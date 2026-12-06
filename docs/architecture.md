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

## Milestones

| # | Milestone | Status |
|---|---|---|
| 0 | Skeleton: FastAPI health route, React app, Docker, CI | ✅ |
| 1 | Fetch and clean core wiki pages | ✅ |
| 2 | Chunking, embeddings, pgvector, retrieval eval set | ⏳ next |
| 3 | `/chat` RAG endpoint with citations and streaming | |
| 4 | Chat UI | |
| 5 | Auth, chat history, Row Level Security | |
| 6 | Hybrid search, query rewriting, better evals | |
| 7 | Spoiler mode | |
| 8 | Voice | |
| 9 | Encyclopedia pages, bookmarks, polish | |
| 10 | AWS deployment | |
