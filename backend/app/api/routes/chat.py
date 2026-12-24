"""POST /api/chat: retrieve wiki chunks, ask the LLM, stream the answer with citations.

The response is a Server-Sent Events stream (text/event-stream). Events, in order:

    event: sources   data: [{"n": 1, "title": ..., "section": ..., "url": ..., "similarity": ...}]
    event: token     data: {"text": "..."}        (many; append them to build the answer)
    event: done      data: {"cited": [1, 3], "finish_reason": "stop", "usage": {...}}
or, if the LLM fails after streaming has started:
    event: error     data: {"message": "...", "retry_after": 2.0}

Errors before streaming (bad input, missing config, database down) are normal HTTP errors
(422 / 503), because after the first byte the status code is already 200.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import asdict

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from app.config import Settings, get_settings
from app.llm import GroqClient, LLMError
from app.prompt import CitationFilter, Source, build_messages, cited_numbers, sources_for
from app.services import Retriever, get_llm, get_retriever

log = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question must not be blank")
        return value


@router.post("/chat", response_class=StreamingResponse)
async def chat(
    body: ChatRequest,
    retriever: Retriever = Depends(get_retriever),
    llm: GroqClient = Depends(get_llm),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    started = time.perf_counter()
    try:
        # psycopg and the embedding model are blocking: run them off the event loop.
        chunks = await run_in_threadpool(retriever.search, body.question, settings.retrieval_k)
    except psycopg.Error as exc:
        log.exception("Retrieval failed")
        raise HTTPException(503, "The knowledge base is unavailable. Try again shortly.") from exc
    retrieval_ms = (time.perf_counter() - started) * 1000

    return StreamingResponse(
        _events(
            llm,
            body.question,
            sources_for(chunks),
            build_messages(body.question, chunks),
            retrieval_ms,
        ),
        media_type="text/event-stream",
        # no-cache: never store answers in a cache. X-Accel-Buffering: tell nginx-style
        # proxies not to buffer, or the "stream" would arrive all at once at the end.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _events(
    llm: GroqClient,
    question: str,
    sources: list[Source],
    messages: list[dict[str, str]],
    retrieval_ms: float,
) -> AsyncIterator[str]:
    yield _sse("sources", [asdict(s) for s in sources])

    started = time.perf_counter()
    parts: list[str] = []
    finish_reason: str | None = None
    usage: dict[str, int] = {}
    citations = CitationFilter()
    try:
        async for chunk in llm.stream_chat(messages):
            text = citations.feed(chunk.text)
            if text:
                parts.append(text)
                yield _sse("token", {"text": text})
            finish_reason = chunk.finish_reason or finish_reason
            usage.update(chunk.usage)
    except LLMError as exc:
        yield _sse("error", {"message": str(exc), "retry_after": exc.retry_after})
        return
    if rest := citations.flush():
        parts.append(rest)
        yield _sse("token", {"text": rest})

    answer = "".join(parts)
    cited = cited_numbers(answer, len(sources))
    yield _sse("done", {"cited": cited, "finish_reason": finish_reason, "usage": usage})
    log.info(
        "chat ok: retrieval %.0f ms, llm %.0f ms, %s prompt + %s completion tokens, "
        "cited %s of %d, finish=%s, question=%r",
        retrieval_ms,
        (time.perf_counter() - started) * 1000,
        usage.get("prompt_tokens"),
        usage.get("completion_tokens"),
        cited,
        len(sources),
        finish_reason,
        question[:80],
    )


def _sse(event: str, data: object) -> str:
    """One Server-Sent Event. json.dumps keeps newlines escaped, so `data:` stays one line."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
