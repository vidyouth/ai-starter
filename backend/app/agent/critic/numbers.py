"""Deterministic number checking (ARCHITECTURE section 7.4 steps 1 and 3-5). Pure functions.

Every number the draft states must trace to the evidence pool: dataset cells, row counts, stat and
group values, numbers inside retrieved chunks and in the question, plus derived forms (fraction
x 100, minutes <-> hours). Identifiers, list ordinals and section numbers are not quantities.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.agent.critic.refs import Markers, extract_markers, strip_markers
from app.agent.state import Evidence, NumberMismatch

REL_TOL = Decimal("0.01")
HEDGE_TOL = Decimal("0.05")
HEDGE_WORDS = frozenset({"about", "approximately", "roughly", "nearly", "around", "over", "under"})
MAX_ABS = Decimal("1e15")
CONTEXT_CHARS = 40

_FENCE = re.compile(r"```.*?(?:```|\Z)", re.DOTALL)
_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(\s?%|\s?[a-zA-Z/°]+)?")
_DATE = re.compile(
    r"(?<![\w.\-])(\d{4})-(\d{2})-(\d{2})"
    r"(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?(?![\w\-])"
)
_TIME = re.compile(r"(?<![\w.\-:])\d{1,2}:\d{2}(?::\d{2})?(?![\w:])")
_SECTION = re.compile(r"(?i)(?:\b(?:section|chapter|step)s?|§)[ \t]*(\d+(?:\.\d+)*)")
_ORDINAL = re.compile(r"(?m)^[ \t]*(\d+)[.)](?=\s)")
_ORDINAL_SUFFIX = frozenset({"st", "nd", "rd", "th"})
_MINUS = "-−"
_TIME_UNITS = frozenset({"min", "mins", "minute", "minutes", "h", "hr", "hrs", "hour", "hours"})
_TIME_NAME_SUFFIXES = ("_min", "_mins", "_minutes", "_h", "_hr", "_hours")
_FILLER = frozenset(
    "a an and are as at be by for from if in is it of on or so the to was were will with".split()
)


@dataclass
class Normalised:
    text: str  # fences and markers removed
    markers: Markers


@dataclass(frozen=True)
class Extracted:
    raw: str  # as shown in a mismatch: "62.6%", "186 min"
    value: Decimal  # absolute value
    decimals: int
    start: int
    end: int
    unit: str
    hedged: bool
    kind: str = "number"  # number | date | section
    day: date | None = None


@dataclass(frozen=True)
class PoolEntry:
    value: Decimal  # absolute value
    ref: str | None  # "K1", "R:INC-1042", dataset step id, "S2"; None for the question


@dataclass
class EvidencePool:
    numbers: list[PoolEntry] = field(default_factory=list)
    dates: set[date] = field(default_factory=set)


@dataclass
class NumberCheck:
    checked: int
    verified: int
    mismatches: list[NumberMismatch]


# ---------- 1. normalise ----------


def normalise(text: str) -> Normalised:
    """Strip fenced code, collect markers, then remove them from the text."""
    no_code = _FENCE.sub(" ", text)
    return Normalised(text=strip_markers(no_code), markers=extract_markers(no_code))


# ---------- 3. extract ----------


def _mask(buf: list[str], start: int, end: int) -> None:
    for i in range(start, end):
        buf[i] = "_"


def _to_date(y: str, m: str, d: str) -> date | None:
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def _id_regexes(id_patterns: Iterable[str]) -> list[re.Pattern[str]]:
    out: list[re.Pattern[str]] = []
    for p in id_patterns:
        core = p[1:] if p.startswith("^") else p
        core = core[:-1] if core.endswith("$") and not core.endswith("\\$") else core
        try:
            out.append(re.compile(rf"(?<![\w\-])(?:{core})(?![\w\-])"))
        except re.error:
            continue
    return out


def _is_hedged(masked: str, start: int) -> bool:
    prefix = masked[:start]
    if prefix.endswith("~") or prefix.rstrip().endswith("~"):
        return True
    tokens = prefix.split()[-2:]
    return any(t.strip("(,.;:\"'*").lower() in HEDGE_WORDS or t.endswith("~") for t in tokens)


def _shown_unit(unit: str) -> str:
    u = unit.strip()
    if not u:
        return ""
    if u == "%":
        return "%"
    low = u.lower()
    if "/" in u or "°" in u or low in _TIME_UNITS or (low not in _FILLER and len(u) <= 5):
        return " " + u
    return ""


def extract_numbers(
    text: str, *, id_patterns: Iterable[str] = (), evidence_ids: Iterable[str] = ()
) -> list[Extracted]:
    """Dates, section numbers and quantities in `text` (already normalised), in text order.

    Skipped: tokens glued to letters/hyphens/dots (CAP-301, v2, 1.2.3 tails), tokens matching an
    entity id pattern or an evidence record id, clock times, list ordinals and ordinal words (2nd).
    """
    buf = list(text)
    out: list[Extracted] = []

    for m in _DATE.finditer(text):
        day = _to_date(m.group(1), m.group(2), m.group(3))
        out.append(Extracted(m.group(0), Decimal(0), 0, m.start(), m.end(), "", False, "date", day))
        _mask(buf, m.start(), m.end())
    for m in _TIME.finditer("".join(buf)):
        _mask(buf, m.start(), m.end())
    for m in _SECTION.finditer("".join(buf)):
        num = m.group(1)
        out.append(
            Extracted(m.group(0).strip(), Decimal(0), 0, m.start(), m.end(), num, False, "section")
        )
        _mask(buf, m.start(1), m.end(1))
    masked = "".join(buf)
    for rx in _id_regexes(id_patterns):
        for m in rx.finditer(masked):
            _mask(buf, m.start(), m.end())
    for eid in evidence_ids:
        if re.search(r"[A-Za-z]", eid):
            for m in re.finditer(rf"(?<![\w\-]){re.escape(eid)}(?![\w\-])", "".join(buf)):
                _mask(buf, m.start(), m.end())
    for m in _ORDINAL.finditer("".join(buf)):
        _mask(buf, m.start(1), m.end(1))

    masked = "".join(buf)
    for m in _NUM.finditer(masked):
        start = m.start()
        if start > 0 and masked[start - 1] in _MINUS:
            if start > 1 and (masked[start - 2].isalnum() or masked[start - 2] == "_"):
                continue  # glued to a word: CAP-301, 10-20
        unit = (m.group(3) or "").strip()
        if unit.lower() in _ORDINAL_SUFFIX and not m.group(3).startswith(" "):
            continue
        whole = m.group(1).replace(",", "")
        frac = m.group(2) or ""
        value = Decimal(f"{whole}.{frac}" if frac else whole)
        out.append(
            Extracted(
                raw=f"{m.group(1)}{'.' + frac if frac else ''}{_shown_unit(m.group(3) or '')}",
                value=value,
                decimals=len(frac),
                start=start,
                end=m.end(),
                unit=unit.lower(),
                hedged=_is_hedged(masked, start),
            )
        )
    out.sort(key=lambda e: e.start)
    return out


# ---------- 4. evidence pool ----------


def _dec(x: float | int) -> Decimal | None:
    try:
        d = Decimal(repr(x)) if isinstance(x, float) else Decimal(x)
    except (InvalidOperation, ValueError):
        return None
    return abs(d) if d.is_finite() and abs(d) <= MAX_ABS else None


def _is_time_name(name: str | None) -> bool:
    if not name:
        return False
    n = name.strip().lower()
    return n in _TIME_UNITS or n.endswith(_TIME_NAME_SUFFIXES)


def _add(pool: EvidencePool, x: float | int, ref: str | None, *, time: bool = False) -> None:
    d = _dec(x)
    if d is None:
        return
    pool.numbers.append(PoolEntry(d, ref))
    if isinstance(x, float) and 0 < d <= 1:
        pool.numbers.append(PoolEntry(d * 100, ref))  # fraction shown as a percentage
    if time:
        pool.numbers.append(PoolEntry(d / 60, ref))
        pool.numbers.append(PoolEntry(d * 60, ref))


def _scan_text(pool: EvidencePool, text: str, ref: str | None) -> None:
    """Every date and number inside free text (a chunk or the question)."""
    for m in _DATE.finditer(text):
        day = _to_date(m.group(1), m.group(2), m.group(3))
        if day:
            pool.dates.add(day)
    buf = list(text)
    for rx in (_DATE, _TIME):
        for m in rx.finditer(text):
            _mask(buf, m.start(), m.end())
    for m in _NUM.finditer("".join(buf)):
        whole = m.group(1).replace(",", "")
        frac = m.group(2) or ""
        unit = (m.group(3) or "").strip().lower()
        _add(
            pool,
            float(f"{whole}.{frac}") if frac else int(whole),
            ref,
            time=unit in _TIME_UNITS,
        )


def build_pool(evidence: Evidence, question: str = "") -> EvidencePool:
    pool = EvidencePool()
    for ds_id, ds in evidence.datasets.items():
        _add(pool, ds.row_count, ds_id)
        time_cols = {c for c in ds.columns if _is_time_name(c)}
        for row in ds.rows:
            rid = row.get(ds.id_column) if ds.id_column else None
            ref = f"R:{rid}" if rid is not None else ds_id
            for col, v in row.items():
                if isinstance(v, bool) or v is None:
                    continue
                if isinstance(v, (int, float)):
                    _add(pool, v, ref, time=col in time_cols)
                elif isinstance(v, str):
                    for m in _DATE.finditer(v):
                        day = _to_date(m.group(1), m.group(2), m.group(3))
                        if day:
                            pool.dates.add(day)
    for row_ref in evidence.rows.values():  # rows registered without a dataset (defensive)
        for v in row_ref.fields.values():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                _add(pool, v, row_ref.ref)
    for s in evidence.stats.values():
        time = _is_time_name(s.unit) or _is_time_name(s.column)
        if s.value is not None:
            _add(pool, s.value, s.ref, time=time)
        _add(pool, s.n, s.ref)
        for g in s.groups or []:
            _add(pool, g.value, s.ref, time=time)
            _add(pool, g.n, s.ref)
    for c in evidence.chunks.values():
        _scan_text(pool, c.content, c.ref)
    _scan_text(pool, question, None)
    return pool


# ---------- 5. match ----------


def is_match(d: Decimal, k: int, p: Decimal, *, hedged: bool = False) -> bool:
    """d: draft value shown with k decimals; p: pool value (both absolute)."""
    q = Decimal(1).scaleb(-k)
    try:
        if p.quantize(q, rounding=ROUND_HALF_UP) == d:
            return True
    except InvalidOperation:
        pass
    diff = abs(d - p)
    if diff <= max(Decimal("0.5") * q, REL_TOL * p):
        return True
    return hedged and diff <= HEDGE_TOL * p


def closest(d: Decimal, pool: EvidencePool) -> PoolEntry | None:
    return min(pool.numbers, key=lambda e: abs(e.value - d), default=None)


def _context(text: str, start: int, end: int) -> str:
    lo, hi = max(0, start - CONTEXT_CHARS), min(len(text), end + CONTEXT_CHARS)
    return " ".join(text[lo:hi].split())


def _section_ok(num: str, evidence: Evidence, cited: list[str]) -> bool:
    chunks = [evidence.chunks[r] for r in cited if r in evidence.chunks] or list(
        evidence.chunks.values()
    )
    head = re.compile(rf"(?<![\d.]){re.escape(num)}(?!\d)")
    body = re.compile(rf"(?i)(?:section|chapter|step|§)s?\s*{re.escape(num)}(?![\d])")
    return any(
        any(head.search(h) for h in c.heading_path) or body.search(c.content) for c in chunks
    )


def check_numbers(
    text: str,
    evidence: Evidence,
    *,
    question: str = "",
    id_patterns: Iterable[str] = (),
) -> NumberCheck:
    """Check every quantity, date and section number in the draft against the evidence."""
    norm = normalise(text)
    items = extract_numbers(
        norm.text, id_patterns=id_patterns, evidence_ids=list(evidence.rows) + list(evidence.stats)
    )
    pool = build_pool(evidence, question)
    verified = 0
    bad: list[NumberMismatch] = []
    for it in items:
        if it.kind == "date":
            ok = it.day is not None and it.day in pool.dates
            near = None
        elif it.kind == "section":
            ok = _section_ok(it.unit, evidence, norm.markers.s)
            near = None
        else:
            ok = any(
                is_match(it.value, it.decimals, e.value, hedged=it.hedged) for e in pool.numbers
            )
            near = None if ok else closest(it.value, pool)
        if ok:
            verified += 1
            continue
        bad.append(
            NumberMismatch(
                value=it.raw,
                context=_context(norm.text, it.start, it.end),
                closest_value=float(near.value) if near else None,
                closest_ref=near.ref if near else None,
            )
        )
    return NumberCheck(checked=len(items), verified=verified, mismatches=bad)
