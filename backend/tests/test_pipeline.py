"""Runs the real PDF reader and embedding model. Only Gemini is faked."""
import json
from io import BytesIO

import pytest
from fastapi import Header
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app import main
from app.answer import NOT_FOUND, answer
from app.documents import Chunk, chunk_pages
from app.store import MemoryStore


def make_pdf(pages):
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    for text in pages:
        pdf.drawString(50, 750, text)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def ask(client, question, headers=None, conversation_id=None):
    """Reads the streamed reply and returns (pieces of text, final event)."""
    response = client.post("/ask", json={"question": question, "conversation_id": conversation_id}, headers=headers)
    assert response.status_code == 200, response.text
    events = [json.loads(line) for line in response.text.splitlines()]
    return [e["text"] for e in events if e["type"] == "delta"], events[-1]


def fake_user(x_test_user: str = Header("alice")):
    """Stands in for the real login check; the X-Test-User header picks the user."""
    return x_test_user


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "store", MemoryStore())
    main.app.dependency_overrides[main.get_llm] = lambda: lambda prompt: iter(["You get ", "14 days. [1]"])
    # Pretend to be a logged-in user; the "X-Test-User" header picks which one.
    main.app.dependency_overrides[main.get_user_id] = fake_user
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def test_upload_then_ask_cites_the_right_page(client):
    pdf = make_pdf([
        "The office kitchen is cleaned every Friday afternoon.",
        "Employees are entitled to 14 days of annual leave after one year of service.",
    ])
    uploaded = client.post("/documents", files={"file": ("handbook.pdf", pdf)})
    assert uploaded.json() == {"filename": "handbook.pdf", "pages": 2, "chunks": 2}

    pieces, result = ask(client, "How many annual leave days do I get?")
    assert pieces == ["You get ", "14 days. [1]"]  # arrived piece by piece
    assert result["citations"][0]["page"] == 2
    assert result["citations"][0]["filename"] == "handbook.pdf"


def test_rejects_non_pdf(client):
    assert client.post("/documents", files={"file": ("a.pdf", b"hello")}).status_code == 415


def test_long_pages_are_split_within_the_model_limit():
    tokenizer = main.get_embedder().tokenizer
    chunks = chunk_pages("a.pdf", [(1, "annual leave policy " * 300)], tokenizer)
    assert len(chunks) > 1
    assert all(len(tokenizer(c.text)["input_ids"]) <= 256 for c in chunks)


def test_refuses_weak_matches_and_made_up_citations():
    chunk = Chunk("a.pdf", 1, "text")
    assert answer("q", [(chunk, 0.01)], llm=lambda p: "x [1]")["answer"] == NOT_FOUND
    assert answer("q", [(chunk, 0.9)], llm=lambda p: "x [7]")["answer"] == NOT_FOUND
    assert answer("q", [(chunk, 0.9)], llm=lambda p: "INSUFFICIENT")["answer"] == NOT_FOUND


def test_busy_model_falls_back_to_the_next_one():
    from types import SimpleNamespace

    from google.genai import errors

    from app.answer import gemini

    tried = []

    def generate_content(model, **kwargs):
        tried.append(model)
        if len(tried) == 1:
            raise errors.ServerError(503, {"error": {"message": "busy"}})
        return SimpleNamespace(text="ok [1]")

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    import app.answer as answer_module
    answer_module._resting_until.clear()
    assert gemini("hi", client=client) == "ok [1]"
    assert len(tried) == 2
    # The busy model is now resting: the next question goes straight to the backup.
    assert gemini("hi", client=client) == "ok [1]"
    assert tried[2] == tried[1]
    answer_module._resting_until.clear()


def test_lists_documents_and_rejects_duplicates(client):
    pdf = make_pdf(["Annual leave is 14 days."])
    client.post("/documents", files={"file": ("a.pdf", pdf)})
    assert client.get("/documents").json() == [{"filename": "a.pdf", "pages": 1}]
    assert client.post("/documents", files={"file": ("a.pdf", pdf)}).status_code == 409


