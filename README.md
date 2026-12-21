# DocuVault AI

Ask questions about your documents and get answers with page citations (RAG).

## How it works
PDF -> text per page -> token-aware chunks -> embeddings (all-MiniLM-L6-v2)
-> similarity search -> Gemini answers from the retrieved chunks only -> citations

## Run the backend (PowerShell, from `backend/`)
    py -m venv .venv
    .\.venv\Scripts\python -m pip install -r requirements-dev.txt
    Copy-Item .env.example .env   # then add your Gemini API key
    .\.venv\Scripts\python -m uvicorn app.main:app --reload

Open http://127.0.0.1:8000/docs to try it. Tests: `.\.venv\Scripts\python -m pytest`

## Current limits
PDF only, no login yet (local use only). Data is saved in Supabase Postgres + pgvector when `DATABASE_URL` is set in `.env`; otherwise it is kept in memory.

## Run the web interface (PowerShell, from `frontend/`)
    npm install
    npm run dev

Open http://localhost:3000. Start the backend first; Next.js forwards `/api/*` to it
(set `API_URL` if the backend is not on port 8000).

## Evaluation
20 questions about a fictional handbook ([questions.json](backend/eval/questions.json)):
16 with a known answer and page, 4 the handbook does not answer (the app must refuse).
Measured with `gemini-3.5-flash-lite` (free tier), k=5, min_score=0.2.

| Metric | Fixed-size token chunks | Sentence chunks (current) |
|---|---|---|
| Retrieval hit rate (right page fetched) | 100% | 100% |
| Evidence hit rate (fetched chunk contains the answer) | 100% | 100% |
| Answer correct | 94% (15/16) | **100% (16/16)** |
| Citation correct | 94% (15/16) | **100% (16/16)** |
| Correctly refused | 100% (4/4) | 100% (4/4) |

Bugs the evaluation found: citations written as `[1, 2]` were not recognised, so correct
answers were shown as refusals; fixed-size chunks cut facts in half at chunk boundaries.

Run it (from `backend/`): `.\.venv\Scripts\python -m eval.run_eval` (add `--no-llm` for the
free retrieval-only part). Gemini replies are cached in `eval/results/cache.json`.

## Usage limits
Every visitor shares one free Gemini quota, so the backend caps usage per day (UTC):
30 questions and 10 uploads per user, 300 questions and 100 uploads for everyone together,
up to 10 documents per user and 100 pages per PDF. Change them with the variables in
`backend/.env.example`. The check and the count happen in one SQL statement, so parallel
requests cannot slip past a limit; refused or invalid requests are not counted.
