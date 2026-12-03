"""T42: plan node with FakeLLM (no network): valid plan, invalid output -> fallback, rule
violations -> one re-ask then fallback, replan prompt carries the critic feedback."""

import pytest

from app.agent.nodes.plan import LlmPlan, PlanDeps, build_messages, fallback_plan, plan_node
from app.agent.state import DataRef, ToolStep, initial_state
from app.ai.base import LLMError
from app.ai.fake import FakeLLM
from app.ai.tools.schemas import (
    ComputeStatsArgs,
    QueryRecordsArgs,
    QueryRecordsResult,
    SearchDocsArgs,
)
from app.api.schemas import ChatTurn
from app.domain.loader import load_domain

QUESTION = "Why does line 3 keep stopping and what do the manuals say?"


@pytest.fixture(scope="module")
def domain():
    return load_domain("manufacturing")


def _step(id_, tool, depends=None, **args):
    return {"id": id_, "tool": tool, "args": args, "depends_on": depends or []}


def _good_plan() -> dict:
    return {
        "action": "execute",
        "rationale": "History, ranking and manuals.",
        "steps": [
            _step(
                "q1",
                "query_records",
                query_name="incidents_by_line",
                params=[{"name": "line", "value": "3"}, {"name": "days", "value": "30"}],
            ),
            _step(
                "k1",
                "compute_stats",
                ["q1"],
                dataset="q1",
                op="sum",
                column="downtime_min",
                group_by="machine_id",
            ),
            _step("s1", "search_docs", query="line 3 stoppages troubleshooting", k=5),
        ],
    }


async def _run(domain, responses, state=None):
    llm = FakeLLM(json_responses=responses)
    state = state or initial_state("r1", QUESTION)
    return await plan_node(state, PlanDeps(llm, domain)), llm


async def test_valid_plan_is_converted_and_typed(domain) -> None:
    out, llm = await _run(domain, [_good_plan()])
    assert not out.fallback
    steps = out.plan.steps
    assert [s.tool for s in steps] == ["query_records", "compute_stats", "search_docs"]
    q, k, s = (st.args for st in steps)
    assert isinstance(q, QueryRecordsArgs) and q.params == {"line": 3, "days": 30}
    assert isinstance(k, ComputeStatsArgs) and k.group_by == "machine_id"
    assert isinstance(s, SearchDocsArgs) and s.k == 5
    assert steps[1].depends_on == ["q1"]
    assert llm.calls[0]["tier"] == "cheap" and llm.calls[0]["purpose"] == "plan"


async def test_compute_stats_depends_on_is_completed(domain) -> None:
    raw = _good_plan()
    raw["steps"][1]["depends_on"] = []
    out, _ = await _run(domain, [raw])
    assert not out.fallback and out.plan.steps[1].depends_on == ["q1"]


async def test_invalid_output_falls_back_without_a_second_call(domain) -> None:
    """complete_json already did its one schema retry; the node must not retry again."""
    out, llm = await _run(domain, [LLMError("invalid_output", "bad json")])
    assert out.fallback and len(llm.calls) == 1
    (step,) = out.plan.steps
    assert step.tool == "search_docs" and step.args.query == QUESTION
    assert out.plan.action == "execute"


async def test_other_llm_errors_propagate(domain) -> None:
    with pytest.raises(LLMError) as ei:
        await _run(domain, [LLMError("rate_limited", "429", retryable=True)])
    assert ei.value.code == "rate_limited"


async def test_rule_violation_gets_one_reask_with_the_problem(domain) -> None:
    bad = _good_plan()
    bad["steps"][0]["args"]["query_name"] = "drop_everything"
    out, llm = await _run(domain, [bad, _good_plan()])
    assert not out.fallback and len(llm.calls) == 2
    reask = llm.calls[1]["messages"][-1].content
    assert "drop_everything" in reask and "incidents_by_line" in reask


async def test_two_rule_violations_fall_back(domain) -> None:
    bad = _good_plan()
    bad["steps"][0]["args"]["query_name"] = "signal_series"  # exists but not agent-exposed
    out, llm = await _run(domain, [bad, bad])
    assert out.fallback and len(llm.calls) == 2
    assert out.reason and "signal_series" in out.reason