def test_users_cannot_see_search_or_delete_each_others_documents(client):
    client.post("/documents", files={"file": ("secret.pdf", make_pdf(["Alice salary is 9000."]))})
    bob = {"X-Test-User": "bob"}
    assert client.get("/documents", headers=bob).json() == []
    _, asked = ask(client, "What is Alice salary?", headers=bob)
    assert asked["answer"] == NOT_FOUND and asked["citations"] == []
    assert client.delete("/documents/secret.pdf", headers=bob).status_code == 404
    assert client.get("/documents").json() == [{"filename": "secret.pdf", "pages": 1}]
    # Bob may use the same filename for his own file.
    assert client.post("/documents", files={"file": ("secret.pdf", make_pdf(["Bob notes."]))}, headers=bob).status_code == 200


def test_owner_can_delete(client):
    client.post("/documents", files={"file": ("a.pdf", make_pdf(["Leave is 14 days."]))})
    assert client.delete("/documents/a.pdf").status_code == 200
    assert client.get("/documents").json() == []


def test_requests_without_a_login_token_are_rejected(monkeypatch):
    from types import SimpleNamespace

    import app.auth

    # Supabase is faked: it answers 401 for any token, as it does for a forged one.
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "test")
    monkeypatch.setattr(app.auth.httpx, "get", lambda *a, **k: SimpleNamespace(status_code=401))
    main.app.dependency_overrides.clear()
    plain = TestClient(main.app)
    assert plain.get("/documents").status_code == 401
    assert plain.post("/ask", json={"question": "anything?"}).status_code == 401
    assert plain.get("/documents", headers={"Authorization": "Bearer not-a-real-token"}).status_code == 401


def test_chat_history_is_saved_private_and_used_for_follow_ups(client, monkeypatch):
    client.post("/documents", files={"file": ("h.pdf", make_pdf(["Annual leave is 14 days.", "Sick leave is 10 days."]))})
    _, first = ask(client, "How much annual leave?")
    conversation = first["conversation_id"]
    assert client.get("/conversations").json() == [{"id": conversation, "title": "How much annual leave?"}]

    prompts = []
    main.app.dependency_overrides[main.get_llm] = lambda: lambda prompt: prompts.append(prompt) or iter(["Ten days. [1]"])
    _, second = ask(client, "And sick leave?", conversation_id=conversation)
    assert second["conversation_id"] == conversation
    assert "How much annual leave?" in prompts[0]  # earlier turn sent along for context

    messages = client.get(f"/conversations/{conversation}/messages").json()
    assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant"]
    assert messages[1]["citations"][0]["filename"] == "h.pdf"

    bob = {"X-Test-User": "bob"}
    assert client.get("/conversations", headers=bob).json() == []
    assert client.get(f"/conversations/{conversation}/messages", headers=bob).status_code == 404
    assert client.post("/ask", json={"question": "hello there", "conversation_id": conversation}, headers=bob).status_code == 404
    assert client.delete(f"/conversations/{conversation}", headers=bob).status_code == 404
    assert client.delete(f"/conversations/{conversation}").status_code == 200


def test_refusal_word_is_never_streamed(client):
    client.post("/documents", files={"file": ("h.pdf", make_pdf(["Annual leave is 14 days."]))})
    main.app.dependency_overrides[main.get_llm] = lambda: lambda prompt: iter(["INSUFF", "ICIENT"])
    pieces, result = ask(client, "How much annual leave?")
    assert pieces == [] and result["answer"] == NOT_FOUND


def test_ai_failure_arrives_as_an_error_event_and_saves_nothing(client):
    client.post("/documents", files={"file": ("h.pdf", make_pdf(["Annual leave is 14 days."]))})

    def broken(prompt):
        raise RuntimeError("network down")

    main.app.dependency_overrides[main.get_llm] = lambda: broken
    _, result = ask(client, "How much annual leave?")
    assert result == {"type": "error", "detail": "The AI service request failed"}
    assert client.get("/conversations").json() == []


def test_streaming_falls_back_when_the_first_model_is_busy():
    from types import SimpleNamespace

    from google.genai import errors

    from app.answer import gemini_stream

    def generate_content_stream(model, **kwargs):
        if model != "second":
            raise errors.ServerError(503, {"error": {"message": "busy"}})
        return iter([SimpleNamespace(text="a"), SimpleNamespace(text="b")])

    client = SimpleNamespace(models=SimpleNamespace(generate_content_stream=generate_content_stream))
    import app.answer as answer_module
    answer_module._resting_until.clear()
    answer_module.BACKUP_MODELS, saved = ["second"], answer_module.BACKUP_MODELS
    try:
        assert "".join(gemini_stream("hi", client=client)) == "ab"
    finally:
        answer_module.BACKUP_MODELS = saved


