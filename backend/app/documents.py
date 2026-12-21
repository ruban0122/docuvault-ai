"""Step 1 and 2 of RAG: get text out of a PDF, then cut it into chunks."""
import re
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


# A sentence ends at . ! or ? followed by a space and a capital letter or digit.
# The capital/digit rule stops "9:00 a.m. to 6:00 p.m." from being split.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


def chunk_pages(filename, pages, tokenizer, max_tokens=220, overlap=40, by="sentence") -> list[Chunk]:
    """Cut each page into chunks of at most max_tokens.

    The embedding model reads at most 256 tokens and silently ignores the rest,
    so we stay below that. Chunks never cross pages, so citations stay exact.

    by="sentence" (default) packs whole sentences, so a fact is never cut in half.
    by="tokens" cuts at a fixed token count (the first version, kept for comparison).
    """
    split = _sentence_chunks if by == "sentence" else _token_windows
    return [Chunk(filename, number, part) for number, text in pages for part in split(text, tokenizer, max_tokens, overlap)]


def _count(text, tokenizer) -> int:
    return len(tokenizer(text, add_special_tokens=False, verbose=False)["input_ids"])


def _token_windows(text, tokenizer, max_tokens, overlap) -> list[str]:
    """Overlapping windows of max_tokens tokens, ignoring sentence boundaries."""
    # offsets = where each token starts and ends in the original string
    offsets = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True, verbose=False)["offset_mapping"]
    parts, start = [], 0
    while start < len(offsets):
        window = offsets[start : start + max_tokens]
        parts.append(text[window[0][0] : window[-1][1]])
        if start + max_tokens >= len(offsets):
            break
        start += max_tokens - overlap
    return parts


def _sentence_chunks(text, tokenizer, max_tokens, overlap) -> list[str]:
    """Pack whole sentences into chunks. The last sentences of a chunk (up to
    `overlap` tokens) are repeated at the start of the next one for context."""
    sentences = []
    for sentence in SENTENCE_END.split(text):
        # A single sentence longer than a chunk is cut by tokens as a last resort.
        if _count(sentence, tokenizer) > max_tokens:
            sentences += _token_windows(sentence, tokenizer, max_tokens, overlap)
        else:
            sentences.append(sentence)

    parts, current = [], []  # current = sentences in the chunk being built
    for sentence in sentences:
        if current and _count(" ".join(current + [sentence]), tokenizer) > max_tokens:
            parts.append(" ".join(current))
            # Carry over trailing sentences that fit in the overlap budget.
            carried = []
            for previous in reversed(current):
                if _count(" ".join([previous] + carried + [sentence]), tokenizer) > max_tokens:
                    break
                if _count(" ".join([previous] + carried), tokenizer) > overlap:
                    break
                carried.insert(0, previous)
            current = carried
        current.append(sentence)
    if current:
        parts.append(" ".join(current))
    return parts
