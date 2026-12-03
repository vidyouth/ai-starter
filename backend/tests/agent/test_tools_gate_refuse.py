"""T43: tools node (overlap, ordering, failure isolation, guard, refs), gate and refuse nodes.
All fakes, no network and no DB."""

import asyncio
import time
from typing import Any
from uuid import uuid4

import pytest

from app.agent.events import SseEnvelope, TokenEvent, ToolCallEvent, ToolResultEvent
from app.agent.nodes.gate import evaluate_gate, gate_node
from app.agent.nodes.refuse import RefuseDeps, refuse_node
from app.agent.nodes.tools import ToolsDeps, tools_node
from app.agent.state import Evidence, initial_state
from app.ai.fake import FakeEmbedder
from app.ai.tools.schemas import (
    ComputeStatsArgs,
    Plan,
    PlanStep,
    QueryRecordsArgs,
    SearchDocsArgs,
    SearchDocsResult,
)
from app.ai.tools.search_docs import build_result
from app.domain.loader import load_domain


@pytest.fixture(scope="module")
def domain():
    return load_domain("manufacturing")


class Events:
    def __init__(self) -> None:
        self.items: list[tuple[type[SseEnvelope], dict[str, Any]]] = []

    def __call__(self, cls: type[SseEnvelope], /, **fields: Any) -> None:
        self.items.append((cls, fields))

    def of(self, cls: type[SseEnvelope]) -> list[dict[str, Any]]:
        return [f for c, f in self.items if c is cls]


def doc_row(title: str, sim: float, cid=None) -> dict[str, Any]:
    return {
        "id": cid or uuid4(),
        "doc_id": uuid4(),
        "doc_title": title,
        "doc_slug": title.lower().replace(" ", "-"),
        "page": 1,
        "heading_path": ["H"],
        "content": f"content of {title}",
        "similarity": sim,
    }


class FakeSearcher:
    def __init__(self, rows=None, delay: float = 0.0, fail: bool = False) -> None:
        self.rows = rows or []
        self.delay = delay
        self.fail = fail
        self.spans: list[tuple[float, float]] = []

    async def search(self, vec, *, embedding_model, k, doc_ids=None):
        start = time.monotonic()
        if self.fail:
            raise RuntimeError("db down")
        await asyncio.sleep(self.delay)
        self.spans.append((start, time.monotonic()))
        return list(self.rows)


INCIDENTS = [
    {"id": "INC-1001", "machine_id": "CAP-301", "downtime_min": 30},
    {"id": "INC-1002", "machine_id": "CAP-301", "downtime_min": 50},
    {"id": "INC-1003", "machine_id": "FIL-201", "downtime_min": 20},
]


class FakeRunner:
    def __init__(self, rows=None, delay: float = 0.0) -> None:
        self.rows = INCIDENTS if rows is None else rows
        self.delay = delay
        self.spans: list[tuple[float, float]] = []

    async def run_readonly(self, sql, params, limit):
        start = time.monotonic()
        await asyncio.sleep(self.delay)
        self.spans.append((start, time.monotonic()))
        return list(self.rows[0].keys()) if self.rows else ["id"], list(self.rows)


def make_deps(domain, events, *, searcher=None, runner=None, timeout=10.0) -> ToolsDeps:
    return ToolsDeps(
        runner=runner or FakeRunner(),
        searcher=searcher or FakeSearcher([doc_row("Manual A", 0.8)]),
        embedder=FakeEmbedder(dim=8),
        domain=domain,
        emit=events,
        tool_timeout_s=timeout,
    )


def search(id_: str, query: str = "stoppage causes", depends=None) -> PlanStep:
    return PlanStep(
        id=id_, tool="search_docs", args=SearchDocsArgs(query=query), depends_on=depends or []
    )


def query(id_: str, name: str = "incidents_by_machine", depends=None, **params) -> PlanStep:
    return PlanStep(
        id=id_,
        tool="query_records",
        args=QueryRecordsArgs(query_name=name, params=params or {"machine_id": "CAP-301"}),
        depends_on=depends or [],
    )


def stats(id_: str, dataset: str, depends=None, **kw) -> PlanStep:
    kw = {"op": "sum", "column": "downtime_min", **kw}
    return PlanStep(
        id=id_,
        tool="compute_stats",
        args=ComputeStatsArgs(dataset=dataset, **kw),
        depends_on=depends or [],
    )


