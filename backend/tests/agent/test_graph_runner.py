"""T46: graph wiring + in-process runner with FakeLLM, fake searcher and in-memory records.
No network, no DB. Event order follows API.md section 4."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest

from app.agent.events import ErrorEvent, FinalEvent, SseEnvelope
from app.agent.graph import (
    GraphDeps,
    reset_reason,
    route_after_critic,
    route_after_plan,
)
from app.agent.runner import AgentDeps, collect_run, run_agent
from app.agent.state import CriticReport, NumberMismatch, initial_state
from app.ai.base import LLMError, TextDelta
from app.ai.client import _emit_token
from app.ai.fake import FakeEmbedder, FakeLLM
from app.ai.tools.schemas import Plan
from app.api.schemas import ChatOptions
from app.domain.loader import load_domain
from tests.agent.test_tools_gate_refuse import FakeRunner, FakeSearcher, doc_row

QUESTION = "What is the total downtime for CAP-301?"
GOOD = "Total downtime is 100 min [K1] per the manual [S1]."
BAD = "Total downtime is 186 min [K1] per the manual [S1]."


@pytest.fixture(scope="module")
def domain():
    return load_domain("manufacturing")


class StreamingFakeLLM(FakeLLM):
    """FakeLLM that, like the real clients, writes tokens to the stream writer when emit=True."""

    async def stream_text(self, messages, *, tier, purpose, emit: bool = False, **kw):  # type: ignore[override]
        async for d in super().stream_text(messages, tier=tier, purpose=purpose, emit=emit, **kw):
            if emit:
                _emit_token(d.text)
            yield d


def _step(id_: str, tool: str, depends: list[str] | None = None, **args: Any) -> dict[str, Any]:
    return {"id": id_, "tool": tool, "args": args, "depends_on": depends or []}


def execute_plan(n: int = 1) -> dict[str, Any]:
    """A plan whose step ids are unique per iteration (the planner may not reuse used ids)."""
    q, s_, k = f"q{n}", f"s{n}", f"k{n}"
    return {
        "action": "execute",
        "rationale": "History and manual.",
        "steps": [
            _step(
                q,
                "query_records",
                query_name="incidents_by_machine",
                params=[{"name": "machine_id", "value": "CAP-301"}],
            ),
            _step(s_, "search_docs", query="capper downtime causes", k=5),
            _step(k, "compute_stats", [q], dataset=q, op="sum", column="downtime_min"),
        ],
    }


def redraft_plan() -> dict[str, Any]:
    return {"action": "redraft", "rationale": "Evidence already there.", "steps": []}


def make_deps(
    domain, llm: FakeLLM, *, sim: float = 0.8, rows=None, **kw: Any
) -> tuple[AgentDeps, FakeSearcher]:
    searcher = FakeSearcher([doc_row("Manual A", sim)])
    runner = FakeRunner(rows=rows)
    graph = GraphDeps(
        llm=llm,
        domain=domain,
        searcher=searcher,
        embedder=FakeEmbedder(dim=8),
        records=runner,
        **kw,
    )
    return AgentDeps(graph=graph, model="main-m", model_cheap="cheap-m", run_id="run-1"), searcher


def names(events: list[SseEnvelope]) -> list[str]:
    """Event shape with node names, token runs collapsed to one 'token*'."""
    out: list[str] = []
    for e in events:
        n = e.event
        if n in ("node_start", "node_end"):
            n = f"{n}({e.node})"  # type: ignore[attr-defined]
        if n == "token" and out and out[-1] == "token*":
            continue
        out.append("token*" if n == "token" else n)
    return out


TOOLS_BLOCK = [
    "node_start(tools)",
    "tool_call",
    "tool_call",
    "tool_result",
    "tool_result",
    "tool_call",
    "tool_result",
    "node_end(tools)",
]
ITERATION = [
    "node_start(plan)",
    "plan",
    "node_end(plan)",
    *TOOLS_BLOCK,
    "node_start(gate)",
    "node_end(gate)",
    "node_start(draft)",
    "token*",
    "node_end(draft)",
    "node_start(critic)",
    "critic",
    "node_end(critic)",
]
RESPOND = ["node_start(respond)", "final", "node_end(respond)", "done"]


async def test_passes_first_time(domain) -> None:
    llm = StreamingFakeLLM(texts=[GOOD], json_responses=[execute_plan()])
    deps, _ = make_deps(domain, llm)
    result = await collect_run(QUESTION, [], ChatOptions(), deps)

    assert names(result.events) == ["run_start", *ITERATION, *RESPOND]
    assert [e.seq for e in result.events] == list(range(1, len(result.events) + 1))
    assert {e.run_id for e in result.events} == {"run-1"}
    start = result.events[0]
    assert (start.model, start.model_cheap, start.provider) == ("main-m", "cheap-m", "gemini")  # type: ignore[attr-defined]
    tokens = [e for e in result.events if e.event == "token"]
    assert "".join(t.text for t in tokens) == GOOD  # type: ignore[attr-defined]
    assert {t.draft_version for t in tokens} == {1}  # type: ignore[attr-defined]
    final = next(e for e in result.events if isinstance(e, FinalEvent))
    assert not final.refused and final.iterations == 1
    assert final.critic and final.critic["verdict"] == "pass"
    assert final.latency_ms >= 0 and final.first_token_ms is not None
    assert final.usage.llm_calls == 2  # plan + draft
    assert result.final is not None and result.final.answer == final.answer
    assert result.status == "ok"
    # critic never saw the tools twice; the LLM was called plan then draft
    assert [c["purpose"] for c in llm.calls] == ["plan", "draft"]


async def test_fail_then_pass_in_iteration_two(domain) -> None:
    llm = StreamingFakeLLM(texts=[BAD, GOOD], json_responses=[execute_plan(1), execute_plan(2)])
    deps, _ = make_deps(domain, llm)
    result = await collect_run(QUESTION, [], ChatOptions(), deps)

    expected = ["run_start", *ITERATION, "draft_reset", *ITERATION, *RESPOND]
    assert names(result.events) == expected

    reset = next(e for e in result.events if e.event == "draft_reset")
    assert reset.draft_version == 2 and "1 unsupported number" in reset.reason  # type: ignore[attr-defined]
    # draft_reset sits after the critic node_end and before the next node_start(plan)
    kinds = [e.event for e in result.events]
    i = kinds.index("draft_reset")
    assert (kinds[i - 1], kinds[i + 1]) == ("node_end", "node_start")
    # tokens before the reset belong to draft v1, after it to v2
    toks = [e for e in result.events if e.event == "token"]
    assert {t.draft_version for t in toks if t.seq < reset.seq} == {1}  # type: ignore[attr-defined]
    assert {t.draft_version for t in toks if t.seq > reset.seq} == {2}  # type: ignore[attr-defined]
    assert [e.iteration for e in result.events if e.event == "plan"] == [1, 2]  # type: ignore[attr-defined]
    critics = [e.report for e in result.events if e.event == "critic"]  # type: ignore[attr-defined]
    assert [(c.verdict, c.action) for c in critics] == [("fail", "replan"), ("pass", "accept")]
    final = next(e for e in result.events if isinstance(e, FinalEvent))
    assert final.iterations == 2 and final.answer == GOOD
    assert final.confidence and final.confidence["revisions"] == 1
    assert result.state is not None and result.state["rejected_drafts"] == [BAD]
    # evidence refs continue across the replan (global numbering), not restarted
    assert result.state["evidence"].stats.keys() >= {"K1"}
    # the second plan prompt carried the critic feedback
    assert "186" in llm.calls[2]["messages"][-1].content


async def test_max_iterations_gives_up(domain) -> None:
    max_it = domain.pack.agent.max_iterations
    llm = StreamingFakeLLM(
        texts=[BAD] * max_it, json_responses=[execute_plan(i + 1) for i in range(max_it)]
    )
    deps, _ = make_deps(domain, llm)
    result = await collect_run(QUESTION, [], ChatOptions(), deps)

    kinds = [e.event for e in result.events]
    assert kinds.count("draft_reset") == max_it - 1
    assert kinds.count("plan") == max_it
    critics = [e.report for e in result.events if e.event == "critic"]  # type: ignore[attr-defined]
    assert [c.action for c in critics] == ["replan"] * (max_it - 1) + ["give_up"]
    n = names(result.events)
    assert n[-5:] == ["node_start(respond)", "notice", "final", "node_end(respond)", "done"]
    notice = next(e for e in result.events if e.event == "notice")
    assert notice.code == "give_up"  # type: ignore[attr-defined]
    final = next(e for e in result.events if isinstance(e, FinalEvent))
    assert final.confidence and final.confidence["unverified_cap"] is True
    assert final.iterations == max_it
    assert result.status == "ok"


async def test_weak_evidence_refuses(domain) -> None:
    llm = StreamingFakeLLM(
        json_responses=[
            {
                "action": "execute",
                "rationale": "manual only",
                "steps": [_step("s1", "search_docs", query="obscure topic")],
            }
        ]
    )
    deps, _ = make_deps(domain, llm, sim=0.1)
    result = await collect_run("Something unrelated?", [], ChatOptions(), deps)

    n = names(result.events)
    assert n[:3] == ["run_start", "node_start(plan)", "plan"]
    assert "node_start(draft)" not in n and "node_start(critic)" not in n
    assert n[-5:] == ["node_start(refuse)", "token*", "final", "node_end(refuse)", "done"]
    final = next(e for e in result.events if isinstance(e, FinalEvent))
    assert final.refused and final.refusal_reason == "weak_evidence"
    assert final.confidence and final.confidence["band"] == "low"
    assert [c["purpose"] for c in llm.calls] == ["plan"]  # no draft call
    toks = "".join(e.text for e in result.events if e.event == "token")  # type: ignore[attr-defined]
    assert toks == final.answer
    assert result.final is not None and result.final.refused


async def test_redraft_skips_tools(domain) -> None:
    llm = StreamingFakeLLM(texts=[BAD, GOOD], json_responses=[execute_plan(), redraft_plan()])
    deps, searcher = make_deps(domain, llm)
    result = await collect_run(QUESTION, [], ChatOptions(), deps)

    second = [
        "node_start(plan)",
        "plan",
        "node_end(plan)",
        "node_start(draft)",
        "token*",
        "node_end(draft)",
        "node_start(critic)",
        "critic",
        "node_end(critic)",
    ]
    assert names(result.events) == [
        "run_start",
        *ITERATION,
        "draft_reset",
        *second,
        *RESPOND,
    ]
    assert len(searcher.spans) == 1  # the second iteration ran no search
    plans = [e.plan for e in result.events if e.event == "plan"]  # type: ignore[attr-defined]
    assert [p.action for p in plans] == ["execute", "redraft"]


async def test_fault_injection_forbidden_is_error_then_done(domain) -> None:
    deps, _ = make_deps(domain, StreamingFakeLLM())
    result = await collect_run(QUESTION, [], ChatOptions(fault_injection=True), deps)
    assert names(result.events) == ["run_start", "error", "done"]
    err = result.events[1]
    assert isinstance(err, ErrorEvent) and err.code == "forbidden_option"
    assert result.events[2].status == "error"  # type: ignore[attr-defined]


async def test_llm_error_maps_to_error_event(domain) -> None:
    llm = StreamingFakeLLM(json_responses=[LLMError("rate_limited", "429", retryable=True)])
    deps, _ = make_deps(domain, llm)
    result = await collect_run(QUESTION, [], ChatOptions(), deps)
    n = names(result.events)
    assert n[-2:] == ["error", "done"]
    err = result.events[-2]
    assert isinstance(err, ErrorEvent)
    assert (err.code, err.retryable, err.node) == ("llm_rate_limited", True, "plan")


async def test_all_tools_failing_is_tool_error(domain) -> None:
    llm = StreamingFakeLLM(
        json_responses=[
            {
                "action": "execute",
                "rationale": "x",
                "steps": [_step("s1", "search_docs", query="q")],
            }
        ]
    )
    deps, searcher = make_deps(domain, llm)
    searcher.fail = True
    result = await collect_run(QUESTION, [], ChatOptions(), deps)
    err = next(e for e in result.events if isinstance(e, ErrorEvent))
    assert err.code == "tool_error"
    assert result.events[-1].status == "error"  # type: ignore[attr-defined]


async def test_run_timeout(domain) -> None:
    class Slow(StreamingFakeLLM):
        async def complete_json(self, *a, **kw):  # type: ignore[override]
            await asyncio.sleep(5)

    deps, _ = make_deps(domain, Slow())
    deps = AgentDeps(graph=deps.graph, run_timeout_s=0.05)
    result = await collect_run(QUESTION, [], ChatOptions(), deps)
    err = next(e for e in result.events if isinstance(e, ErrorEvent))
    assert err.code == "run_timeout"
    assert names(result.events)[-1] == "done"


class BlockingLLM(StreamingFakeLLM):
    """The draft stream emits one token, then hangs until cancelled."""

    cancelled = False

    async def stream_text(self, messages, **kw) -> AsyncIterator[TextDelta]:  # type: ignore[override]
        _emit_token("partial ")
        yield TextDelta(text="partial ")
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            self.cancelled = True
            raise


async def test_cancelling_consumer_cancels_the_graph(domain) -> None:
    llm = BlockingLLM(json_responses=[execute_plan()])
    deps, _ = make_deps(domain, llm)
    before = asyncio.all_tasks()
    got: list[str] = []

    async def consume() -> None:
        async for ev in run_agent(QUESTION, [], ChatOptions(), deps):
            got.append(ev.event)

    task = asyncio.create_task(consume())
    for _ in range(200):
        if "token" in got:
            break
        await asyncio.sleep(0.01)
    assert "token" in got
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.05)
    assert llm.cancelled
    assert not [t for t in asyncio.all_tasks() - before if not t.done()]
    assert "done" not in got and "final" not in got


async def test_breaking_out_of_the_iterator_leaves_no_tasks(domain) -> None:
    llm = BlockingLLM(json_responses=[execute_plan()])
    deps, _ = make_deps(domain, llm)
    before = asyncio.all_tasks()
    gen = run_agent(QUESTION, [], ChatOptions(), deps)
    async for ev in gen:
        if ev.event == "token":
            break
    await gen.aclose()
    await asyncio.sleep(0.05)
    assert llm.cancelled
    assert not [t for t in asyncio.all_tasks() - before if not t.done()]


# ---------- pure routing ----------


def _report(action: str, **kw: Any) -> CriticReport:
    return CriticReport(
        iteration=1,
        verdict="pass" if action == "accept" else "fail",
        numbers_checked=1,
        numbers_verified=0,
        action=action,  # type: ignore[arg-type]
        **kw,
    )


def test_route_after_plan() -> None:
    st = initial_state("r", "q")
    assert route_after_plan(st) == "tools"
    st["plan"] = Plan(action="redraft", steps=[], rationale="r")
    assert route_after_plan(st) == "draft"
    st["plan"] = Plan(action="execute", steps=[], rationale="r")
    assert route_after_plan(st) == "tools"


def test_route_after_critic() -> None:
    st = initial_state("r", "q")
    st["critic"] = _report("replan")
    assert route_after_critic(st, 3) == "revise"
    st["iteration"] = 3  # guard: never loop past the limit even if the report says replan
    assert route_after_critic(st, 3) == "respond"
    for action in ("accept", "give_up"):
        st["critic"] = _report(action)
        assert route_after_critic(st, 3) == "respond"


def test_reset_reason() -> None:
    m = NumberMismatch(value="186", context="c", closest_value=100.0, closest_ref="K1")
    assert reset_reason(_report("replan", mismatches=[m])) == "critic: 1 unsupported number"
    r = reset_reason(
        _report("replan", mismatches=[m, m], invalid_refs=["S9"], missing_citations=True)
    )
    assert r == "critic: 2 unsupported numbers, 1 invalid reference, missing citations"
