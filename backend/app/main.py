"""The web API. Run with: uvicorn app.main:app --reload

Every endpoint needs a logged-in user, and only touches that user's documents.
"""
import logging
import os
from functools import lru_cache

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.answer import answer, gemini
from app.auth import get_user_id
from app.documents import chunk_pages, extract_pages
from app.store import MemoryStore, PostgresStore

load_dotenv()
app = FastAPI(title="DocuVault AI")
# Saved in Supabase when DATABASE_URL is set, otherwise kept in memory.
store = PostgresStore(os.environ["DATABASE_URL"]) if os.getenv("DATABASE_URL") else MemoryStore()
MAX_BYTES = 10 * 1024 * 1024


@lru_cache
def get_embedder():
    from app.embeddings import Embedder

    return Embedder()


def get_llm():
    return gemini


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


@app.get("/documents")
def list_documents(user_id: str = Depends(get_user_id)):
    return store.list_documents(user_id)


@app.post("/documents")
def upload(file: UploadFile, user_id: str = Depends(get_user_id), embedder=Depends(get_embedder)):
    filename = (file.filename or "document.pdf")[:200]
    if store.has(user_id, filename):
        raise HTTPException(409, "A file with this name is already uploaded")
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File is larger than 10 MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(415, "Only PDF files are supported for now")
    try:
        pages = extract_pages(data)
    except Exception:
        raise HTTPException(422, "Could not read this PDF")
    if not pages:
        raise HTTPException(422, "No text found (scanned PDFs are not supported yet)")
    chunks = chunk_pages(filename, pages, embedder.tokenizer)
    store.add(user_id, filename, len(pages), chunks, embedder.encode([c.text for c in chunks]))
    return {"filename": filename, "pages": len(pages), "chunks": len(chunks)}


@app.delete("/documents/{filename}")
def delete(filename: str, user_id: str = Depends(get_user_id)):
    if not store.delete(user_id, filename):
        raise HTTPException(404, "Document not found")
    return {"deleted": filename}


@app.post("/ask")
def ask(body: Question, user_id: str = Depends(get_user_id), embedder=Depends(get_embedder), llm=Depends(get_llm)):
    hits = store.search(user_id, embedder.encode([body.question])[0])
    try:
        return answer(body.question, hits, llm)
    except KeyError:
        raise HTTPException(503, "GEMINI_API_KEY is not set in backend/.env")
    except Exception as error:
        logging.getLogger("uvicorn.error").exception("Gemini request failed")
        if getattr(error, "code", None) in (429, 503):
            raise HTTPException(503, "The AI model is busy or over quota. Try again shortly.")
        raise HTTPException(502, "The AI service request failed")
