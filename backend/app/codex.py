"""The codex: browse the wiki pages we store, by category, with typo-tolerant title search.

No model and no LLM: everything comes straight from the `pages` table, so it is fast and free.

Categories are defined once, here (CATEGORIES). Each category and each of its groups
(the filter chips, e.g. Items > Talismans) is a `Filter` over three page fields:

    infobox_type      the wiki template ("weapon", "item", "boss", ...)
    kind              the infobox's own "type" field, lower-cased ("talisman", "katana", ...)
    armor set         untyped pages titled "... Set" (the wiki has no infobox for sets)

A Filter turns into SQL for listing (`Filter.sql`) and into a Python test for counting
(`Filter.matches`), so the counts shown on the category list always agree with the lists.
Pages that fit no category (about 260 overview pages) are still found by search.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SET_SUFFIX = " Set"
PAGE_SIZE = 60
COUNTS_TTL = 600.0  # seconds; pages only change when ingestion runs


@dataclass(frozen=True)
class Filter:
    infobox_types: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()  # keep only these kinds (lower-case); empty = any
    exclude_kinds: tuple[str, ...] = ()
    armor_sets: bool = False  # also include untyped "... Set" pages

    def matches(self, infobox_type: str | None, kind: str | None, is_set: bool) -> bool:
        if self.armor_sets and is_set:
            return True
        if infobox_type not in self.infobox_types:
            return False
        if self.kinds and kind not in self.kinds:
            return False
        return not (self.exclude_kinds and kind in self.exclude_kinds)

    def sql(self) -> tuple[str, list[Any]]:
        """A WHERE condition (with %s placeholders) and its parameters."""
        parts, params = [], []
        if self.infobox_types:
            typed = ["infobox_type = any(%s)"]
            params.append(list(self.infobox_types))
            if self.kinds:
                typed.append("lower(infobox->>'type') = any(%s)")
                params.append(list(self.kinds))
            if self.exclude_kinds:
                typed.append("coalesce(lower(infobox->>'type'), '') <> all(%s)")
                params.append(list(self.exclude_kinds))
            parts.append("(" + " and ".join(typed) + ")")
        if self.armor_sets:
            parts.append("(infobox_type is null and title like %s)")
            params.append("%" + SET_SUFFIX)
        return ("(" + " or ".join(parts) + ")" if parts else "true"), params


@dataclass(frozen=True)
class Group:
    key: str
    label: str
    filter: Filter


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    filter: Filter
    groups: tuple[Group, ...] = field(default=())

    def group(self, key: str) -> Group | None:
        return next((g for g in self.groups if g.key == key), None)


def _kinds(*kinds: str) -> tuple[str, ...]:
    return tuple(k.lower() for k in kinds)


RANGED = _kinds("Bow", "Light Bow", "Greatbow", "Crossbow", "Crossbow (Cut Content)", "Ballista")
SHIELDS = _kinds("Small Shield", "Medium Shield", "Greatshield", "Thrusting Shield")
CATALYSTS = _kinds("Glintstone Staff", "Sacred Seal")

CATEGORIES: tuple[Category, ...] = (
    Category(
        "weapons",
        "Weapons",
        Filter(("weapon",)),
        (
            Group(
                "melee", "Melee", Filter(("weapon",), exclude_kinds=RANGED + SHIELDS + CATALYSTS)
            ),
            Group("ranged", "Bows & Crossbows", Filter(("weapon",), kinds=RANGED)),
            Group("shields", "Shields", Filter(("weapon",), kinds=SHIELDS)),
            Group("catalysts", "Staves & Seals", Filter(("weapon",), kinds=CATALYSTS)),
        ),
    ),
    Category(
        "armor",
        "Armor",
        Filter(("armor",), armor_sets=True),
        (
            Group("sets", "Sets", Filter(armor_sets=True)),
            Group("head", "Head", Filter(("armor",), kinds=("head",))),
            Group("chest", "Chest", Filter(("armor",), kinds=("chest",))),
            Group("arms", "Arms", Filter(("armor",), kinds=("arms",))),
            Group("legs", "Legs", Filter(("armor",), kinds=("legs",))),
        ),
    ),
    Category(
        "items",
        "Items",
        Filter(("item",)),
        (
            Group("talismans", "Talismans", Filter(("item",), kinds=("talisman",))),
            Group("sorceries", "Sorceries", Filter(("item",), kinds=("sorcery",))),
            Group("incantations", "Incantations", Filter(("item",), kinds=("incantation",))),
            Group("spirits", "Spirit Ashes", Filter(("item",), kinds=("spirit ashes", "ashes"))),
            Group("ashes-of-war", "Ashes of War", Filter(("item",), kinds=("ash of war",))),
            Group("skills", "Skills", Filter(("item",), kinds=("skill", "unique skill"))),
            Group("tools", "Tools", Filter(("item",), kinds=("tool",))),
            Group("key-items", "Key Items", Filter(("item",), kinds=("key item",))),
            Group("crafting", "Crafting", Filter(("item",), kinds=("crafting material",))),
            Group(
                "ammo",
                "Arrows & Bolts",
                Filter(
                    ("item",),
                    kinds=_kinds("Arrow", "Bolt", "Greatarrow", "Greatbolt", "Ammunition"),
                ),
            ),
            Group("info", "Info", Filter(("item",), kinds=("info item", "info"))),
        ),
    ),
    Category(
        "bosses",
        "Bosses & Enemies",
        Filter(("boss", "enemy")),
        (
            Group("bosses", "Bosses", Filter(("boss",))),
            Group("enemies", "Enemies", Filter(("enemy",))),
        ),
    ),
    Category(
        "characters",
        "Characters",
        Filter(("character", "faction")),
        (
            Group("people", "Characters", Filter(("character",))),
            Group("factions", "Factions", Filter(("faction",))),
        ),
    ),
    Category(
        "places",
        "Places",
        Filter(("region", "subregion", "legacy dungeon", "dungeon", "evergaol", "location")),
        (
            Group("regions", "Regions", Filter(("region", "subregion"))),
            Group("legacy-dungeons", "Legacy Dungeons", Filter(("legacy dungeon",))),
            Group("dungeons", "Dungeons", Filter(("dungeon", "evergaol"))),
            Group("locations", "Locations", Filter(("location",))),
        ),
    ),
    Category(
        "lore",
        "Lore",
        Filter(("lore", "school", "class", "object", "playerrole")),
        (
            Group("lore", "Lore", Filter(("lore",))),
            Group("schools", "Schools of Magic", Filter(("school",))),
        ),
    ),
)
BY_KEY = {c.key: c for c in CATEGORIES}


def category_of(infobox_type: str | None, kind: str | None, is_set: bool) -> str | None:
    return next((c.key for c in CATEGORIES if c.filter.matches(infobox_type, kind, is_set)), None)


# ---- shaping rows for the API ------------------------------------------------------------

_WORDS = {
    "str": "Strength",
    "dex": "Dexterity",
    "int": "Intelligence",
    "fai": "Faith",
    "arc": "Arcane",
    "req": "requirement",
    "scale": "scaling",
    "fp": "FP",
    "hp": "HP",
    "dmg": "damage",
    "res": "resistance",
    "aka": "Also known as",
    "ost": "Music",
    "vs": "vs",
}
HIDDEN_FACTS = {"image desc", "image_desc"}


def fact_label(key: str) -> str:
    """'str_req' -> 'Strength requirement', 'physical_power' -> 'Physical power'."""
    words = [_WORDS.get(w, w) for w in re.split(r"[_\s]+", key.strip()) if w]
    label = " ".join(words)
    return label[:1].upper() + label[1:]


def facts(infobox: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {"label": fact_label(k), "value": str(v)}
        for k, v in infobox.items()
        if k not in HIDDEN_FACTS and str(v).strip()
    ]


def kind_label(infobox_type: str | None, infobox: dict[str, Any], title: str) -> str | None:
    """The small subtitle shown under a title: the infobox type, or 'Armor set'."""
    if infobox_type is None:
        return "Armor set" if title.endswith(SET_SUFFIX) else None
    kind = str(infobox.get("type") or "").strip()
    # A boss infobox's "type" is its tier ("legend", "enemy"), not what the page is.
    if not kind or kind.lower() == infobox_type or infobox_type == "boss":
        return infobox_type.replace("_", " ").title()
    return kind[:1].upper() + kind[1:]


def body_sections(sections: Iterable[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Cleaned sections for display; drop empty ones."""
    return [
        {"heading": s.get("heading") or "", "level": int(s.get("level") or 2), "text": s["text"]}
        for s in sections or []
        if str(s.get("text") or "").strip()
    ]


