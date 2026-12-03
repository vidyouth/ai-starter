"""Manufacturing seed: 18 machines, 10 failure codes, 110 incidents with the line-3 story.

Story: CAP-301 TRQ-02 (capper torque drift) is about 40 % of line-3 downtime and its frequency
rises over the last 10 days. Deterministic for a fixed (rng seed, anchor): the incident ids come
from incident_seq (reset restarts it at 1001) and every timestamp is derived from the anchor.
Telemetry and the KPI backfill arrive in M3.
"""

import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app.domain.seed import SeedReport

from .content import (
    CODE_WEIGHTS,
    DESCRIPTIONS,
    FAILURE_CODES,
    MACHINE_TYPES,
    MACHINE_WEIGHTS,
    RESOLUTIONS,
    ROOT_CAUSES,
)

LINES = (1, 2, 3)
STORY_MACHINE, STORY_CODE = "CAP-301", "TRQ-02"
TARGET_SHARE_PCT = 40.0
SHARE_TOLERANCE = 0.3
WINDOW_DAYS = 30
STORY_TRQ_TOTAL, STORY_TRQ_EARLY = 17, 4  # 4 in days 30..10 ago, 13 in the last 10 days
LINE_TOTALS = {1: 27, 2: 28, 3: 55}  # 110 incidents
# Open at the anchor: (machine, code, severity, minutes before the anchor)
OPEN_INCIDENTS = [
    ("FIL-101", "VLV-01", 2, 95),
    ("CNV-201", "JAM-01", 2, 35),
    ("FIL-301", "VLV-01", 3, 140),
]
MIN_GAP = timedelta(minutes=45)  # between two incidents on the same machine

MACHINE_TABLES = ("telemetry", "incidents", "machines", "failure_codes")


@dataclass(frozen=True)
class IncidentRow:
    machine_id: str
    failure_code: str
    severity: int
    status: str
    started_at: datetime
    resolved_at: datetime | None
    description: str
    root_cause: str | None
    resolution: str | None


@dataclass
class _Spec:
    machine: str
    mtype: str
    code: str
    duration: int | None  # minutes; None = open
    lo: datetime
    hi: datetime
    open_minutes_ago: int | None = None
    open_severity: int = 2


def machine_rows() -> list[tuple[Any, ...]]:
    rows = []
    for line in LINES:
        for i, (mtype, (prefix, name, vendor, model, crit)) in enumerate(
            MACHINE_TYPES.items()
        ):
            year = 2018 + (line * 2 + i) % 6
            rows.append(
                (
                    f"{prefix}-{line}01",
                    f"{name} {line}",
                    mtype,
                    line,
                    vendor,
                    model,
                    f"{year}-{(i * 2 + line) % 12 + 1:02d}-15",
                    crit,
                )
            )
    return rows


def failure_code_rows() -> list[tuple[Any, ...]]:
    return [
        (code, mt, cat, desc, (lo + hi) // 2, pre, ref)
        for code, (mt, cat, desc, lo, hi, pre, ref) in FAILURE_CODES.items()
    ]


def _weighted(rng: random.Random, weights: dict[str, int]) -> str:
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys])[0]


def _duration(code: str, rng: random.Random) -> int:
    lo, hi = FAILURE_CODES[code][3:5]
    return round(rng.triangular(lo, hi, lo + (hi - lo) * 0.35))


def _severity(minutes: int) -> int:
    return 1 if minutes < 20 else 2 if minutes < 45 else 3 if minutes < 90 else 4


def _machines_by_line() -> dict[int, list[tuple[str, str]]]:
    out: dict[int, list[tuple[str, str]]] = {n: [] for n in LINES}
    for line in LINES:
        for mtype, (prefix, *_rest) in MACHINE_TYPES.items():
            out[line].append((f"{prefix}-{line}01", mtype))
    return out


