"""Tests for the chunker, using a word counter instead of the real tokenizer."""

from ingest.chunk import chunk_page, heading_paths, infobox_facts


def words(text: str) -> int:
    return len(text.split())


def page(sections: list[tuple[str, int, str]], infobox: dict | None = None) -> dict:
    return {
        "pageid": 7,
        "title": "Moonveil",
        "infobox": infobox or {},
        "sections": [{"heading": h, "level": lvl, "text": t} for h, lvl, t in sections],
    }


def test_heading_paths_follow_levels() -> None:
    sections = [
        {"heading": "", "level": 1},
        {"heading": "Background", "level": 2},
        {"heading": "Birth", "level": 3},
        {"heading": "Burial", "level": 4},
        {"heading": "Shattering", "level": 3},
        {"heading": "Notes", "level": 2},
    ]

    assert heading_paths(sections) == [
        "",
        "Background",
        "Background > Birth",
        "Background > Birth > Burial",
        "Background > Shattering",
        "Notes",
    ]


def test_small_page_becomes_one_chunk_with_header() -> None:
    chunks = chunk_page(
        page(
            [
                ("", 1, "Moonveil is a katana."),
                ("Description", 2, "Katana forged of glintstone."),
                ("Acquisition", 2, "Dropped by the Magma Wyrm."),
            ]
        ),
        words,
    )

    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.page_id == 7 and chunk.chunk_index == 0
    assert chunk.section == "Introduction; Description; Acquisition"
    assert chunk.content == (
        "Moonveil > Description; Acquisition\n\n"
        "Moonveil is a katana.\n\n"
        "Description:\nKatana forged of glintstone.\n\n"
        "Acquisition:\nDropped by the Magma Wyrm."
    )
    assert chunk.token_count == words(chunk.content)


def test_long_section_is_split_and_every_chunk_fits() -> None:
    paragraphs = "\n\n".join(f"Paragraph {i} " + "lore " * 40 for i in range(6))
    chunks = chunk_page(page([("Background", 2, paragraphs)]), words, max_tokens=100)

    # Each 42-word paragraph is too big to pair with the header budget in one piece,
    # but two pieces of the same section still fit together in a 100-token chunk.
    assert len(chunks) == 3
    assert all(c.token_count <= 100 for c in chunks)
    assert all(c.content.startswith("Moonveil > Background\n\nBackground:\n") for c in chunks)
    assert all(c.content.count("Background:") == 1 for c in chunks)  # label not repeated
    assert [c.chunk_index for c in chunks] == [0, 1, 2]
    # No text lost: every paragraph appears exactly once.
    joined = "\n".join(c.content for c in chunks)
    assert all(joined.count(f"Paragraph {i} ") == 1 for i in range(6))


def test_single_huge_sentence_falls_back_to_word_splits() -> None:
    chunks = chunk_page(page([("", 1, "word " * 250)]), words, max_tokens=60)

    assert len(chunks) > 1
    assert all(c.token_count <= 60 for c in chunks)
    assert sum(c.content.count("word") for c in chunks) == 250


def test_infobox_facts_keep_text_values_only() -> None:
    facts = infobox_facts(
        {
            "type": "Katana",
            "weight": "6.5",
            "str_scale": "E",
            "location": "Gael Tunnel",
            "hp": "861",
        }
    )

    assert facts == "type: Katana\nlocation: Gael Tunnel"


def test_facts_are_appended_as_a_section() -> None:
    chunks = chunk_page(page([("", 1, "Lead.")], infobox={"region": "Caelid"}), words)

    assert chunks[0].content.endswith("Facts:\nregion: Caelid")
    assert chunks[0].section == "Introduction; Facts"
