"""compute_stats tool: pure, deterministic statistics over rows from query_records.

Why pure Python: the critic matches every number in the answer against these outputs, so they
must be reproducible and rounded the same way every time (Decimal, ROUND_HALF_UP, 2 places).

Conventions (API.md section 9 leaves these open; documented here):
- Rows with a null/missing value in the used column are skipped (n counts rows actually used).
- Windows are anchored at the latest timestamp in the data: last = (anchor-N, anchor],
  previous = (anchor-2N, anchor-N]. Half-open, so no row is counted in both.
- group_by results are sorted by value desc, ties by key asc, then cut to top_n.
"""

import math
import statistics
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.ai.tools.schemas import ComputeStatsArgs, ComputeStatsResult, StatGroup

DECIMALS = Decimal("0.01")
DEFAULT_WINDOW_DAYS = 7
_GROUPABLE = {"count", "sum", "mean", "median", "share"}
_NEEDS_COLUMN = {"sum", "mean", "median", "min", "max", "p90", "trend", "delta_pct"}
_NEEDS_TIME = {"rate_per_day", "trend", "delta_pct"}
_UNITS = {"share": "%", "delta_pct": "%", "rate_per_day": "per day", "trend": "per day"}

Row = Mapping[str, Any]


class StatsError(ValueError):
    """Invalid args for the dataset (bad column, wrong type, unsupported combination)."""


def round2(x: float | Decimal | int) -> float:
    """Decimal-safe rounding: go through str() so 2.675 rounds to 2.68, not 2.67."""
    d = x if isinstance(x, Decimal) else Decimal(str(x))
    return float(d.quantize(DECIMALS, rounding=ROUND_HALF_UP))


def _num(v: Any, column: str) -> float | None:
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int | float | Decimal):
        raise StatsError(f"column '{column}' is not numeric (got {type(v).__name__})")
    f = float(v)
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _ts(v: Any, column: str) -> datetime | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        d = v
    elif isinstance(v, date):
        d = datetime(v.year, v.month, v.day)
    elif isinstance(v, str):
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError as e:
            raise StatsError(f"column '{column}' is not a timestamp: {v!r}") from e
    else:
        raise StatsError(f"column '{column}' is not a timestamp (got {type(v).__name__})")
    return d.replace(tzinfo=UTC) if d.tzinfo is None else d.astimezone(UTC)


def _check_columns(rows: list[Row], *names: str | None) -> None:
    if not rows:
        return
    present = set().union(*(r.keys() for r in rows))
    for n in names:
        if n is not None and n not in present:
            raise StatsError(f"unknown column '{n}'")


def percentile(values: list[float], p: float) -> float:
    """Linear interpolation between closest ranks (numpy default); p in 0..100."""
    s = sorted(values)
    pos = (len(s) - 1) * p / 100
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _aggregate(op: str, values: list[float]) -> float | None:
    if op == "count":
        return float(len(values))
    if not values:
        return None
    if op == "sum":
        return float(sum(Decimal(str(v)) for v in values))
    if op == "mean":
        return statistics.fmean(values)
    if op == "median":
        return statistics.median(values)
    if op == "min":
        return min(values)
    if op == "max":
        return max(values)
    if op == "p90":
        return percentile(values, 90)
    raise StatsError(f"unsupported op '{op}'")


def _slope_per_day(points: list[tuple[datetime, float]]) -> float | None:
    """Ordinary least squares slope of value against time, in value units per day."""
    if len(points) < 2:
        return None
    t0 = min(t for t, _ in points)
    xs = [(t - t0).total_seconds() / 86400 for t, _ in points]
    ys = [v for _, v in points]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sxx


def _grouped(args: ComputeStatsArgs, rows: list[Row]) -> tuple[list[StatGroup], int]:
    gb = args.group_by or ""
    buckets: dict[str, list[Row]] = {}
    for r in rows:
        key = r.get(gb)
        buckets.setdefault("null" if key is None else str(key), []).append(r)

    def vals(rs: Iterable[Row]) -> list[float]:
        assert args.column
        return [x for r in rs if (x := _num(r.get(args.column), args.column)) is not None]

    if args.op == "count":
        raw = {k: (float(len(rs)), len(rs)) for k, rs in buckets.items()}
    elif args.op == "share":
        if args.column:
            per = {k: vals(rs) for k, rs in buckets.items()}
            sums = {k: Decimal(str(sum(Decimal(str(v)) for v in vs))) for k, vs in per.items()}
            total = sum(sums.values(), Decimal(0))
            raw = {
                k: (float(s / total * 100) if total else 0.0, len(per[k])) for k, s in sums.items()
            }
        else:
            total_n = len(rows)
            raw = {k: (len(rs) / total_n * 100, len(rs)) for k, rs in buckets.items()}
    else:
        raw = {}
        for k, rs in buckets.items():
            vs = vals(rs)
            agg = _aggregate(args.op, vs)
            if agg is not None:
                raw[k] = (agg, len(vs))
    groups = [StatGroup(key=k, value=round2(v), n=n) for k, (v, n) in raw.items()]
    groups.sort(key=lambda g: (-g.value, g.key))
    n_total = sum(g.n for g in groups)
    return (groups[: args.top_n] if args.top_n else groups), n_total


