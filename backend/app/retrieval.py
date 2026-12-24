"""Vector search over the knowledge base: question -> most similar chunks."""

from __future__ import annotations

from dataclasses import dataclass, field

import psycopg

from app.embeddings import Embedder


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    page_id: int
    title: str
    url: str
    section: str
    content: str
    similarity: float  # cosine similarity, 1.0 = same direction
    # Page data for the UI (migration 0002). Defaults keep older callers and tests working.
    image_url: str | None = None
    infobox_type: str | None = None
    infobox: dict[str, str] = field(default_factory=dict)


def search(
    conn: psycopg.Connection,
    embedder: Embedder,
    question: str,
    k: int = 5,
    *,
    use_query_prefix: bool = True,
) -> list[RetrievedChunk]:
    """Embed the question and return the k nearest chunks (via the match_chunks SQL function).

    `conn` must have pgvector registered (db.connection.connect does this).
    """
    query_vector = embedder.embed_query(question, use_prefix=use_query_prefix)
    rows = conn.execute(
        "select chunk_id, page_id, title, url, section, content, similarity,"
        " image_url, infobox_type, infobox from public.match_chunks(%s, %s)",
        (query_vector, k),
    ).fetchall()
    return [RetrievedChunk(*row[:9], infobox=row[9] or {}) for row in rows]
