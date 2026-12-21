<p align="center"><img src="docs/logo.png" alt="DocuVault AI" width="520"></p>

# DocuVault AI

[![CI](https://github.com/ruban0122/docuvault-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/ruban0122/docuvault-ai/actions/workflows/ci.yml)

**Upload PDFs, ask questions, get answers with file and page citations.** It refuses when the documents don't contain the answer.

**Live demo:** https://docuvault-ai-wfi3.vercel.app (sign up with any email)

<p align="center"><img src="docs/login.png" alt="DocuVault AI login screen" width="420"></p>

![DocuVault AI answering a question with citations](docs/screenshot.png)

## Highlights
- **Hand-written RAG pipeline** (no LangChain): page-aware sentence chunking, local embeddings, pgvector search, grounded prompting and citation validation.
- **Measured, not guessed:** a 20-question evaluation set. Switching to sentence chunks raised answer accuracy from 94% to **100%**, and CI fails if retrieval quality drops.
- **Multi-user and secure:** Supabase Auth, and every query is filtered by user, so no one sees another user's documents. Retrieved text is treated as untrusted to reduce prompt injection.
- **Streaming answers** with chat history and follow-up questions.
- **Built to stay up on free tiers:** fallback across Gemini models with timeouts and a circuit breaker, atomic per-user and app-wide daily limits, and a scheduled keep-alive.

## Architecture

```mermaid
flowchart TB
    User(["👤 User in the browser"])

    subgraph Vercel["▲ Vercel (free tier)"]
        FE["<b>Next.js frontend</b><br/>chat UI · streams answers<br/>forwards /api/* to the backend"]
        BE["<b>FastAPI backend</b> · Singapore<br/>chunking · embeddings (MiniLM, ONNX)<br/>retrieval · citation checks · daily limits"]
    end

    subgraph Supabase["⚡ Supabase (free tier)"]
        Auth["<b>Auth</b><br/>email login, issues tokens"]
        DB[("<b>Postgres + pgvector</b><br/>documents · chunks · chats · usage")]
    end

    Gemini["✨ <b>Google Gemini</b><br/>writes the answer<br/>(falls back to other models)"]

    User -->|"1 · log in"| Auth
    User -->|"2 · upload / ask"| FE
    FE -->|"3 · request + login token"| BE
    BE -.->|"verify token"| Auth
    BE <-->|"4 · store / search vectors"| DB
    BE <-->|"5 · sources in, answer out"| Gemini
```

How a request flows:

```mermaid
flowchart LR
    subgraph Upload["📄 Upload a PDF"]
        direction LR
        U1["Extract text<br/>per page"] --> U2["Split into<br/>sentence chunks"] --> U3["Embed each chunk<br/>(384 numbers)"] --> U4[("Save to<br/>pgvector")]
    end
```

```mermaid
flowchart LR
    subgraph Ask["💬 Ask a question"]
        direction LR
        A1["Embed the<br/>question"] --> A2["Find 5 closest<br/>chunks (yours only)"] --> A3["Gemini answers<br/>from sources only"] --> A4["Validate<br/>citations"] --> A5["Stream answer<br/>or refuse"]
    end
```

**Upload:** pypdf extracts text page by page; chunks are at most 220 tokens with ~40 tokens of overlap and never cross pages, so every chunk has one page number to cite. Vectors are stored with an HNSW index.

**Ask:** the question is embedded and compared by cosine similarity, and weak matches are dropped. Gemini only sees numbered `<source>` blocks and must cite them; citations that don't match a real source are removed. If the sources don't contain the answer, the app says so instead of guessing.

## Tech stack
| Layer | Tools |
|---|---|
| Frontend | Next.js 16, React 19, Tailwind CSS v4, shadcn/ui |
| Backend | Python 3.12, FastAPI, streaming NDJSON |
| AI | Gemini (google-genai), all-MiniLM-L6-v2 on ONNX Runtime (fastembed) |
| Data and auth | Supabase Postgres, pgvector (HNSW), Supabase Auth |
| Ops | Vercel, Docker, GitHub Actions, pytest |

## Evaluation
20 questions about a fictional company handbook ([questions.json](backend/eval/questions.json)): 16 with a known answer and page, and 4 the handbook doesn't answer, which the app must refuse. Measured with `gemini-3.5-flash-lite` (free tier), k=5, min_score=0.2.

| Metric | Fixed-size token chunks | Sentence chunks (current) |
|---|---|---|
| Retrieval hit rate (right page fetched) | 100% | 100% |
| Evidence hit rate (fetched chunk contains the answer) | 100% | 100% |
| Answer correct | 94% (15/16) | **100% (16/16)** |
| Citation correct | 94% (15/16) | **100% (16/16)** |
| Correctly refused | 100% (4/4) | 100% (4/4) |

Bugs the evaluation found: citations written as `[1, 2]` weren't recognised, so correct answers were shown as refusals; and fixed-size chunks cut facts in half at chunk boundaries.

## Engineering decisions
- **ONNX instead of PyTorch** for embeddings: same vectors (cosine similarity 1.0), but the image shrank from 2.44 GB to 799 MB, which made free serverless hosting possible.
- **Model fallback + circuit breaker:** a busy model used to leave users waiting 40+ seconds. Now each call has a 10 s timeout, the next model is tried, and a failing model is skipped for 5 minutes.
- **Atomic usage limits:** the limit check and the count happen in one SQL statement, so parallel requests can't slip past a limit. Refused requests aren't counted.
- **Migrations under an advisory lock**, so two server instances starting together can't run them twice.

## Run it locally
Backend (PowerShell, from `backend/`):

    py -m venv .venv
    .\.venv\Scripts\python -m pip install -r requirements-dev.txt
    Copy-Item .env.example .env   # then fill in the keys
    .\.venv\Scripts\python -m uvicorn app.main:app --reload

Frontend (from `frontend/`, with `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` in `.env.local`):

    npm install
    npm run dev

Open http://localhost:3000. Without `DATABASE_URL`, the backend keeps data in memory.

Or run the backend with Docker: `docker build -t docuvault backend` then `docker run --env-file backend/.env -p 7860:7860 docuvault`.

## Tests and CI
- `pytest`: 24 tests covering the pipeline, user isolation, streaming, refusals, limits and model fallback (Gemini is faked). Database tests run when `TEST_DATABASE_URL` is available.
- `python -m eval.run_eval --no-llm --fail-under 1.0`: the free retrieval check that CI uses as a quality gate.
- GitHub Actions runs the tests, the quality gate, the frontend lint and build, and the Docker build on every push.

## Limits
PDF only, up to 4 MB and 100 pages, 10 documents per user. Daily (UTC): 30 questions and 10 uploads per user, 300 questions and 100 uploads overall, to protect the shared free Gemini quota. The first question after a quiet period takes about 10 to 15 seconds while the serverless function starts.