def state_with(steps: list[PlanStep], **over):
    st = initial_state("r1", "why does it stop?")
    st["plan"] = Plan(action="execute", steps=steps, rationale="test")
    st.update(over)
    return st


# ---------- tools node ----------


async def test_independent_steps_overlap(domain):
    searcher, runner = FakeSearcher([doc_row("Manual A", 0.8)], delay=0.15), FakeRunner(delay=0.15)
    ev = Events()
    t0 = time.monotonic()
    out = await tools_node(
        state_with([search("s1"), query("q1")]),
        make_deps(domain, ev, searcher=searcher, runner=runner),
    )
    elapsed = time.monotonic() - t0
    (s_start, s_end), (q_start, q_end) = searcher.spans[0], runner.spans[0]
    assert s_start < q_end and q_start < s_end  # intervals intersect
    assert elapsed < 0.28  # ~0.15 in parallel, ~0.30 if serial
    assert [s.ok for s in out["steps"]] == [True, True]


async def test_depends_on_ordering_respected(domain):
    runner = FakeRunner(delay=0.05)
    ev = Events()
    # plan lists the dependent step first; it must still wait for q1
    out = await tools_node(
        state_with([stats("k1", "q1", depends=["q1"]), query("q1")]),
        make_deps(domain, ev, runner=runner),
    )
    order = [f["step_id"] for f in ev.of(ToolResultEvent)]
    assert order == ["q1", "k1"]
    calls = [f["step_id"] for f in ev.of(ToolCallEvent)]
    assert calls == ["q1", "k1"]
    assert [s.step_id for s in out["steps"]] == ["q1", "k1"]
    assert out["evidence"].stats["K1"].value == 100.0  # 30+50+20


async def test_implicit_dependency_on_dataset(domain):
    ev = Events()
    out = await tools_node(state_with([stats("k1", "q1"), query("q1")]), make_deps(domain, ev))
    assert all(s.ok for s in out["steps"])
    assert [f["step_id"] for f in ev.of(ToolResultEvent)] == ["q1", "k1"]


async def test_failing_tool_does_not_crash_run(domain):
    ev = Events()
    deps = make_deps(domain, ev, searcher=FakeSearcher(fail=True))
    out = await tools_node(state_with([search("s1"), query("q1"), stats("k1", "q1")]), deps)
    by_id = {s.step_id: s for s in out["steps"]}
    assert by_id["s1"].ok is False and by_id["s1"].error == "RuntimeError"
    assert by_id["q1"].ok and by_id["k1"].ok
    assert out["evidence"].searched is False
    assert out["tool_calls_total"] == 3
    res = {f["step_id"]: f for f in ev.of(ToolResultEvent)}
    assert res["s1"]["ok"] is False and res["s1"]["error"] == "RuntimeError"


async def test_failed_dependency_skips_dependent_without_counting(domain):
    ev = Events()
    out = await tools_node(
        state_with([query("q1", name="no_such_query"), stats("k1", "q1")]), make_deps(domain, ev)
    )
    by_id = {s.step_id: s for s in out["steps"]}
    assert by_id["q1"].error.startswith("query_not_allowed")
    assert by_id["k1"].error == "dependency_failed: q1"
    assert out["tool_calls_total"] == 1


async def test_invalid_params_and_unknown_dataset_are_error_results(domain):
    ev = Events()
    out = await tools_node(
        state_with([query("q1", params_bad=1), stats("k1", "nope")]), make_deps(domain, ev)
    )
    by_id = {s.step_id: s for s in out["steps"]}
    assert by_id["q1"].error.startswith("invalid_params")
    assert by_id["k1"].error == "invalid_args: unknown dataset 'nope'"


async def test_timeout_becomes_error_result(domain):
    ev = Events()
    deps = make_deps(domain, ev, searcher=FakeSearcher(delay=0.5), timeout=0.05)
    out = await tools_node(state_with([search("s1")]), deps)
    assert out["steps"][0].ok is False and out["steps"][0].error == "timeout"


