"""T44: draft node with FakeLLM (no network): token emission only from the draft call, evidence
numbers only in the prompt, fault injection on v1 only, forbidden_option when the flag is off."""

import re
from typing import Any
from uuid import uuid4

import pytest
from langgraph.graph import END, START, StateGraph

from app.agent.events import NoticeEvent, SseEnvelope
from app.agent.nodes.draft import (
    DraftDeps,
    ForbiddenOptionError,
    build_messages,
    check_options,
    draft_node,
    inject_fault,
)
from app.agent.nodes.plan import PlanDeps, plan_node
from app.agent.state import AgentState, Evidence, initial_state
from app.ai.base import LLMError, Message, Usage
from app.ai.client import BaseLLM
from app.ai.fake import FakeLLM
from app.ai.tools.schemas import (
    ComputeStatsResult,
    QueryRecordsResult,
    RetrievedChunk,
    StatGroup,
)
from app.api.schemas import ChatOptions
from app.domain.loader import load_domain

QUESTION = "What is the total downtime and the sealing speed spec?"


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


class SpyLLM(FakeLLM):
    """FakeLLM that also records the `emit` flag of every stream call."""

    def __init__(self, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        self.emit_flags: list[bool] = []

    async def stream_text(self, messages, *, tier, purpose, emit: bool = False, **kw):  # type: ignore[override]
        self.emit_flags.append(emit)
        async for d in super().stream_text(messages, tier=tier, purpose=purpose, emit=emit, **kw):
            yield d


def make_evidence() -> Evidence:
    ev = Evidence()
    ev.chunks["S1"] = RetrievedChunk(
        ref="S1",
        chunk_id=uuid4(),
        doc_id=uuid4(),
        doc_title="Manual",
        doc_slug="manual",
        page=3,
        heading_path=["Sealing"],
        content="Sealing speed must stay at 7.1 mm/s.",
        similarity=0.8,
    )
    ev.stats["K1"] = ComputeStatsResult(
        ref="K1",
        op="sum",
        dataset="q1",
        column="downtime_min",
        group_by=None,
        value=124.0,
        groups=None,
        n=9,
        unit="min",
        description="total downtime_min",
    )
    ev.add_dataset(
        QueryRecordsResult(
            dataset="q1",
            query_name="incidents",
            columns=["id", "downtime_min"],
            rows=[{"id": "INC-7", "downtime_min": 31}],
            row_count=1,
            truncated=False,
            id_column="id",
        )
    )
    return ev


def make_state(**over: Any) -> AgentState:
    s = initial_state("r1", QUESTION)
    s["evidence"] = make_evidence()
    s.update(over)  # type: ignore[typeddict-item]
    return s


def deps(domain, llm, events=None, allow=False) -> DraftDeps:
    return DraftDeps(llm, domain, events or Events(), allow_fault_injection=allow)


def user_text(llm: FakeLLM, i: int = 0) -> str:
    return llm.calls[i]["messages"][1].content


def numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text))


# ---------- basics ----------


async def test_draft_streams_from_main_tier_with_emit(domain):
    llm = SpyLLM(texts=["Total downtime is 124.0 min [K1]."])
    out = await draft_node(make_state(), deps(domain, llm))
    assert out == {"draft": "Total downtime is 124.0 min [K1]."}
    [call] = llm.calls
    assert (call["kind"], call["purpose"], call["tier"]) == ("stream", "draft", "main")
    assert llm.emit_flags == [True]


async def test_empty_draft_raises(domain):
    llm = FakeLLM(texts=["   "])
    with pytest.raises(LLMError) as e:
        await draft_node(make_state(), deps(domain, llm))
    assert e.value.code == "invalid_output"


# ---------- tokens only from the draft ----------


async def test_planner_makes_no_stream_call_draft_streams_with_emit(domain):
    plan = {
        "action": "execute",
        "rationale": "docs",
        "steps": [{"id": "s1", "tool": "search_docs", "args": {"query": "sealing speed"}}],
    }
    llm = SpyLLM(texts=["answer [S1]"], json_responses=[plan])
    await plan_node(initial_state("r1", QUESTION), PlanDeps(llm, domain))
    assert llm.emit_flags == []  # planner: complete_json only, never streams
    await draft_node(make_state(), deps(domain, llm))
    assert llm.emit_flags == [True]


