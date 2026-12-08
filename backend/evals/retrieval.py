"""Measure retrieval quality on a fixed question set.

Usage (from backend/):  python -m evals.retrieval [--k 10] [--no-prefix] [--show-misses]

For each question in evals/retrieval_questions.jsonl we search the database and
find the rank of the first chunk that comes from a correct page. Reported:
    hit@1   correct page in the top result
    hit@5   correct page anywhere in the top 5 (what the LLM will see in Milestone 3)
    MRR     mean reciprocal rank: 1 for rank 1, 1/2 for rank 2, ..., 0 if not in top k
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Iterable, Sequence
from pathlib import Path

QUESTIONS_PATH = Path(__file__).parent / "retrieval_questions.jsonl"


def first_hit_rank(retrieved_titles: Sequence[str], expected: Iterable[str]) -> int | None:
    """1-based rank of the first retrieved title that is expected, or None."""
    wanted = set(expected)
    for rank, title in enumerate(retrieved_titles, start=1):
        if title in wanted:
            return rank
    return None


def summarize(ranks: Sequence[int | None]) -> dict[str, float]:
    n = len(ranks)
    if n == 0:
        return {"questions": 0, "hit@1": 0.0, "hit@5": 0.0, "mrr": 0.0}
    return {
        "questions": n,
        "hit@1": sum(r == 1 for r in ranks) / n,
        "hit@5": sum(r is not None and r <= 5 for r in ranks) / n,
        "mrr": sum(1 / r for r in ranks if r is not None) / n,
    }


def load_questions(path: Path = QUESTIONS_PATH) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate retrieval on the question set.")
    parser.add_argument("--k", type=int, default=10, help="chunks to retrieve per question")
    parser.add_argument("--no-prefix", action="store_true", help="embed questions without prefix")
    parser.add_argument("--show-misses", action="store_true", help="print what came back instead")
    args = parser.parse_args()

    from app.config import get_settings
    from app.embeddings import Embedder
    from app.retrieval import search
    from db.connection import connect

    settings = get_settings()
    embedder = Embedder(settings.embedding_model, settings.model_cache_dir)
    questions = load_questions()

    ranks: list[int | None] = []
    started = time.monotonic()
    with connect() as conn:
        for q in questions:
            results = search(
                conn, embedder, q["question"], args.k, use_query_prefix=not args.no_prefix
            )
            rank = first_hit_rank([r.title for r in results], q["expected"])
            ranks.append(rank)
            mark = f"#{rank}" if rank else "MISS"
            print(f"{mark:>5}  {q['question']}")
            if args.show_misses and (rank is None or rank > 5):
                for r in results[:5]:
                    print(f"         {r.similarity:.3f}  {r.title} > {r.section[:60]}")
    seconds = time.monotonic() - started

    s = summarize(ranks)
    print(
        f"\n{s['questions']} questions | hit@1 {s['hit@1']:.0%} | hit@5 {s['hit@5']:.0%}"
        f" | MRR {s['mrr']:.3f} | prefix {'off' if args.no_prefix else 'on'}"
        f" | {seconds / len(questions) * 1000:.0f} ms/question"
    )


if __name__ == "__main__":
    main()
