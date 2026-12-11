"""Runs the real PDF reader and embedding model. Only Gemini is faked."""
from io import BytesIO

import pytest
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


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "store", MemoryStore())
    main.app.dependency_overrides[main.get_llm] = lambda: lambda prompt: "You get 14 days. [1]"
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def test_upload_then_ask_cites_the_right_page(client):
    pdf = make_pdf([
        "The office kitchen is cleaned every Friday afternoon.",
        "Employees are entitled to 14 days of annual leave after one year of service.",
    ])
    uploaded = client.post("/documents", files={"file": ("handbook.pdf", pdf)})
    assert uploaded.json() == {"filename": "handbook.pdf", "pages": 2, "chunks": 2}

    result = client.post("/ask", json={"question": "How many annual leave days do I get?"}).json()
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
    assert gemini("hi", client=client) == "ok [1]"
    assert len(tried) == 2


def test_lists_documents_and_rejects_duplicates(client):
    pdf = make_pdf(["Annual leave is 14 days."])
    client.post("/documents", files={"file": ("a.pdf", pdf)})
    assert client.get("/documents").json() == [{"filename": "a.pdf", "pages": 1}]
    assert client.post("/documents", files={"file": ("a.pdf", pdf)}).status_code == 409
