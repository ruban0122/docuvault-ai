"""Measures how well DocuVault AI finds and answers, on a fixed set of questions.

Run from backend/ (PowerShell):
    .\\.venv\\Scripts\\python -m eval.run_eval --no-llm      # retrieval only, free, no Gemini
    .\\.venv\\Scripts\\python -m eval.run_eval               # also asks Gemini (uses quota)
    .\\.venv\\Scripts\\python -m eval.run_eval --chunk 120 --k 8 --min-score 0.25   # try other settings

It uses the real chunker, embedding model and prompt, but an in-memory store, so
it never touches your Supabase data. Gemini answers are cached in
eval/results/cache.json: if the free quota runs out halfway, run it again later
and it continues where it stopped.
"""
import argparse
import hashlib
import json
import re
import statistics
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from app.answer import NOT_FOUND, answer, finish, gemini, relevant
from app.documents import chunk_pages, extract_pages
from app.embeddings import Embedder
from app.store import MemoryStore

HERE = Path(__file__).parent
RESULTS = HERE / "results"
USER = "eval"


def normalise(text: str) -> str:
    # "RM 1,500" and "RM1500" should both match "1500".
    return re.sub(r"[,\s]+", " ", text.lower()).replace(" ", "")


def contains_facts(text: str, must_contain: list[list[str]]) -> bool:
    flat = normalise(text)
    return all(any(normalise(option) in flat for option in group) for group in must_contain)


def load_cache() -> dict:
    path = RESULTS / "cache.json"
    return json.loads(path.read_text()) if path.exists() else {}


def save_cache(cache: dict) -> None:
    (RESULTS / "cache.json").write_text(json.dumps(cache, indent=1))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--chunk", type=int, default=220, help="max tokens per chunk")
    parser.add_argument("--by", default="sentence", choices=["sentence", "tokens"], help="how chunks are cut")
    parser.add_argument("--overlap", type=int, default=40, help="tokens shared by neighbouring chunks")
    parser.add_argument("--k", type=int, default=5, help="chunks retrieved per question")
    parser.add_argument("--min-score", type=float, default=0.2, help="weaker chunks are dropped")
    parser.add_argument("--no-llm", action="store_true", help="measure retrieval only (no Gemini calls)")
    parser.add_argument(
        "--fail-under", type=float, default=None,
        help="exit with an error if the evidence hit rate is below this (0-1); used by CI",
    )
    parser.add_argument("--pause", type=float, default=6, help="seconds between Gemini calls (free tier limit)")
    args = parser.parse_args()
    load_dotenv()
    RESULTS.mkdir(exist_ok=True)

    dataset = json.loads((HERE / "questions.json").read_text())
    pdf = HERE.parent.parent / dataset["document"]
    filename = pdf.name

    # 1. Ingest the document exactly like an upload does.
    embedder = Embedder()
    pages = extract_pages(pdf.read_bytes())
    chunks = chunk_pages(filename, pages, embedder.tokenizer, args.chunk, args.overlap, args.by)
    store = MemoryStore()
    store.add(USER, filename, len(pages), chunks, embedder.encode([c.text for c in chunks]))
    print(f"{filename}: {len(pages)} pages -> {len(chunks)} chunks (chunk={args.chunk}, overlap={args.overlap})")

    settings = f"by={args.by} chunk={args.chunk} overlap={args.overlap} k={args.k} min_score={args.min_score}"
    cache = load_cache()
    rows = []
    for item in dataset["questions"]:
        # 2. Retrieval: is the page with the answer among the chunks we would send to Gemini?
        started = time.perf_counter()
        hits = store.search(USER, embedder.encode([item["question"]])[0], k=args.k)
        retrieval_ms = (time.perf_counter() - started) * 1000
        kept = relevant(hits, args.min_score)
        pages_found = [c.page for c, _ in kept]
        row = {
            "id": item["id"],
            "question": item["question"],
            "expected_page": item["page"],
            "retrieved": [(c.page, round(s, 3)) for c, s in hits],
            "retrieval_ms": round(retrieval_ms, 1),
        }
        if item["page"] is not None:
            row["retrieval_hit"] = item["page"] in pages_found
            # Reciprocal rank: 1 if the right page came first, 1/2 if second, 0 if missing.
            row["reciprocal_rank"] = 1 / (pages_found.index(item["page"]) + 1) if row["retrieval_hit"] else 0.0
            # Stricter: does a chunk we send actually contain the answer text, not just the right page?
            row["evidence_hit"] = any(contains_facts(c.text, item["must_contain"]) for c, _ in kept)

        # 3. Answer: ask Gemini with the same prompt the app uses.
        if not args.no_llm:
            key = hashlib.sha256(f"{settings}|{item['question']}".encode()).hexdigest()[:16]
            if key not in cache:
                started = time.perf_counter()
                try:
                    _, raw = answer(item["question"], hits, gemini, min_score=args.min_score, raw=True)
                except Exception as error:
                    print(f"  {item['id']}: Gemini failed ({type(error).__name__}: {str(error)[:80]}).")
                    print("  Stopping. Run the same command later; finished answers are saved.")
                    break
                # The raw reply is cached, so a change to how replies are checked
                # can be re-scored without asking Gemini again.
                cache[key] = {"raw": raw, "answer_ms": round((time.perf_counter() - started) * 1000)}
                save_cache(cache)
                time.sleep(args.pause)
            kept_hits = relevant(hits, args.min_score)
            result = finish(cache[key]["raw"], kept_hits) if kept_hits else finish("", [])
            refused = result["answer"] == NOT_FOUND
            cited = sorted({c["page"] for c in result["citations"]})
            row.update(answer=result["answer"], raw=cache[key]["raw"], cited_pages=cited, answer_ms=cache[key]["answer_ms"])
            if item["page"] is None:
                row["correct"] = refused  # should say it doesn't know
            else:
                row["correct"] = not refused and contains_facts(result["answer"], item["must_contain"])
                row["citation_correct"] = item["page"] in cited
        rows.append(row)
        print(f"  {item['id']} " + ("." if row.get("evidence_hit", True) and row.get("correct", True) else "x"))

    report(rows, settings, len(dataset["questions"]), args.no_llm)

    if args.fail_under is not None:
        answerable = [r for r in rows if r["expected_page"] is not None]
        rate = sum(r["evidence_hit"] for r in answerable) / len(answerable)
        if rate < args.fail_under:
            print(f"FAILED: evidence hit rate {rate:.0%} is below the required {args.fail_under:.0%}")
            raise SystemExit(1)
        print(f"PASSED: evidence hit rate {rate:.0%} (required {args.fail_under:.0%})")


