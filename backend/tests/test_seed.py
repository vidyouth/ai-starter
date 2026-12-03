"""Seed plumbing and the manufacturing story data. Pure tests need no DB; the db-marked test
runs `seed --reset` twice against DATABASE_URL_TEST and compares counts and the incidents md5."""

import os
import random
import re
from datetime import UTC, datetime, timedelta

import pytest

from app.cli import main
from app.domain.loader import DEFAULT_DOMAIN_ROOT, DomainError, load_domain
from app.domain.seed import SeedReport, default_anchor, load_seed_module, parse_anchor, run_seed

ANCHOR = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
DOCS = DEFAULT_DOMAIN_ROOT / "manufacturing" / "docs"


@pytest.fixture(scope="module")
def pack():
    loaded = load_domain("manufacturing")
    return loaded, load_seed_module(loaded)


@pytest.fixture(scope="module")
def incidents(pack):
    return pack[1].build_incidents(random.Random(pack[0].pack.seed.random_seed), ANCHOR)


def _minutes(r) -> float:
    return (r.resolved_at - r.started_at).total_seconds() / 60


def test_parse_and_default_anchor():
    assert parse_anchor("2026-12-08T09:00:00Z") == ANCHOR
    assert parse_anchor("2026-12-08T09:00:00") == ANCHOR  # naive means UTC
    with pytest.raises(DomainError):
        parse_anchor("tomorrow")
    a = default_anchor(datetime(2026, 12, 3, 14, 37, 12, tzinfo=UTC))
    assert a == datetime(2026, 12, 3, 14, 0, tzinfo=UTC)


def test_build_is_deterministic_per_seed_and_anchor(pack):
    loaded, mod = pack
    seed = loaded.pack.seed.random_seed
    a = mod.build_incidents(random.Random(seed), ANCHOR)
    assert a == mod.build_incidents(random.Random(seed), ANCHOR)
    other = mod.build_incidents(random.Random(seed), datetime(2026, 12, 9, 9, tzinfo=UTC))
    assert [r.machine_id for r in other] == [r.machine_id for r in a]  # same story, shifted


def test_incident_counts_and_open(incidents):
    assert len(incidents) == 110
    by_line = {n: sum(1 for r in incidents if r.machine_id[4] == str(n)) for n in (1, 2, 3)}
    assert by_line == {1: 27, 2: 28, 3: 55}
    open_ = [r for r in incidents if r.status == "open"]
    assert 2 <= len(open_) <= 3
    assert all(r.resolved_at is None and r.resolution is None for r in open_)
    assert [r.started_at for r in incidents] == sorted(r.started_at for r in incidents)
    assert all(r.resolved_at <= ANCHOR for r in incidents if r.resolved_at)


def test_no_overlap_per_machine(incidents):
    by_machine: dict[str, list] = {}
    for r in incidents:
        by_machine.setdefault(r.machine_id, []).append(r)
    for rows in by_machine.values():
        for prev, nxt in zip(rows, rows[1:], strict=False):
            assert prev.resolved_at is not None and prev.resolved_at < nxt.started_at


def test_cap301_story(incidents):
    l3 = [r for r in incidents if r.machine_id[4] == "3" and r.status == "resolved"]
    total = sum(_minutes(r) for r in l3)
    cap = sum(_minutes(r) for r in l3 if r.machine_id == "CAP-301")
    assert 38.0 <= 100 * cap / total <= 42.0
    trq = [r for r in incidents if (r.machine_id, r.failure_code) == ("CAP-301", "TRQ-02")]
    recent = [r for r in trq if r.started_at >= ANCHOR - timedelta(days=10)]
    assert len(trq) == 17 and len(recent) == 13  # frequency rises over the last 10 days
    for r in trq:
        assert "CT-200 Manual §4.2" in r.resolution or "CT-200 Manual §6.1" in r.resolution
        assert "CT-200 Manual §6.1" in r.resolution and "Guide §3.4" in r.resolution
        assert "air" in r.root_cause.lower() and "clutch" in r.root_cause.lower()
    secondary = {r.machine_id for r in l3 if r.machine_id != "CAP-301"}
    assert {"CNV-301", "FIL-301"} <= secondary


