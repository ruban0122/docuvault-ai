"""Turn text into vectors with a free model that runs on your own machine.

The model is all-MiniLM-L6-v2 in ONNX format, run by onnxruntime (through the
fastembed library). It gives the same vectors as the PyTorch version, but
without PyTorch the backend needs a fraction of the memory and disk space,
which lets it run on free serverless hosting.
"""
import os
import tempfile

# Serverless hosts like Vercel only allow writing to the temp folder (/tmp).
# The Hugging Face download library keeps its own cache in ~/.cache, separate
# from the model folder, so point it at the temp folder too. This must run
# before fastembed (and with it huggingface_hub) is imported.
os.environ.setdefault("HF_HOME", os.path.join(tempfile.gettempdir(), "huggingface"))

import numpy as np  # noqa: E402
from fastembed import TextEmbedding  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402

MODEL = "sentence-transformers/all-MiniLM-L6-v2"


class TokenCounter:
    """Splits text into the model's tokens, so chunks can be measured in tokens.

    It is called like a Hugging Face tokenizer (the chunker was written for
    that): tokenizer(text, add_special_tokens=False, return_offsets_mapping=True).
    """

    def __init__(self, tokenizer: Tokenizer):
        # A copy without truncation: fastembed's own copy cuts text at 256 tokens,
        # which would hide that a chunk is too long.
        self.tokenizer = Tokenizer.from_str(tokenizer.to_str())
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()

    def __call__(self, text, add_special_tokens=True, return_offsets_mapping=False, verbose=False):
        encoding = self.tokenizer.encode(text, add_special_tokens=add_special_tokens)
        return {"input_ids": encoding.ids, "offset_mapping": encoding.offsets}


class Embedder:
    def __init__(self, name=MODEL):
        # EMBED_CACHE_DIR lets the deployed app use model files bundled with it.
        self.model = TextEmbedding(name, cache_dir=os.getenv("EMBED_CACHE_DIR") or None)
        # (empty counts as unset: fastembed then uses the temp folder, /tmp on Linux)
        self.tokenizer = TokenCounter(self.model.model.tokenizer)

    def encode(self, texts: list[str]) -> np.ndarray:
        vectors = np.array(list(self.model.embed(texts)), dtype=np.float32)
        # Length 1 for every vector, so a dot product is the cosine similarity.
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
