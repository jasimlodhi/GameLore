"""Step 3 of ingestion: chunk cleaned pages and embed every chunk. Offline (CPU).

Usage (from backend/):  python -m ingest.embed_chunks

Reads data/clean/pages.jsonl, writes (git-ignored) data/index/:
    chunks.jsonl     one chunk per line (page_id, chunk_index, section, content, token_count)
    embeddings.npy   float32 array [n_chunks, 384], row i belongs to line i of chunks.jsonl
    stats.json       chunk/token statistics and timing
"""

from __future__ import annotations

import json
import logging
import statistics
import time
from dataclasses import asdict

import numpy as np

from app.config import get_settings
from app.embeddings import EMBEDDING_DIM, Embedder
from ingest.chunk import DEFAULT_MAX_TOKENS, chunk_page
from ingest.config import get_ingest_settings

logger = logging.getLogger("ingest.embed")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    data_dir = get_ingest_settings().data_dir
    clean_path = data_dir / "clean" / "pages.jsonl"
    out_dir = data_dir / "index"
    out_dir.mkdir(parents=True, exist_ok=True)
    if not clean_path.exists():
        raise SystemExit(f"{clean_path} not found. Run `python -m ingest.clean_pages` first.")

    started = time.monotonic()
    logger.info("Loading %s (cache: %s)", settings.embedding_model, settings.model_cache_dir)
    embedder = Embedder(settings.embedding_model, settings.model_cache_dir)

    chunks = []
    with clean_path.open(encoding="utf-8") as f:
        for line in f:
            chunks.extend(chunk_page(json.loads(line), embedder.count_tokens))
    tokens = [c.token_count for c in chunks]
    logger.info("Made %d chunks; embedding them (this is the slow part) ...", len(chunks))

    embed_started = time.monotonic()
    vectors = embedder.embed_documents([c.content for c in chunks])
    embed_seconds = time.monotonic() - embed_started
    assert vectors.shape == (len(chunks), EMBEDDING_DIM), vectors.shape

    with (out_dir / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for chunk in chunks:
            f.write(json.dumps(asdict(chunk), ensure_ascii=False) + "\n")
    np.save(out_dir / "embeddings.npy", vectors)

    stats = {
        "model": settings.embedding_model,
        "max_tokens": DEFAULT_MAX_TOKENS,
        "chunks": len(chunks),
        "pages": len({c.page_id for c in chunks}),
        "tokens": {
            "total": sum(tokens),
            "median": statistics.median(tokens),
            "p95": sorted(tokens)[int(len(tokens) * 0.95)],
            "max": max(tokens),
            "over_512": sum(t > 512 for t in tokens),
        },
        "embed_seconds": round(embed_seconds, 1),
        "chunks_per_second": round(len(chunks) / embed_seconds, 1),
        "total_seconds": round(time.monotonic() - started, 1),
    }
    (out_dir / "stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    logger.info("Done: %s", json.dumps(stats))


if __name__ == "__main__":
    main()
