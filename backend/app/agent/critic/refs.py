"""Citation marker parsing and validation (ARCHITECTURE section 7.4 steps 1-2). Pure functions.

Markers: [S3] (document chunk), [R:<record id>] (record row), [K2] (computed stat). Grouped forms
such as [S1, S2] or [K1;K2] are accepted. Brackets holding anything else are plain text.
"""

import re
from dataclasses import dataclass, field

from app.agent.state import Evidence

_BRACKET = re.compile(r"\[([^\[\]\n]*)\]")
_SPLIT = re.compile(r"\s*[,;]\s*")
_PART = re.compile(r"^(?:(S|K)(\d+)|R:\s*(\S.*?))$")


@dataclass
class Markers:
    """Refs in order of first use, without brackets: S ['S1'], K ['K1'], R bare ids ['INC-1042']."""

    s: list[str] = field(default_factory=list)
    r: list[str] = field(default_factory=list)
    k: list[str] = field(default_factory=list)

    @property
    def any(self) -> bool:
        return bool(self.s or self.r or self.k)


def _parse_body(body: str) -> list[tuple[str, str]] | None:
    """[(kind, id)] when every part of the bracket body is a marker, else None."""
    out: list[tuple[str, str]] = []
    for part in _SPLIT.split(body.strip()):
        m = _PART.match(part)
        if m is None:
            return None
        if m.group(3) is not None:
            out.append(("R", m.group(3).strip()))
        else:
            out.append((m.group(1), f"{m.group(1)}{m.group(2)}"))
    return out


def extract_markers(text: str) -> Markers:
    found = Markers()
    for m in _BRACKET.finditer(text):
        parsed = _parse_body(m.group(1))
        for kind, ref in parsed or []:
            bucket = {"S": found.s, "K": found.k, "R": found.r}[kind]
            if ref not in bucket:
                bucket.append(ref)
    return found


def strip_markers(text: str) -> str:
    """Remove marker brackets (and the space before them) so their digits never count as numbers."""

    def drop(m: re.Match[str]) -> str:
        return "" if _parse_body(m.group(2)) is not None else m.group(0)

    return re.sub(r"([ \t]*)\[([^\[\]\n]*)\]", drop, text)


def invalid_refs(markers: Markers, evidence: Evidence) -> list[str]:
    """Markers pointing at nothing in the evidence, as written in the draft ('S9', 'R:X', 'K4')."""
    bad = [r for r in markers.s if r not in evidence.chunks]
    bad += [f"R:{r}" for r in markers.r if r not in evidence.rows]
    bad += [r for r in markers.k if r not in evidence.stats]
    return bad


def missing_citations(markers: Markers, numbers_found: int) -> bool:
    """True when the draft states numbers but carries no marker at all."""
    return numbers_found > 0 and not markers.any