class _Scripted(BaseLLM):
    provider = "gemini"

    async def _stream_once(self, messages, model, temperature, max_tokens, usage: Usage):
        for piece in ("Hello ", "world [S1]"):
            yield piece

    async def _json_once(self, messages, schema, model, temperature, usage) -> str:
        return '{"action":"redraft","steps":[],"rationale":"r"}'

    def _classify(self, exc: Exception) -> LLMError:
        return LLMError("provider_error", str(exc))


async def test_real_client_writes_tokens_to_stream_writer_only_for_draft(domain):
    llm = _Scripted(model="m", model_cheap="c")
    events = Events()

    async def draft(state: AgentState) -> dict[str, Any]:
        return await draft_node(state, deps(domain, llm, events))

    async def other(state: AgentState) -> dict[str, Any]:
        # a non-draft streaming call (emit default False) must not reach the writer
        async for _ in llm.stream_text(
            [Message(role="user", content="x")], tier="cheap", purpose="p"
        ):
            pass
        await llm.complete_json([Message(role="user", content="x")], _Plan, purpose="plan")
        return {}

    g = StateGraph(AgentState)
    g.add_node("other", other)
    g.add_node("draft", draft)
    g.add_edge(START, "other")
    g.add_edge("other", "draft")
    g.add_edge("draft", END)
    chunks = [c async for c in g.compile().astream(make_state(), stream_mode="custom")]
    assert [c["text"] for c in chunks] == ["Hello ", "world [S1]"]
    assert all(c["type"] == "token" for c in chunks)


from pydantic import BaseModel  # noqa: E402


class _Plan(BaseModel):
    action: str
    steps: list[str]
    rationale: str


# ---------- prompt contents ----------


async def test_prompt_contains_only_evidence_numbers(domain):
    llm = FakeLLM(texts=["ok [K1]"])
    await draft_node(make_state(), deps(domain, llm))
    system = llm.calls[0]["messages"][0].content
    user = user_text(llm)
    assert "[S1]" in user and "[R:INC-7]" in user and "[K1]" in user
    allowed = numbers(make_evidence().render()) | numbers(QUESTION) | {"1"}  # {"1"}: "Question"
    assert numbers(user) <= allowed
    assert "1.5" not in user and "186" not in user
    assert "revised draft" not in system  # v1 has no revision note


async def test_revision_gets_critic_feedback_and_real_evidence(domain):
    llm = FakeLLM(texts=["fixed [K1]"])
    fb = "Unsupported: '186 min' (closest K1=124.0). Use the evidence value."
    state = make_state(draft_version=2, iteration=2, critic_feedback=fb)
    state["options"] = ChatOptions(fault_injection=True)
    events = Events()
    await draft_node(state, deps(domain, llm, events, allow=True))
    assert fb in llm.calls[0]["messages"][0].content
    assert "revised draft" in llm.calls[0]["messages"][0].content
    assert "[K1] total downtime_min: 124.0 min" in user_text(llm)
    assert events.of(NoticeEvent) == []  # v2: no injection, no notice


# ---------- fault injection ----------


async def test_fault_injection_changes_k1_for_drafter_on_v1_only(domain):
    state = make_state()
    state["options"] = ChatOptions(fault_injection=True)
    events = Events()
    llm = FakeLLM(texts=["a", "b"])

    await draft_node(state, deps(domain, llm, events, allow=True))
    assert "[K1] total downtime_min: 186.0 min" in user_text(llm, 0)
    assert "124.0" not in user_text(llm, 0)
    [notice] = events.of(NoticeEvent)
    assert notice["code"] == "fault_injected" and notice["level"] == "warning"
    assert state["evidence"].stats["K1"].value == 124.0  # real evidence untouched

    state["draft_version"] = 2
    await draft_node(state, deps(domain, llm, events, allow=True))
    assert "[K1] total downtime_min: 124.0 min" in user_text(llm, 1)
    assert len(events.of(NoticeEvent)) == 1


