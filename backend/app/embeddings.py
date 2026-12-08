"""Text -> vector, with BAAI/bge-small-en-v1.5 running locally through fastembed (ONNX).

Used by ingestion (documents) and, from Milestone 3, by the API (questions).
Both sides must use the same model, or their vectors are not comparable.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

import numpy as np

EMBEDDING_DIM = 384

# bge models were trained with this instruction in front of short *queries*
# (not passages) for query -> passage retrieval.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder:
    def __init__(self, model_name: str, cache_dir: Path, threads: int | None = None) -> None:
        # Hugging Face's newer "Xet" chunked download failed on a slow connection;
        # plain HTTPS is reliable and the model is only ~65 MB. Override by setting
        # HF_HUB_DISABLE_XET yourself. Must be set before huggingface_hub is imported.
        os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
        from fastembed import TextEmbedding  # imported lazily: slow import, big dependency

        self.model_name = model_name
        self._model = TextEmbedding(model_name, cache_dir=str(cache_dir), threads=threads)
        self._tokenizer = _load_tokenizer(cache_dir, model_name)

    def count_tokens(self, text: str) -> int:
        """Tokens the model sees, including the [CLS]/[SEP] markers. The model reads at most 512."""
        return len(self._tokenizer.encode(text).ids)

    def embed_documents(self, texts: Iterable[str], batch_size: int = 64) -> np.ndarray:
        vectors = np.array(list(self._model.embed(list(texts), batch_size=batch_size)))
        return _normalize(vectors)

    def embed_query(self, question: str, *, use_prefix: bool = True) -> np.ndarray:
        text = QUERY_PREFIX + question if use_prefix else question
        return _normalize(np.array(list(self._model.embed([text]))))[0]


def _normalize(vectors: np.ndarray) -> np.ndarray:
    """Scale every vector to length 1, so cosine similarity is a plain dot product."""
    vectors = vectors.astype(np.float32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.clip(norms, 1e-12, None)


def _load_tokenizer(cache_dir: Path, model_name: str):
    """The model's own tokenizer, without truncation, so counts are honest above 512."""
    from tokenizers import Tokenizer

    short_name = model_name.split("/")[-1].lower()  # "bge-small-en-v1.5"
    candidates = [
        p for p in sorted(cache_dir.glob("**/tokenizer.json")) if short_name in str(p).lower()
    ]
    if not candidates:
        raise FileNotFoundError(f"tokenizer.json for {model_name} not found under {cache_dir}")
    tokenizer = Tokenizer.from_file(str(candidates[0]))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer
