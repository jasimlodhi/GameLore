"""Long-lived objects the API reuses across requests: DB pool, embedder, chat store, Groq client.

They are created on first use (not at import or startup), so the health check, tests and CI
work without a database, model files or API keys. Routes get them through FastAPI
dependencies, which tests replace with fakes (app.dependency_overrides).
"""

from __future__ import annotations

import logging
import threading

from fastapi import Depends, HTTPException, Request
from pgvector.psycopg import register_vector
from psycopg_pool import ConnectionPool

from app.config import Settings, get_settings
from app.embeddings import Embedder
from app.history import ChatStore
from app.llm import GroqClient
from app.retrieval import RetrievedChunk, search

log = logging.getLogger(__name__)
_lock = threading.Lock()


def open_pool(database_url: str) -> ConnectionPool:
    """A small Postgres connection pool shared by search and saved chats.

    Opening a connection to the Supabase pooler (Sydney) costs ~1 s, so connections are
    reused. `check` tests each one before handing it out: the pooler closes idle
    connections, and a dead one would otherwise fail the next request.
    """
    return ConnectionPool(
        database_url,
        min_size=1,
        max_size=4,
        max_idle=300,
        timeout=15,  # seconds to wait for a free connection
        # autocommit: searches are single read-only queries, so skip BEGIN/COMMIT (each
        # extra statement is a full network round trip, ~200 ms from here to Sydney).
        # Saved-chat writes open explicit transactions (conn.transaction()).
        kwargs={
            "connect_timeout": 15,
            "application_name": "gamelore-api",
            "autocommit": True,
        },
        configure=register_vector,
        check=ConnectionPool.check_connection,
        open=True,
        name="gamelore",
    )


class Retriever:
    """Question -> top-k chunks."""

    def __init__(self, pool: ConnectionPool, embedder: Embedder) -> None:
        self.pool = pool
        self.embedder = embedder

    def search(self, question: str, k: int) -> list[RetrievedChunk]:
        with self.pool.connection() as conn:
            return search(conn, self.embedder, question, k)


def get_pool(request: Request, settings: Settings = Depends(get_settings)) -> ConnectionPool:
    """Sync dependency (opening the pool blocks, so FastAPI runs it in a worker thread)."""
    state = request.app.state
    if getattr(state, "pool", None) is None:
        if settings.database_url is None or not settings.database_url.get_secret_value():
            raise HTTPException(503, "The knowledge base is not configured (DATABASE_URL).")
        with _lock:
            if getattr(state, "pool", None) is None:
                log.info("Opening the database pool")
                state.pool = open_pool(settings.database_url.get_secret_value())
    return state.pool


def get_retriever(
    request: Request,
    pool: ConnectionPool = Depends(get_pool),
    settings: Settings = Depends(get_settings),
) -> Retriever:
    """Sync dependency: FastAPI runs it in a worker thread, so loading the model doesn't block."""
    state = request.app.state
    if getattr(state, "retriever", None) is None:
        with _lock:
            if getattr(state, "retriever", None) is None:
                log.info("Loading the embedding model")
                embedder = Embedder(settings.embedding_model, settings.model_cache_dir)
                state.retriever = Retriever(pool, embedder)
    return state.retriever


def get_chat_store(pool: ConnectionPool = Depends(get_pool)) -> ChatStore:
    return ChatStore(pool)


async def get_llm(request: Request, settings: Settings = Depends(get_settings)) -> GroqClient:
    state = request.app.state
    if getattr(state, "llm", None) is None:
        if settings.groq_api_key is None or not settings.groq_api_key.get_secret_value():
            raise HTTPException(503, "The language model is not configured (GROQ_API_KEY).")
        state.llm = GroqClient(
            settings.groq_api_key.get_secret_value(),
            model=settings.chat_model,
            base_url=settings.groq_base_url,
            reasoning_effort=settings.chat_reasoning_effort,
            max_tokens=settings.chat_max_tokens,
        )
    return state.llm


async def close_services(state) -> None:
    """Called on shutdown: close the pool and the HTTP client if they were created."""
    if getattr(state, "pool", None) is not None:
        state.pool.close()
    if getattr(state, "llm", None) is not None:
        await state.llm.aclose()
