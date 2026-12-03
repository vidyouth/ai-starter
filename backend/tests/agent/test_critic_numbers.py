"""T40: table-driven cases for the deterministic critic (numbers + refs). No LLM, no I/O."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from app.agent.critic.numbers import (
    build_pool,
    check_numbers,
    extract_numbers,
    is_match,
    normalise,
)
from app.agent.critic.refs import extract_markers, invalid_refs, missing_citations, strip_markers
from app.agent.state import Evidence
from app.ai.tools.schemas import ComputeStatsResult, QueryRecordsResult, RetrievedChunk, StatGroup

ID_PATTERNS = [r"^[A-Z]{3}-\d{3}$", r"^INC-\d{4}$"]


def chunk(ref: str, content: str, heading: list[str] | None = None) -> RetrievedChunk:
    return RetrievedChunk(
        ref=ref,
        chunk_id=uuid4(),
        doc_id=uuid4(),
        doc_title="Manual",
        doc_slug="manual",
        page=1,
        heading_path=heading or [],
        content=content,
        similarity=0.8,
    )


def stat(
    ref: str,
    value: float | None,
    *,
    unit: str | None = None,
    column: str | None = None,
    groups: list[StatGroup] | None = None,
    n: int = 5,
) -> ComputeStatsResult:
    return ComputeStatsResult(
        ref=ref,
        op="mean",
        dataset="q1",
        column=column,
        group_by=None,
        value=value,
        groups=groups,
        n=n,
        unit=unit,
        description="stat",
    )


def make_evidence() -> Evidence:
    ev = Evidence()
    ev.add_search(
        __import__("app.ai.tools.schemas", fromlist=["SearchDocsResult"]).SearchDocsResult(
            chunks=[
                chunk(
                    "S1",
                    "Set the spindle to 7.1 mm/s. Inspect every 30 min.",
                    ["7 Setup", "7.1 Speed"],
                ),
                chunk("S2", "Step 4: replace the filter. Review on 2025-03-02.", ["Maintenance"]),
            ],
            max_similarity=0.8,
            dropped_below_threshold=0,
        )
    )
    ev.add_dataset(
        QueryRecordsResult(
            dataset="q1",
            query_name="events",
            columns=["id", "downtime_min", "rate", "defects", "opened"],
            rows=[
                {
                    "id": "INC-1042",
                    "downtime_min": 124,
                    "rate": 0.75,
                    "defects": 3,
                    "opened": "2025-03-01T10:00:00+00:00",
                },
                {
                    "id": "INC-1043",
                    "downtime_min": 90,
                    "rate": 0.5,
                    "defects": 12,
                    "opened": "2025-03-04",
                },
            ],
            row_count=2,
            truncated=False,
            id_column="id",
        )
    )
    ev.add_stat(stat("K1", 58.33, unit="%"))
    ev.add_stat(
        stat(
            "K2",
            12.345,
            unit="min",
            column="downtime_min",
            groups=[StatGroup(key="A", value=3.5, n=2)],
        )
    )
    return ev


EV = make_evidence()


def verdict(text: str, question: str = ""):
    return check_numbers(text, EV, question=question, id_patterns=ID_PATTERNS)


# ---------- check_numbers: table ----------

OK_CASES = [
    ("exact integer from a row", "Downtime was 124 minutes [R:INC-1042].", 1),
    ("exact decimal from stat", "The share is 58.33% [K1].", 1),
    ("rounded to 1 dp", "The share is 58.3% [K1].", 1),
    ("rounded to 0 dp", "About 58% of events [K1].", 1),
    ("two-dp half-up tolerance", "Mean downtime 12.35 min [K2].", 1),
    ("fraction times 100", "Rate was 75% [R:INC-1042].", 1),
    ("fraction 0.5 as 50 percent", "Rate was 50% [R:INC-1043].", 1),
    ("minutes to hours", "That is 2.07 hours of downtime [R:INC-1042].", 1),
    ("hours to minutes", "The 90 min stop [R:INC-1043] and 1.5 h.", 2),
    ("number from chunk text", "Use 7.1 mm/s [S1].", 1),
    ("chunk minutes", "Inspect every 30 min [S1] (0.5 h).", 2),
    ("number from question", "Over the last 7 days, defects were 3 [R:INC-1042].", 2),
    ("group value and n", "Group A scored 3.5 over 2 events [K2].", 2),
    ("row count", "There are 2 events [R:INC-1042].", 1),
    ("hedge widens to 5 percent", "Roughly 130 minutes [R:INC-1042].", 1),
    ("hedge tilde", "~ 125 minutes [R:INC-1042].", 1),
    ("1 percent relative", "Downtime was 125 minutes [R:INC-1042].", 1),
    ("identifier CAP-301 skipped", "Machine CAP-301 stopped [S1].", 0),
    ("identifier INC-1042 skipped", "See INC-1042 for details.", 0),
    ("version token v2 skipped", "Firmware v2 is installed.", 0),
    ("list ordinals skipped", "1. Check the filter\n2) Restart\n3. Verify", 0),
    ("ordinal words skipped", "The 2nd and 3rd shifts.", 0),
    ("section number in heading_path", "See section 7.1 [S1].", 1),
    ("section parent number", "See section 7 [S1].", 1),
    ("step number in chunk content", "Follow step 4 [S2].", 1),
    ("iso date matches datetime cell", "Opened on 2025-03-01 [R:INC-1042].", 1),
    ("iso date in chunk", "Review on 2025-03-02 [S2].", 1),
    ("clock time ignored", "It stopped at 14:30 [R:INC-1042].", 0),
    ("fenced code ignored", "Result:\n```\ntotal = 999999\n```\nDone [S1].", 0),
    ("markers digits ignored", "Per [S1] and [S2], [K1, K2] agree.", 0),
    ("identifier from evidence masked", "Rows INC-1042 and INC-1043 [S1].", 0),
]


@pytest.mark.parametrize("name,text,expected_checked", OK_CASES, ids=[c[0] for c in OK_CASES])
def test_verified(name: str, text: str, expected_checked: int) -> None:
    r = verdict(text, question="Compare the last 7 days")
    assert r.mismatches == [], r.mismatches
    assert (r.checked, r.verified) == (expected_checked, expected_checked)


BAD_CASES = [
    ("62.6% mismatch, closest K1", "Share was 62.6% [K1].", "62.6%", 58.33, "K1"),
    ("unsupported minutes", "Downtime was 130 min [R:INC-1042].", "130 min", 124.0, "R:INC-1042"),
    (
        "hedge does not cover 10 percent",
        "About 140 minutes [R:INC-1042].",
        "140 minutes",
        124.0,
        "R:INC-1042",
    ),
    ("fraction not scaled twice", "Rate was 7.5% [R:INC-1042].", "7.5%", 7.1, None),
    ("unknown section", "See section 9.9 [S1].", "section 9.9", None, None),
    ("date not in evidence", "Opened on 2025-04-09 [R:INC-1042].", "2025-04-09", None, None),
    ("invalid calendar date", "Opened on 2025-13-45.", "2025-13-45", None, None),
]


@pytest.mark.parametrize("name,text,value,cv,cref", BAD_CASES, ids=[c[0] for c in BAD_CASES])
def test_mismatch(name: str, text: str, value: str, cv: float | None, cref: str | None) -> None:
    r = verdict(text)
    assert [m.value for m in r.mismatches] == [value]
    m = r.mismatches[0]
    assert r.verified == r.checked - 1
    if cv is not None:
        assert m.closest_value == pytest.approx(cv)
        if cref is not None:
            assert m.closest_ref == cref
    assert value.split()[0] in m.context or "section" in value or "-" in value


def test_mismatch_k1_closest_ref_and_context() -> None:
    m = verdict("Share was 62.6% [K1].").mismatches[0]
    assert (m.closest_ref, m.closest_value) == ("K1", pytest.approx(58.33))
    assert "Share was 62.6%" in m.context


def test_negative_sign_matches_absolute() -> None:
    assert verdict("Fell by -58.3% [K1].").mismatches == []
    assert extract_numbers("range 10-20 units")[0].raw.startswith("10")
    assert len(extract_numbers("range 10-20 units")) == 1  # 20 glued to a hyphen


# ---------- extract / normalise / is_match ----------


def test_extract_skips_and_keeps() -> None:
    items = extract_numbers("CAP-301 ran 12 times at v2, 1.5 h, 62.6%", id_patterns=ID_PATTERNS)
    assert [i.raw for i in items] == ["12 times", "1.5 h", "62.6%"]


def test_extract_id_pattern_without_hyphen_glue() -> None:
    assert extract_numbers("ABC 301 and X", id_patterns=[r"^ABC 301$"]) == []


def test_normalise_strips_code_and_markers() -> None:
    n = normalise("a [S1] b ```x 5``` [R:INC-1042] [note 3] [K2]")
    assert "5" not in n.text and "S1" not in n.text and "[note 3]" in n.text
    assert (n.markers.s, n.markers.r, n.markers.k) == (["S1"], ["INC-1042"], ["K2"])


@pytest.mark.parametrize(
    "d,k,p,hedged,expected",
    [
        ("12.35", 2, "12.345", False, True),
        ("12.3", 1, "12.345", False, True),
        ("0.626", 3, "0.6", False, False),
        ("130", 0, "124", True, True),
        ("130", 0, "124", False, False),
        ("100", 0, "99.6", False, True),
    ],
)
def test_is_match(d: str, k: int, p: str, hedged: bool, expected: bool) -> None:
    assert is_match(Decimal(d), k, Decimal(p), hedged=hedged) is expected


def test_pool_derived_forms_and_dates() -> None:
    pool = build_pool(EV, "last 7 days")
    values = {e.value for e in pool.numbers}
    assert Decimal("75.00") in values and Decimal("90") / 60 in values
    assert date(2025, 3, 1) in pool.dates and date(2025, 3, 2) in pool.dates


def test_no_pool_gives_no_closest() -> None:
    r = check_numbers("Total 5 units.", Evidence())
    assert r.mismatches[0].closest_value is None and r.mismatches[0].closest_ref is None


# ---------- refs ----------


def test_refs_validation() -> None:
    m = extract_markers("x [S1][S9] [R:INC-1042] [R:NOPE-1] [K1, K7] [S2; S1]")
    assert m.s == ["S1", "S9", "S2"] and m.r == ["INC-1042", "NOPE-1"] and m.k == ["K1", "K7"]
    assert invalid_refs(m, EV) == ["S9", "R:NOPE-1", "K7"]


def test_refs_strip_and_plain_brackets() -> None:
    assert strip_markers("a [S1] b [see 3] c[K1]") == "a b [see 3] c"
    assert not extract_markers("no markers [here]").any


def test_missing_citations() -> None:
    assert missing_citations(extract_markers("5 faults"), 1) is True
    assert missing_citations(extract_markers("5 faults [S1]"), 1) is False
    assert missing_citations(extract_markers("none"), 0) is False
