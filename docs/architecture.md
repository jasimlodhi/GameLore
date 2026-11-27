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

## Milestones

| # | Milestone | Status |
|---|---|---|
| 0 | Skeleton: FastAPI health route, React app, Docker, CI | ✅ |
| 1 | Fetch and clean core wiki pages | ⏳ next |
| 2 | Chunking, embeddings, pgvector, retrieval eval set | |
| 3 | `/chat` RAG endpoint with citations and streaming | |
| 4 | Chat UI | |
| 5 | Auth, chat history, Row Level Security | |
| 6 | Hybrid search, query rewriting, better evals | |
| 7 | Spoiler mode | |
| 8 | Voice | |
| 9 | Encyclopedia pages, bookmarks, polish | |
| 10 | AWS deployment | |
