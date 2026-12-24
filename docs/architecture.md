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
| LLM client | Plain `httpx` to Groq's OpenAI-compatible API, no SDK | Every request field visible; tests fake Groq with `httpx.MockTransport` |
| Answer streaming | Server-Sent Events on `POST /api/chat` | Plain HTTP, one-way, works through AWS load balancers/CloudFront; sources shown before the answer |
| Citations | Numbered sources `[n]` + a streaming citation filter | gpt-oss natively cites as `【1†L1-L2】`; the filter rewrites that to `[1]` even when split across tokens |
| API DB access | `psycopg_pool` (1–4 connections, checked before use, autocommit) | A new connection to Sydney costs ~1 s; the pooler drops idle connections; autocommit saves a round trip |
| Model in Docker | Downloaded at image build, `HF_HUB_OFFLINE=1` at runtime | Containers start ready and never depend on Hugging Face |
| Chat UI streaming | `fetch` + a small SSE parser (not `EventSource`) | `EventSource` only does GET; fetch also allows Stop via `AbortController` |
| Answer rendering | `react-markdown` (no raw HTML), `[n]` → citation chips with hover/tap popups | Model output can't inject markup; sources stay one hover away |
| Look and art | Dark grey parchment, pale-ink text, original SVG silhouettes in parallax layers | Game art is copyrighted; original art is safe to publish. Motion off for reduced-motion users |
| Fonts | Cinzel + EB Garamond (OFL) via `@fontsource`, bundled | No requests to Google Fonts (visitor privacy), works offline |
| Frontend tests | Vitest for the stream parser and citation logic | The logic most likely to break silently; runs in CI |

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
python -m db.check_rls           # prove RLS isolation on the chat tables (rolled back)
python -m ingest.embed_chunks    # offline: chunk + embed -> data/index/{chunks.jsonl, embeddings.npy}
python -m ingest.load_db         # sync pages + chunks to Postgres (batched, resumable; --full)
python -m ingest.fetch_images    # infobox image -> pages.image_url (wiki API, ~60 requests)
python -m evals.retrieval        # hit@1 / hit@5 / MRR on evals/retrieval_questions.jsonl
```

- **Connection:** Supabase **session pooler** (IPv4, port 5432; the direct host is
  IPv6-only on the free plan). `DATABASE_URL` lives in `backend/.env` as a pydantic `SecretStr`.
  Project region: `ap-southeast-2` (Sydney); the AWS deployment should use the same region.
- **Schema** (`0001_pages_and_chunks.sql`): `pages` (one row per wiki page, infobox as `jsonb`)
  and `chunks` (`content`, `section`, `embedding vector(384)`), an **HNSW** index with
  `vector_cosine_ops`, and `match_chunks(query_embedding, match_count)` in SQL.
  `0002_page_images.sql` adds `pages.image_url` and makes `match_chunks` also return the
  page's image, infobox type and infobox (drop + recreate: a return type can't be altered).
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

## Chat endpoint (Milestone 3)

```
POST /api/chat   {"question": "..."}   (1-500 characters)
-> text/event-stream:
   event: sources  data: [{"n":1,"title":...,"section":...,"url":...,"similarity":...}, ...]
   event: token    data: {"text": "..."}          (repeated)
   event: done     data: {"cited":[1,3],"finish_reason":"stop","usage":{...}}
   (or event: error data: {"message":...,"retry_after":...} if the LLM fails mid-stream)