def _random_mix(
    rng, line: int, n: int, lo, hi, exclude_codes=(), exclude_machines=()
) -> list[_Spec]:
    machines = _machines_by_line()[line]
    mw = {m: MACHINE_WEIGHTS[t] for m, t in machines if m not in exclude_machines}
    mtype_of = dict(machines)
    specs = []
    while len(specs) < n:
        machine = _weighted(rng, mw)
        mtype = mtype_of[machine]
        cw = {c: w for c, w in CODE_WEIGHTS[mtype].items() if c not in exclude_codes}
        code = _weighted(rng, cw)
        specs.append(_Spec(machine, mtype, code, _duration(code, rng), lo, hi))
    return specs


def _share(story: list[_Spec], rest: list[_Spec]) -> float:
    t = sum(s.duration or 0 for s in story)
    o = sum(s.duration or 0 for s in rest)
    return 100 * t / (t + o)


def _tune_share(rng: random.Random, trq: list[_Spec], others: list[_Spec]) -> None:
    """Nudge single durations (inside each code's MTTR range) until CAP-301's share of line-3
    downtime is ~40 %. CAP-301 also has a few non-TRQ incidents; they count as the machine's."""
    story = trq + [s for s in others if s.machine == STORY_MACHINE]
    rest = [s for s in others if s.machine != STORY_MACHINE]
    for _ in range(5000):
        share = _share(story, rest)
        if abs(share - TARGET_SHARE_PCT) <= SHARE_TOLERANCE:
            return
        # too high: lengthen a non-story incident; too low: lengthen a story one or shorten another
        grow, spec = (True, rng.choice(rest)) if share > TARGET_SHARE_PCT else rng.choice(
            [(True, rng.choice(story)), (False, rng.choice(rest))]
        )
        lo, hi = FAILURE_CODES[spec.code][3:5]
        step = rng.randint(1, 6)
        if grow and spec.duration + step <= hi:
            spec.duration += step
        elif not grow and spec.duration - step >= lo:
            spec.duration -= step
    raise RuntimeError("could not tune the story share")


