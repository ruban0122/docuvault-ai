"""The web API. Run with: uvicorn app.main:app --reload

Every endpoint needs a logged-in user, and only touches that user's documents.
"""
import json
import logging
import os
from functools import lru_cache
from uuid import UUID

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.answer import gemini_stream, search_text, stream_answer
from app.auth import get_user_id
from app.documents import chunk_pages, extract_pages
from app.store import MemoryStore, PostgresStore

load_dotenv()
app = FastAPI(title="DocuVault AI")
# Saved in Supabase when DATABASE_URL is set, otherwise kept in memory.
store = PostgresStore(os.environ["DATABASE_URL"]) if os.getenv("DATABASE_URL") else MemoryStore()
# Vercel refuses request bodies over 4.5 MB, so files stay safely below that.
MAX_BYTES = 4 * 1024 * 1024


def limit(name: str, default: int) -> int:
    """Limits come from environment variables, so they can change without new code."""
    return int(os.getenv(name, default))


def charge(user_id: str, kind: str) -> None:
    """Counts one question or upload against today's limits, or refuses with 429.

    Two limits: one per user, and one for everyone together, which protects the
    shared free Gemini quota even if many people sign up.
    """
    per_user = limit(f"DAILY_{kind.upper()}_LIMIT", 30 if kind == "question" else 10)
    everyone = limit(f"GLOBAL_DAILY_{kind.upper()}_LIMIT", 300 if kind == "question" else 100)
    if not store.use(user_id, kind, per_user):
        raise HTTPException(429, f"You have reached today's limit of {per_user} {kind}s. It resets at midnight UTC.")
    if not store.use("everyone", kind, everyone):
        store.undo_use(user_id, kind)  # the user should not pay for a refused request
        raise HTTPException(429, "DocuVault AI has reached its daily limit for everyone. Please try again tomorrow.")


@lru_cache
def get_embedder():
    from app.embeddings import Embedder

    return Embedder()


def get_llm():
    return gemini_stream


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    conversation_id: UUID | None = None  # empty = start a new chat


@app.get("/health")
def health():
    """Lets the host check the server is up, without logging in.

    It also runs a tiny query, so a scheduled ping counts as database activity
    and the free Supabase project does not pause after a quiet week.
    """
    try:
        store.ping()
    except Exception:
        logging.getLogger("uvicorn.error").exception("Database check failed")
        raise HTTPException(503, "Database unavailable")
    return {"status": "ok", "database": "ok"}


@app.get("/documents")
def list_documents(user_id: str = Depends(get_user_id)):
    return store.list_documents(user_id)


@app.post("/documents")
def upload(file: UploadFile, user_id: str = Depends(get_user_id), embedder=Depends(get_embedder)):
    filename = (file.filename or "document.pdf")[:200]
    if store.has(user_id, filename):
        raise HTTPException(409, "A file with this name is already uploaded")
    max_documents = limit("MAX_DOCUMENTS_PER_USER", 10)
    if len(store.list_documents(user_id)) >= max_documents:
        raise HTTPException(403, f"You can keep up to {max_documents} documents. Delete one to upload another.")
    charge(user_id, "upload")
    try:
        return process_upload(file, filename, user_id, embedder)
    except HTTPException:
        # A file we refused (too big, not a PDF...) does not count as an upload.
        store.undo_use(user_id, "upload")
        store.undo_use("everyone", "upload")
        raise


def process_upload(file, filename, user_id, embedder):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File is larger than 4 MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(415, "Only PDF files are supported for now")
    try:
        pages = extract_pages(data)
    except Exception:
        raise HTTPException(422, "Could not read this PDF")
    if not pages:
        raise HTTPException(422, "No text found (scanned PDFs are not supported yet)")
    max_pages = limit("MAX_PAGES_PER_DOCUMENT", 100)
    if len(pages) > max_pages:
        raise HTTPException(413, f"This PDF has {len(pages)} pages; the limit is {max_pages}.")
    chunks = chunk_pages(filename, pages, embedder.tokenizer)
    store.add(user_id, filename, len(pages), chunks, embedder.encode([c.text for c in chunks]))
    return {"filename": filename, "pages": len(pages), "chunks": len(chunks)}


@app.delete("/documents/{filename}")
def delete(filename: str, user_id: str = Depends(get_user_id)):
    if not store.delete(user_id, filename):
        raise HTTPException(404, "Document not found")
    return {"deleted": filename}


@app.get("/conversations")
def list_conversations(user_id: str = Depends(get_user_id)):
    return store.list_conversations(user_id)


@app.get("/conversations/{conversation_id}/messages")
def get_messages(conversation_id: UUID, user_id: str = Depends(get_user_id)):
    messages = store.get_messages(user_id, str(conversation_id))
    if messages is None:
        raise HTTPException(404, "Conversation not found")
    return messages


@app.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: UUID, user_id: str = Depends(get_user_id)):
    if not store.delete_conversation(user_id, str(conversation_id)):
        raise HTTPException(404, "Conversation not found")
    return {"deleted": str(conversation_id)}


def error_message(error: Exception) -> str:
    if isinstance(error, KeyError):
        return "GEMINI_API_KEY is not set in backend/.env"
    logging.getLogger("uvicorn.error").exception("Gemini request failed")
    if getattr(error, "code", None) in (429, 503):
        return "The AI model is busy or over quota. Try again shortly."
    return "The AI service request failed"


@app.post("/ask")
def ask(body: Question, user_id: str = Depends(get_user_id), embedder=Depends(get_embedder), llm=Depends(get_llm)):
    """Streams the answer as NDJSON: one JSON object per line.

    {"type": "delta", "text": "..."}   a new piece of the answer
    {"type": "done", "answer": ..., "citations": [...], "conversation_id": ...}
    {"type": "error", "detail": "..."}
    """
    history = []
    if body.conversation_id:
        history = store.get_messages(user_id, str(body.conversation_id))
        if history is None:
            raise HTTPException(404, "Conversation not found")
    charge(user_id, "question")
    hits = store.search(user_id, embedder.encode([search_text(body.question, history)])[0])

    def events():
        try:
            for event in stream_answer(body.question, hits, llm, history):
                if event["type"] == "done":
                    # Saved only once the answer is complete, so a failed request leaves no half chat.
                    conversation_id = str(body.conversation_id or store.create_conversation(user_id, body.question[:80]))
                    store.add_messages(conversation_id, [
                        {"role": "user", "content": body.question},
                        {"role": "assistant", "content": event["answer"], "citations": event["citations"]},
                    ])
                    event["conversation_id"] = conversation_id
                yield json.dumps(event) + "\n"
        except Exception as error:
            # The 200 status is already sent once streaming starts, so errors travel as an event.
            yield json.dumps({"type": "error", "detail": error_message(error)}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")