```

- **Flow** (`app/api/routes/chat.py`): embed question → `match_chunks` top 5 → build prompt →
  stream Groq → clean citations → SSE. Retrieval runs *before* the stream starts, so a database
  failure is a real HTTP 503; LLM failures after the first byte arrive as an `error` event.
  Missing `DATABASE_URL`/`GROQ_API_KEY` → 503 (the health check, tests and CI need neither).
- **Prompt** (`app/prompt.py`): system rules (answer only from the sources, cite `[n]`, say
  so when the sources don't cover it, treat source text as data not instructions) + one user
  message with the numbered chunks and the question. ~1,000–1,500 prompt tokens.
- **LLM** (`app/llm.py`): `openai/gpt-oss-120b`, `reasoning_effort=low`,
  `include_reasoning=false` (hidden thinking never reaches the client), temperature 0.2.
  Rate limits (429) become a readable message with `retry_after`; the provider's raw error
  text stays in the server log. Free tier: ~8,000 tokens/minute, so ~3–5 questions a minute.
- **Lifecycle** (`app/services.py`): embedder, DB pool and HTTP client are created on first
  use and closed on shutdown (FastAPI lifespan); tests replace them via dependency overrides.
- **Observed latency** (local dev machine → Supabase Sydney): retrieval ~0.4 s (each DB round
  trip ~200 ms from here; ~1 ms once the API runs in AWS Sydney), Groq ~0.75 s, first
  request after start +2–3 s (model load, pool open).
- **Live check:** answers cite correctly ("Rennala's children" → `[1][2][5]`); out-of-scope
  questions ("best pizza topping in Limgrave") and retrieval misses ("talisman that increases
  max HP") get an honest "the excerpts don't cover it" instead of an invented answer.
- **Not yet:** follow-up understanding (M6). Saved chats and rate limits: see Milestone 5.

## Chat UI (Milestone 4)

```
frontend/src/
  lib/chatStream.ts      fetch POST /api/chat, SSE parser, typed events, HTTP error messages
  lib/citations.ts       [1] / [1, 3] -> "#cite-N" Markdown links
  hooks/useChat.ts       thread state: searching -> streaming -> done | stopped | error
  components/Answer.tsx  question bubble, Markdown answer, status, error + retry countdown
  components/CitationChip.tsx  chip + popup (title, section, wiki link); flips to stay visible
  components/Composer.tsx      textarea (Enter sends, Shift+Enter newline, 500-char counter, Stop)
  components/EmptyState.tsx    intro + example questions
  components/Scenery.tsx       Limgrave backdrop, the Tarnished figure, fog and embers
  components/CodexCard.tsx     image + infobox facts of the answer's main page
