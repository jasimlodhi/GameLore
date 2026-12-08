-- Milestone 2: knowledge-base storage for retrieval.
-- Applied by `python -m db.migrate`; never edit a migration after it has been applied,
-- add a new numbered file instead.

-- pgvector lives in Supabase's "extensions" schema (their recommended layout).
create extension if not exists vector with schema extensions;

-- One row per wiki page. Chunks point here so every answer can cite its source.
create table public.pages (
    id            bigint primary key,           -- MediaWiki pageid
    title         text        not null unique,
    url           text        not null,
    revid         bigint      not null,         -- wiki revision we ingested (for re-syncs)
    license       text        not null,
    categories    text[]      not null default '{}',
    infobox_type  text,
    infobox       jsonb       not null default '{}',
    is_stub       boolean     not null default false,
    ingested_at   timestamptz not null default now()
);

-- The searchable pieces of each page.
create table public.chunks (
    id            bigint generated always as identity primary key,
    page_id       bigint      not null references public.pages (id) on delete cascade,
    chunk_index   int         not null,         -- order within the page
    section       text        not null,         -- heading path, e.g. "Background > Night of Black Knives"
    content       text        not null,         -- the text that was embedded
    token_count   int         not null,
    embedding     extensions.vector(384) not null,  -- bge-small-en-v1.5, L2-normalized
    unique (page_id, chunk_index)
);

create index chunks_page_id_idx on public.chunks (page_id);

-- Approximate nearest-neighbour index. The operator class must match the query's
-- distance operator (<=> is cosine distance), otherwise Postgres won't use the index.
create index chunks_embedding_hnsw_idx on public.chunks
    using hnsw (embedding extensions.vector_cosine_ops);

-- Row Level Security on, with no policies: the public anon/authenticated roles see
-- nothing. The backend connects as the database owner, which RLS does not restrict.
alter table public.pages  enable row level security;
alter table public.chunks enable row level security;

-- Vector search in one round trip. similarity = 1 - cosine distance (1.0 = same direction).
create function public.match_chunks(
    query_embedding extensions.vector(384),
    match_count     int default 5
)
returns table (
    chunk_id    bigint,
    page_id     bigint,
    title       text,
    url         text,
    section     text,
    content     text,
    similarity  double precision
)
language sql
stable
set search_path = public, extensions  -- pinned, so callers can't swap in other operators
as $$
    select c.id, p.id, p.title, p.url, c.section, c.content,
           1 - (c.embedding <=> query_embedding) as similarity
    from public.chunks c
    join public.pages p on p.id = c.page_id
    order by c.embedding <=> query_embedding
    limit match_count;
$$;

-- Postgres lets everyone execute new functions, and Supabase's Data API would expose
-- this one at /rest/v1/rpc/match_chunks. Only the backend should call it.
revoke execute on function public.match_chunks(extensions.vector, int) from public, anon, authenticated;