def pct(values) -> str:
    values = list(values)
    return f"{100 * sum(values) / len(values):.0f}% ({sum(values)}/{len(values)})" if values else "n/a"


def report(rows, settings, total, no_llm):
    answerable = [r for r in rows if r["expected_page"] is not None]
    lines = [
        f"# Evaluation results ({datetime.now():%Y-%m-%d %H:%M})",
        "",
        f"Settings: `{settings}`. Questions run: {len(rows)} of {total}.",
        "",
        "| Metric | Result |",
        "|---|---|",
        f"| Retrieval hit rate (right page among chunks sent to Gemini) | {pct(r['retrieval_hit'] for r in answerable)} |",
        f"| Evidence hit rate (a chunk sent to Gemini contains the answer) | {pct(r['evidence_hit'] for r in answerable)} |",
        f"| Mean reciprocal rank (1.0 = right page always first) | {statistics.mean(r['reciprocal_rank'] for r in answerable):.2f} |",
        f"| Median retrieval time | {statistics.median(r['retrieval_ms'] for r in rows):.0f} ms |",
    ]
    if not no_llm and all("answer" in r for r in rows):
        refusals = [r for r in rows if r["expected_page"] is None]
        lines += [
            f"| Answer correct (answerable questions) | {pct(r['correct'] for r in answerable)} |",
            f"| Citation correct (cites the right page) | {pct(r['citation_correct'] for r in answerable)} |",
            f"| Correctly refused (not in the handbook) | {pct(r['correct'] for r in refusals)} |",
            f"| Median answer time (Gemini, incl. backup models) | {statistics.median(r['answer_ms'] for r in rows) / 1000:.1f} s |",
        ]
    lines += ["", "## Misses", ""]
    misses = [r for r in rows if r.get("retrieval_hit") is False or r.get("evidence_hit") is False or r.get("correct") is False]
    for r in misses:
        lines.append(f"- **{r['id']}** {r['question']} (expected page {r['expected_page']})")
        lines.append(f"  - retrieved (page, score): {r['retrieved']}")
        if "answer" in r:
            lines.append(f"  - answer: {r['answer'][:200]}")
            lines.append(f"  - model's raw reply: {r['raw'][:200]!r}")
    if not misses:
        lines.append("None.")

    text = "\n".join(lines) + "\n"
    (RESULTS / "latest.md").write_text(text, encoding="utf-8")
    (RESULTS / "latest.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print("\n" + text)


if __name__ == "__main__":
    main()
