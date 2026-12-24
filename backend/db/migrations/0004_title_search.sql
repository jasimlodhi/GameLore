-- Codex browser (Milestone 5b): fast, typo-tolerant search on page titles.
--
-- pg_trgm compares strings by their overlapping three-letter pieces ("moo", "oon", "onv"...),
-- so "moonvel" still matches "Moonveil". It is built into Postgres (free on Supabase) and
-- lives in the `extensions` schema like pgvector. The GIN index serves both
-- `title ilike '%...%'` and the similarity operator, so searches never scan every page.

create extension if not exists pg_trgm with schema extensions;

create index if not exists pages_title_trgm_idx
    on public.pages using gin (title extensions.gin_trgm_ops);

-- Category lists filter on the infobox type.
create index if not exists pages_infobox_type_idx on public.pages (infobox_type);
