from app.prompt import (
    SYSTEM_PROMPT,
    CitationFilter,
    build_messages,
    cited_numbers,
    sources_for,
)
from app.retrieval import RetrievedChunk


def make_chunk(n: int, title: str, content: str, similarity: float = 0.8) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=n,
        page_id=100 + n,
        title=title,
        url=f"https://eldenring.wiki.gg/wiki/{title.replace(' ', '_')}",
        section="Introduction",
        content=content,
        similarity=similarity,
    )


CHUNKS = [
    make_chunk(
        1, "Moonveil", "Moonveil > Introduction\nA katana with a glintstone blade.", 0.61234
    ),
    make_chunk(2, "Rennala", "Rennala > Lore\nQueen of the Full Moon."),
]


def test_build_messages_numbers_sources_and_keeps_question_last() -> None:
    messages = build_messages("  Who wields Moonveil?  ", CHUNKS)

    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[0]["content"] == SYSTEM_PROMPT
    user = messages[1]["content"]
    assert "[1] Moonveil > Introduction\nA katana" in user
    assert "[2] Rennala > Lore" in user
    assert user.index("[1]") < user.index("[2]") < user.index("Question:")
    assert user.endswith("Question: Who wields Moonveil?")


def test_build_messages_without_chunks_says_so() -> None:
    user = build_messages("Who is Torrent?", [])[1]["content"]

    assert "no matching wiki excerpts" in user
    assert "[1]" not in user


def test_sources_for_numbers_from_one_and_rounds_similarity() -> None:
    sources = sources_for(CHUNKS)

    assert [s.n for s in sources] == [1, 2]
    assert sources[0].title == "Moonveil"
    assert sources[0].url.endswith("/wiki/Moonveil")
    assert sources[0].similarity == 0.612


def test_cited_numbers_handles_common_citation_styles() -> None:
    answer = "Moonveil is a katana [1]. Rennala [2][1] rules [1, 2]. Also [ 2 ] and see [7]."

    # [7] has no source and "[ 2 ]" is not a citation; duplicates collapse.
    assert cited_numbers(answer, source_count=2) == [1, 2]


def test_cited_numbers_empty_when_no_citations() -> None:
    assert cited_numbers("I could not find that in the wiki excerpts.", 5) == []


def run_filter(*pieces: str) -> str:
    f = CitationFilter()
    return "".join(f.feed(p) for p in pieces) + f.flush()


def test_citation_filter_cleans_gpt_oss_styles_even_when_split() -> None:
    pieces = [
        "Radahn, Rykard and Ranni \u3010",
        "1\u2020L1",
        "-L2\u3011\u30102\u2020L4\u3011",
        " [3].",
    ]

    answer = run_filter(*pieces)

    assert answer == "Radahn, Rykard and Ranni [1][2] [3]."
    assert cited_numbers(answer, 5) == [1, 2, 3]


def test_citation_filter_handles_grouped_and_dagger_forms() -> None:
    assert run_filter("See [1\u2020L1-L3, 2\u2020L9].") == "See [1, 2]."


def test_citation_filter_leaves_other_brackets_alone() -> None:
    text = "A note [sic] and a list [a, b] and an open [bracket"

    assert run_filter(text) == text
    assert run_filter("[" + "x" * 40 + "]") == "[" + "x" * 40 + "]"


def test_codex_facts_picks_useful_keys_and_cleans_values() -> None:
    from app.prompt import codex_facts

    infobox = {
        "voice": "Someone",
        "location": "Caelid; ; Land of Shadows",
        "classification": "Demigod; Shardbearer",
        "aka": "x" * 200,
        "type": "-",
        "weight": "0",
    }

    facts = codex_facts(infobox)

    assert facts[0] == ("Classification", "Demigod; Shardbearer")
    assert facts[1] == ("Location", "Caelid; Land of Shadows")
    assert facts[2][0] == "Also known as" and facts[2][1].endswith("…")
    assert len(facts) == 3  # "-" and "0" are skipped, "voice" is not a codex key


def test_sources_carry_image_kind_and_facts() -> None:
    chunk = RetrievedChunk(
        chunk_id=1,
        page_id=2,
        title="Moonveil",
        url="u",
        section="Introduction",
        content="Moonveil > Introduction",
        similarity=0.7,
        image_url="https://img/moonveil.png",
        infobox_type="weapon",
        infobox={"type": "Katana", "skills": "Transient Moonlight"},
    )

    source = sources_for([chunk])[0]

    assert source.image == "https://img/moonveil.png"
    assert source.kind == "weapon"
    assert source.facts == [("Type", "Katana"), ("Skill", "Transient Moonlight")]
