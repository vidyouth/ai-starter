# DEMO NUMBERS

Headline numbers of the manufacturing seed, pasted from the `SeedReport` printed by
`cd backend && uv run python -m app.cli seed --reset [--anchor ...]` (T35). Telemetry and KPI
backfill arrive in M3, so `telemetry` is 0 for now. Refresh this file when the seed changes.

## Anchor-independent (identical for every anchor; use these in the pitch)

| Number | Value |
|---|---|
| Machines / failure codes / incidents | 18 / 10 / 110 |
| Incidents per line | line 1: 27, line 2: 28, line 3: 55 |
| Line-3 downtime (30 d) | 2329.0 min |
| CAP-301 downtime (30 d) | 925.0 min |
| **CAP-301 share of line-3 downtime** | **39.7 %** (all CAP-301 downtime is TRQ-02) |
| CAP-301 TRQ-02 incidents | 17 total: 13 in the last 10 days, 4 before |
| Open incidents at the anchor | 3: INC-1108 (FIL-301 VLV-01), INC-1109 (FIL-101 VLV-01), INC-1110 (CNV-201 JAM-01) |
| Incident ids | INC-1001 .. INC-1110 (oldest first) |
| Secondary contributors (line 3) | CNV-301 JAM-01 (belt jams), FIL-301 VLV-01 (valve clogs) |

Story: worn clutch pads plus supply air below 5.5 bar (CT-200 Manual §4.2 and §6.1, Line
Troubleshooting Guide §3.4). CAP-301 is left free of open incidents so the `line3_drift`
simulator scenario can open a fresh TRQ-02 live.

## Anchor-dependent: incidents md5

The md5 covers id, machine, code, severity, status, started/resolved (UTC), downtime, texts and
source, ordered by id. It is identical on every re-run with the same `--anchor`.

| Anchor | incidents md5 |
|---|---|
| `2026-12-08T09:00:00Z` (pinned, run twice: identical) | `5e8b80f2aa6f8ef6f5392294c65bba51` |
| `2026-12-03T03:00:00Z` (default anchor of the run that left the dev DB seeded) | `27bffd99a6efbb83345c55348bfc5720` |

The default anchor is now truncated to the hour, so the md5 changes every hour unless
`--anchor` is given. For demo day, pin it and keep the matching md5 here.

## Verify

```
cd backend && uv run python -m app.cli seed --reset --anchor 2026-12-08T09:00:00Z
uv run pytest -q tests/test_seed.py   # db-marked test needs DATABASE_URL_TEST
```
