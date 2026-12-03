"""Heading-aware splitter (ARCHITECTURE section 9, step 3). Pure: no DB, no FastAPI.

Markdown/TXT pages (page is None) track the `#..######` heading path. PDF pages detect
numbered (`4.2 Heading text`) and ALL-CAPS headings, or use a supplied outline. Chunks are
800-1000 chars (overlap included), carry ~120 chars of overlap with the previous chunk of
the same section, and never cross a page boundary or a heading.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.services.ingest.extract import ExtractedPage

MIN_CHARS = 800
MAX_CHARS = 1000
OVERLAP_CHARS = 120

_MD_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s{0,3}(```|~~~)")
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+[A-Z]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_PARAGRAPH = re.compile(r"\n\s*\n")


@dataclass(frozen=True)
class Chunk:
    page: int | None
    heading_path: list[str]
    chunk_idx: int
    content: str

    @property
    def char_count(self) -> int:
        return len(self.content)


@dataclass(frozen=True)
class OutlineEntry:
    """A PDF outline (bookmark) entry: level is 1-based, page is 1-based."""

    level: int
    page: int
    title: str


def _is_all_caps_heading(line: str) -> bool:
    letters = [c for c in line if c.isalpha()]
    return (
        len(letters) >= 3
        and len(line) <= 80
        and line.upper() == line
        and not line.endswith((".", ",", ";", ":"))
    )


def _pdf_heading(line: str) -> tuple[int, str] | None:
    if len(line) > 100:
        return None
    m = _NUMBERED.match(line)
    if m and not line.endswith((".", ",", ";")):
        return m.group(1).count(".") + 1, line
    if _is_all_caps_heading(line):
        return 1, line
    return None


class _HeadingStack:
    def __init__(self) -> None:
        self._items: list[tuple[int, str]] = []

    def push(self, level: int, title: str) -> None:
        while self._items and self._items[-1][0] >= level:
            self._items.pop()
        self._items.append((level, title))

    def path(self) -> list[str]:
        return [t for _, t in self._items]


def _sections(
    pages: Sequence[ExtractedPage], outline: Sequence[OutlineEntry] | None
) -> list[tuple[int | None, list[str], str]]:
    """Walk lines, return (page, heading_path, body_text) sections in document order."""
    stack = _HeadingStack()
    out: list[tuple[int | None, list[str], str]] = []
    for p in pages:
        if outline and p.page is not None:
            for e in outline:
                if e.page == p.page and e.title.strip():
                    stack.push(e.level, e.title.strip())
        body: list[str] = []
        path = stack.path()
        in_fence = False
        for raw in p.text.splitlines():
            line = raw.strip()
            heading: tuple[int, str] | None = None
            if p.page is None:
                if _FENCE.match(raw):
                    in_fence = not in_fence
                elif not in_fence and (m := _MD_HEADING.match(raw)):
                    heading = (len(m.group(1)), m.group(2).strip())
            elif not outline and line:
                heading = _pdf_heading(line)
            if heading:
                text = "\n".join(body).strip()
                if text:
                    out.append((p.page, path, text))
                body = []
                stack.push(*heading)
                path = stack.path()
            else:
                body.append(raw.rstrip())
        text = "\n".join(body).strip()
        if text:
            out.append((p.page, path, text))
    return out


def _units(text: str) -> list[tuple[str, str]]:
    """(separator_before, unit) pairs: paragraphs split further into sentences."""
    units: list[tuple[str, str]] = []
    for para in _PARAGRAPH.split(text):
        sentences = [s.strip() for s in _SENTENCE_END.split(" ".join(para.split())) if s.strip()]
        for i, s in enumerate(sentences):
            units.append(("\n\n" if i == 0 and units else " ", s))
    return units


def _tail(text: str) -> str:
    """Last ~OVERLAP_CHARS chars, starting on a word boundary."""
    if len(text) <= OVERLAP_CHARS:
        return text
    t = text[-OVERLAP_CHARS:]
    if not text[-OVERLAP_CHARS - 1].isspace():
        idx = t.find(" ")
        t = t[idx + 1 :] if idx >= 0 else t
    return t.lstrip()


def _chunk_text(text: str) -> list[str]:
    chunks: list[str] = []
    cur = ""
    has_new = False  # cur holds content beyond the overlap prefix
    for sep, unit in _units(text):
        while unit:
            joiner = sep if cur else ""
            room = MAX_CHARS - len(cur) - len(joiner)
            if len(unit) <= room:
                cur += joiner + unit
                has_new = True
                break
            if has_new and len(cur) >= MIN_CHARS:
                chunks.append(cur)
                cur = _tail(cur)
                has_new = False
                continue
            # Too big for the room but chunk is under-filled: fill it with a word-boundary cut.
            cut = unit.rfind(" ", 1, room + 1)
            if cut <= 0:
                cut = room
            cur += joiner + unit[:cut].rstrip()
            has_new = True
            unit = unit[cut:].lstrip()
            sep = " "
    if has_new and cur.strip():
        chunks.append(cur)
    return chunks


def split_pages(
    pages: Sequence[ExtractedPage], outline: Sequence[OutlineEntry] | None = None
) -> list[Chunk]:
    """Split extracted pages into chunks with {page, heading_path, chunk_idx}."""
    result: list[Chunk] = []
    for page, path, text in _sections(pages, outline):
        for content in _chunk_text(text):
            result.append(Chunk(page, list(path), len(result), content))
    return result
