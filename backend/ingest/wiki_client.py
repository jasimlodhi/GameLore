"""A small, polite client for the MediaWiki Action API.

Why write our own instead of using a wiki library?
    We only need three things (list a category, crawl category trees, fetch
    page wikitext), and writing them shows how the API actually works:
    JSON responses, "continue" tokens for paging, and batching up to 50 titles
    per request.

Politeness rules (wiki.gg and other wikis are run by volunteers):
    - Identify ourselves with a descriptive User-Agent.
    - At most one request per `min_interval` seconds, never in parallel.
    - Send `maxlag=5`: if the wiki's database replicas are lagging, the server
      answers with a "maxlag" error and we wait instead of adding load.
    - Retry 429/5xx with exponential backoff, respecting Retry-After.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

logger = logging.getLogger(__name__)

NS_MAIN = 0  # articles
NS_CATEGORY = 14
MAX_TITLES_PER_REQUEST = 50  # MediaWiki limit for normal (non-bot) clients
RETRY_STATUS = {429, 500, 502, 503, 504}


class WikiApiError(RuntimeError):
    """The wiki returned an error we should not retry, or we ran out of retries."""


@dataclass(frozen=True)
class RawPage:
    """One page as fetched from the wiki, before any cleaning."""

    pageid: int
    title: str
    revid: int
    timestamp: str  # ISO time of the revision we fetched
    wikitext: str
    categories: list[str] = field(default_factory=list)


@dataclass
class CrawlResult:
    pages: list[str]  # article titles, sorted
    categories: list[str]  # every category visited, sorted


class WikiClient:
    def __init__(
        self,
        api_url: str,
        user_agent: str,
        *,
        min_interval: float = 1.0,
        max_retries: int = 5,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        # `transport`, `sleep` and `clock` are injectable so tests run without
        # network access and without actually waiting.
        # Not httpx's base_url: it appends a trailing slash ("api.php/"), which
        # the wiki answers with a redirect to a 404 page.
        self._api_url = api_url
        self._http = httpx.Client(
            headers={"User-Agent": user_agent},
            timeout=timeout,
            transport=transport,
            follow_redirects=True,
        )
        self._min_interval = min_interval
        self._max_retries = max_retries
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None
        self.request_count = 0

    def __enter__(self) -> WikiClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------------ HTTP layer

    def _wait_for_slot(self) -> None:
        """Sleep just long enough to keep `min_interval` between requests."""
        if self._last_request is not None:
            elapsed = self._clock() - self._last_request
            if elapsed < self._min_interval:
                self._sleep(self._min_interval - elapsed)
        self._last_request = self._clock()

    def get(self, params: dict[str, Any]) -> dict[str, Any]:
        """One API call with rate limiting and retries. Returns the parsed JSON."""
        params = {**params, "format": "json", "formatversion": "2", "maxlag": "5"}
        last_problem = ""
        for attempt in range(self._max_retries + 1):
            self._wait_for_slot()
            self.request_count += 1
            retry_after: float | None = None
            try:
                response = self._http.get(self._api_url, params=params)
            except httpx.TransportError as exc:  # DNS failure, timeout, connection reset...
                last_problem = f"{type(exc).__name__}: {exc}"
            else:
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                if response.status_code in RETRY_STATUS:
                    last_problem = f"HTTP {response.status_code}"
                else:
                    response.raise_for_status()  # other 4xx: our bug, don't retry
                    data = response.json()
                    error = data.get("error")
                    if error is None:
                        return data
                    if error.get("code") != "maxlag":
                        raise WikiApiError(f"{error.get('code')}: {error.get('info')}")
                    last_problem = "maxlag (wiki is busy)"
                    retry_after = retry_after or 5.0

            if attempt == self._max_retries:
                break
            delay = retry_after if retry_after is not None else min(60.0, 2.0**attempt)
            logger.warning("Wiki request failed (%s); retrying in %.0fs", last_problem, delay)
            self._sleep(delay)

        raise WikiApiError(f"Giving up after {self._max_retries + 1} attempts: {last_problem}")

    def query_all(self, params: dict[str, Any]) -> Iterator[dict[str, Any]]:
        """Run action=query, following "continue" tokens until every result is returned."""
        continuation: dict[str, Any] = {}
        while True:
            data = self.get({"action": "query", **params, **continuation})
            if "query" in data:
                yield data["query"]
            if "continue" not in data:
                return
            continuation = data["continue"]

    # ------------------------------------------------------------------ categories

    def category_members(self, category: str) -> list[dict[str, Any]]:
        """Direct members of a category: articles (ns 0) and sub-categories (ns 14)."""
        members: list[dict[str, Any]] = []
        for result in self.query_all(
            {
                "list": "categorymembers",
                "cmtitle": _category_title(category),
                "cmnamespace": f"{NS_MAIN}|{NS_CATEGORY}",
                "cmprop": "title|type",
                "cmlimit": "max",
            }
        ):
            members.extend(result.get("categorymembers", []))
        return members

    def crawl_categories(
        self,
        roots: Iterable[str],
        *,
        max_depth: int,
        exclude: Iterable[str] = (),
    ) -> CrawlResult:
        """Breadth-first walk down the category tree, collecting article titles.

        Wiki category graphs contain cycles (Lore -> Characters -> ... -> Lore),
        so every category is visited at most once. `max_depth` 0 means only the
        root categories themselves.
        """
        excluded = {_category_title(c) for c in exclude}
        queue = deque((_category_title(root), 0) for root in roots)
        visited: set[str] = set()
        pages: set[str] = set()

        while queue:
            category, depth = queue.popleft()
            if category in visited or category in excluded:
                continue
            visited.add(category)
            for member in self.category_members(category):
                if member.get("type") == "subcat" or member.get("ns") == NS_CATEGORY:
                    if depth < max_depth:
                        queue.append((member["title"], depth + 1))
                else:
                    pages.add(member["title"])
            logger.info("Crawled %s (depth %d): %d pages so far", category, depth, len(pages))

        return CrawlResult(pages=sorted(pages), categories=sorted(visited))

    # ------------------------------------------------------------------ pages

    def fetch_pages(self, titles: Iterable[str]) -> Iterator[RawPage]:
        """Fetch current wikitext + visible categories, 50 titles per request.

        Redirects are followed, so the returned title can differ from the one
        asked for; callers should de-duplicate by `pageid`.
        """
        batch: list[str] = []
        for title in titles:
            batch.append(title)
            if len(batch) == MAX_TITLES_PER_REQUEST:
                yield from self._fetch_batch(batch)
                batch = []
        if batch:
            yield from self._fetch_batch(batch)

    def _fetch_batch(self, titles: list[str]) -> Iterator[RawPage]:
        # A response can be split across several "continue" rounds (e.g. when
        # the pages have many categories), so merge partial results by pageid.
        merged: dict[int, dict[str, Any]] = {}
        for result in self.query_all(
            {
                "titles": "|".join(titles),
                "prop": "revisions|categories",
                "rvprop": "ids|timestamp|content",
                "rvslots": "main",
                "clshow": "!hidden",  # skip maintenance categories
                "cllimit": "max",
                "redirects": "1",
            }
        ):
            for page in result.get("pages", []):
                if page.get("missing") or page.get("invalid"):
                    logger.warning("Skipping missing/invalid page: %s", page.get("title"))
                    continue
                entry = merged.setdefault(page["pageid"], {"title": page["title"], "cats": []})
                entry["cats"].extend(c["title"] for c in page.get("categories", []))
                if page.get("revisions"):
                    entry["rev"] = page["revisions"][0]

        for pageid, entry in merged.items():
            rev = entry.get("rev")
            if rev is None:
                logger.warning("No revision returned for %s", entry["title"])
                continue
            yield RawPage(
                pageid=pageid,
                title=entry["title"],
                revid=rev["revid"],
                timestamp=rev["timestamp"],
                wikitext=rev["slots"]["main"]["content"],
                categories=sorted({_strip_namespace(c) for c in entry["cats"]}),
            )


def _category_title(name: str) -> str:
    return name if name.startswith("Category:") else f"Category:{name}"


def _strip_namespace(title: str) -> str:
    return title.split(":", 1)[1] if ":" in title else title


def _parse_retry_after(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:  # HTTP-date form; rare for wikis, fall back to backoff
        return None
