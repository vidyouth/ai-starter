"""Table-driven tests for compute_stats (pure, no DB/LLM)."""

import pytest

from app.ai.tools.compute_stats import StatsError, compute_stats, round2
from app.ai.tools.schemas import ComputeStatsArgs

ROWS = [
    {"g": "a", "v": 10, "t": "2026-01-01T00:00:00Z"},
    {"g": "a", "v": 20, "t": "2026-01-02T00:00:00Z"},
    {"g": "b", "v": 30, "t": "2026-01-03T00:00:00Z"},
    {"g": "c", "v": 40, "t": "2026-01-04T00:00:00Z"},
    {"g": "b", "v": None, "t": "2026-01-05T00:00:00Z"},
]


def run(rows, **kw):
    return compute_stats(ComputeStatsArgs(dataset="q1", **kw), rows)


@pytest.mark.parametrize(
    ("kw", "value", "n"),
    [
        ({"op": "count"}, 5, 5),
        ({"op": "count", "column": "v"}, 4, 4),
        ({"op": "sum", "column": "v"}, 100, 4),
        ({"op": "mean", "column": "v"}, 25, 4),
        ({"op": "median", "column": "v"}, 25, 4),
        ({"op": "min", "column": "v"}, 10, 4),
        ({"op": "max", "column": "v"}, 40, 4),
        ({"op": "p90", "column": "v"}, 37, 4),  # 30 + (40-30)*0.7
        ({"op": "rate_per_day", "time_column": "t"}, 1.25, 5),  # 5 rows / 4 days
        ({"op": "rate_per_day", "time_column": "t", "window_days": 2}, 1, 2),
        ({"op": "trend", "column": "v", "time_column": "t"}, 10, 4),
    ],
)
def test_scalar_ops(kw, value, n):
    r = run(ROWS, **kw)
    assert (r.value, r.n, r.groups) == (value, n, None)


@pytest.mark.parametrize(
    "kw",
    [
        {"op": "count"},
        {"op": "sum", "column": "v"},
        {"op": "mean", "column": "v"},
        {"op": "median", "column": "v"},
        {"op": "min", "column": "v"},
        {"op": "max", "column": "v"},
        {"op": "p90", "column": "v"},
        {"op": "rate_per_day", "time_column": "t"},
        {"op": "trend", "column": "v", "time_column": "t"},
        {"op": "delta_pct", "column": "v", "time_column": "t"},
    ],
)
def test_empty_dataset(kw):
    r = run([], **kw)
    assert r.n == 0
    assert r.value == (0 if kw["op"] == "count" else None)


def test_empty_grouped():
    assert run([], op="share", column="v", group_by="g").groups == []
    assert run([], op="count", group_by="g").groups == []


def test_group_by_sorted_desc_with_tie_break_and_top_n():
    rows = [{"g": k} for k in ["b", "a", "a", "c", "c", "d"]]
    r = run(rows, op="count", group_by="g")
    assert [(g.key, g.value, g.n) for g in r.groups] == [
        ("a", 2, 2),
        ("c", 2, 2),
        ("b", 1, 1),
        ("d", 1, 1),
    ]
    assert r.value is None and r.n == 6
    assert [g.key for g in run(rows, op="count", group_by="g", top_n=3).groups] == ["a", "c", "b"]


def test_group_sum_mean_median():
    assert [(g.key, g.value) for g in run(ROWS, op="sum", column="v", group_by="g").groups] == [
        ("c", 40),
        ("a", 30),
        ("b", 30),
    ]
    assert run(ROWS, op="mean", column="v", group_by="g").groups[0].key == "c"


def test_share_sums_to_100_and_rounds():
    r = run(ROWS, op="share", column="v", group_by="g")
    assert [(g.key, g.value) for g in r.groups] == [("c", 40), ("a", 30), ("b", 30)]
    r2 = run([{"g": "x", "v": 1}, {"g": "y", "v": 2}], op="share", column="v", group_by="g")
    assert [g.value for g in r2.groups] == [66.67, 33.33]
    # share without column = share of row counts
    assert run(ROWS, op="share", group_by="g").groups[0].value == 40
    # zero total does not divide by zero
    assert run([{"g": "x", "v": 0}], op="share", column="v", group_by="g").groups[0].value == 0


