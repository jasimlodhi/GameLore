"""Find each page's infobox image on the wiki and store its thumbnail URL in pages.image_url.

    python -m ingest.fetch_images            # only pages without an image_url yet (resumable)
    python -m ingest.fetch_images --refresh  # re-resolve every page

Steps:
1. Read the infobox `image = <file name>` of every page from data/raw/pages.jsonl (offline).
2. Ask the wiki API for a 320 px thumbnail URL of each file, 50 files per request
   (prop=imageinfo), through the same polite, rate-limited WikiClient as fetch_pages.
3. Update pages.image_url in one transaction.

The images stay on the wiki; the browser loads the thumbnails from there (credited).
"""

from __future__ import annotations

import argparse
import json
import logging
import re
from collections.abc import Iterable, Iterator

from db.connection import connect
from ingest.config import IngestSettings
from ingest.wiki_client import WikiClient

log = logging.getLogger(__name__)

THUMB_WIDTH = 320
BATCH = 50

# First "| image = File name.png" in the page (the infobox comes first on the wiki).
_IMAGE_PARAM = re.compile(r"^\s*\|\s*image\s*=\s*([^\n|}]*)", re.MULTILINE | re.IGNORECASE)
_IMAGE_FILE = re.compile(r"\.(png|jpe?g|webp|gif)$", re.IGNORECASE)


def infobox_image(wikitext: str) -> str | None:
    """The infobox image file name, normalised ("File:" prefix removed), or None."""
    match = _IMAGE_PARAM.search(wikitext or "")
    if not match:
        return None
    name = match.group(1).strip()
    name = re.sub(r"^(file|image):", "", name, flags=re.IGNORECASE).strip()
    if not name or not _IMAGE_FILE.search(name):  # empty, galleries, templates, ...
        return None
    return name.replace("_", " ")


def page_images(raw_pages: Iterable[dict]) -> dict[int, str]:
    """page id -> image file name, for pages whose infobox names an image."""
    found = {}
    for page in raw_pages:
        name = infobox_image(page.get("wikitext", ""))
        if name:
            found[page["pageid"]] = name
    return found


def resolve_thumbnails(client: WikiClient, files: Iterable[str]) -> Iterator[tuple[str, str]]:
    """Yield (file name, thumbnail URL) for each file the wiki knows."""
    files = sorted(set(files))
    for start in range(0, len(files), BATCH):
        batch = files[start : start + BATCH]
        data = client.get(
            {
                "action": "query",
                "prop": "imageinfo",
                "iiprop": "url",
                "iiurlwidth": str(THUMB_WIDTH),
                "titles": "|".join(f"File:{name}" for name in batch),
            }
        )
        query = data.get("query", {})
        # The API normalises titles (e.g. first letter upper-case); map back to our names.
        renamed = {n["to"]: n["from"] for n in query.get("normalized", [])}
        for page in query.get("pages", []):
            info = (page.get("imageinfo") or [{}])[0]
            url = info.get("thumburl") or info.get("url")
            if page.get("missing") or not url:
                continue
            title = renamed.get(page["title"], page["title"])
            yield title.removeprefix("File:"), url


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--refresh", action="store_true", help="re-resolve every page")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per request is too noisy

    settings = IngestSettings()
    raw_path = settings.data_dir / "raw" / "pages.jsonl"
    with raw_path.open(encoding="utf-8") as f:
        wanted = page_images(json.loads(line) for line in f)
    log.info("%d pages name an infobox image", len(wanted))

    with connect(vector=False) as conn:
        if not args.refresh:
            done = {
                row[0] for row in conn.execute("select id from pages where image_url is not null")
            }
            wanted = {pid: name for pid, name in wanted.items() if pid not in done}
            conn.commit()
        if not wanted:
            log.info("Nothing to do (all pages already have an image URL; use --refresh)")
            return

        with WikiClient(
            settings.wiki_api_url,
            settings.wiki_user_agent,
            min_interval=settings.wiki_request_interval,
        ) as client:
            urls = dict(resolve_thumbnails(client, wanted.values()))
            log.info(
                "Resolved %d of %d files in %d requests",
                len(urls),
                len(set(wanted.values())),
                client.request_count,
            )

        rows = [(urls[name], pid) for pid, name in wanted.items() if name in urls]
        with conn.transaction():
            with conn.cursor() as cur:
                cur.executemany("update pages set image_url = %s where id = %s", rows)
        total = conn.execute("select count(*) from pages where image_url is not null").fetchone()
        log.info("Updated %d pages; %d pages now have an image", len(rows), total[0])


if __name__ == "__main__":
    main()