async def test_ninth_call_refused_by_guard(domain):
    assert domain.pack.agent.max_tool_calls == 8
    ev = Events()
    steps = [search(f"s{i}", query=f"question {i}") for i in range(1, 4)]
    out = await tools_node(state_with(steps, tool_calls_total=6), make_deps(domain, ev))
    by_id = {s.step_id: s for s in out["steps"]}
    assert by_id["s1"].ok and by_id["s2"].ok  # calls 7 and 8
    assert by_id["s3"].ok is False and by_id["s3"].error == "max_tool_calls"  # call 9
    assert out["tool_calls_total"] == 8
    # the refused step is still paired call/result in the stream
    assert [f["step_id"] for f in ev.of(ToolCallEvent)].count("s3") == 1


async def test_guard_across_levels(domain):
    ev = Events()
    out = await tools_node(
        state_with([query("q1"), stats("k1", "q1")], tool_calls_total=7), make_deps(domain, ev)
    )
    by_id = {s.step_id: s for s in out["steps"]}
    assert by_id["q1"].ok and by_id["k1"].error == "max_tool_calls"
    assert out["tool_calls_total"] == 8


async def test_refs_and_previews(domain):
    rows = [doc_row("Manual A", 0.9), doc_row("Manual B", 0.7), doc_row("Weak", 0.3)]
    ev = Events()
    out = await tools_node(
        state_with([search("s1"), query("q1"), stats("k1", "q1", group_by="machine_id")]),
        make_deps(domain, ev, searcher=FakeSearcher(rows)),
    )
    evidence = out["evidence"]
    assert list(evidence.chunks) == ["S1", "S2"]  # 0.3 is below min_similarity
    assert set(evidence.rows) == {"INC-1001", "INC-1002", "INC-1003"}
    assert evidence.rows["INC-1001"].entity == "incident"
    assert evidence.rows["INC-1001"].label == "INC-1001"  # template column missing: keeps id
    assert evidence.rows["INC-1001"].dataset == "q1"
    assert list(evidence.stats) == ["K1"]
    assert evidence.nearest_sources == ["Manual A", "Manual B", "Weak"]
    res = {f["step_id"]: f for f in ev.of(ToolResultEvent)}
    assert res["s1"]["refs"] == ["S1", "S2"] and res["s1"]["summary"] == "2 chunks, max sim 0.90"
    assert res["q1"]["refs"] == ["R:INC-1001", "R:INC-1002", "R:INC-1003"]
    assert res["q1"]["summary"] == "3 rows"
    assert res["k1"]["refs"] == ["K1"] and res["k1"]["preview"]["ref"] == "K1"
    assert ev.of(ToolCallEvent)[0]["args"] == {"query": "stoppage causes", "k": 6}


async def test_query_preview_truncated_to_ten(domain):
    rows = [{"id": f"INC-{i:04d}", "downtime_min": i} for i in range(1, 26)]
    ev = Events()
    await tools_node(state_with([query("q1")]), make_deps(domain, ev, runner=FakeRunner(rows=rows)))
    res = ev.of(ToolResultEvent)[0]
    assert len(res["preview"]["rows"]) == 10 and res["preview"]["row_count"] == 25
    assert len(res["refs"]) == 25


async def test_refs_continue_across_iterations_and_dedupe_chunks(domain):
    shared = uuid4()
    rows1 = [doc_row("Manual A", 0.9, cid=shared), doc_row("Manual B", 0.8)]
    ev = Events()
    st = state_with([search("s1")])
    out1 = await tools_node(st, make_deps(domain, ev, searcher=FakeSearcher(rows1)))

    rows2 = [doc_row("Manual A", 0.9, cid=shared), doc_row("Manual C", 0.7)]
    st2 = state_with(
        [search("s2", query="another angle"), query("q1"), stats("k1", "q1")],
        evidence=out1["evidence"],
        tool_calls_total=out1["tool_calls_total"],
        iteration=2,
    )
    ev2 = Events()
    out2 = await tools_node(st2, make_deps(domain, ev2, searcher=FakeSearcher(rows2)))
    evidence = out2["evidence"]
    assert list(evidence.chunks) == ["S1", "S2", "S3"]  # shared chunk keeps S1; Manual C is S3
    res = {f["step_id"]: f for f in ev2.of(ToolResultEvent)}
    assert res["s2"]["refs"] == ["S1", "S3"]
    assert res["k1"]["refs"] == ["K1"]
    assert ev2.of(ToolResultEvent)[0]["iteration"] == 2
    assert out2["tool_calls_total"] == 4


