"""The codex: browse and read the stored wiki pages. Public and read-only (no sign-in, no LLM).

    GET /api/codex/categories                          categories + groups with page counts
    GET /api/codex/pages?category=&group=&q=&offset=   one page of a list (60 per page)
    GET /api/codex/pages/{id}                          one entry: image, facts, sections

Responses carry Cache-Control so browsers (and later a CDN in front of the API) can reuse
them: the data only changes when ingestion runs.
"""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app import codex
from app.codex import CodexStore, CountsCache
from app.services import get_pool

router = APIRouter(prefix="/codex", tags=["codex"])

CACHE = "public, max-age=300"
DB_DOWN = "The codex is unavailable right now. Try again shortly."


class GroupOut(BaseModel):
    key: str
    label: str
    count: int


class CategoryOut(GroupOut):
    groups: list[GroupOut]


class PageSummary(BaseModel):
    id: int
    title: str
    kind: str | None
    category: str | None
    image_url: str | None


class PageList(BaseModel):
    items: list[PageSummary]
    next_offset: int | None


class Fact(BaseModel):
    label: str
    value: str


class Section(BaseModel):
    heading: str
    level: int
    text: str


class Entry(PageSummary):
    url: str
    license: str
    is_stub: bool
    facts: list[Fact]
    sections: list[Section]


def get_codex_store(pool=Depends(get_pool)) -> CodexStore:
    return CodexStore(pool)


def get_counts_cache(request: Request) -> CountsCache:
    state = request.app.state
    if getattr(state, "codex_counts", None) is None:
        state.codex_counts = CountsCache()
    return state.codex_counts


async def _db(func, *args):
    try:
        return await run_in_threadpool(func, *args)
    except psycopg.Error as exc:
        raise HTTPException(503, DB_DOWN) from exc


def _summary(row: dict) -> dict:
    infobox = row.get("infobox") or {}
    kind = str(infobox.get("type") or "").lower() or None
    is_set = row["infobox_type"] is None and row["title"].endswith(codex.SET_SUFFIX)
    return {
        "id": row["id"],
        "title": row["title"],
        "kind": codex.kind_label(row["infobox_type"], infobox, row["title"]),
        "category": codex.category_of(row["infobox_type"], kind, is_set),
        "image_url": row.get("image_url"),
    }


@router.get("/categories", response_model=list[CategoryOut])
async def categories(
    response: Response,
    store: CodexStore = Depends(get_codex_store),
    cache: CountsCache = Depends(get_counts_cache),
):
    response.headers["Cache-Control"] = CACHE
    return await _db(cache.get, store)


@router.get("/pages", response_model=PageList)
async def list_pages(
    response: Response,
    category: str | None = None,
    group: str | None = None,
    q: str | None = Query(None, max_length=80),
    offset: int = Query(0, ge=0, le=10_000),
    store: CodexStore = Depends(get_codex_store),
):
    where = None
    if category is not None:
        cat = codex.BY_KEY.get(category)
        if cat is None:
            raise HTTPException(404, "Unknown category.")
        where = cat.filter
        if group is not None:
            grp = cat.group(group)
            if grp is None:
                raise HTTPException(404, "Unknown group.")
            where = grp.filter
    elif group is not None:
        raise HTTPException(422, "A group needs a category.")
    q = " ".join(q.split()) if q else None

    rows = await _db(store.list_pages, where, q or None, offset, codex.PAGE_SIZE)
    has_more = len(rows) > codex.PAGE_SIZE
    response.headers["Cache-Control"] = CACHE
    return {
        "items": [_summary(r) for r in rows[: codex.PAGE_SIZE]],
        "next_offset": offset + codex.PAGE_SIZE if has_more else None,
    }


@router.get("/pages/{page_id}", response_model=Entry)
async def get_page(page_id: int, response: Response, store: CodexStore = Depends(get_codex_store)):
    row = await _db(store.get_page, page_id)
    if row is None:
        raise HTTPException(404, "Page not found.")
    response.headers["Cache-Control"] = CACHE
    return {
        **_summary(row),
        "url": row["url"],
        "license": row["license"],
        "is_stub": row["is_stub"],
        "facts": codex.facts(row.get("infobox") or {}),
        "sections": codex.body_sections(row.get("sections")),
    }
