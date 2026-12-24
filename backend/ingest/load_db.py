"""Step 4 of ingestion: sync pages + embedded chunks into Postgres (Supabase).

Usage (from backend/):
    python -m ingest.load_db          # upload new/changed pages, delete removed ones
    python -m ingest.load_db --full   # re-upload everything (e.g. after changing the model)

Each page row also carries its cleaned sections (pages.sections, for the codex view).
Pages loaded before that column existed get them in a cheap backfill pass at the end.

Why batches instead of one big transaction?
    On a slow or flaky uplink a single 40-minute COPY fails as soon as the
    connection blips, and the rollback loses all progress. Here each batch of
    pages is its own small transaction (delete those pages, COPY them again), so
    a dropped connection costs one batch, which is retried after reconnecting.

How unchanged pages are skipped:
    For every page the database computes md5 of its stored chunk texts; we
    compute the same fingerprint locally and only upload pages that differ. So
    a re-run resumes where it stopped, and a future re-ingest uploads only
    pages whose content changed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import psycopg
from psycopg.types.json import Jsonb

from db.connection import connect
from ingest.config import get_ingest_settings

logger = logging.getLogger("ingest.load")

BATCH_PAGES = 100
MAX_ATTEMPTS = 4
SEPARATOR = "\x1f"  # unit separator: joins chunk texts for the fingerprint

FINGERPRINT_SQL = f"""
    select page_id, md5(string_agg(content, E'\\x{ord(SEPARATOR):02x}' order by chunk_index))
    from public.chunks group by page_id
"""


def fingerprint(contents: list[str]) -> str:
    """Same as FINGERPRINT_SQL: md5 of the page's chunk texts in order."""
    return hashlib.md5(SEPARATOR.join(contents).encode("utf-8")).hexdigest()


def pages_to_upload(
    local: dict[int, str], remote: dict[int, str], *, full: bool = False
) -> tuple[list[int], list[int]]:
    """(page ids to (re)upload, page ids to delete) given local and remote fingerprints."""
    upload = sorted(pid for pid, fp in local.items() if full or remote.get(pid) != fp)
    delete = sorted(set(remote) - set(local))
    return upload, delete


def _read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def _upload_batch(
    conn: psycopg.Connection,
    page_ids: list[int],
    pages: dict[int, dict],
    chunk_rows: dict[int, list[tuple[dict, np.ndarray]]],
) -> None:
    with conn.transaction():
        conn.execute("set local statement_timeout = '10min'")
        conn.execute("delete from public.pages where id = any(%s)", (page_ids,))  # cascades
        with conn.cursor().copy(
            "copy public.pages (id, title, url, revid, license, categories, infobox_type,"
            " infobox, is_stub, sections) from stdin"
        ) as copy:
            for pid in page_ids:
                p = pages[pid]
                copy.write_row(
                    (
                        pid,
                        p["title"],
                        p["url"],
                        p["revid"],
                        p["license"],
                        p["categories"],
                        p["infobox_type"],
                        Jsonb(p["infobox"]),
                        p["is_stub"],
                        Jsonb(p["sections"]),
                    )
                )
        # Binary COPY: each vector travels as 384 raw float32s (1.5 KB), not ~4 KB of text.
        with conn.cursor().copy(
            "copy public.chunks (page_id, chunk_index, section, content, token_count, embedding)"
            " from stdin (format binary)"
        ) as copy:
            copy.set_types(["int8", "int4", "text", "text", "int4", "vector"])
            for pid in page_ids:
                for chunk, vector in chunk_rows[pid]:
                    copy.write_row(
                        (
                            pid,
                            chunk["chunk_index"],
                            chunk["section"],
                            chunk["content"],
                            chunk["token_count"],
                            vector,
                        )
                    )


def backfill_sections(conn: psycopg.Connection, pages: dict[int, dict]) -> None:
    """Fill pages.sections where it is still empty (pages loaded before migration 0005)."""
    missing = [
        pid
        for (pid,) in conn.execute("select id from public.pages where sections is null")
        if pid in pages
    ]
    conn.commit()
    for start in range(0, len(missing), BATCH_PAGES * 5):
        batch = missing[start : start + BATCH_PAGES * 5]
        with conn.transaction():
            conn.execute(
                "update public.pages p set sections = v.sections"
                " from unnest(%s::bigint[], %s::jsonb[]) as v(id, sections) where p.id = v.id",
                (batch, [Jsonb(pages[pid]["sections"]) for pid in batch]),
            )
        logger.info("Backfilled sections: %d / %d pages", start + len(batch), len(missing))


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync pages and chunks into Postgres.")
    parser.add_argument("--full", action="store_true", help="re-upload every page")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    data_dir = get_ingest_settings().data_dir
    chunks = _read_jsonl(data_dir / "index" / "chunks.jsonl")
    vectors = np.load(data_dir / "index" / "embeddings.npy")
    if len(chunks) != len(vectors):
        raise SystemExit("chunks.jsonl and embeddings.npy differ in length; re-run embed_chunks.")

    chunk_rows: dict[int, list[tuple[dict, np.ndarray]]] = defaultdict(list)
    for chunk, vector in zip(chunks, vectors, strict=True):
        chunk_rows[chunk["page_id"]].append((chunk, vector))
    pages = {
        p["pageid"]: p
        for p in _read_jsonl(data_dir / "clean" / "pages.jsonl")
        if p["pageid"] in chunk_rows
    }
    local = {pid: fingerprint([c["content"] for c, _ in rows]) for pid, rows in chunk_rows.items()}

    conn = connect()
    remote = dict(conn.execute(FINGERPRINT_SQL).fetchall())
    # End the implicit read transaction. Otherwise each `with conn.transaction()` below
    # would only be a savepoint inside it, and nothing would commit until the very end.
    conn.commit()
    upload, delete = pages_to_upload(local, remote, full=args.full)
    logger.info(
        "%d pages local, %d in database: %d to upload, %d unchanged, %d to delete",
        len(local),
        len(remote),
        len(upload),
        len(local) - len(upload),
        len(delete),
    )

    started = time.monotonic()
    done = 0
    for start in range(0, len(upload), BATCH_PAGES):
        batch = upload[start : start + BATCH_PAGES]
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                _upload_batch(conn, batch, pages, chunk_rows)
                break
            except psycopg.OperationalError as exc:  # dropped connection, timeout...
                if attempt == MAX_ATTEMPTS:
                    raise
                wait = 5 * attempt
                logger.warning("Batch failed (%s); reconnecting in %ds", str(exc).strip(), wait)
                time.sleep(wait)
                conn.close()
                conn = connect()
        done += len(batch)
        elapsed = time.monotonic() - started
        logger.info(
            "Uploaded %d / %d pages (%.0fs, ~%.0fs left)",
            done,
            len(upload),
            elapsed,
            elapsed / done * (len(upload) - done),
        )

    backfill_sections(conn, pages)

    if delete:
        with conn.transaction():
            conn.execute("delete from public.pages where id = any(%s)", (delete,))
        logger.info("Deleted %d pages that no longer exist locally", len(delete))
    if upload or delete:
        conn.execute("analyze public.pages, public.chunks")  # fresh planner statistics
        conn.commit()

    counts = conn.execute(
        "select (select count(*) from public.pages), (select count(*) from public.chunks),"
        " pg_size_pretty(pg_total_relation_size('public.chunks')),"
        " pg_size_pretty(pg_database_size(current_database()))"
    ).fetchone()
    conn.close()
    logger.info(
        "Database now has %d pages, %d chunks. chunks table %s, database %s (limit 500 MB)",
        *counts,
    )


if __name__ == "__main__":
    main()