def _place(
    rng, spec: _Spec, busy: dict[str, list[tuple[datetime, datetime]]], anchor
) -> tuple:
    far = anchor + timedelta(days=365)
    if spec.open_minutes_ago is not None:
        start = anchor - timedelta(minutes=spec.open_minutes_ago)
        busy.setdefault(spec.machine, []).append((start, far))
        return start, None
    span = int((spec.hi - spec.lo).total_seconds() // 60) - spec.duration
    for _ in range(1000):
        start = spec.lo + timedelta(minutes=rng.randrange(span))
        end = start + timedelta(minutes=spec.duration)
        if all(
            end + MIN_GAP <= b0 or start >= b1 + MIN_GAP
            for b0, b1 in busy.get(spec.machine, [])
        ):
            busy.setdefault(spec.machine, []).append((start, end))
            return start, end
    raise RuntimeError(f"no free slot for {spec.machine} {spec.code}")


def _texts(
    rng: random.Random, spec: _Spec, open_: bool
) -> tuple[str, str | None, str | None]:
    fields = {
        "machine": spec.machine,
        "n": rng.randint(1, 12),
        "p": round(rng.uniform(5.0, 5.4), 1),
        "t": round(rng.uniform(2.0, 2.5), 1),
        "amp": rng.randint(15, 19),
        "temp": rng.randint(86, 95),
        "vib": round(rng.uniform(7.2, 9.5), 1),
        "vol": rng.randint(470, 496),
        "drift": round(rng.uniform(0.16, 0.3), 2),
    }
    desc = rng.choice(DESCRIPTIONS[spec.code]).format(**fields)
    if open_:
        return desc, None, None
    root = rng.choice(ROOT_CAUSES[spec.code]).format(**fields)
    by_type = RESOLUTIONS[spec.code]
    res = rng.choice(by_type.get(spec.mtype) or by_type["*"]).format(**fields)
    return desc, root, res


def build_incidents(rng: random.Random, anchor: datetime) -> list[IncidentRow]:
    """Pure and deterministic. Sorted by started_at, so INC-1001 is the oldest."""
    anchor = anchor.replace(second=0, microsecond=0)
    lo = anchor - timedelta(days=WINDOW_DAYS) + timedelta(hours=1)
    hi = anchor - timedelta(hours=3)
    mtype_of = {m: t for ms in _machines_by_line().values() for m, t in ms}
    open_specs = {
        line: [
            _Spec(m, mtype_of[m], c, None, lo, hi, minutes, sev)
            for m, c, sev, minutes in OPEN_INCIDENTS
            if int(m[4]) == line
        ]
        for line in LINES
    }
    specs: list[_Spec] = []
    story_trq: list[_Spec] = []
    story_others: list[_Spec] = []
    split = anchor - timedelta(days=10)
    for line in LINES:
        total = LINE_TOTALS[line]
        specs += open_specs[line]
        n_rest = total - len(open_specs[line])
        if line != 3:
            specs += _random_mix(rng, line, n_rest, lo, hi)
            continue
        story_trq = [
            _Spec(
                STORY_MACHINE,
                "capper",
                STORY_CODE,
                _duration(STORY_CODE, rng),
                lo,
                split,
            )
            for _ in range(STORY_TRQ_EARLY)
        ] + [
            _Spec(
                STORY_MACHINE,
                "capper",
                STORY_CODE,
                _duration(STORY_CODE, rng),
                split,
                hi,
            )
            for _ in range(STORY_TRQ_TOTAL - STORY_TRQ_EARLY)
        ]
        fixed = [
            ("CNV-301", "conveyor", "JAM-01", 9),
            ("FIL-301", "filler", "VLV-01", 7),
        ]
        for machine, mtype, code, count in fixed:
            story_others += [
                _Spec(machine, mtype, code, _duration(code, rng), lo, hi)
                for _ in range(count)
            ]
        n_mix = n_rest - len(story_trq) - len(story_others)
        story_others += _random_mix(
            rng,
            3,
            n_mix,
            lo,
            hi,
            exclude_codes=(STORY_CODE, "BRG-01"),
            exclude_machines=(STORY_MACHINE,),
        )
        _tune_share(rng, story_trq, story_others)
        specs += story_trq + story_others

    busy: dict[str, list[tuple[datetime, datetime]]] = {}
    ordered = [s for s in specs if s.open_minutes_ago is not None] + [
        s for s in specs if s.open_minutes_ago is None
    ]
    rows: list[IncidentRow] = []
    for spec in ordered:
        start, end = _place(rng, spec, busy, anchor)
        is_open = end is None
        desc, root, res = _texts(rng, spec, is_open)
        sev = spec.open_severity if is_open else _severity(spec.duration)
        rows.append(
            IncidentRow(
                spec.machine,
                spec.code,
                sev,
                "open" if is_open else "resolved",
                start,
                end,
                desc,
                root,
                res,
            )
        )
    rows.sort(key=lambda r: (r.started_at, r.machine_id, r.failure_code))
    return rows


async def reset(conn) -> None:
    """Delete domain tables only (documents/doc_chunks are untouched) and restart incident ids."""
    await conn.execute(f"truncate {', '.join(MACHINE_TABLES)} restart identity")
    await conn.execute("select setval('public.incident_seq', 1001, false)")


_MD5_SQL = """
select md5(string_agg(concat_ws('|', id, machine_id, failure_code, severity, status,
  to_char(started_at at time zone 'utc', 'YYYY-MM-DD"T"HH24:MI:SS'),
  coalesce(to_char(resolved_at at time zone 'utc', 'YYYY-MM-DD"T"HH24:MI:SS'), '-'),
  coalesce(downtime_min::text, '-'), description, coalesce(root_cause, '-'),
  coalesce(resolution, '-'), source), E'\\n' order by id))
from incidents
"""

# Same SQL as the pack's downtime_share_by_machine query (domain.yaml), pinned to the anchor.
_SHARE_SQL = """
with d as (
  select i.machine_id, coalesce(sum(i.downtime_min), 0)::float8 as downtime_min
  from incidents i join machines m on m.id = i.machine_id
  where m.line = 3 and i.started_at >= %(as_of)s - make_interval(days => 30)
    and i.started_at <= %(as_of)s
  group by i.machine_id
)
select machine_id, downtime_min,
  round((100 * downtime_min / nullif(sum(downtime_min) over (), 0))::numeric, 1)::float8
from d order by downtime_min desc, machine_id
"""


async def _one(conn, sql: str, params=None):
    cur = await conn.execute(sql, params)
    return await cur.fetchone()


async def seed(conn, rng: random.Random, anchor: datetime) -> SeedReport:
    """Insert machines, failure codes and incidents; return the SeedReport from the DB state."""
    anchor = anchor.replace(second=0, microsecond=0)
    if (await _one(conn, "select count(*) from machines"))[0]:
        raise RuntimeError("domain tables are not empty: run with --reset")
    rows = build_incidents(rng, anchor)
    async with conn.cursor() as cur:
        await cur.executemany(
            "insert into failure_codes (code, machine_type, category, description, "
            "typical_mttr_min, precursor_signal, manual_ref) values (%s,%s,%s,%s,%s,%s,%s)",
            failure_code_rows(),
        )
        open_machines = {r.machine_id for r in rows if r.status == "open"}
        await cur.executemany(
            "insert into machines (id, name, type, line, vendor, model, install_date, "
            "criticality, status) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            [
                (
                    *m,
                    "down"
                    if m[0] in open_machines
                    else "degraded"
                    if m[0] == STORY_MACHINE
                    else "running",
                )
                for m in machine_rows()
            ],
        )
        # id is omitted: incident_seq assigns it, in started_at order (executemany is ordered)
        await cur.executemany(
            "insert into incidents (machine_id, failure_code, severity, status, started_at, "
            "resolved_at, description, root_cause, resolution) "
            "values (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            [
                (
                    r.machine_id,
                    r.failure_code,
                    r.severity,
                    r.status,
                    r.started_at,
                    r.resolved_at,
                    r.description,
                    r.root_cause,
                    r.resolution,
                )
                for r in rows
            ],
        )
    return await _report(conn, anchor)


