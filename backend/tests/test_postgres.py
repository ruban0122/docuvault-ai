"""Talks to the real database in DATABASE_URL. Skipped if it isn't set."""
import os
import uuid

import pytest
from dotenv import load_dotenv

from app.documents import Chunk

load_dotenv()
pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL not set")


def test_saved_chunks_survive_a_new_connection_and_are_searchable():
    from app.main import get_embedder
    from app.store import PostgresStore

    embedder = get_embedder()
    name = f"test-{uuid.uuid4().hex}.pdf"
    chunks = [Chunk(name, 1, "The kitchen is cleaned on Fridays."),
              Chunk(name, 2, "Employees get 14 days of annual leave.")]
    PostgresStore(os.environ["DATABASE_URL"]).add(name, 2, chunks, embedder.encode([c.text for c in chunks]))
    try:
        store = PostgresStore(os.environ["DATABASE_URL"])  # a fresh store, like after a restart
        assert store.has(name)
        assert {"filename": name, "pages": 2} in store.list_documents()
        best, score = store.search(embedder.encode(["How much annual leave?"])[0], k=50)[0]
        assert (best.filename, best.page) == (name, 2) and score > 0.3
    finally:
        with store.connect() as conn:
            conn.execute("delete from documents where filename = %s", (name,))
