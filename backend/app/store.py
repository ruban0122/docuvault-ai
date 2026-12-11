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


class PostgresStore:
    def __init__(self, url: str):
        import psycopg
        from pgvector.psycopg import register_vector

        self.url = url
        self.psycopg = psycopg
        self.register_vector = register_vector
        with self.connect(register=False) as conn:
            for sql in sorted(Path(__file__).parent.parent.glob("migrations/*.sql")):
                conn.execute(sql.read_text())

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
