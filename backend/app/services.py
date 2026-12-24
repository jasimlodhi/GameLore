"""Long-lived objects the API reuses across requests: DB pool + embedder, and the Groq client.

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
from app.llm import GroqClient
from app.retrieval import RetrievedChunk, search

log = logging.getLogger(__name__)
_lock = threading.Lock()


class Retriever:
    """Question -> top-k chunks, using a small Postgres connection pool.

    Opening a connection to the Supabase pooler (Sydney) costs ~1 s, so connections are
    reused. `check` tests each one before handing it out: the pooler closes idle
    connections, and a dead one would otherwise fail the next request.
    """

    def __init__(self, database_url: str, embedder: Embedder) -> None:
        self.embedder = embedder
        self.pool = ConnectionPool(
            database_url,
            min_size=1,
            max_size=4,
            max_idle=300,
            timeout=15,  # seconds to wait for a free connection
            # autocommit: searches are single read-only queries, so skip BEGIN/COMMIT (each
            # extra statement is a full network round trip, ~200 ms from here to Sydney).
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

    def search(self, question: str, k: int) -> list[RetrievedChunk]:
        with self.pool.connection() as conn:
            return search(conn, self.embedder, question, k)

    def close(self) -> None:
        self.pool.close()


def get_retriever(request: Request, settings: Settings = Depends(get_settings)) -> Retriever:
    """Sync dependency: FastAPI runs it in a worker thread, so loading the model doesn't block."""
    state = request.app.state
    if getattr(state, "retriever", None) is None:
        if settings.database_url is None or not settings.database_url.get_secret_value():
            raise HTTPException(503, "The knowledge base is not configured (DATABASE_URL).")
        with _lock:
            if getattr(state, "retriever", None) is None:
                log.info("Loading embedding model and opening the database pool")
                embedder = Embedder(settings.embedding_model, settings.model_cache_dir)
                state.retriever = Retriever(settings.database_url.get_secret_value(), embedder)
    return state.retriever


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
    if getattr(state, "retriever", None) is not None:
        state.retriever.close()
    if getattr(state, "llm", None) is not None:
        await state.llm.aclose()