def test_every_resolution_cites_an_existing_manual_section(incidents, pack):
    docs = {
        "CT-200 Manual": "ct-200-capper-manual.md",
        "FX-300 Manual": "fx-300-rotary-filler-manual.md",
        "CV-100 Manual": "cv-100-conveyor-vfd-manual.md",
        "Line Troubleshooting Guide": "line-troubleshooting-loto-guide.md",
    }
    cite = re.compile(
        r"(CT-200 Manual|FX-300 Manual|CV-100 Manual|Line Troubleshooting Guide) §(\d+(?:\.\d+)?)"
    )
    for r in (r for r in incidents if r.status == "resolved"):
        cites = cite.findall(r.resolution)
        assert cites, r.resolution
        for doc, sec in cites:
            text = (DOCS / docs[doc]).read_text(encoding="utf-8")
            assert re.search(rf"^#{{2,3}} {re.escape(sec)}\.? ", text, re.M), (doc, sec)


def test_failure_codes_match_the_manual_fault_tables(pack):
    _, mod = pack
    guide = (DOCS / "line-troubleshooting-loto-guide.md").read_text(encoding="utf-8")
    rows = mod.failure_code_rows()
    assert len(rows) == 10
    for code, _mt, _cat, _desc, mttr, _pre, ref in rows:
        m = re.search(rf"\| {code} \|[^|]*\| (\d+)-(\d+) min \|", guide)
        assert m, code
        assert int(m[1]) <= mttr <= int(m[2])
        assert ref.split("#")[0] in {p.stem for p in DOCS.glob("*.md")}


def test_machines(pack):
    rows = pack[1].machine_rows()
    ids = [r[0] for r in rows]
    assert len(ids) == len(set(ids)) == 18
    assert all(re.fullmatch(r"[A-Z]{3}-\d{3}", i) for i in ids)
    assert {"FIL-301", "CAP-301", "CNV-301", "CAM-301"} <= set(ids)


class _FakeConn:
    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, sql, params=None):
        self.sql.append(sql)


async def test_reset_touches_only_domain_tables(pack):
    conn = _FakeConn()
    await pack[1].reset(conn)
    joined = " ".join(conn.sql)
    assert "truncate" in joined and "incident_seq', 1001, false" in joined
    assert "documents" not in joined and "doc_chunks" not in joined
    assert "kpi_snapshots" not in joined


def test_cli_seed_args_and_report_render(capsys):
    r = SeedReport(anchor=ANCHOR, counts={"machines": 18}, headline={"k": "v"})
    out = r.render()
    assert "machines: 18" in out and "k: v" in out
    assert main(["seed", "--domain", "nope", "--anchor", "2026-12-08T09:00:00Z"]) == 1
    assert "FAIL" in capsys.readouterr().err
    assert main(["seed", "--anchor", "garbage"]) == 1


@pytest.mark.db
async def test_seed_reset_twice_is_identical_against_test_db(pack):
    from app.db.pool import create_pool

    loaded, _ = pack
    pool = create_pool(os.environ["DATABASE_URL_TEST"])
    assert pool is not None
    await pool.open(wait=True, timeout=10)
    try:
        first = await run_seed(pool, loaded, reset=True, anchor=ANCHOR)
        second = await run_seed(pool, loaded, reset=True, anchor=ANCHOR)
    finally:
        await pool.close()
    assert first.counts == second.counts
    assert first.counts["incidents"] == 110 and first.counts["machines"] == 18
    assert first.headline["incidents_md5"] == second.headline["incidents_md5"]
    assert first.headline["incident_ids"].startswith("INC-1001")
