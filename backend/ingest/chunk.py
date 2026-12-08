"""Split cleaned pages into retrieval chunks.

Rules (see docs/architecture.md, Milestone 2):
- Consecutive sections of a page are packed together up to `max_tokens`, so a
  short item page becomes one chunk instead of three fragments.
- A section that is too long on its own is split at paragraph, then line,
  then sentence, then word boundaries.
- Every chunk starts with a header line ("Page title" plus section path) so it
  is understandable on its own, both for the embedding model and for the LLM.

Token counting is injected (`count_tokens`) so tests can use a simple word
counter while the real pipeline uses the embedding model's tokenizer.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

TokenCounter = Callable[[str], int]

DEFAULT_MAX_TOKENS = 350
FACTS_HEADING = "Facts"


@dataclass(frozen=True)
class Chunk:
    page_id: int
    chunk_index: int
    section: str  # heading path(s) covered, e.g. "Background > The Shattering"
    content: str  # header line + text: exactly what gets embedded
    token_count: int


@dataclass(frozen=True)
class _Block:
    """One section (or a piece of one) with its heading path."""

    path: str
    text: str


def heading_paths(sections: list[dict]) -> list[str]:
    """Turn flat (heading, level) sections into paths: ["", "Background", "Background > Birth"]."""
    stack: list[tuple[int, str]] = []
    paths = []
    for s in sections:
        level, heading = s["level"], s["heading"]
        if not heading:  # the lead section
            stack = []
            paths.append("")
            continue
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, heading))
        paths.append(" > ".join(h for _, h in stack))
    return paths


def infobox_facts(infobox: dict[str, str]) -> str:
    """Text-like infobox fields as "key: value" lines; purely numeric/grade values are dropped."""
    lines = []
    for key, value in infobox.items():
        if len(re.findall(r"[A-Za-z]", value)) >= 3:
            lines.append(f"{key.replace('_', ' ')}: {value}")
    return "\n".join(lines)


def _split_text(text: str, max_tokens: int, count: TokenCounter) -> list[str]:
    """Split text into pieces of at most max_tokens, preferring larger natural boundaries."""
    if count(text) <= max_tokens:
        return [text]
    for separator, pattern in (("\n\n", r"\n\n+"), ("\n", r"\n"), (" ", r"(?<=[.!?])\s+")):
        parts = [p for p in re.split(pattern, text) if p.strip()]
        if len(parts) > 1:
            return _pack(parts, separator, max_tokens, count)
    # One giant "sentence": fall back to words.
    return _pack(text.split(), " ", max_tokens, count)


def _pack(parts: list[str], separator: str, max_tokens: int, count: TokenCounter) -> list[str]:
    """Greedily join parts while they fit; recurse into parts that are too big alone."""
    pieces: list[str] = []
    current = ""
    for part in parts:
        candidate = f"{current}{separator}{part}" if current else part
        if count(candidate) <= max_tokens:
            current = candidate
            continue
        if current:
            pieces.append(current)
        if count(part) <= max_tokens:
            current = part
        else:
            pieces.extend(_split_text(part, max_tokens, count))
            current = ""
    if current:
        pieces.append(current)
    return pieces


def _header(title: str, paths: Iterable[str]) -> str:
    named = [p for p in dict.fromkeys(paths) if p]
    return f"{title} > {'; '.join(named)}" if named else title


def _render(title: str, blocks: list[_Block]) -> str:
    body = []
    previous_path = None
    for block in blocks:
        heading = block.path.rsplit(" > ", 1)[-1]
        # Label a block with its heading only where the section changes.
        if heading and block.path != previous_path:
            body.append(f"{heading}:\n{block.text}")
        else:
            body.append(block.text)
        previous_path = block.path
    return _header(title, (b.path for b in blocks)) + "\n\n" + "\n\n".join(body)


def chunk_page(
    page: dict, count_tokens: TokenCounter, max_tokens: int = DEFAULT_MAX_TOKENS
) -> list[Chunk]:
    """Chunk one cleaned page (a record from data/clean/pages.jsonl)."""
    title = page["title"]
    sections = list(page["sections"])
    facts = infobox_facts(page.get("infobox", {}))
    if facts:
        sections.append({"heading": FACTS_HEADING, "level": 2, "text": facts})

    # Budget for the text itself: leave room for the header and heading labels.
    budget = max_tokens - count_tokens(title) - 24

    blocks: list[_Block] = []
    for path, section in zip(heading_paths(sections), sections, strict=True):
        for piece in _split_text(section["text"], budget, count_tokens):
            blocks.append(_Block(path, piece))

    groups: list[list[_Block]] = []
    for block in blocks:
        if groups and count_tokens(_render(title, [*groups[-1], block])) <= max_tokens:
            groups[-1].append(block)
        else:
            groups.append([block])

    chunks = []
    for index, group in enumerate(groups):
        content = _render(title, group)
        chunks.append(
            Chunk(
                page_id=page["pageid"],
                chunk_index=index,
                section="; ".join(dict.fromkeys(b.path or "Introduction" for b in group)),
                content=content,
                token_count=count_tokens(content),
            )
        )
    return chunks