@pytest.mark.parametrize(
    "mutate,needle",
    [
        (
            lambda p: p["steps"].extend(
                _step(f"x{i}", "search_docs", query="abc def") for i in range(4)
            ),
            "at most",
        ),
        (lambda p: p["steps"][2].update(id="q1"), "unique"),
        (lambda p: p["steps"][0].update(depends_on=["k1"]), "earlier"),
        (lambda p: p["steps"][1]["args"].update(dataset="nope"), "dataset"),
        (
            lambda p: p["steps"][0]["args"]["params"].__setitem__(
                0, {"name": "line", "value": "99"}
            ),
            "line",
        ),
        (
            lambda p: p["steps"][0]["args"]["params"].__setitem__(
                0, {"name": "line", "value": "abc"}
            ),
            "expected int",
        ),
        (
            lambda p: p["steps"][0]["args"]["params"].append({"name": "as_of", "value": "x"}),
            "reserved",
        ),
        (lambda p: p["steps"][0]["args"].update(params=[]), "required"),
        (lambda p: p.update(action="redraft"), "redraft"),
        (lambda p: p.update(steps=[]), "at least one"),
    ],
)
async def test_rules_enforced(domain, mutate, needle) -> None:
    raw = _good_plan()
    mutate(raw)
    out, llm = await _run(domain, [raw, raw])
    assert out.fallback and needle in (out.reason or "")


async def test_flat_schema_has_no_free_dict_or_union() -> None:
    """Gemini rejects additionalProperties; keep the LLM-facing schema free of it."""
    assert "additionalProperties" not in str(LlmPlan.model_json_schema())


def _replan_state():
    st = initial_state("r1", QUESTION, history=[ChatTurn(role="user", content="hello there")])
    st["iteration"] = 2
    st["critic_feedback"] = "Unsupported: '186 min' (closest K1=124.0)."
    ds = QueryRecordsResult(
        dataset="q1",
        query_name="incidents_by_line",
        columns=["id", "downtime_min"],
        rows=[{"id": "INC-1", "downtime_min": 5}],
        row_count=1,
        truncated=False,
        id_column="id",
    )
    st["evidence"].add_dataset(ds)
    assert isinstance(next(iter(st["evidence"].rows.values())), DataRef)
    return st


def test_replan_prompt_contains_critic_feedback_and_context(domain) -> None:
    msgs = build_messages(_replan_state(), domain, 6)
    user = msgs[1].content
    assert "Unsupported: '186 min' (closest K1=124.0)." in user
    assert "<feedback>" in user and "revision 2" in user
    assert "dataset q1 (incidents_by_line: 1 rows" in user
    assert "hello there" in user and "Question: " + QUESTION in user
    assert "incidents_by_line" in msgs[0].content  # catalogue in the system part
    assert "{" + "question}" not in user and "{persona}" not in msgs[0].content


def test_first_pass_prompt_has_no_feedback_block(domain) -> None:
    user = build_messages(initial_state("r1", QUESTION), domain, 6)[1].content
    assert "<feedback>" not in user and "revision" not in user


async def test_replan_can_redraft_and_cannot_reuse_ids(domain) -> None:
    st = _replan_state()
    redraft = {"action": "redraft", "steps": [], "rationale": "Evidence has the number."}
    out, _ = await _run(domain, [redraft], st)
    assert out.plan.action == "redraft" and out.plan.steps == [] and not out.fallback

    st = _replan_state()
    st["steps"] = [ToolStep(iteration=1, step_id="q1", tool="query_records", ok=True, summary="x")]
    reuse = _good_plan()
    out, _ = await _run(domain, [reuse, reuse], st)
    assert out.fallback and "already used" in (out.reason or "")


async def test_step_budget_shrinks_with_tool_calls_used(domain) -> None:
    st = initial_state("r1", QUESTION)
    st["tool_calls_total"] = domain.pack.agent.max_tool_calls - 1
    llm = FakeLLM(json_responses=[_good_plan(), _good_plan()])
    out = await plan_node(st, PlanDeps(llm, domain))
    assert out.fallback  # 3 steps > 1 remaining
    assert "At most 1 steps" in llm.calls[0]["messages"][0].content


def test_fallback_plan_step_id_avoids_ids_used_in_earlier_iterations(domain):
    assert fallback_plan("why did it stop?", domain).steps[0].id == "s1"
    plan = fallback_plan("why did it stop?", domain, frozenset({"s1", "s2"}))
    assert plan.steps[0].id == "s3"