def test_sentence_chunks_never_cut_a_sentence_in_half():
    tokenizer = main.get_embedder().tokenizer
    sentences = [f"Rule {i} says employees may request up to {i} remote working days per week." for i in range(40)]
    chunks = chunk_pages("a.pdf", [(1, " ".join(sentences))], tokenizer)
    assert len(chunks) > 1
    for chunk in chunks:
        assert len(tokenizer(chunk.text)["input_ids"]) <= 256
        assert chunk.text.startswith("Rule ") and chunk.text.endswith("per week.")
    assert all(any(s in c.text for c in chunks) for s in sentences)  # nothing lost


def test_reads_grouped_citations():
    chunks = [(Chunk("a.pdf", 1, "x"), 0.9), (Chunk("a.pdf", 2, "y"), 0.9)]
    for reply in ["Two days [1, 2].", "Two days [1][2].", "Two days [1,2]."]:
        result = answer("q", chunks, llm=lambda p, r=reply: r)
        assert [c["page"] for c in result["citations"]] == [1, 2], reply


def test_daily_question_limit_per_user(client, monkeypatch):
    monkeypatch.setenv("DAILY_QUESTION_LIMIT", "2")
    client.post("/documents", files={"file": ("h.pdf", make_pdf(["Annual leave is 14 days."]))})
    ask(client, "How much annual leave?")
    ask(client, "How much annual leave?")
    refused = client.post("/ask", json={"question": "How much annual leave?"})
    assert refused.status_code == 429 and "limit of 2 questions" in refused.json()["detail"]
    ask(client, "How much annual leave?", headers={"X-Test-User": "bob"})  # bob has his own allowance


def test_app_wide_limit_and_refused_requests_cost_nothing(client, monkeypatch):
    monkeypatch.setenv("GLOBAL_DAILY_QUESTION_LIMIT", "1")
    client.post("/documents", files={"file": ("h.pdf", make_pdf(["Annual leave is 14 days."]))})
    ask(client, "How much annual leave?")
    refused = client.post("/ask", json={"question": "Second question?"}, headers={"X-Test-User": "bob"})
    assert refused.status_code == 429 and "for everyone" in refused.json()["detail"]
    # Bob was refused by the app-wide limit, so his own counter was given back.
    from datetime import datetime, timezone
    assert main.store.usage[("bob", datetime.now(timezone.utc).date(), "question")] == 0


def test_upload_limits(client, monkeypatch):
    monkeypatch.setenv("DAILY_UPLOAD_LIMIT", "2")
    monkeypatch.setenv("MAX_PAGES_PER_DOCUMENT", "2")
    # Invalid files do not use up the daily allowance.
    assert client.post("/documents", files={"file": ("bad.pdf", b"not a pdf")}).status_code == 415
    assert client.post("/documents", files={"file": ("big.pdf", make_pdf(["a", "b", "c"]))}).status_code == 413
    assert client.post("/documents", files={"file": ("a.pdf", make_pdf(["a"]))}).status_code == 200
    assert client.post("/documents", files={"file": ("b.pdf", make_pdf(["b"]))}).status_code == 200
    assert client.post("/documents", files={"file": ("c.pdf", make_pdf(["c"]))}).status_code == 429


def test_document_count_limit(client, monkeypatch):
    monkeypatch.setenv("MAX_DOCUMENTS_PER_USER", "1")
    client.post("/documents", files={"file": ("a.pdf", make_pdf(["a"]))})
    refused = client.post("/documents", files={"file": ("b.pdf", make_pdf(["b"]))})
    assert refused.status_code == 403 and "Delete one" in refused.json()["detail"]


def test_rejects_files_over_4_mb(client):
    big = b"%PDF" + b"0" * (4 * 1024 * 1024)
    response = client.post("/documents", files={"file": ("big.pdf", big)})
    assert response.status_code == 413 and "4 MB" in response.json()["detail"]


def test_health_needs_no_login(client):
    main.app.dependency_overrides.clear()
    assert client.get("/health").json() == {"status": "ok", "database": "ok"}
