# GameLore

An AI-powered Elden Ring encyclopedia and chat assistant, built on a custom
Retrieval-Augmented Generation (RAG) pipeline: Python, FastAPI, Supabase
Postgres + pgvector, local embeddings and Groq-hosted LLMs. Planned deployment: AWS (free tier).

> Status: **Milestone 5b done**: EldenLore chat UI with streaming, cited answers, email sign-in, saved chats protected by Row Level Security, and a browsable codex of 4,000 wiki pages with typo-tolerant search (retrieval hit@5 91% on a 35-question eval). See [docs/architecture.md](docs/architecture.md).

## Stack

| Layer | Choice |
|---|---|
| Frontend | React, TypeScript, Tailwind CSS (Vite) |
| Backend | Python 3.12, FastAPI |
| Database | Supabase Postgres + pgvector, Supabase Auth |
| Embeddings | `BAAI/bge-small-en-v1.5` (384-d), run locally |
| LLM / speech-to-text | Groq free tier |
| Deployment | Docker → AWS (free tier) |

Everything runs on free tiers.

## Running locally

Prerequisites: Python 3.12+, Node.js 22+, and optionally Docker.

### Backend

```bash
cd backend
python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # Windows: copy .env.example .env
uvicorn app.main:app --reload
```

- Health check: http://localhost:8000/api/health
- Interactive API docs: http://localhost:8000/docs
- Ask a question (needs `DATABASE_URL` and `GROQ_API_KEY` in `.env`; streams Server-Sent Events):
  `curl -N -X POST http://localhost:8000/api/chat -H "content-type: application/json" -d '{"question":"Who are Rennala\'s children?"}'`
- Tests and lint: `pytest` and `ruff check .`

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The page should say **Backend online**.

### Building the knowledge base

From `backend/` with the venv active:

```bash
python -m ingest.fetch_pages   # download ~4,000 wiki pages (~2 min, rate-limited)
python -m ingest.clean_pages   # clean them into sections (offline, ~30 s)
```

Output goes to `data/` (git-ignored). See `data/clean/report.json` for what was kept and dropped.

Then, with `DATABASE_URL` set in `backend/.env` (Supabase session pooler):

```bash
python -m db.migrate           # create tables, pgvector index, search function
python -m ingest.embed_chunks  # chunk + embed locally (~20 min on a laptop CPU)
python -m ingest.load_db       # upload to Supabase
python -m ingest.fetch_images  # item/character image URLs from the wiki (~1 min)
python -m evals.retrieval      # measure retrieval quality
```

### Backend in Docker

```bash
docker compose up --build
```

## Project structure

```
backend/     FastAPI app, tests, (later) ingestion scripts and evals
frontend/    React + TypeScript single-page app
docs/        Architecture notes and decision records
.github/     CI workflow
```

## Data and licensing

Knowledge-base text will come from community wikis licensed under
CC BY-SA. Every answer links to the source pages it used. The scraped corpus
is not committed to this repository; only the scripts that build it are.
Elden Ring is a trademark of FromSoftware / Bandai Namco. This is a
non-commercial fan project.
