"""Tests for the wikitext cleaner. The snippets are synthetic, modelled on real page patterns."""

from ingest.clean import CleanStats, clean_page, normalize_template_name, page_url

BASE = "https://wiki.example/wiki/"


def make_raw(wikitext: str, title: str = "Test Blade") -> dict:
    return {
        "pageid": 1,
        "title": title,
        "revid": 10,
        "timestamp": "2026-01-01T00:00:00Z",
        "categories": ["Katanas"],
        "wikitext": wikitext,
    }


def clean(wikitext: str, title: str = "Test Blade", stats: CleanStats | None = None):
    return clean_page(make_raw(wikitext, title), base_url=BASE, license_name="CC", stats=stats)


def section(page, heading: str) -> str:
    return next(s.text for s in page.sections if s.heading == heading)


def test_lead_renders_links_and_word_templates() -> None:
    page = clean("'''{{PAGENAME}}''' is a [[weapons|melee armament]] in {{ER}}. [[Gael Tunnel]]")

    assert page.sections[0].heading == ""
    assert page.sections[0].text == "Test Blade is a melee armament in Elden Ring. Gael Tunnel"


def test_files_categories_and_language_links_are_removed() -> None:
    page = clean(
        "Text [[File:Icon.png|40px|Icon]] here.[[Category:Katanas]]\n[[ru:Клинок]]\n[[Map: Abyss]]"
    )

    assert page.sections[0].text == "Text here.\n\nMap: Abyss"


def test_description_keeps_english_only() -> None:
    page = clean("==Description==\n{{Description\n|EN_line1= First line.\n|JP_line1= 日本語\n}}")

    assert section(page, "Description") == "First line."


def test_infobox_becomes_facts_and_is_not_in_text() -> None:
    page = clean(
        "{{Infobox_Weapon <!-- comment -->\n| title = Test Blade\n| image = x.png\n"
        "| type = [[Katanas|Katana]]\n| weight = 6.5\n| japanese = 刀\n| range = \n}}\nLead."
    )

    assert page.infobox_type == "weapon"
    assert page.infobox == {"type": "Katana", "weight": "6.5"}
    assert page.sections[0].text == "Lead."


def test_quote_includes_speaker() -> None:
    page = clean("{{Quote|text=Ohh, [[Erdtree]].|speaker=Stranded Soul}}")

    assert page.sections[0].text == '"Ohh, Erdtree." — Stranded Soul'


def test_template_table_rows_become_list_items() -> None:
    page = clean(
        "==Drops==\n{{Drops table|start}}\n{{Drops table|row\n| name = [[Moon Sword]]\n"
        "| drop rate = 100\n| quantity =\n| notes = Once\n}}\n{{Drops table|end}}"
    )

    assert section(page, "Drops") == "- name: Moon Sword; drop rate: 100; notes: Once"


def test_gallery_captions_and_tabber_tabs_are_kept_as_lists() -> None:
    page = clean(
        "==Dungeons==\n<gallery>\nManse.png|[[Midra's Manse]]|link=Midra's Manse\n</gallery>\n"
        "==Sites of Grace==\n<tabber>\n|-| Woodland Trail =\n{{Infobox Location|title=A}}\n\n"
        "|-| Divided Falls =\n{{Infobox Location|title=B}}\n</tabber>"
    )

    assert section(page, "Dungeons") == "- Midra's Manse"
    assert section(page, "Sites of Grace") == "- Woodland Trail\n\n- Divided Falls"


def test_numeric_tables_are_dropped_text_tables_kept() -> None:
    stats = CleanStats()
    page = clean(
        "==Stats==\n{|\n|-\n| 73 || 87 || 0\n|-\n| 31 || 57 || 26\n|}\n"
        "==Items==\n{|\n|-\n! Item !! Where\n|-\n| [[Moon Sword]] || Gael Tunnel\n|}",
        stats=stats,
    )

    assert [s.heading for s in page.sections] == ["Items"]
    assert section(page, "Items") == "Item | Where\nMoon Sword | Gael Tunnel"
    assert (stats.dropped_tables, stats.kept_tables) == (1, 1)


def test_nested_lists_keep_indentation() -> None:
    page = clean("==Notes==\n* Top\n** Child\n*** Grandchild")

    assert section(page, "Notes") == "- Top\n  - Child\n    - Grandchild"


def test_furniture_sections_and_unknown_templates_are_dropped_and_counted() -> None:
    stats = CleanStats()
    page = clean(
        "{{stub}}{{Navbox Weapons}}Lead {{icon|fp}}text {{Mystery|x}}.\n==Gallery==\nPictures",
        stats=stats,
    )

    assert page.is_stub is True
    assert [s.heading for s in page.sections] == [""]
    assert page.sections[0].text == "Lead text."
    assert stats.dropped_unknown_templates == {"mystery": 1}


def test_dlc_marker_and_headings_with_icons() -> None:
    page = clean("==[[File:Icon.png|40px|Notes]] Notes==\nThe Church {{SOTE}} is here.")

    assert page.sections[0].heading == "Notes"
    assert page.sections[0].text == "The Church (Shadow of the Erdtree) is here."


def test_metadata_and_url() -> None:
    page = clean("Text", title="Ash of War: Lion's Claw")

    assert page.url == "https://wiki.example/wiki/Ash_of_War:_Lion's_Claw"
    assert page.license == "CC"
    assert page.categories == ["Katanas"]
    assert page_url(BASE, "Rennala, Queen of the Full Moon").endswith(
        "Rennala,_Queen_of_the_Full_Moon"
    )


def test_normalize_template_name() -> None:
    assert normalize_template_name("Template:Infobox_Item") == "infobox item"
    assert normalize_template_name("  SotE ") == "sote"