async def test_fault_injection_corrupts_first_group_of_a_grouped_stat(domain):
    state = make_state()
    state["options"] = ChatOptions(fault_injection=True)
    k1 = state["evidence"].stats["K1"]
    k1.value = None
    k1.groups = [
        StatGroup(key="asset-a", value=100.0, n=3),
        StatGroup(key="asset-b", value=50.0, n=2),
    ]
    events = Events()
    llm = FakeLLM(texts=["a"])

    await draft_node(state, deps(domain, llm, events, allow=True))
    shown = user_text(llm, 0)
    assert "asset-a: 150.0 (n=3)" in shown and "asset-b: 50.0 (n=2)" in shown
    assert "asset-a: 100.0" not in shown
    [notice] = events.of(NoticeEvent)
    assert notice["code"] == "fault_injected"
    assert state["evidence"].stats["K1"].groups[0].value == 100.0  # real evidence untouched


async def test_fault_value_is_not_masked_by_a_derived_evidence_number(domain):
    """Live regression: 925 * 1.5 = 1387.5 was within 1 % of 23 * 60 (a minutes cell), so the
    critic verified the injected value. The injector must pick a value the critic can reject."""
    from decimal import Decimal

    from app.agent.critic.numbers import build_pool, is_match

    state = make_state()
    state["options"] = ChatOptions(fault_injection=True)
    k1 = state["evidence"].stats["K1"]
    k1.value = None
    k1.column = "downtime_min"
    k1.unit = "min"
    k1.groups = [StatGroup(key="asset-a", value=925.0, n=17)]
    state["evidence"].add_dataset(
        QueryRecordsResult(
            dataset="q2",
            query_name="events",
            columns=["id", "downtime_min"],
            rows=[{"id": "E-1", "downtime_min": 23.0}],
            row_count=1,
            truncated=False,
            id_column="id",
        )
    )
    faulty, change = inject_fault(state["evidence"], state["question"])
    assert change is not None
    real, shown = change
    pool = build_pool(state["evidence"], state["question"])
    assert not any(
        is_match(Decimal(str(shown)), k, e.value, hedged=True)
        for k in (0, 1, 2)
        for e in pool.numbers
    )
    assert shown != real


async def test_no_injection_when_option_off(domain):
    llm = FakeLLM(texts=["a"])
    events = Events()
    await draft_node(make_state(), deps(domain, llm, events, allow=True))
    assert "124.0 min" in user_text(llm)
    assert events.of(NoticeEvent) == []


async def test_fault_injection_without_k1_is_a_silent_noop(domain):
    state = make_state()
    state["evidence"].stats.clear()
    state["options"] = ChatOptions(fault_injection=True)
    events = Events()
    await draft_node(state, deps(domain, FakeLLM(texts=["a"]), events, allow=True))
    assert events.of(NoticeEvent) == []


# ---------- forbidden_option ----------


async def test_forbidden_option_when_flag_off(domain):
    state = make_state()
    state["options"] = ChatOptions(fault_injection=True)
    llm = FakeLLM(texts=["a"])
    with pytest.raises(ForbiddenOptionError) as e:
        await draft_node(state, deps(domain, llm, allow=False))
    assert e.value.code == "forbidden_option" and e.value.option == "fault_injection"
    assert llm.calls == []  # nothing was sent to the model


def test_check_options():
    check_options(ChatOptions(), allow_fault_injection=False)
    check_options(ChatOptions(fault_injection=True), allow_fault_injection=True)
    with pytest.raises(ForbiddenOptionError):
        check_options(ChatOptions(fault_injection=True), allow_fault_injection=False)


def test_build_messages_has_no_unfilled_slots(domain):
    msgs = build_messages(make_state(), domain, make_evidence())
    assert not re.search(r"\{[a-z_]+\}", msgs[0].content + msgs[1].content)
