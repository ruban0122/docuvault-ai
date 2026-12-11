"""Turn text into vectors with a free model that runs on your own machine."""
from sentence_transformers import SentenceTransformer


class Embedder:
    def __init__(self, name="sentence-transformers/all-MiniLM-L6-v2"):
        self.model = SentenceTransformer(name)
        self.tokenizer = self.model.tokenizer

    def encode(self, texts: list[str]):
        return self.model.encode(texts, normalize_embeddings=True)
