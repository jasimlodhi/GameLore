-- Codex entries (Milestone 5b): keep each page's cleaned sections for display.
--
-- The chunks can't be turned back into a readable page: long sections are split across
-- chunks and short ones are packed together. So the loader also stores the cleaned
-- sections, in order: [{"heading": "Description", "level": 2, "text": "..."}, ...]
-- (the lead section has heading ""). Filled by `python -m ingest.load_db`.

alter table public.pages add column if not exists sections jsonb;
