"""Step 2 of ingestion: clean raw wikitext into sectioned plain text. Offline, re-runnable.

Usage (from backend/, venv active):
    python -m ingest.clean_pages

Reads data/raw/pages.jsonl and writes (git-ignored):
    data/clean/pages.jsonl   one cleaned page per line (see ingest.clean.CleanPage)
    data/clean/report.json   what was kept and what was dropped, for quality checks
"""

from __future__ import annotations

import json
import logging
import os
import statistics
from datetime import UTC, datetime

from ingest.clean import CleanStats, clean_page
from ingest.config import get_ingest_settings

logger = logging.getLogger("ingest.clean")

# Pages with less text than this are reported; they are usually stubs.
SHORT_PAGE_CHARS = 200


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_ingest_settings()
    raw_path = settings.data_dir / "raw" / "pages.jsonl"
    clean_dir = settings.data_dir / "clean"
    clean_dir.mkdir(parents=True, exist_ok=True)
    if not raw_path.exists():
        raise SystemExit(f"{raw_path} not found. Run `python -m ingest.fetch_pages` first.")

    stats = CleanStats()
    sizes: list[int] = []
    empty: list[str] = []
    short: list[str] = []
    stubs = 0
    section_count = 0

    out_path = clean_dir / "pages.jsonl"
    tmp = out_path.with_suffix(".jsonl.tmp")
    with raw_path.open(encoding="utf-8") as raw_file, tmp.open("w", encoding="utf-8") as out:
        for line in raw_file:
            page = clean_page(
                json.loads(line),
                base_url=settings.wiki_base_url,
                license_name=settings.wiki_license,
                stats=stats,
            )
            if not page.sections:
                empty.append(page.title)
                continue  # nothing to retrieve from
            chars = page.char_count
            sizes.append(chars)
            section_count += len(page.sections)
            stubs += page.is_stub
            if chars < SHORT_PAGE_CHARS:
                short.append(page.title)
            out.write(json.dumps(page.to_dict(), ensure_ascii=False) + "\n")
    os.replace(tmp, out_path)

    report = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "pages_written": len(sizes),
        "pages_empty_skipped": len(empty),
        "sections": section_count,
        "stub_pages": stubs,
        "chars_total": sum(sizes),
        "chars_per_page": {
            "median": statistics.median(sizes) if sizes else 0,
            "p95": sorted(sizes)[int(len(sizes) * 0.95)] if sizes else 0,
            "max": max(sizes, default=0),
        },
        "tables": {"kept": stats.kept_tables, "dropped_numeric": stats.dropped_tables},
        "dropped_unknown_templates": dict(stats.dropped_unknown_templates.most_common(40)),
        "empty_pages": empty[:50],
        "short_pages_sample": short[:50],
        "short_pages_count": len(short),
    }
    (clean_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logger.info(
        "Wrote %d pages (%d sections, %.1f M chars); skipped %d empty. Report: %s",
        len(sizes),
        section_count,
        sum(sizes) / 1e6,
        len(empty),
        clean_dir / "report.json",
    )


if __name__ == "__main__":
    main()