def _describe(args: ComputeStatsArgs) -> str:
    what = f"{args.op} of {args.column}" if args.column else args.op
    if args.op == "share" and args.column:
        what = f"share of {args.column}"
    parts = [what]
    if args.group_by:
        parts.append(f"by {args.group_by}")
    if args.top_n:
        parts.append(f"(top {args.top_n})")
    if args.op in ("delta_pct", "rate_per_day") and args.window_days:
        parts.append(f"over {args.window_days}d")
    if args.op == "delta_pct" and not args.window_days:
        parts.append(f"over {DEFAULT_WINDOW_DAYS}d")
    return " ".join(parts)


def validate_args(args: ComputeStatsArgs) -> None:
    if args.op in _NEEDS_COLUMN and not args.column:
        raise StatsError(f"op '{args.op}' requires 'column'")
    if args.op in _NEEDS_TIME and not args.time_column:
        raise StatsError(f"op '{args.op}' requires 'time_column'")
    if args.group_by and args.op not in _GROUPABLE:
        raise StatsError(f"group_by is not allowed with op '{args.op}'")
    if args.op == "share" and not args.group_by:
        raise StatsError("op 'share' requires 'group_by'")
    if args.window_days and args.op not in ("delta_pct", "rate_per_day"):
        raise StatsError(f"window_days is not allowed with op '{args.op}'")


def compute_stats(
    args: ComputeStatsArgs, rows: list[Row], *, ref: str = "K1"
) -> ComputeStatsResult:
    """Pure part of the tool. `ref` is the next free K<n> (numbered globally across a run)."""
    validate_args(args)
    _check_columns(rows, args.column, args.group_by, args.time_column)

    value: float | None = None
    groups: list[StatGroup] | None = None
    n = 0

    if args.group_by:
        groups, n = _grouped(args, rows)
    elif args.op == "count":
        if args.column:
            n = sum(1 for r in rows if r.get(args.column) is not None)
        else:
            n = len(rows)
        value = float(n)
    elif args.op in ("rate_per_day", "trend", "delta_pct"):
        value, n = _time_op(args, rows)
    else:
        assert args.column
        vs = [x for r in rows if (x := _num(r.get(args.column), args.column)) is not None]
        n = len(vs)
        agg = _aggregate(args.op, vs)
        value = None if agg is None else agg

    return ComputeStatsResult(
        ref=ref,
        op=args.op,
        dataset=args.dataset,
        column=args.column,
        group_by=args.group_by,
        value=None if value is None else round2(value),
        groups=groups,
        n=n,
        unit=_UNITS.get(args.op),
        description=_describe(args),
    )


def _time_op(args: ComputeStatsArgs, rows: list[Row]) -> tuple[float | None, int]:
    tc = args.time_column or ""
    col = args.column
    pts: list[tuple[datetime, Row]] = []
    for r in rows:
        t = _ts(r.get(tc), tc)
        if t is not None:
            pts.append((t, r))
    if not pts:
        return None, 0
    anchor = max(t for t, _ in pts)

    if args.op == "rate_per_day":
        if args.window_days:
            start = anchor - timedelta(days=args.window_days)
            n = sum(1 for t, _ in pts if start < t <= anchor)
            return n / args.window_days, n
        span = max(1.0, (anchor - min(t for t, _ in pts)).total_seconds() / 86400)
        return len(pts) / span, len(pts)

    assert col
    valued = [(t, v) for t, r in pts if (v := _num(r.get(col), col)) is not None]
    if args.op == "trend":
        return _slope_per_day(valued), len(valued)

    # delta_pct: sum of column in the last window vs the one before it
    w = timedelta(days=args.window_days or DEFAULT_WINDOW_DAYS)
    last = [v for t, v in valued if anchor - w < t <= anchor]
    prev = [v for t, v in valued if anchor - 2 * w < t <= anchor - w]
    n = len(last) + len(prev)
    s_prev = sum(Decimal(str(v)) for v in prev)
    if not prev or s_prev == 0:
        return None, n  # undefined, never a made-up number
    s_last = sum(Decimal(str(v)) for v in last)
    return float((s_last - s_prev) / abs(s_prev) * 100), n
