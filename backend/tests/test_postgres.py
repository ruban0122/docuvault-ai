"""Talks to the real database in DATABASE_URL. Skipped if it isn't set."""
import os
import uuid

import pytest
from dotenv import load_dotenv

from app.documents import Chunk

load_dotenv()
pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="no database configured")


def test_saved_chunks_survive_a_new_connection_and_are_searchable():
    from app.main import get_embedder
    from app.store import PostgresStore

    embedder = get_embedder()
    name = f"test-{uuid.uuid4().hex}.pdf"
    chunks = [Chunk(name, 1, "The kitchen is cleaned on Fridays."),
              Chunk(name, 2, "Employees get 14 days of annual leave.")]
    alice, bob = str(uuid.uuid4()), str(uuid.uuid4())
    PostgresStore(os.environ["TEST_DATABASE_URL"]).add(alice, name, 2, chunks, embedder.encode([c.text for c in chunks]))
    try:
        store = PostgresStore(os.environ["TEST_DATABASE_URL"])  # a fresh store, like after a restart
        assert store.has(alice, name) and not store.has(bob, name)
        assert store.list_documents(alice) == [{"filename": name, "pages": 2}]
        question = embedder.encode(["How much annual leave?"])[0]
        best, score = store.search(alice, question)[0]
        assert (best.filename, best.page) == (name, 2) and score > 0.3
        assert store.search(bob, question) == []  # isolation, checked in the real database
        assert not store.delete(bob, name)
    finally:
        with store.connect() as conn:
            conn.execute("delete from documents where filename = %s", (name,))


def test_conversations_are_saved_and_private():
    from app.store import PostgresStore

    store = PostgresStore(os.environ["TEST_DATABASE_URL"])
    alice, bob = str(uuid.uuid4()), str(uuid.uuid4())
    conversation = store.create_conversation(alice, "Leave question")
    try:
        citation = {"id": 1, "filename": "h.pdf", "page": 2, "excerpt": "14 days"}
        store.add_messages(conversation, [
            {"role": "user", "content": "How much leave?"},
            {"role": "assistant", "content": "14 days [1]", "citations": [citation]},
        ])
        assert store.list_conversations(alice) == [{"id": conversation, "title": "Leave question"}]
        assert store.get_messages(alice, conversation)[1]["citations"] == [citation]
        assert store.get_messages(bob, conversation) is None
        assert not store.delete_conversation(bob, conversation)
    finally:
        assert store.delete_conversation(alice, conversation)


def test_usage_limit_is_enforced_in_the_database():
    from app.store import PostgresStore

    store = PostgresStore(os.environ["TEST_DATABASE_URL"])
    user = f"test-{uuid.uuid4().hex}"
    try:
        assert store.use(user, "question", 2) and store.use(user, "question", 2)
        assert not store.use(user, "question", 2)  # third one refused
        store.undo_use(user, "question")
        assert store.use(user, "question", 2)  # a use given back can be used again
    finally:
        with store.connect() as conn:
            conn.execute("delete from usage where user_id = %s", (user,))