def like_pattern(q: str) -> str:
    """'%q%' with the LIKE wildcards in the user's text escaped."""
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def list_query(where: Filter | None, q: str | None, offset: int, limit: int) -> tuple[str, list]:
    """SQL for one page of a list: alphabetical, or best match first when searching."""
    condition, params = where.sql() if where else ("true", [])
    sql = f"select id, title, infobox_type, infobox, image_url from public.pages where {condition}"
    if q:
        # ILIKE finds substrings ("knife" -> "Black Knife"); the trigram operator `%`
        # finds near-misses ("moonvel" -> "Moonveil"). The GIN index serves both.
        sql += " and (title ilike %s or title operator(extensions.%%) %s)"
        sql += (
            " order by lower(title) = lower(%s) desc, title ilike %s desc,"
            " extensions.similarity(title, %s) desc, lower(title)"
        )
        params += [like_pattern(q), q, q, like_pattern(q)[1:], q]
    else:
        sql += " order by lower(title)"
    sql += " limit %s offset %s"
    params += [limit + 1, offset]  # one extra row tells us whether there is a next page
    return sql, params


# ---- database access ---------------------------------------------------------------------


class CodexStore:
    """Read-only queries on `pages`. Counts are cached: they only change on ingestion."""

    def __init__(self, pool: ConnectionPool) -> None:
        self.pool = pool

    def kind_counts(self) -> list[tuple[str | None, str | None, bool, int]]:
        with self.pool.connection() as conn:
            return conn.execute(
                "select infobox_type, lower(infobox->>'type'),"
                " infobox_type is null and title like %s, count(*)"
                " from public.pages group by 1, 2, 3",
                ("%" + SET_SUFFIX,),
            ).fetchall()

    def list_pages(self, where: Filter | None, q: str | None, offset: int, limit: int):
        sql, params = list_query(where, q, offset, limit)
        with self.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            return cur.execute(sql, params).fetchall()

    def get_page(self, page_id: int) -> dict[str, Any] | None:
        with self.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            return cur.execute(
                "select id, title, url, license, infobox_type, infobox, image_url, is_stub,"
                " sections from public.pages where id = %s",
                (page_id,),
            ).fetchone()


def count_categories(rows: Iterable[tuple[str | None, str | None, bool, int]]) -> list[dict]:
    """Category list with page counts (and counts per group), from grouped kind counts."""
    rows = list(rows)
    out = []
    for category in CATEGORIES:

        def total(f: Filter) -> int:
            return sum(n for t, k, is_set, n in rows if f.matches(t, k, is_set))

        out.append(
            {
                "key": category.key,
                "label": category.label,
                "count": total(category.filter),
                "groups": [
                    {"key": g.key, "label": g.label, "count": total(g.filter)}
                    for g in category.groups
                ],
            }
        )
    return out


class CountsCache:
    """Remembers the category counts for COUNTS_TTL seconds (one DB query per 10 min)."""

    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self._value: list[dict] | None = None
        self._at = 0.0
        self._lock = threading.Lock()

    def get(self, store: CodexStore) -> list[dict]:
        with self._lock:
            if self._value is None or self.clock() - self._at > COUNTS_TTL:
                self._value = count_categories(store.kind_counts())
                self._at = self.clock()
            return self._value
