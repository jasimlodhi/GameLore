from evals.retrieval import QUESTIONS_PATH, first_hit_rank, load_questions, summarize


def test_first_hit_rank() -> None:
    retrieved = ["Erdtree", "Moonveil", "Moonveil", "Torrent"]

    assert first_hit_rank(retrieved, ["Moonveil"]) == 2
    assert first_hit_rank(retrieved, ["Torrent", "Erdtree"]) == 1
    assert first_hit_rank(retrieved, ["Melina"]) is None


def test_summarize() -> None:
    s = summarize([1, 2, None, 6])

    assert s["questions"] == 4
    assert s["hit@1"] == 0.25
    assert s["hit@5"] == 0.5
    assert abs(s["mrr"] - (1 + 0.5 + 1 / 6) / 4) < 1e-9


def test_question_set_is_well_formed() -> None:
    questions = load_questions(QUESTIONS_PATH)

    assert len(questions) >= 30
    assert all(q["question"].strip() and q["expected"] for q in questions)
    assert len({q["question"] for q in questions}) == len(questions)  # no duplicates
