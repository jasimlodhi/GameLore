"""Step 1 of ingestion: download raw wikitext for the core Elden Ring pages.

Usage (from backend/, venv active):
    python -m ingest.fetch_pages --list-only      # crawl categories, print counts
    python -m ingest.fetch_pages --limit 20       # small sample
    python -m ingest.fetch_pages                  # everything

Output (git-ignored, under data/raw/):
    titles.json   which pages were selected and how (roots, depth, date)
    pages.jsonl   one JSON object per page: ids, title, categories, wikitext
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from datetime import UTC, datetime
from pathlib import Path

from ingest.config import get_ingest_settings
from ingest.wiki_client import WikiClient

logger = logging.getLogger("ingest.fetch")

# "Core" knowledge for a lore assistant: who, where, what happened, and the
# items whose descriptions carry most of Elden Ring's story.
ROOT_CATEGORIES = ["Characters", "Locations", "Lore", "Items", "Weapons"]

# Sub-categories that are large but add little a lore assistant needs.
EXCLUDED_CATEGORIES = [
    "Items sorted",  # duplicate listing of Items
    "Crafting Materials",
    "Harvestables",
    "Bolstering Materials",
    "Gestures",
]

MAX_DEPTH = 3


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch raw wiki pages for GameLore.")
    parser.add_argument("--list-only", action="store_true", help="crawl and count, don't fetch")
    parser.add_argument("--limit", type=int, default=None, help="fetch only the first N titles")
    parser.add_argument("--max-depth", type=int, default=MAX_DEPTH)
    parser.add_argument(
        "--recrawl", action="store_true", help="re-crawl categories even if titles.json exists"
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_ingest_settings()
    raw_dir = settings.data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    started = time.monotonic()
    with WikiClient(
        settings.wiki_api_url,
        settings.wiki_user_agent,
        min_interval=settings.wiki_request_interval,
    ) as client:
        titles_path = raw_dir / "titles.json"
        if titles_path.exists() and not (args.recrawl or args.list_only):
            # The crawl costs ~200 requests; reuse the saved selection.
            all_titles = json.loads(titles_path.read_text(encoding="utf-8"))["pages"]
            logger.info(
                "Using %d titles from %s (pass --recrawl to refresh)", len(all_titles), titles_path
            )
        else:
            crawl = client.crawl_categories(
                ROOT_CATEGORIES, max_depth=args.max_depth, exclude=EXCLUDED_CATEGORIES
            )
            logger.info(
                "Selected %d pages from %d categories", len(crawl.pages), len(crawl.categories)
            )
            _write_json(
                titles_path,
                {
                    "source": settings.wiki_api_url,
                    "license": settings.wiki_license,
                    "crawled_at": _now(),
                    "roots": ROOT_CATEGORIES,
                    "excluded": EXCLUDED_CATEGORIES,
                    "max_depth": args.max_depth,
                    "categories": crawl.categories,
                    "pages": crawl.pages,
                },
            )
            all_titles = crawl.pages
        if args.list_only:
            return

        titles = all_titles[: args.limit] if args.limit else all_titles
        count = _fetch_to_jsonl(client, titles, raw_dir / "pages.jsonl")
        logger.info(
            "Saved %d pages to %s using %d requests in %.0fs",
            count,
            raw_dir / "pages.jsonl",
            client.request_count,
            time.monotonic() - started,
        )


def _fetch_to_jsonl(client: WikiClient, titles: list[str], path: Path) -> int:
    """Stream pages into a temp file, then swap it in, so a crash never leaves half a dataset."""
    tmp = path.with_suffix(".jsonl.tmp")
    seen: set[int] = set()
    fetched_at = _now()
    with tmp.open("w", encoding="utf-8") as out:
        for i, page in enumerate(client.fetch_pages(titles), start=1):
            if page.pageid in seen:  # two titles redirected to the same page
                continue
            seen.add(page.pageid)
            record = {
                "pageid": page.pageid,
                "title": page.title,
                "revid": page.revid,
                "timestamp": page.timestamp,
                "fetched_at": fetched_at,
                "categories": page.categories,
                "wikitext": page.wikitext,
            }
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            if i % 250 == 0:
                logger.info("Fetched %d / %d", i, len(titles))
    os.replace(tmp, path)  # atomic on the same drive
    return len(seen)


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


if __name__ == "__main__":
    main()
