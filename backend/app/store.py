"""Step 3 and 4: keep embeddings and find the closest ones to a question.

Every method takes the user's id, so one user can never read or search
another user's documents. MemoryStore is for fast tests; PostgresStore keeps
data in Supabase. Both have the same methods.
"""
from pathlib import Path

import numpy as np

from app.documents import Chunk


class MemoryStore:
    def __init__(self):
        self.rows: list[tuple[str, Chunk, np.ndarray]] = []  # (user_id, chunk, vector)
        self.docs: dict[tuple[str, str], int] = {}  # (user_id, filename) -> pages
        self.conversations: dict[str, dict] = {}
        self.usage: dict[tuple, int] = {}

    def has(self, user_id: str, filename: str) -> bool:
        return (user_id, filename) in self.docs

    def list_documents(self, user_id: str) -> list[dict]:
        return [{"filename": f, "pages": p} for (u, f), p in self.docs.items() if u == user_id]

    def add(self, user_id: str, filename: str, pages: int, chunks: list[Chunk], vectors) -> None:
        self.docs[(user_id, filename)] = pages
        self.rows += [(user_id, c, v) for c, v in zip(chunks, vectors)]

    def delete(self, user_id: str, filename: str) -> bool:
        if self.docs.pop((user_id, filename), None) is None:
            return False
        self.rows = [r for r in self.rows if (r[0], r[1].filename) != (user_id, filename)]
        return True

    def search(self, user_id: str, query: np.ndarray, k: int = 5) -> list[tuple[Chunk, float]]:
        mine = [(c, v) for u, c, v in self.rows if u == user_id]
        if not mine:
            return []
        # Vectors have length 1, so the dot product is the cosine similarity.
        scores = np.stack([v for _, v in mine]) @ query
        best = np.argsort(scores)[::-1][:k]
        return [(mine[i][0], float(scores[i])) for i in best]

    # --- chat history ---
    def create_conversation(self, user_id: str, title: str) -> str:
        import uuid

        conversation_id = str(uuid.uuid4())
        self.conversations[conversation_id] = {"user_id": user_id, "title": title, "messages": []}
        return conversation_id

    def list_conversations(self, user_id: str) -> list[dict]:
        return [{"id": i, "title": c["title"]} for i, c in reversed(self.conversations.items()) if c["user_id"] == user_id]

    def get_messages(self, user_id: str, conversation_id: str) -> list[dict] | None:
        conversation = self.conversations.get(conversation_id)
        if not conversation or conversation["user_id"] != user_id:
            return None  # not found, or someone else's
        return list(conversation["messages"])

    def add_messages(self, conversation_id: str, messages: list[dict]) -> None:
        self.conversations[conversation_id]["messages"] += messages

    def delete_conversation(self, user_id: str, conversation_id: str) -> bool:
        if self.get_messages(user_id, conversation_id) is None:
            return False
        del self.conversations[conversation_id]
        return True

    def ping(self) -> None:
        """Nothing to check: memory is always there."""

    # --- usage limits ---
    def use(self, user_id: str, kind: str, limit: int) -> bool:
        """Count one use. Returns False (and counts nothing) if the limit is reached."""
        from datetime import datetime, timezone

        key = (user_id, datetime.now(timezone.utc).date(), kind)
        if self.usage.get(key, 0) >= limit:
            return False
        self.usage[key] = self.usage.get(key, 0) + 1
        return True

    def undo_use(self, user_id: str, kind: str) -> None:
        from datetime import datetime, timezone

        key = (user_id, datetime.now(timezone.utc).date(), kind)
        self.usage[key] = max(self.usage.get(key, 0) - 1, 0)