```

- **Flow:** the question is added to the thread in a *searching* state; `sources` arrive first
  ("Consulting 5 wiki excerpts…"), tokens append as they stream (with a cursor), `done` or
  `error` ends it. Stop aborts the fetch; the backend closes the Groq stream.
- **Citations:** `[n]` in the answer become gold chips. Hover, keyboard focus or tap opens a
  popup with the page title, section and an "Open on the wiki" link; Escape or clicking
  elsewhere closes a pinned popup. The popup measures its space and flips below / shifts
  sideways so the scroll area never clips it.
- **Errors:** validation and 503 messages come from FastAPI's `detail`; a 5xx without JSON
  (Vite proxy, later a load balancer) reads as "server not reachable"; rate limits show a
  countdown before "Try again".
- **Scenery:** see "EldenLore theme" below (it replaced the first SVG silhouettes).
- **Checked in the browser** against the live backend: desktop 1440×900 and mobile 375×812,
  example question, typed question, list answer, citation popups (incl. flip near the top),
  Stop, backend down → error → backend up → Try again.
- **Answer-quality note (for M6):** one list answer included Miquella as a Shardbearer, cited
  to the Shardbearers page, which does not say that. Faithfulness checks belong in the evals.

## EldenLore theme (Milestone 4b)

The UI is branded **EldenLore** (the repo and code stay GameLore).

- **Art** (`frontend/public/art/`, credited in `CREDITS.md`): the user's Raging Wolf Tarnished
  image and a Limgrave image. Originals stay in git-ignored `art-source/`;
  `scripts/prepare_art.py` removes the Tarnished's flat background without AI: flood fill
  from the border through background-coloured pixels, plus enclosed background-coloured holes
  (the gap between arm and body), then a soft alpha ramp and de-matting of the grey fringe.
  Output is WebP (Tarnished 126 KB with alpha, Limgrave 36 KB).
- **Stage:** Limgrave fills the screen behind a vignette and dims once the chat starts; the
  panel is smoked glass (`backdrop-filter: blur`). The Tarnished stands right of the panel on
  the welcome screen and glides (1.2 s CSS transition of `left`/`height`) to the left of the
  panel when the first question is asked; New chat sends it back. Positions keep it over the
  panel border at most, never the text. Wide screens only; on mobile a small figure sits above
  the intro. Pointer parallax and `prefers-reduced-motion` work as before.
- **Item images:** wiki.gg has no `pageimages` API, so `ingest/fetch_images.py` reads the
  infobox `| image =` field from the raw wikitext (3,511 of 4,047 pages), resolves 320 px
  thumbnails with `prop=imageinfo` (50 files per request, 1 request/s), and stores the URL
  in `pages.image_url` (3,294 pages). Region pages have no infobox image. The browser loads the
  thumbnails straight from wiki.gg (hotlinking works; a missing image just hides itself).
- **Sources carry more:** each source in the `sources` event now has `image`, `kind` (infobox
  type) and `facts` (up to 4 infobox fields such as type, location, effect, chosen by
  `prompt.codex_facts`). The LLM prompt is unchanged.
- **Codex card** (screens ≥ 1280 px): beside the panel, the first *cited* source with an
  image or facts (top retrieved while streaming), like an in-game item description.
  Citation popups show a small thumbnail.
- **Eval unchanged** after the migration (the ranking SQL is the same): hit@1 69%, hit@5 91%,
  MRR 0.791.

## Auth and saved chats (Milestone 5)

Choices: **email + password** sign-in only, and **guests can chat**; signing in adds saved
chats. **Email confirmation is off** for now: Supabase's built-in mailer only delivers to the
project's team members, so public sign-ups could never confirm. Revisit at deployment (M10)
with a free SMTP provider (e.g. Brevo, 300 emails/day).

- **Tokens** (`app/auth.py`): the browser signs in with Supabase and sends the access token
  as `Authorization: Bearer`. The backend verifies it with the project's **public** ES256 key
  from `<SUPABASE_URL>/auth/v1/.well-known/jwks.json` (PyJWT, keys cached an hour), checking
  signature, expiry (30 s leeway), audience `authenticated`, issuer and `role`. Only ES256/RS256
  are accepted (blocks `alg: none` and HS256 key confusion). No token = guest; a bad or
  expired token = **401**, never a silent guest. No Supabase secret is stored anywhere:
  the frontend uses the public publishable key, the backend only the project URL.
  `GET /api/me` returns the signed-in user.
- **Schema** (`0003_conversations.sql`): `conversations` (owner, title, timestamps) and
  `messages` (role, content, `sources` jsonb, `cited` numbers; `user_id` copied from the
  conversation so policies stay a column check). Messages are never edited.
- **RLS:** users manage only their own conversations; they read/delete only their own
  messages and may add messages only to a conversation they own. `anon` has no table
  privileges. The backend connects as the database owner (which bypasses RLS), so for these
  tables it switches to the `authenticated` role with the user's claims inside a transaction,
  the way Supabase's own Data API works; RLS then also guards our server code.
- **Proof:** `python -m db.check_rls` creates two throwaway users, acts as each, checks
  isolation (read, insert into another's chat, rename, delete, impersonate; guest access) and
  rolls everything back: 7/7 pass.
- **Chat store** (`app/history.py`): every query runs in `as_user()`, one transaction that
  starts with `select set_config('role', 'authenticated', true), set_config('request.jwt.claims',
  ..., true)` (one round trip; both are `SET LOCAL`, so the pooled connection returns clean as
  the owner). Search and saved chats share one connection pool (`services.get_pool`).
- **Endpoints** (sign-in required, 401 otherwise): `GET /api/conversations` (newest first),
  `GET /api/conversations/{id}` (with messages), `PATCH` (rename, 1–120 chars, whitespace
  tidied), `DELETE` (cascades to messages). Another user's chat is a plain 404.
- **Saving from `/api/chat`:** guests are never saved. For a signed-in user the finished
  question + answer (with sources and cited numbers) are stored before `done`, which carries
  `conversation_id` and `saved`. A new chat's title is the first question (≤ 80 chars, cut at
  a word). `conversation_id` in the request continues a chat: 401 for guests, 404 if it isn't
  yours (checked before any LLM call). Stopped or failed answers are not saved; a failed save
  is logged and the answer is still delivered (`saved: false`).
- **Rate limit** (`app/ratelimit.py`): sliding window per visitor on `/api/chat`, guests by
  client IP (8 questions / 10 min) and signed-in users by account (25 / 10 min), configurable
  via `RATE_LIMIT_*`. Over the limit: **429** + `Retry-After`; the UI counts down before
  "Try again". Groq's free tier (~5 questions a minute in total) is the shared resource being
  protected. Counters are in process memory: correct for one container; several instances
  would need Redis, and behind a load balancer the client IP must come from the trusted
  proxy's `X-Forwarded-For` (uvicorn `--proxy-headers`), both noted for M10.
- **Checked by hand:** sign-up and sign-in with a real account, asking while signed in,
  reload keeps the session, reopen, rename and delete a saved chat (user-tested in their own
  browser); guest flow, sidebar and dialog in the browser pane on desktop and mobile.
- **Tests:** an in-memory `FakeChatStore` mimics RLS isolation for route tests;
  `tests/conftest.py` gives every test settings without `backend/.env`, so no test can reach
  Supabase or Groq. The real store was checked live with throwaway users (then deleted).
- **Frontend:** `lib/supabase.ts` (Supabase browser client, sign-in only; session in
  localStorage, auto-refreshed), `hooks/useAuth.ts` (email/password sign-up, sign-in, sign-out,
  friendly errors), `lib/conversations.ts` (saved-chat API + stored messages → exchanges).
  `streamChat` sends `Authorization: Bearer` and the current `conversation_id`; `done`'s id
  becomes the open chat. `AuthDialog` is a native `<dialog>`. The **sidebar** (`Sidebar.tsx`)
  slides over the left (outside click or Escape closes it; focus returns to the toggle; `inert`
  when closed) with **Chats** (new, open, rename inline, delete with confirm; the row icons are
  always faintly visible) and a **Codex** tab (Milestone 5b, below). Its toggle is **one fixed button at the
  top-left, above the sidebar** (☰ ↔ ×): an in-header button was covered by the open sidebar on
  windows narrower than ~1100 px. Component tests (`Sidebar.test.tsx`, `App.test.tsx`, Testing
  Library + jsdom) click through rename, delete, open and toggle against a fake API; the Tarnished fades out while it is open during a chat. Signing out clears the
  open chat. The Supabase library pushes the bundle over Vite's 500 KB warning (fine for now;
  could be split later).

## Sidebar layout (Milestones 5 and 5b)

Decided 2026-12-24, before Milestone 5:

- **Everything stays where it is now.** The Tarnished stands right of the panel on the
  welcome screen and glides to the left when the chat starts; the codex card stays right.
- **Collapsible sidebar on the left**, closed by default (a small toggle button shows it
  exists). It slides in *over* the left side without moving the panel or the codex card.
  While it is open the Tarnished fades out (opacity only, ~0.3 s) and fades back in when it
  closes; on the welcome screen nothing needs to fade. Phones: a full-height drawer.
  Reduced motion: no slide or fade.
- **Tabs:** *Chats* (saved conversations, Milestone 5) and *Codex* (Milestone 5b).
- **Codex (5b):** categories Weapons, Armor, Items, Bosses (+ enemies), Characters, Locations
  (location, dungeon, legacy dungeon, evergaol, region, subregion) and Lore (+ factions), from
  `pages.infobox_type`; title search. Quests are left out (the wiki has no quest type).
  An entry opens an **encyclopedia page** in the panel (image, infobox facts, intro) from our
  own database: instant, no LLM call. "Ask about this" hands it to the chat.

## Codex: browse and read the wiki (Milestone 5b)

The sidebar's **Codex** tab browses the stored pages; an entry opens as an encyclopedia page in
the main panel. Everything comes straight from `pages`: no embedding, no LLM, no sign-in.

- **Categories** (`app/codex.py`, one definition): Weapons (Melee, Bows & Crossbows, Shields,
  Staves & Seals), Armor (Sets, Head, Chest, Arms, Legs), Items (Talismans, Sorceries,
  Incantations, Spirit Ashes, Ashes of War, Skills, Tools, Key Items, Crafting, Arrows &
  Bolts, Info), Bosses & Enemies, Characters (+ factions), Places (regions, legacy dungeons,
  dungeons, locations) and Lore (+ schools of magic). A `Filter` matches on `infobox_type`,
  the infobox's own `type` ("kind"), and untyped pages titled "… Set" (the wiki has no
  infobox for armor sets). The same Filter produces the SQL for lists and the Python test for
  counts, so counts always match lists. 3,787 of 4,047 pages are categorised; the rest
  (overview pages) are found by search. Bosses are always labelled "Boss": a boss infobox's
  `type` is its tier ("legend", "enemy").
- **Search:** migration 0004 enables `pg_trgm` and a GIN trigram index on titles. `ILIKE`
  finds substrings ("knife" → Black Knife), the `%` similarity operator finds typos ("moonvel"
  → Moonveil, "rivers of blod" → Rivers of Blood). Ranking: exact title, then prefix, then
  similarity. User text is escaped for `LIKE`.
- **Entry text:** migration 0005 adds `pages.sections` (the cleaned sections as JSON). The
  chunks can't be turned back into a page (long sections split, short ones packed), so the
  loader stores the sections too; `load_db` backfilled the existing 4,047 pages in ~30 s
  instead of a full re-upload. Database: 60 MB of 500 MB.
- **API** (public, read-only, `Cache-Control: public, max-age=300` so a CDN can cache later):
  `GET /api/codex/categories` (counts cached in-process for 10 min),
  `GET /api/codex/pages?category=&group=&q=&offset=` (60 per page, one extra row tells if
  there is more), `GET /api/codex/pages/{id}` (image, kind, all facts with readable labels,
  sections, wiki URL, license, stub flag). Database errors → 503.
- **Frontend:** `CodexBrowser.tsx` (categories → list with filter chips, search with a
  250 ms debounce, "Load more"; stays mounted when switching tabs), `CodexEntry.tsx` (image,
  intro, the first 8 facts with "Show all", sections with lists, sections over 900 characters
  folded, wiki link and CC BY-SA credit; sets the tab title). While an entry is open the chat
  is kept but hidden, the codex card hides and the Tarnished steps left as in a chat.
  **"Ask about this"** returns to the chat with "Tell me about <title>." in the message box,
  focused but not sent (no Groq call until the user sends). Typing a question while reading
  also returns to the chat. On windows under 1,408 px opening an entry closes the sidebar
  (it would cover the text).
- **Links:** an open entry is `#/codex/<id>` (`useEntryRoute`). A hash route needs no router
  library and no server rewrites on S3. History stays one level deep: opening from the chat
  pushes a step, switching entries replaces it, closing steps back, so the browser's Back
  always returns to the chat; a shared link is closed by replacing the URL.
