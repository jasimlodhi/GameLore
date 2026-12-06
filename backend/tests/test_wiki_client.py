"""Tests for the MediaWiki client, using an in-memory fake wiki (httpx.MockTransport)."""

import zlib
from collections.abc import Callable

import httpx
import pytest

from ingest.wiki_client import WikiApiError, WikiClient

API = "https://wiki.example/api.php"


class FakeClock:
    """Time that only moves when the client 'sleeps', so tests never wait."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def __call__(self) -> float:
        return self.now


def make_client(
    handler: Callable[[httpx.Request], httpx.Response], clock: FakeClock | None = None, **kw
) -> WikiClient:
    clock = clock or FakeClock()
    return WikiClient(
        API,
        "GameLore-tests",
        transport=httpx.MockTransport(handler),
        sleep=clock.sleep,
        clock=clock,
        **kw,
    )


def test_sends_user_agent_maxlag_and_exact_api_url() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"query": {}})

    with make_client(handler) as client:
        client.get({"action": "query"})

    request = seen[0]
    assert str(request.url).startswith(API + "?")  # no "api.php/" trailing slash
    assert request.headers["User-Agent"] == "GameLore-tests"
    assert request.url.params["maxlag"] == "5"
    assert request.url.params["formatversion"] == "2"


def test_requests_are_spaced_by_min_interval() -> None:
    clock = FakeClock()
    with make_client(lambda r: httpx.Response(200, json={}), clock, min_interval=1.0) as client:
        client.get({})
        client.get({})
        client.get({})

    assert clock.sleeps == [1.0, 1.0]


def test_retries_429_using_retry_after_then_succeeds() -> None:
    clock = FakeClock()
    responses = iter(
        [
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(200, json={"error": {"code": "maxlag", "info": "lagged"}}),
            httpx.Response(200, json={"query": {"ok": True}}),
        ]
    )
    with make_client(lambda r: next(responses), clock, min_interval=0) as client:
        data = client.get({})

    assert data == {"query": {"ok": True}}
    assert clock.sleeps == [7.0, 5.0]  # Retry-After, then the default maxlag wait


def test_gives_up_after_max_retries() -> None:
    with make_client(lambda r: httpx.Response(503), max_retries=2, min_interval=0) as client:
        with pytest.raises(WikiApiError, match="3 attempts: HTTP 503"):
            client.get({})


def test_api_errors_are_not_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"error": {"code": "badvalue", "info": "nope"}})

    with make_client(handler) as client:
        with pytest.raises(WikiApiError, match="badvalue"):
            client.get({})
    assert calls == 1


def test_query_all_follows_continue_tokens() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "cmcontinue" not in request.url.params:
            return httpx.Response(
                200,
                json={
                    "continue": {"cmcontinue": "page2", "continue": "-||"},
                    "query": {"categorymembers": [{"title": "A", "type": "page"}]},
                },
            )
        return httpx.Response(
            200, json={"query": {"categorymembers": [{"title": "B", "type": "page"}]}}
        )

    with make_client(handler) as client:
        members = client.category_members("Bosses")

    assert [m["title"] for m in members] == ["A", "B"]


def test_crawl_handles_cycles_depth_and_exclusions() -> None:
    tree = {
        "Category:Lore": [("Category:Characters", "subcat"), ("Erdtree", "page")],
        "Category:Characters": [
            ("Category:Lore", "subcat"),  # cycle back to the root
            ("Category:Bosses", "subcat"),
            ("Category:Merchants", "subcat"),
            ("Ranni", "page"),
        ],
        "Category:Bosses": [("Category:Deep", "subcat"), ("Malenia", "page")],
        "Category:Merchants": [("Kale", "page")],
        "Category:Deep": [("Too Deep", "page")],
    }
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        category = request.url.params["cmtitle"]
        asked.append(category)
        members = [{"title": t, "type": kind} for t, kind in tree[category]]
        return httpx.Response(200, json={"query": {"categorymembers": members}})

    with make_client(handler) as client:
        result = client.crawl_categories(["Lore"], max_depth=2, exclude=["Merchants"])

    assert result.pages == ["Erdtree", "Malenia", "Ranni"]
    assert sorted(asked) == ["Category:Bosses", "Category:Characters", "Category:Lore"]


def test_fetch_pages_batches_by_50_and_merges_continued_results() -> None:
    requests: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        titles = request.url.params["titles"].split("|")
        if "clcontinue" not in request.url.params:
            requests.append(titles)
        pages = []
        for i, title in enumerate(titles):
            page = {"pageid": zlib.crc32(title.encode()), "title": title}  # stable fake id
            if title == "Gone":
                page = {"title": title, "missing": True}
            elif "clcontinue" in request.url.params:
                page["categories"] = [{"title": "Category:Extra"}]
            else:
                page["revisions"] = [
                    {
                        "revid": i,
                        "timestamp": "2026-01-01T00:00:00Z",
                        "slots": {"main": {"content": f"text of {title}"}},
                    }
                ]
                page["categories"] = [{"title": "Category:Katanas"}]
            pages.append(page)
        body: dict = {"query": {"pages": pages}}
        if "clcontinue" not in request.url.params and "Page 0" in titles:
            body["continue"] = {"clcontinue": "x", "continue": "||"}
        return httpx.Response(200, json=body)

    titles = [f"Page {i}" for i in range(50)] + ["Gone", "Page 50"]
    with make_client(handler) as client:
        pages = list(client.fetch_pages(titles))

    assert [len(batch) for batch in requests] == [50, 2]
    assert len(pages) == 51  # "Gone" is skipped
    first = next(p for p in pages if p.title == "Page 0")
    assert first.wikitext == "text of Page 0"
    assert first.categories == ["Extra", "Katanas"]  # merged across the continuation
