"""T45: critic node and respond node over hand-built state (no LLM, no network)."""

from typing import Any
from uuid import uuid4

import pytest

from app.agent.events import CriticEvent, NoticeEvent, SseEnvelope
from app.agent.nodes.critic import CriticDeps, critic_node
from app.agent.nodes.respond import (
    RespondDeps,
    final_event_fields,
    respond_node,
    strip_unknown_markers,
)
from app.agent.state import AgentState, Evidence, initial_state
from app.ai.tools.schemas import ComputeStatsResult, QueryRecordsResult, RetrievedChunk
from app.api.schemas import ChatOptions
from app.domain.loader import load_domain

RID = "INC-1042"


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


def chunk(ref: str, sim: float = 0.8) -> RetrievedChunk:
    return RetrievedChunk(
        ref=ref,
        chunk_id=uuid4(),
        doc_id=uuid4(),
        doc_title="Doc " + ref,
        doc_slug="doc-" + ref.lower(),
        page=1,
        heading_path=["H"],
        content="Some passage text for " + ref,
        similarity=sim,
    )


def make_evidence() -> Evidence:
    ev = Evidence()
    ev.chunks["S1"] = chunk("S1")
    ev.chunks["S2"] = chunk("S2", 0.7)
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
            columns=["id", "failure_code"],
            rows=[{"id": RID, "failure_code": "F-07"}],
            row_count=1,
            truncated=False,
            id_column="id",
        )
    )
    return ev


def make_state(draft: str, **over: Any) -> AgentState:
    s = initial_state("r1", "How much downtime?")
    s["evidence"] = make_evidence()
    s["draft"] = draft
    s.update(over)  # type: ignore[typeddict-item]
    return s


# ---------- critic node ----------


async def test_critic_pass_accepts_and_emits(domain):
    ev = Events()
    out = await critic_node(make_state("Downtime was 124 min [K1]."), CriticDeps(domain, ev))
    assert set(out) == {"critic", "critic_feedback"}
    assert out["critic"].verdict == "pass" and out["critic"].action == "accept"
    assert out["critic_feedback"] is None
    [fields] = ev.of(CriticEvent)
    assert fields["report"] is out["critic"]


async def test_critic_fail_replans_with_feedback(domain):
    out = await critic_node(make_state("Downtime was 186 min [K1]."), CriticDeps(domain, Events()))
    assert out["critic"].verdict == "fail" and out["critic"].action == "replan"
    assert "186" in (out["critic_feedback"] or "")


async def test_critic_gives_up_at_max_iterations(domain):
    limit = domain.pack.agent.max_iterations
    out = await critic_node(
        make_state("Downtime was 186 min [K1].", iteration=limit), CriticDeps(domain, Events())
    )
    assert out["critic"].action == "give_up"
    assert out["critic_feedback"] is None


async def test_critic_off_is_observe_only(domain):
    state = make_state("Downtime was 186 min [K1].", options=ChatOptions(critic=False))
    ev = Events()
    out = await critic_node(state, CriticDeps(domain, ev))
    assert out["critic"].enforced is False
    assert out["critic"].verdict == "fail"  # still scored
    assert out["critic"].action == "accept"  # but never loops
    assert out["critic_feedback"] is None
    assert len(ev.of(CriticEvent)) == 1


# ---------- respond node ----------


async def respond(domain, draft: str, report=None, **over: Any):
    state = make_state(draft, **over)
    if report is None:
        out = await critic_node(state, CriticDeps(domain, Events()))
        state["critic"] = out["critic"]
    else:
        state["critic"] = report
    ev = Events()
    out = await respond_node(state, RespondDeps(domain, ev))
    return state, out["final"], ev


async def test_citations_only_cite_used_s_refs(domain):
    _, final, _ = await respond(domain, "Downtime was 124 min [K1], per the manual [S2].")
    assert [c.ref for c in final.citations] == ["S2"]
    assert final.citations[0].doc_title == "Doc S2"


async def test_unknown_markers_are_stripped(domain):
    _, final, _ = await respond(domain, "Seen [S1, S9] and [S8] and [K7] and [R:INC-0000].")
    assert final.answer == "Seen [S1] and and and."
    assert [c.ref for c in final.citations] == ["S1"]
    assert final.data_refs == [] and final.stats == []


async def test_data_refs_resolve_label_via_pack_template(domain):
    ent = next(e for e in domain.pack.entities if e.name == "incident")
    expected = ent.label_template.format_map({"id": RID, "failure_code": "F-07"})
    _, final, _ = await respond(domain, f"See [R:{RID}] and downtime 124 min [K1].")
    [ref] = final.data_refs
    assert ref.ref == f"R:{RID}" and ref.entity == "incident"
    assert ref.label == expected != RID
    assert ref.dataset == "q1" and ref.fields["failure_code"] == "F-07"
    assert [s.ref for s in final.stats] == ["K1"]


async def test_clean_answer_has_confidence_and_no_cap(domain):
    state, final, ev = await respond(domain, "Downtime was 124 min [K1] [S1].")
    assert final.confidence is not None
    assert final.confidence.unverified_cap is False
    assert final.critic is state["critic"]
    assert ev.of(NoticeEvent) == []
    fields = final_event_fields(state, final)
    assert fields["iterations"] == 1
    assert fields["citations"][0]["ref"] == "S1"


async def test_give_up_sets_unverified_cap(domain):
    limit = domain.pack.agent.max_iterations
    state, final, ev = await respond(
        domain, "Downtime was 186 min [K1] [S1].", iteration=limit, draft_version=limit
    )
    assert state["critic"].action == "give_up"
    assert final.confidence is not None
    assert final.confidence.unverified_cap is True
    assert final.confidence.score <= 0.35
    assert [n["code"] for n in ev.of(NoticeEvent)] == ["give_up"]
    assert final.critic is not None and final.critic.mismatches


async def test_critic_off_still_reports_unenforced(domain):
    _, final, ev = await respond(
        domain, "Downtime was 186 min [K1].", options=ChatOptions(critic=False)
    )
    assert final.critic is not None and final.critic.enforced is False
    assert ev.of(NoticeEvent) == []  # accepted, not given up


def test_strip_keeps_plain_brackets():
    out = strip_unknown_markers("Note [see above] and [S1] [S5].", make_evidence())
    assert out == "Note [see above] and [S1]."