async def _report(conn, anchor: datetime) -> SeedReport:
    counts = {}
    for table in ("machines", "failure_codes", "incidents", "telemetry"):
        counts[table] = (await _one(conn, f"select count(*) from {table}"))[0]
    counts["incidents_open"] = (
        await _one(conn, "select count(*) from incidents where status = 'open'")
    )[0]
    per_line = await (
        await conn.execute(
            "select m.line, count(*), coalesce(sum(i.downtime_min), 0) from incidents i "
            "join machines m on m.id = i.machine_id group by m.line order by m.line"
        )
    ).fetchall()
    cur = await conn.execute(_SHARE_SQL, {"as_of": anchor})
    share_rows = await cur.fetchall()
    line3_total = sum(r[1] for r in share_rows)
    story = next((r for r in share_rows if r[0] == STORY_MACHINE), None)
    trq_recent, trq_early = await _one(
        conn,
        "select count(*) filter (where started_at >= %(a)s - interval '10 days'), "
        "count(*) filter (where started_at < %(a)s - interval '10 days') "
        "from incidents where machine_id = %(m)s and failure_code = %(c)s",
        {"a": anchor, "m": STORY_MACHINE, "c": STORY_CODE},
    )
    open_rows = await (
        await conn.execute(
            "select id, machine_id, failure_code from incidents where status = 'open' "
            "order by substring(id from 5)::int"
        )
    ).fetchall()
    first_last = await _one(
        conn,
        "select min(substring(id from 5)::int), max(substring(id from 5)::int) from incidents",
    )
    md5 = (await _one(conn, _MD5_SQL))[0]
    headline = {
        "incidents_by_line": ", ".join(f"line {r[0]}: {r[1]}" for r in per_line),
        "line3_downtime_min_30d": f"{line3_total:.1f}",
        f"{STORY_MACHINE}_downtime_min_30d": f"{story[1]:.1f}" if story else "0",
        f"{STORY_MACHINE}_share_of_line3_downtime_pct": f"{story[2]}" if story else "0",
        f"{STORY_MACHINE}_{STORY_CODE}_incidents": (
            f"{trq_recent + trq_early} total, {trq_recent} in the last 10 days, "
            f"{trq_early} before"
        ),
        "open_incidents": ", ".join(f"{r[0]} ({r[1]} {r[2]})" for r in open_rows),
        "incident_ids": f"INC-{first_last[0]} .. INC-{first_last[1]}",
        "incidents_md5": md5,
    }
    return SeedReport(anchor=anchor, counts=counts, headline=headline)
