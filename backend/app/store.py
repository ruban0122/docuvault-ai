"""Step 3 and 4: keep embeddings and find the closest ones to a question.

MemoryStore is used by fast tests. PostgresStore keeps data in Supabase.
Both have the same methods, so the rest of the app doesn't care which one it gets.
"""
from pathlib import Path

import numpy as np

from app.documents import Chunk


class MemoryStore:
    def __init__(self):
        self.chunks: list[Chunk] = []
        self.vectors: list[np.ndarray] = []

    def has(self, filename: str) -> bool:
        return any(c.filename == filename for c in self.chunks)

    def list_documents(self) -> list[dict]:
        pages: dict[str, set[int]] = {}
        for chunk in self.chunks:
            pages.setdefault(chunk.filename, set()).add(chunk.page)
        return [{"filename": name, "pages": len(numbers)} for name, numbers in pages.items()]

    def add(self, filename: str, pages: int, chunks: list[Chunk], vectors) -> None:
        self.chunks.extend(chunks)
        self.vectors.extend(vectors)

    def search(self, query: np.ndarray, k: int = 5) -> list[tuple[Chunk, float]]:
        if not self.chunks:
            return []
        # Vectors have length 1, so the dot product is the cosine similarity.
        scores = np.stack(self.vectors) @ query
        best = np.argsort(scores)[::-1][:k]
        return [(self.chunks[i], float(scores[i])) for i in best]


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

    def has(self, filename: str) -> bool:
        with self.connect() as conn:
            return conn.execute("select 1 from documents where filename = %s", (filename,)).fetchone() is not None

    def list_documents(self) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("select filename, pages from documents order by created_at").fetchall()
        return [{"filename": f, "pages": p} for f, p in rows]

    def add(self, filename: str, pages: int, chunks: list[Chunk], vectors) -> None:
        # One transaction: either the document and all its chunks are saved, or nothing.
        with self.connect() as conn, conn.transaction():
            doc_id = conn.execute(
                "insert into documents (filename, pages) values (%s, %s) returning id", (filename, pages)
            ).fetchone()[0]
            with conn.cursor() as cur:
                cur.executemany(
                    "insert into chunks (document_id, page, text, embedding) values (%s, %s, %s, %s)",
                    [(doc_id, c.page, c.text, np.asarray(v, dtype=np.float32)) for c, v in zip(chunks, vectors)],
                )

    def search(self, query: np.ndarray, k: int = 5) -> list[tuple[Chunk, float]]:
        # <=> is pgvector's cosine distance; similarity = 1 - distance.
        with self.connect() as conn:
            rows = conn.execute(
                """select d.filename, c.page, c.text, 1 - (c.embedding <=> %s) as score
                   from chunks c join documents d on d.id = c.document_id
                   order by c.embedding <=> %s limit %s""",
                (np.asarray(query, dtype=np.float32),) * 2 + (k,),
            ).fetchall()
        return [(Chunk(f, p, t), float(s)) for f, p, t, s in rows]
