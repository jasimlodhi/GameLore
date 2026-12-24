-- Milestone 4b: page images and infobox data for the chat UI (citation popups, codex card).

-- Thumbnail URL of the page's infobox image on the wiki (filled by `python -m ingest.fetch_images`).
alter table public.pages add column if not exists image_url text;

-- match_chunks gains three output columns. Postgres can't change a function's return type
-- in place, so drop and recreate it (this file runs in one transaction, so callers never
-- see it missing).
drop function if exists public.match_chunks(extensions.vector, int);

create function public.match_chunks(
    query_embedding extensions.vector(384),
    match_count     int default 5
)
returns table (
    chunk_id      bigint,
    page_id       bigint,
    title         text,
    url           text,
    section       text,
    content       text,
    similarity    double precision,
    image_url     text,
    infobox_type  text,
    infobox       jsonb
)
language sql
stable
set search_path = public, extensions
as $$
    select c.id, p.id, p.title, p.url, c.section, c.content,
           1 - (c.embedding <=> query_embedding) as similarity,
           p.image_url, p.infobox_type, p.infobox
    from public.chunks c
    join public.pages p on p.id = c.page_id
    order by c.embedding <=> query_embedding
    limit match_count;
$$;

-- Same lock-down as before: only the backend (database owner) may call it.
revoke execute on function public.match_chunks(extensions.vector, int) from public, anon, authenticated;
