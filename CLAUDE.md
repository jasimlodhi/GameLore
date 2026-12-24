# CLAUDE.md

GameLore: an AI-powered Elden Ring encyclopedia and chat assistant built on a custom RAG
pipeline. It is a learning and portfolio project for a deployment-engineer role. Read
`README.md` and `docs/architecture.md` before starting work.

## Stack

- Frontend: React + TypeScript + Tailwind (Vite), in `frontend/`
- Backend: Python 3.12+, FastAPI, in `backend/` (Dockerized)
- Data: Supabase Postgres + pgvector, Supabase Auth
- Embeddings: `BAAI/bge-small-en-v1.5` via fastembed (384-d, cosine, normalized), run locally
- LLM and speech-to-text: Groq (Whisper for STT)
- Deployment target: AWS free tier

## Rules

1. **Incremental milestones.** Work one milestone at a time (see the table in
   `docs/architecture.md`). Don't start the next milestone until the current one passes
   and the user agrees.
2. **Explain before implementing.** The user wants to understand what is built: briefly
   explain the concept and the decision first, then implement in small, reviewable steps.
   Don't dump large amounts of unexplained code.
3. **No hardcoded secrets.** Configuration comes from environment variables. Real values go in
   `.env` (git-ignored). Every variable is documented in `.env.example` with no real values.
   The Supabase service-role key and the Groq key live only in the backend. Anything
   prefixed `VITE_` is public.
4. **Row Level Security** is enabled on every Supabase table that holds user data, with
   policies limiting each user to their own rows.
5. **Free tiers only** (Supabase, Groq, AWS, GitHub Actions). Flag anything that could cost
   money before adding it.
6. **Tests for important logic** (chunking, retrieval, prompt building, auth checks, API
   routes). CI must stay green: `ruff check .`, `ruff format --check .`, `pytest`,
   `npm test`, `npm run build`, and the backend Docker build.
7. **Keep `docs/architecture.md` updated** when a decision, component or milestone status
   changes.
8. **No LangChain (or similar frameworks) for the core RAG pipeline.** Fetch, chunk, embed,
   retrieve, prompt and generate in plain Python so each step is visible and debuggable.
9. **Docker stays the deployment unit.** The backend image must build and pass its health check.
10. **Never commit** `.env` files, secrets, or the scraped wiki corpus (`data/`).

## Commands

Backend (from `backend/`, venv activated):

```bash
pip install -r requirements-dev.txt
uvicorn app.main:app --reload     # http://localhost:8000/api/health
ruff check . && ruff format --check . && pytest
python -m ingest.fetch_pages      # wiki -> data/raw/ (network, rate-limited; --recrawl, --limit N)
python -m ingest.clean_pages      # data/raw -> data/clean/ (offline)
python -m db.migrate              # apply SQL migrations (needs DATABASE_URL)
python -m db.check_rls            # prove RLS on user tables (live DB, rolled back)
python -m ingest.embed_chunks     # data/clean -> data/index/ (CPU, ~18 min)
python -m ingest.load_db          # data/index -> Supabase (batched, resumable, skips unchanged)
python -m ingest.fetch_images     # infobox images -> pages.image_url (network, rate-limited)
python -m evals.retrieval         # retrieval quality: hit@1, hit@5, MRR
```

Schema changes: add a new numbered file in `backend/db/migrations/`; never edit an applied one.
Run `evals.retrieval` before and after any change to chunking, embedding or search, and
report the numbers.

Ingestion etiquette: never parallelize requests to the wiki or lower the 1 s interval.
Tests must not hit the network (use `httpx.MockTransport`).

Frontend (from `frontend/`):

```bash
npm ci
npm run dev       # http://localhost:5173, /api is proxied to :8000
npm run build     # type-check + production build
npm test          # Vitest: unit + component tests (jsdom, Testing Library)
```

Docker (repo root): `docker compose up --build`