- **Checked by hand:** user-tested in their own browser; browser pane on desktop and mobile.
- **Tests:** backend `test_codex.py` (filters, SQL/params alignment, counts, cache TTL,
  labels, routes with a fake store); frontend `lib/codex.test.ts` (links, text → blocks,
  query strings, errors), `Codex.test.tsx` (tab and entry), and `App.test.tsx` (open an entry
  from the sidebar, Ask about this fills the box without a request).

## Milestones

| # | Milestone | Status |
|---|---|---|
| 0 | Skeleton: FastAPI health route, React app, Docker, CI | ✅ |
| 1 | Fetch and clean core wiki pages | ✅ |
| 2 | Chunking, embeddings, pgvector, retrieval eval set | ✅ |
| 3 | `/chat` RAG endpoint with citations and streaming | ✅ |
| 4 | Chat UI | ✅ |
| 4b | EldenLore theme, item images, codex card | ✅ |
| 5 | Auth, saved chats, Row Level Security, sidebar with Chats tab | ✅ |
| 5b | Codex sidebar tab and encyclopedia entries | ✅ |
| 6 | Hybrid search, query rewriting, better evals | |
| 7 | Spoiler mode | |
| 8 | Voice | |
| 9 | Bookmarks, polish | |
| 10 | AWS deployment | |

### Planned for Milestone 9: sign-in prompts (no sign-in gate)

The site stays open to guests: no sign-in page up front. A gate would slow first-time
visitors (recruiters trying the demo), hide the welcome screen, and block shared Codex links.
Instead, signing in is offered where it helps:

- After a guest's first answer: a small line under it, "Sign in to save this chat and pick
  it up later", with Sign in and Create account buttons.
- On the guest rate-limit message: a Sign in button next to "Sign in for a higher limit".
- In the sidebar's Chats tab for guests: "Sign in to keep your chats here" with a button.

None of these change anything for signed-in users.
