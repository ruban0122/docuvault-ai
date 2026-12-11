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