def test_ties_median_even_and_duplicates():
    rows = [{"v": x} for x in (5, 5, 5, 5)]
    assert run(rows, op="median", column="v").value == 5
    assert run([{"v": 1}, {"v": 2}], op="median", column="v").value == 1.5
    assert run([{"v": 7}], op="p90", column="v").value == 7


def _day(d, v):
    return {"t": f"2026-01-{d:02d}T00:00:00Z", "v": v}


def test_delta_pct_window_boundaries():
    # anchor = Jan 10, window 3d: last = (Jan7, Jan10] -> 8,9,10 ; previous = (Jan4, Jan7] -> 5,6,7
    rows = [_day(d, 10) for d in range(1, 11)]
    rows[3]["v"] = 999  # Jan 4: exactly on the previous window's open edge, excluded
    rows[6]["v"] = 20  # Jan 7: previous window's closing edge, included in previous only
    r = run(rows, op="delta_pct", column="v", time_column="t", window_days=3)
    assert r.value == round2((30 - 40) / 40 * 100) == -25
    assert r.n == 6


def test_delta_pct_default_window_and_undefined():
    rows = [_day(d, 10) for d in range(1, 15)]
    assert run(rows, op="delta_pct", column="v", time_column="t").value == 0
    # no previous data or zero previous -> None, not a made-up number
    assert (
        run([_day(10, 5)], op="delta_pct", column="v", time_column="t", window_days=3).value is None
    )
    z = [_day(5, 0), _day(10, 5)]
    assert run(z, op="delta_pct", column="v", time_column="t", window_days=5).value is None


def test_rate_per_day_window_edges_and_short_span():
    rows = [_day(d, 1) for d in (1, 2, 3, 4)]
    # window 2d from anchor Jan 4: (Jan2, Jan4] -> Jan 3, 4
    assert run(rows, op="rate_per_day", time_column="t", window_days=2).n == 2
    # all rows within one day: span floors at 1 day
    same = [{"t": "2026-01-01T01:00:00Z"}, {"t": "2026-01-01T02:00:00Z"}]
    assert run(same, op="rate_per_day", time_column="t").value == 2


def test_trend_degenerate():
    assert run([_day(1, 5)], op="trend", column="v", time_column="t").value is None
    same = [_day(1, 5), _day(1, 9)]
    assert run(same, op="trend", column="v", time_column="t").value is None
    assert (
        run([_day(1, 9), _day(2, 5), _day(3, 1)], op="trend", column="v", time_column="t").value
        == -4
    )


def test_naive_and_date_timestamps_accepted():
    from datetime import date, datetime

    rows = [{"t": date(2026, 1, 1)}, {"t": datetime(2026, 1, 3)}, {"t": "2026-01-05"}]
    assert run(rows, op="rate_per_day", time_column="t").value == 0.75


def test_decimal_safe_rounding():
    assert round2(2.675) == 2.68
    assert round2(1.005) == 1.01
    assert round2(0.1 + 0.2) == 0.3
    assert run([{"v": 0.1}, {"v": 0.2}], op="sum", column="v").value == 0.3
    assert run([{"v": 1}, {"v": 2}, {"v": 2}], op="mean", column="v").value == 1.67


def test_result_metadata():
    r = run(ROWS, op="share", column="v", group_by="g", top_n=2)
    assert (r.ref, r.dataset, r.unit, r.column, r.group_by) == ("K1", "q1", "%", "v", "g")
    assert r.description == "share of v by g (top 2)"
    assert compute_stats(ComputeStatsArgs(dataset="q1", op="count"), ROWS, ref="K7").ref == "K7"


@pytest.mark.parametrize(
    "kw",
    [
        {"op": "sum"},
        {"op": "sum", "column": "nope"},
        {"op": "sum", "column": "g"},
        {"op": "trend", "column": "v"},
        {"op": "rate_per_day"},
        {"op": "share"},
        {"op": "max", "column": "v", "group_by": "g"},
        {"op": "sum", "column": "v", "window_days": 3},
        {"op": "rate_per_day", "time_column": "g"},
    ],
)
def test_invalid_args_raise(kw):
    with pytest.raises(StatsError):
        run(ROWS, **kw)
