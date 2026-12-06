"""Turn raw wikitext into clean, sectioned plain text plus structured infobox facts.

How it works:
    mwparserfromhell parses wikitext into a tree of nodes (Text, Wikilink,
    Template, Tag, Heading...). We walk that tree and decide, node type by node
    type, what plain text each node becomes. Templates are the hard part: the
    wiki uses ~230 of them, so known ones get a handler and unknown ones are
    dropped *and counted*, so we can see what we lose (CleanStats).

The output keeps the page's own section structure (heading + text), because
Milestone 2 chunks by section and every chunk must cite its source page.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from urllib.parse import quote

import mwparserfromhell
from mwparserfromhell.nodes import (
    Argument,
    Comment,
    ExternalLink,
    Heading,
    HTMLEntity,
    Tag,
    Template,
    Text,
    Wikilink,
)
from mwparserfromhell.wikicode import Wikicode

# --- Template handling ---------------------------------------------------------

# Inline templates that stand for words.
WORD_TEMPLATES = {
    "er": "Elden Ring",
    "sote": "(Shadow of the Erdtree)",
    "snd": " – ",
    "ndash": "–",
}

# Templates that are page furniture: navigation boxes, icons, maintenance tags,
# transclusions of other pages. Matched by exact name or by prefix.
DROP_TEMPLATES = {
    "icon", "r", "tp", "for", "about", "stub", "clear", "reflist", "image needed",
    "transcludesection", "tabber", "main", "see also", "cite", "spoiler", "toc",
    "dlc",
}  # fmt: skip
DROP_PREFIXES = ("navbox", "#lst", "#lsth", "#dpl", "#invoke", "template:weapon upgrades", "#if")

# Infobox fields that are presentation, not facts.
INFOBOX_SKIP_FIELDS = {"title", "image", "image1", "image2", "image3", "caption", "japanese"}

# Section headings we drop entirely (lower-case).
DROP_SECTIONS = {"gallery", "videos", "references", "navigation", "see also", "external links"}

# Tags whose content is not prose.
DROP_TAGS = {"ref", "references", "math", "nowiki", "imagemap", "templatestyles"}

NON_PROSE_NAMESPACES = ("file:", "image:", "category:", "media:")

# Links to the same article in other languages: [[ru:...]], [[zh-hans:...]]
INTERLANGUAGE_LINK = re.compile(r"^[a-z]{2,3}(-[a-z]{2,4})?:")


@dataclass
class Section:
    heading: str  # "" for the lead (text before the first heading)
    level: int  # 1 for the lead, 2 for "==", 3 for "===", ...
    text: str


@dataclass
class CleanPage:
    pageid: int
    title: str
    url: str
    revid: int
    timestamp: str
    license: str
    categories: list[str]
    infobox_type: str | None
    infobox: dict[str, str]
    is_stub: bool
    sections: list[Section] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def char_count(self) -> int:
        return sum(len(s.text) for s in self.sections)


@dataclass
class CleanStats:
    """What the cleaner threw away, so lost content is visible, not silent."""

    dropped_unknown_templates: Counter[str] = field(default_factory=Counter)
    dropped_tables: int = 0
    kept_tables: int = 0


def normalize_template_name(raw: Wikicode | str) -> str:
    """'Infobox_Item <!-- x -->' / 'Template:infobox item' -> 'infobox item'."""
    name = raw.strip_code() if isinstance(raw, Wikicode) else str(raw)
    name = name.replace("_", " ").strip().lower()
    name = name.removeprefix("template:")
    return re.sub(r"\s+", " ", name)


class _Renderer:
    def __init__(self, page_title: str, stats: CleanStats) -> None:
        self.page_title = page_title
        self.stats = stats

    def render(self, code: Wikicode | str | None) -> str:
        if code is None:
            return ""
        if isinstance(code, str):
            code = mwparserfromhell.parse(code)
        return "".join(self._node(node) for node in code.nodes)

    def _node(self, node: object) -> str:  # one branch per node type
        if isinstance(node, Text):
            return str(node.value)
        if isinstance(node, Wikilink):
            return self._wikilink(node)
        if isinstance(node, Template):
            return self._template(node)
        if isinstance(node, Tag):
            return self._tag(node)
        if isinstance(node, HTMLEntity):
            return node.normalize()
        if isinstance(node, ExternalLink):
            return self.render(node.title) if node.title else ""
        if isinstance(node, Heading):
            return "\n" + self.render(node.title).strip() + "\n"
        if isinstance(node, (Comment, Argument)):
            return ""
        return str(node)

    def _wikilink(self, link: Wikilink) -> str:
        target = str(link.title).strip()
        if target.lower().lstrip(":").startswith(NON_PROSE_NAMESPACES):
            return ""  # images and category tags are not text
        if link.text is None and INTERLANGUAGE_LINK.match(target):
            return ""
        if link.text is not None:
            return self.render(link.text)
        return target.split("#", 1)[0] or target.lstrip("#")

    def _template(self, tpl: Template) -> str:
        name = normalize_template_name(tpl.name)
        if name in WORD_TEMPLATES:
            return WORD_TEMPLATES[name]
        if name == "pagename":
            return self.page_title
        if name == "description":
            return self._description(tpl)
        if name == "quote":
            return self._quote(tpl)
        if name.startswith("infobox"):
            return ""  # extracted separately by extract_infobox()
        if name.endswith(" table"):
            return self._table_row_template(tpl)
        if name in DROP_TEMPLATES or name.startswith(DROP_PREFIXES):
            return ""
        self.stats.dropped_unknown_templates[name] += 1
        return ""

    def _description(self, tpl: Template) -> str:
        """In-game item text. Keep English only: EN, or EN_line1, EN_line2, ..."""
        parts = [
            self.render(p.value).strip()
            for p in tpl.params
            if re.fullmatch(r"EN(_line\d+)?", str(p.name).strip())
        ]
        text = "\n\n".join(p for p in parts if p)
        return f"\n{text}\n" if text else ""

    def _table_row_template(self, tpl: Template) -> str:
        """Data tables built from templates: {{Drops table|start}}, {{Drops table|row|name=..}}.

        One generic rule covers drops, shop, NPC encounter and quest item tables:
        "start"/"end" render nothing; each "row" becomes "- key: value; key: value".
        """
        if not tpl.has("1") or str(tpl.get("1").value).strip().lower() != "row":
            return ""
        fields = []
        for p in tpl.params:
            key = str(p.name).strip()
            if key.isdigit() or key.lower() in INFOBOX_SKIP_FIELDS:
                continue
            value = _collapse_ws(tidy(self.render(p.value)).replace("\n", "; "))
            if value and value != "-":
                fields.append(f"{key.replace('_', ' ')}: {value}")
        return "\n- " + "; ".join(fields) + "\n" if fields else ""

    def _quote(self, tpl: Template) -> str:
        text = _param(tpl, "text", "1")
        if text is None:
            return ""
        speaker = _param(tpl, "speaker", "2")
        rendered = f'"{self.render(text).strip()}"'
        if speaker is not None and self.render(speaker).strip():
            rendered += f" — {self.render(speaker).strip()}"
        return f"\n{rendered}\n"

    def _tag(self, tag: Tag) -> str:
        name = str(tag.tag).lower()
        if name in DROP_TAGS:
            return ""
        if name == "br":
            return "\n"
        if name == "li":  # "*" / "#" list markers; the item text follows as a Text node
            return "- "
        if name in ("dt", "dd"):  # ";" / ":" definition lists and indents
            return ""
        if name == "hr":
            return "\n"
        if name == "table":
            return self._table(tag)
        if name == "gallery":
            return self._gallery(tag)
        return self.render(tag.contents)

    def _gallery(self, gallery: Tag) -> str:
        """Image galleries often list things ("Dungeons: Midra's Manse"). Keep the captions.

        Each line is "File.png|caption|key=value...": the caption is the part
        that is neither the file name nor a key=value option.
        """
        captions = []
        for line in str(gallery.contents).splitlines():
            parts = [p.strip() for p in line.split("|")[1:]]
            for part in parts:
                if part and not re.match(r"^[a-z_ ]+=", part):
                    caption = _collapse_ws(self.render(part))
                    if caption:
                        captions.append(f"- {caption}")
                    break
        return "\n" + "\n".join(captions) + "\n" if captions else ""

    def _table(self, table: Tag) -> str:
        """Render rows as "cell | cell". Drop tables that are mostly numbers (stat grids)."""
        rows: list[list[str]] = []
        for row in table.contents.filter_tags(recursive=False, matches=lambda n: n.tag == "tr"):
            cells = [
                _collapse_ws(self.render(cell.contents))
                for cell in row.contents.filter_tags(
                    recursive=False, matches=lambda n: n.tag in ("td", "th")
                )
            ]
            if any(cells):
                rows.append(cells)
        all_cells = [c for row in rows for c in row if c]
        numeric = sum(1 for c in all_cells if re.fullmatch(r"[-+\d.,%/()\s*~x×]+", c))
        if not all_cells or numeric / len(all_cells) > 0.5:
            self.stats.dropped_tables += 1
            return ""
        self.stats.kept_tables += 1
        return "\n" + "\n".join(" | ".join(c for c in row if c) for row in rows) + "\n"


def _param(tpl: Template, *names: str) -> Wikicode | None:
    for name in names:
        if tpl.has(name):
            return tpl.get(name).value
    return None


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def tidy(text: str) -> str:
    """Final whitespace and leftover-markup cleanup on rendered text."""
    text = re.sub(r"__[A-Z]+__", "", text)  # magic words like __NOTOC__
    # <tabber> tab headers "|-| Tab name =" -> "- Tab name"
    # ([ \t]* rather than \s*: \s also matches newlines and would merge the lines.)
    text = re.sub(r"^[ \t]*\|-\|[ \t]*(.*?)[ \t]*=[ \t]*$", r"- \1", text, flags=re.MULTILINE)
    text = re.sub(r"'{2,}", "", text)  # stray bold/italic quotes
    lines = []
    for line in text.splitlines():
        line = re.sub(r"[ \t]+", " ", line).strip()
        line = re.sub(r"^(- )+", lambda m: "  " * (len(m.group(0)) // 2 - 1) + "- ", line)
        if line in ("-", "|", ":"):
            continue
        lines.append(line)
    text = "\n".join(lines)
    text = re.sub(r"\(\s*\)", "", text)  # "()" left after a dropped icon
    text = re.sub(r" +([,.;:!?])", r"\1", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract_infobox(code: Wikicode, renderer: _Renderer) -> tuple[str | None, dict[str, str]]:
    """First infobox on the page -> ("weapon", {"type": "Katana", "weight": "6.5", ...})."""
    for tpl in code.filter_templates(recursive=False):
        name = normalize_template_name(tpl.name)
        if not name.startswith("infobox"):
            continue
        fields: dict[str, str] = {}
        for p in tpl.params:
            key = str(p.name).strip().lower()
            if key in INFOBOX_SKIP_FIELDS or not key:
                continue
            value = _collapse_ws(tidy(renderer.render(p.value)).replace("\n", "; "))
            if value and value != "-":
                fields[key] = value
        return name.removeprefix("infobox").strip() or None, fields
    return None, {}


def page_url(base_url: str, title: str) -> str:
    return base_url + quote(title.replace(" ", "_"), safe="/:(),'!")


def clean_page(
    raw: dict, *, base_url: str, license_name: str, stats: CleanStats | None = None
) -> CleanPage:
    """Clean one raw page record (as written by fetch_pages)."""
    stats = stats if stats is not None else CleanStats()
    renderer = _Renderer(raw["title"], stats)
    code = mwparserfromhell.parse(raw["wikitext"])

    infobox_type, infobox = extract_infobox(code, renderer)
    is_stub = any(
        normalize_template_name(t.name) == "stub" for t in code.filter_templates(recursive=False)
    )

    sections: list[Section] = []
    for part in code.get_sections(flat=True, include_lead=True, include_headings=True):
        heading_node = part.nodes[0] if part.nodes and isinstance(part.nodes[0], Heading) else None
        if heading_node is not None:
            heading = _collapse_ws(tidy(renderer.render(heading_node.title)))
            level = heading_node.level
            body = Wikicode(part.nodes[1:])
        else:
            heading, level, body = "", 1, part
        if heading.lower() in DROP_SECTIONS:
            continue
        text = tidy(renderer.render(body))
        if text:
            sections.append(Section(heading=heading, level=level, text=text))

    return CleanPage(
        pageid=raw["pageid"],
        title=raw["title"],
        url=page_url(base_url, raw["title"]),
        revid=raw["revid"],
        timestamp=raw["timestamp"],
        license=license_name,
        categories=raw.get("categories", []),
        infobox_type=infobox_type,
        infobox=infobox,
        is_stub=is_stub,
        sections=sections,
    )