async def test_parallel_stats_get_deterministic_k_refs(domain):
    ev = Events()
    out = await tools_node(
        state_with(
            [query("q1"), stats("k1", "q1"), stats("k2", "q1", op="max")],
        ),
        make_deps(domain, ev),
    )
    assert out["evidence"].stats["K1"].op == "sum"
    assert out["evidence"].stats["K2"].op == "max"


async def test_cycle_and_unknown_dependency_become_errors(domain):
    ev = Events()
    out = await tools_node(
        state_with(
            [
                search("a1", depends=["a2"]),
                search("a2", depends=["a1"]),
                search("b1", depends=["zz"]),
                search("ok1"),
            ]
        ),
        make_deps(domain, ev),
    )
    by_id = {s.step_id: s for s in out["steps"]}
    assert by_id["ok1"].ok
    assert by_id["a1"].error == "dependency_cycle"
    assert by_id["b1"].error == "unknown_dependency: zz"
    assert out["tool_calls_total"] == 1


async def test_redraft_plan_is_a_noop(domain):
    st = initial_state("r1", "q")
    st["plan"] = Plan(action="redraft", steps=[], rationale="reuse")
    ev = Events()
    out = await tools_node(st, make_deps(domain, ev))
    assert out["steps"] == [] and out["tool_calls_total"] == 0 and ev.items == []


# ---------- gate ----------


def _evidence(sims: list[float], *, searched=True, rows=0) -> Evidence:
    ev = Evidence()
    if searched:
        ev.add_search(
            build_result([doc_row("D", s) for s in sims], min_similarity=0.0)
            if sims
            else SearchDocsResult(chunks=[], max_similarity=None, dropped_below_threshold=0)
        )
    if rows:
        from app.ai.tools.schemas import QueryRecordsResult

        ev.add_dataset(
            QueryRecordsResult(
                dataset="q1",
                query_name="x",
                columns=["id"],
                rows=[{"id": str(i)} for i in range(rows)],
                row_count=rows,
                truncated=False,
                id_column="id",
            )
        )
    return ev


MIN = 0.62


@pytest.mark.parametrize(
    ("ev", "passed"),
    [
        (_evidence([0.5, 0.4]), False),  # weak retrieval, no rows
        (_evidence([], searched=False), False),  # no search, no rows
        (_evidence([0.8]), True),  # strong retrieval
        (_evidence([0.62]), True),  # exactly at the threshold passes
        (_evidence([0.4], rows=3), True),  # weak retrieval but rows
        (_evidence([], searched=False, rows=2), True),  # data-only question
        (_evidence([], searched=True, rows=0), False),  # searched, found nothing
    ],
)
def test_gate_rule(ev, passed):
    r = evaluate_gate(ev, min_similarity=MIN)
    assert r.passed is passed
    assert r.route == ("draft" if passed else "refuse")
    assert r.reason == ("ok" if passed else "weak_evidence")


def test_gate_node_reads_domain_threshold(domain):
    st = initial_state("r1", "q")
    st["evidence"] = _evidence([0.5])
    assert gate_node(st, domain).passed is False
    st["evidence"] = _evidence([0.7])
    assert gate_node(st, domain).passed is True


# ---------- refuse ----------


async def test_refuse_streams_text_with_nearest_titles(domain):
    st = initial_state("r1", "what is the airspeed of a swallow?")
    st["evidence"].nearest_sources = ["Manual A", "Manual B", "Manual C", "Manual D"]
    st["draft_version"] = 1
    ev = Events()
    out = await refuse_node(st, RefuseDeps(domain=domain, emit=ev))
    tokens = ev.of(TokenEvent)
    assert len(tokens) > 1 and all(t["draft_version"] == 1 for t in tokens)
    streamed = "".join(t["text"] for t in tokens)
    final = out["final"]
    assert streamed.strip() == final.answer.strip() == out["draft"].strip()
    assert "Manual A, Manual B, Manual C" in final.answer and "Manual D" not in final.answer
    assert "{nearest_sources}" not in final.answer
    assert final.refused and final.refusal_reason == "weak_evidence"
    assert final.confidence.score == 0.0 and final.confidence.band == "low"
    assert final.citations == [] and final.data_refs == [] and final.stats == []


async def test_refuse_without_nearest_sources_drops_the_line(domain):
    st = initial_state("r1", "q")
    ev = Events()
    out = await refuse_node(st, RefuseDeps(domain=domain, emit=ev))
    assert "{nearest_sources}" not in out["final"].answer
    assert "Closest" not in out["final"].answer
