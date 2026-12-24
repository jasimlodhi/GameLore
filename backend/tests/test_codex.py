"""Codex categories, SQL building and the /api/codex routes (fake store, no database)."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import codex
from app.api.routes.codex import get_codex_store, get_counts_cache
from app.codex import BY_KEY, CountsCache, Filter
from app.main import app

# ---- filters and categories -----------------------------------------------------------------


def test_filter_matches_types_kinds_and_sets() -> None:
    melee = BY_KEY["weapons"].group("melee").filter
    assert melee.matches("weapon", "katana", False)
    assert not melee.matches("weapon", "greatshield", False)
    assert not melee.matches("armor", "katana", False)

    sets = BY_KEY["armor"].group("sets").filter
    assert sets.matches(None, None, True)
    assert not sets.matches("armor", "chest", False)
    # The whole Armor category covers both typed armor and untyped sets.
    assert BY_KEY["armor"].filter.matches(None, None, True)
    assert BY_KEY["armor"].filter.matches("armor", "legs", False)


def test_filter_sql_and_params_line_up() -> None:
    sql, params = BY_KEY["weapons"].group("melee").filter.sql()
    assert sql.count("%s") == len(params)
    assert "infobox_type = any(%s)" in sql and "<> all(%s)" in sql
    assert params[0] == ["weapon"] and "greatshield" in params[1]

    sql, params = BY_KEY["armor"].filter.sql()
    assert "infobox_type is null and title like %s" in sql and params[-1] == "% Set"
    assert Filter().sql() == ("true", [])


def test_categories_have_unique_keys_and_groups_stay_inside_their_category() -> None:
    assert len(BY_KEY) == len(codex.CATEGORIES)
    samples = [
        (t, k, s)
        for t in ("weapon", "armor", "item", "boss", "enemy", "character", "location", None)
        for k in ("katana", "chest", "talisman", "tool", None)
        for s in (False, True)
    ]
    for category in codex.CATEGORIES:
        assert len({g.key for g in category.groups}) == len(category.groups)
        for group in category.groups:
            for t, k, s in samples:
                if group.filter.matches(t, k, s):
                    assert category.filter.matches(t, k, s), (category.key, group.key, t, k, s)


def test_count_categories_adds_up_grouped_rows() -> None:
    rows = [
        ("weapon", "katana", False, 10),
        ("weapon", "greatshield", False, 3),
        ("armor", "head", False, 4),
        (None, None, True, 2),  # armor sets
        (None, None, False, 7),  # uncategorised: in no category
        ("item", "talisman", False, 5),
    ]
    out = {c["key"]: c for c in codex.count_categories(rows)}

    assert out["weapons"]["count"] == 13
    groups = {g["key"]: g["count"] for g in out["weapons"]["groups"]}
    assert groups == {"melee": 10, "ranged": 0, "shields": 3, "catalysts": 0}
    assert out["armor"]["count"] == 6
    assert out["items"]["groups"][0] == {"key": "talismans", "label": "Talismans", "count": 5}
    assert sum(c["count"] for c in out.values()) == 24  # the 7 uncategorised are not counted


def test_counts_cache_reuses_the_result_until_it_expires() -> None:
    now = [0.0]
    calls = []

    class Store:
        def kind_counts(self):
            calls.append(1)
            return [("boss", None, False, 1)]

    cache = CountsCache(clock=lambda: now[0])
    cache.get(Store())
    now[0] = codex.COUNTS_TTL - 1
    cache.get(Store())
    assert len(calls) == 1
    now[0] = codex.COUNTS_TTL + 1
    cache.get(Store())
    assert len(calls) == 2


# ---- shaping ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "label"),
    [
        ("str_req", "Strength requirement"),
        ("dex_scale", "Dexterity scaling"),
        ("physical_power", "Physical power"),
        ("fp_cost", "FP cost"),
        ("res rot", "Resistance rot"),
        ("aka", "Also known as"),
        ("sell_price", "Sell price"),
    ],
)
def test_fact_labels(key: str, label: str) -> None:
    assert codex.fact_label(key) == label


def test_facts_keep_order_and_skip_blank_and_hidden_fields() -> None:
    infobox = {"type": "Katana", "image desc": "x", "weight": "6.5", "effects": " "}
    assert codex.facts(infobox) == [
        {"label": "Type", "value": "Katana"},
        {"label": "Weight", "value": "6.5"},
    ]


def test_kind_labels() -> None:
    assert codex.kind_label("weapon", {"type": "Katana"}, "Moonveil") == "Katana"
    assert codex.kind_label("boss", {"type": "boss"}, "Radahn") == "Boss"
    assert codex.kind_label("boss", {"type": "enemy"}, "Ancient Dragon-Man") == "Boss"
    assert codex.kind_label("lore", {}, "Giants' Flame") == "Lore"
    assert codex.kind_label(None, {}, "Black Knife Set") == "Armor set"
    assert codex.kind_label(None, {}, "Tools") is None


def test_body_sections_drop_empty_ones() -> None:
    raw = [
        {"heading": "", "level": 1, "text": "Moonveil is a katana."},
        {"heading": "Notes", "level": 2, "text": "  "},
        {"heading": "Trivia", "level": 2, "text": "Four kanji."},
    ]
    assert codex.body_sections(raw) == [
        {"heading": "", "level": 1, "text": "Moonveil is a katana."},
        {"heading": "Trivia", "level": 2, "text": "Four kanji."},
    ]
    assert codex.body_sections(None) == []


def test_like_pattern_escapes_wildcards() -> None:
    assert codex.like_pattern("50%_off\\") == "%50\\%\\_off\\\\%"


def test_list_query_without_search_is_alphabetical() -> None:
    sql, params = codex.list_query(BY_KEY["lore"].filter, None, 120, 60)
    assert sql.endswith("order by lower(title) limit %s offset %s")
    assert params[-2:] == [61, 120]  # one extra row to detect a next page
    assert sql.count("%s") == len(params)


def test_list_query_with_search_ranks_matches() -> None:
    sql, params = codex.list_query(None, "moonvel", 0, 60)
    assert "operator(extensions.%%)" in sql and "extensions.similarity" in sql
    assert sql.count("%s") == len(params)
    assert params == ["%moonvel%", "moonvel", "moonvel", "moonvel%", "moonvel", 61, 0]


# ---- routes -----------------------------------------------------------------------------

ROWS = [
    {
        "id": 1,
        "title": "Moonveil",
        "url": "https://eldenring.wiki.gg/wiki/Moonveil",
        "license": "CC BY-SA 4.0",
        "infobox_type": "weapon",
        "infobox": {"type": "Katana", "weight": "6.5", "image desc": "hidden"},
        "image_url": "https://img/moonveil.png",
        "is_stub": False,
        "sections": [
            {"heading": "", "level": 1, "text": "Moonveil is a katana."},
            {"heading": "Notes", "level": 2, "text": "Glintstone."},
        ],
    },
    {
        "id": 2,
        "title": "Black Knife Set",
        "url": "https://eldenring.wiki.gg/wiki/Black_Knife_Set",
        "license": "CC BY-SA 4.0",
        "infobox_type": None,
        "infobox": {},
        "image_url": None,
        "is_stub": False,
        "sections": [],
    },
]


class FakeCodexStore:
    def __init__(self, rows=ROWS, fail=False) -> None:
        self.rows = rows
        self.fail = fail
        self.calls: list[tuple] = []

    def _check(self) -> None:
        if self.fail:
            raise psycopg.OperationalError("connection lost")

    def kind_counts(self):
        self._check()
        return [("weapon", "katana", False, 1), (None, None, True, 1)]

    def list_pages(self, where, q, offset, limit):
        self._check()
        self.calls.append((where, q, offset, limit))
        return self.rows[offset : offset + limit + 1]

    def get_page(self, page_id):
        self._check()
        return next((r for r in self.rows if r["id"] == page_id), None)


@pytest.fixture
def store() -> FakeCodexStore:
    fake = FakeCodexStore()
    app.dependency_overrides[get_codex_store] = lambda: fake
    app.dependency_overrides[get_counts_cache] = lambda: CountsCache()
    return fake


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_categories_with_counts_and_cache_header(client, store) -> None:
    response = client.get("/api/codex/categories")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=300"
    body = {c["key"]: c for c in response.json()}
    assert body["weapons"]["count"] == 1 and body["armor"]["count"] == 1
    assert body["weapons"]["groups"][0] == {"key": "melee", "label": "Melee", "count": 1}


def test_list_passes_the_group_filter_and_tidied_search(client, store) -> None:
    response = client.get(
        "/api/codex/pages", params={"category": "weapons", "group": "melee", "q": "  moon   veil "}
    )

    assert response.status_code == 200
    where, q, offset, limit = store.calls[-1]
    assert where == BY_KEY["weapons"].group("melee").filter
    assert (q, offset, limit) == ("moon veil", 0, codex.PAGE_SIZE)
    first = response.json()["items"][0]
    assert first == {
        "id": 1,
        "title": "Moonveil",
        "kind": "Katana",
        "category": "weapons",
        "image_url": "https://img/moonveil.png",
    }
    assert response.json()["items"][1]["category"] == "armor"
    assert response.json()["next_offset"] is None


def test_list_reports_the_next_page(client, store, monkeypatch) -> None:
    monkeypatch.setattr(codex, "PAGE_SIZE", 1)

    body = client.get("/api/codex/pages").json()

    assert [i["id"] for i in body["items"]] == [1]
    assert body["next_offset"] == 1
    assert store.calls[-1][0] is None  # no category: search everything


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"category": "spells"}, 404),
        ({"category": "weapons", "group": "nope"}, 404),
        ({"group": "melee"}, 422),
        ({"q": "x" * 81}, 422),
        ({"offset": -1}, 422),
    ],
)
def test_list_rejects_bad_parameters(client, store, params, status) -> None:
    assert client.get("/api/codex/pages", params=params).status_code == status


def test_entry_has_facts_and_sections(client, store) -> None:
    response = client.get("/api/codex/pages/1")

    assert response.status_code == 200
    entry = response.json()
    assert entry["title"] == "Moonveil" and entry["kind"] == "Katana"
    assert entry["license"] == "CC BY-SA 4.0" and entry["url"].endswith("/Moonveil")
    assert entry["facts"] == [
        {"label": "Type", "value": "Katana"},
        {"label": "Weight", "value": "6.5"},
    ]
    assert [s["heading"] for s in entry["sections"]] == ["", "Notes"]


def test_unknown_entry_is_404(client, store) -> None:
    assert client.get("/api/codex/pages/999").status_code == 404


def test_database_trouble_is_503(client) -> None:
    app.dependency_overrides[get_codex_store] = lambda: FakeCodexStore(fail=True)
    app.dependency_overrides[get_counts_cache] = lambda: CountsCache()

    for path in ("/api/codex/categories", "/api/codex/pages", "/api/codex/pages/1"):
        response = client.get(path)
        assert response.status_code == 503
        assert response.json()["detail"] == "The codex is unavailable right now. Try again shortly."


def test_codex_needs_no_database_url_until_used(client) -> None:
    # conftest's offline settings have no DATABASE_URL: the real store dependency says so.
    assert client.get("/api/codex/categories").status_code == 503