class PostgresStore:
    def __init__(self, url: str):
        import psycopg
        from pgvector.psycopg import register_vector

        self.url = url
        self.psycopg = psycopg
        self.register_vector = register_vector
        self.migrate()

    def migrate(self):
        """Apply each file in migrations/ once, in order, and remember it.

        The advisory lock makes a second process (a reloading server, a test run)
        wait instead of changing the same tables at the same time.
        """
        with self.connect(register=False) as conn, conn.transaction():
            conn.execute("select pg_advisory_xact_lock(4242)")
            conn.execute("create table if not exists schema_migrations (name text primary key)")
            conn.execute("alter table schema_migrations enable row level security")
            done = {row[0] for row in conn.execute("select name from schema_migrations")}
            for sql in sorted(Path(__file__).parent.parent.glob("migrations/*.sql")):
                if sql.name not in done:
                    conn.execute(sql.read_text())
                    conn.execute("insert into schema_migrations (name) values (%s)", (sql.name,))

    def connect(self, register=True):
        # prepare_threshold=None: the Supabase pooler can't keep prepared statements.
        conn = self.psycopg.connect(self.url, prepare_threshold=None)
        if register:
            self.register_vector(conn)  # lets us pass numpy arrays as vectors
        return conn

    def has(self, user_id: str, filename: str) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "select 1 from documents where user_id = %s and filename = %s", (user_id, filename)
            ).fetchone()
        return row is not None

    def list_documents(self, user_id: str) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute(
                "select filename, pages from documents where user_id = %s order by created_at", (user_id,)
            ).fetchall()
        return [{"filename": f, "pages": p} for f, p in rows]

    def add(self, user_id: str, filename: str, pages: int, chunks: list[Chunk], vectors) -> None:
        # One transaction: either the document and all its chunks are saved, or nothing.
        with self.connect() as conn, conn.transaction():
            doc_id = conn.execute(
                "insert into documents (user_id, filename, pages) values (%s, %s, %s) returning id",
                (user_id, filename, pages),
            ).fetchone()[0]
            with conn.cursor() as cur:
                cur.executemany(
                    "insert into chunks (document_id, page, text, embedding) values (%s, %s, %s, %s)",
                    [(doc_id, c.page, c.text, np.asarray(v, dtype=np.float32)) for c, v in zip(chunks, vectors)],
                )

    def delete(self, user_id: str, filename: str) -> bool:
        # "on delete cascade" in the schema removes the chunks too.
        with self.connect() as conn:
            cur = conn.execute("delete from documents where user_id = %s and filename = %s", (user_id, filename))
            return cur.rowcount > 0

    def search(self, user_id: str, query: np.ndarray, k: int = 5) -> list[tuple[Chunk, float]]:
        # <=> is pgvector's cosine distance; similarity = 1 - distance.
        # The where clause is the isolation: only this user's chunks are considered.
        vector = np.asarray(query, dtype=np.float32)
        with self.connect() as conn:
            rows = conn.execute(
                """select d.filename, c.page, c.text, 1 - (c.embedding <=> %s) as score
                   from chunks c join documents d on d.id = c.document_id
                   where d.user_id = %s
                   order by c.embedding <=> %s limit %s""",
                (vector, user_id, vector, k),
            ).fetchall()
        return [(Chunk(f, p, t), float(s)) for f, p, t, s in rows]

    # --- chat history ---
    def create_conversation(self, user_id: str, title: str) -> str:
        with self.connect() as conn:
            row = conn.execute(
                "insert into conversations (user_id, title) values (%s, %s) returning id", (user_id, title)
            ).fetchone()
        return str(row[0])

    def list_conversations(self, user_id: str) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute(
                "select id, title from conversations where user_id = %s order by updated_at desc limit 50", (user_id,)
            ).fetchall()
        return [{"id": str(i), "title": t} for i, t in rows]

    def get_messages(self, user_id: str, conversation_id: str) -> list[dict] | None:
        with self.connect() as conn:
            # Checking the owner first means a guessed id from another user returns nothing.
            owner = conn.execute(
                "select 1 from conversations where id = %s and user_id = %s", (conversation_id, user_id)
            ).fetchone()
            if owner is None:
                return None
            rows = conn.execute(
                "select role, content, citations from messages where conversation_id = %s order by id",
                (conversation_id,),
            ).fetchall()
        return [{"role": r, "content": c, "citations": cit} for r, c, cit in rows]

    def add_messages(self, conversation_id: str, messages: list[dict]) -> None:
        from psycopg.types.json import Jsonb

        with self.connect() as conn, conn.transaction():
            with conn.cursor() as cur:
                cur.executemany(
                    "insert into messages (conversation_id, role, content, citations) values (%s, %s, %s, %s)",
                    [(conversation_id, m["role"], m["content"], Jsonb(m.get("citations", []))) for m in messages],
                )
            conn.execute("update conversations set updated_at = now() where id = %s", (conversation_id,))

    def delete_conversation(self, user_id: str, conversation_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("delete from conversations where id = %s and user_id = %s", (conversation_id, user_id))
            return cur.rowcount > 0

    # --- usage limits ---
    def use(self, user_id: str, kind: str, limit: int) -> bool:
        """Count one use. Returns False (and counts nothing) if the limit is reached.

        One statement does the check and the +1 together, so two requests at the
        same moment cannot both slip past the limit.
        """
        with self.connect() as conn:
            row = conn.execute(
                """insert into usage (user_id, day, kind, count)
                   values (%s, (now() at time zone 'utc')::date, %s, 1)
                   on conflict (user_id, day, kind)
                   do update set count = usage.count + 1 where usage.count < %s
                   returning count""",
                (user_id, kind, limit),
            ).fetchone()
        return row is not None and row[0] <= limit

    def undo_use(self, user_id: str, kind: str) -> None:
        """Gives a use back, e.g. when an upload turned out to be invalid."""
        with self.connect() as conn:
            conn.execute(
                """update usage set count = greatest(count - 1, 0)
                   where user_id = %s and day = (now() at time zone 'utc')::date and kind = %s""",
                (user_id, kind),
            )

    def ping(self) -> None:
        """Raises if the database cannot be reached."""
        with self.connect(register=False) as conn:
            conn.execute("select 1")
