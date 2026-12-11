"""Step 1 and 2 of RAG: get text out of a PDF, then cut it into chunks."""
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader


@dataclass
class Chunk:
    filename: str
    page: int
    text: str


def extract_pages(data: bytes) -> list[tuple[int, str]]:
    """Return (page_number, text) for every page that has text."""
    reader = PdfReader(BytesIO(data))
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        text = " ".join((page.extract_text() or "").split())
        if text:
            pages.append((number, text))
    return pages


def chunk_pages(filename, pages, tokenizer, max_tokens=220, overlap=40) -> list[Chunk]:
    """Cut each page into overlapping windows measured in tokens.

    The embedding model reads at most 256 tokens and silently ignores the rest,
    so we stay below that. Chunks never cross pages, so citations stay exact.
    The overlap keeps a sentence on a boundary visible in both chunks.
    """
    chunks = []
    for number, text in pages:
        # offsets = where each token starts and ends in the original string
        offsets = tokenizer(
            text, add_special_tokens=False, return_offsets_mapping=True, verbose=False
        )["offset_mapping"]
        start = 0
        while start < len(offsets):
            window = offsets[start : start + max_tokens]
            chunks.append(Chunk(filename, number, text[window[0][0] : window[-1][1]]))
            if start + max_tokens >= len(offsets):
                break
            start += max_tokens - overlap
    return chunks
