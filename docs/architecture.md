# GameLore architecture

## Overview

Two pipelines:

1. **Offline ingestion** (scripts run manually): fetch wiki pages via the
   MediaWiki API → clean → chunk by section → embed → store in Postgres/pgvector.
2. **Online query** (per request): React → FastAPI (verifies Supabase JWT) →
   embed question → `match_chunks()` vector search in Postgres → build prompt
   with numbered chunks → Groq LLM → stream answer + citations back.

```
React (Vite) ──/api──▶ FastAPI ──▶ Groq (LLM, Whisper)
     │                    │
     ▼                    ▼
Supabase Auth      Supabase Postgres + pgvector
                          ▲
             ingestion scripts (offline)
```

## Key decisions

| Decision | Choice | Why |
|---|---|---|
| Orchestration | Plain Python, no LangChain | Learn each RAG step; fewer abstractions to debug |
| Vector store | pgvector in Supabase | Vectors, metadata and user data in one DB; SQL filtering |
| Embedding model | `bge-small-en-v1.5`, 384-d | Free, CPU-friendly, 512-token input, strong retrieval |
| Embedding runtime | `fastembed` (ONNX) | ~100 MB RAM vs. GBs for PyTorch: fits AWS free-tier instances |
| Similarity | Cosine (`<=>`), normalized vectors | Standard for sentence embeddings |
| Vector index | HNSW, `vector_cosine_ops` | Must match the metric or Postgres ignores it |
| LLM | Groq `gpt-oss-120b` (answers), `gpt-oss-20b` (helpers) | Free tier; model names kept in config |
| Speech | Groq Whisper (STT), browser `speechSynthesis` (TTS) | Free; Groq's TTS free quota is tiny |
| Packaging | Docker from day one | Same image locally, in CI and on AWS |
| Deployment | AWS free tier (details in deployment milestone) | Project goal |
| Wiki source | Eldenpedia (`eldenring.wiki.gg`), CC BY-SA 4.0 | Most active Elden Ring wiki (Fandom's community moved); MediaWiki API |
| Fetch format | Raw wikitext, 50 pages per request | ~50× fewer requests than rendered HTML; infoboxes arrive as structured `key = value` data |
| Wikitext parsing | `mwparserfromhell` + per-template handlers | Real parser (syntax tree), not regex; unknown templates are dropped *and counted* |
| DB access | `psycopg` 3 + raw SQL, versioned migration files | Vector search and bulk COPY are plain SQL; migrations make the schema reproducible |
| DB connection | Supabase session pooler | IPv4-reachable (direct host is IPv6-only on free tier) |
| Chunk size | ≤350 tokens, section-packed, title + heading prefix | Fits the 512-token model limit; every chunk understandable on its own |

## Ingestion (Milestone 1)

Code lives in `backend/ingest/`; output goes to the git-ignored `data/` folder at the repo root.

```
python -m ingest.fetch_pages   # network: crawl categories -> data/raw/titles.json
                               #          fetch wikitext   -> data/raw/pages.jsonl
python -m ingest.clean_pages   # offline: clean            -> data/clean/pages.jsonl + report.json
```

- **Scope:** category trees under Characters, Locations, Lore, Items and Weapons (depth 3,
  minus crafting/harvestable/gesture noise): ~4,050 pages. The category graph has cycles,
  so the crawl tracks visited categories.
- **Politeness:** one request per second, descriptive User-Agent, `maxlag=5`, retries with
  backoff that respect `Retry-After`. A full fetch is ~82 requests (~1.5 min); the crawl
  (~200 requests) is cached in `titles.json` and only redone with `--recrawl`.
- **Cleaning:** each page becomes `{title, url, revid, license, categories, infobox_type,
  infobox{...}, is_stub, sections[{heading, level, text}]}`. In-game descriptions keep the
  English text, quotes keep their speaker, data-table templates (drops, shops, NPC
  encounters) become list items, galleries and tabs keep their captions, and numeric stat
  tables are dropped. `{{SOTE}}` becomes "(Shadow of the Erdtree)" to help spoiler mode later.
- **Attribution:** every cleaned page carries its source URL and license, so answers can
  cite it (CC BY-SA requires attribution).
- **Re-running:** `clean_pages` needs no network, so the cleaner can be improved and re-run
  freely. `revid` is stored so a later incremental update can re-fetch only changed pages.

## Knowledge base and retrieval (Milestone 2)

```
python -m db.migrate             # apply backend/db/migrations/*.sql (tracked in schema_migrations)
python -m ingest.embed_chunks    # offline: chunk + embed -> data/index/{chunks.jsonl, embeddings.npy}
python -m ingest.load_db         # sync pages + chunks to Postgres (batched, resumable; --full)
python -m evals.retrieval        # hit@1 / hit@5 / MRR on evals/retrieval_questions.jsonl
```

- **Connection:** Supabase **session pooler** (IPv4, port 5432; the direct host is
  IPv6-only on the free plan). `DATABASE_URL` lives in `backend/.env` as a pydantic `SecretStr`.
  Project region: `ap-southeast-2` (Sydney); the AWS deployment should use the same region.
- **Schema** (`0001_pages_and_chunks.sql`): `pages` (one row per wiki page, infobox as `jsonb`)
  and `chunks` (`content`, `section`, `embedding vector(384)`), an **HNSW** index with
  `vector_cosine_ops`, and `match_chunks(query_embedding, match_count)` in SQL.
- **Security:** RLS enabled with no policies (anon/authenticated read nothing), no automatic
  Data API grants, and `execute` on `match_chunks` revoked from public/anon/authenticated.
  The backend connects as the database owner.
- **Chunking** (`ingest/chunk.py`): consecutive sections are packed up to **350 tokens**
  (counted with the model's own tokenizer, hard limit 512); long sections split at paragraph →
  line → sentence → word. Every chunk starts with `Title > Section path`. Text-valued infobox
  fields are added as a "Facts" section. No overlap: splits fall on natural boundaries.
  Result: 8,270 chunks from 4,047 pages, median 244 tokens.
- **Embeddings** (`app/embeddings.py`, shared with the API): `bge-small-en-v1.5` (quantized
  ONNX via fastembed), vectors L2-normalized. Questions get bge's query instruction prefix;
  passages don't. Model files are cached in `data/models/` (git-ignored, ~66 MB). CPU speed
  here: ~8 chunks/s, so a full re-embed takes ~18 minutes; that is why embedding and loading
  are separate steps.
- **Loading:** resumable sync in batches of 100 pages, each its own transaction (delete those
  pages, binary `COPY` them back). Pages whose stored chunk text has the same md5 fingerprint
  are skipped, so re-runs resume and later re-ingests upload only changed pages. A single big
  transaction was tried first and failed: a 40-minute COPY over a slow (~10 KB/s) uplink to
  Sydney dies on the first connection blip. The batched version survived two dropped
  connections by reconnecting and retrying. Result: 4,047 pages, 8,270 chunks, `chunks`
  37 MB, database 51 MB of the free 500 MB.

### Retrieval baseline (35 questions, `evals/retrieval_questions.jsonl`)

| Query embedding | hit@1 | hit@5 | MRR |
|---|---|---|---|
| **with bge query prefix (default)** | 69% | **91%** | 0.791 |
| without prefix | 71% | 86% | 0.799 |

hit@5 matters most (the LLM sees ~5 chunks), so the prefix stays on. Misses share one pattern:
the question uses generic words while the answer page has a specific name ("Which talisman
increases maximum HP?" → *Crimson Amber Medallion*; list/overview pages rank above it).
Milestone 6 (hybrid keyword + vector search, query rewriting) targets this and is measured
against this baseline. ~370 ms per question (embedding + round trip to Sydney).

## Milestones

| # | Milestone | Status |
|---|---|---|
| 0 | Skeleton: FastAPI health route, React app, Docker, CI | ✅ |
| 1 | Fetch and clean core wiki pages | ✅ |
| 2 | Chunking, embeddings, pgvector, retrieval eval set | ✅ |
| 3 | `/chat` RAG endpoint with citations and streaming | ⏳ next |
| 4 | Chat UI | |
| 5 | Auth, chat history, Row Level Security | |
| 6 | Hybrid search, query rewriting, better evals | |
| 7 | Spoiler mode | |
| 8 | Voice | |
| 9 | Encyclopedia pages, bookmarks, polish | |
| 10 | AWS deployment | |
