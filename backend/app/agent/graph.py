"""LangGraph wiring (ARCHITECTURE section 7.1): plan -> tools -> gate -> draft -> critic -> respond.

    START -> plan -> tools -> gate -> draft -> critic -> respond -> END
    plan --redraft--> draft            (the planner skips the tools on a revision)
    gate --weak evidence--> refuse -> END
    critic --replan--> revise -> plan  (revise bumps iteration and draft_version)


Event plumbing. Every event goes through ONE channel: the LangGraph stream writer. Nodes receive
`emit` (below) which writes `{"type": <event name>, **fields}`; the draft node's tokens come from
the LLM client through the same writer. A single ordered channel is what keeps `node_end(draft)`
behind the last token, which two separate queues could not guarantee. The runner turns each
payload into a typed event and adds run_id, seq and ts.

State ownership: nodes return partial updates; this module owns `iteration` and `draft_version`
(bumped only by the internal `revise` node, which also emits `draft_reset` and archives the
rejected draft in `rejected_drafts`). `revise` is not a visible node: it emits no node_start/end.
"""

import operator
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from app.agent.events import (
    DraftResetEvent,
    FinalEvent,
    NodeEndEvent,
    NodeName,
    NodeStartEvent,
    PlanEvent,
    SseEnvelope,
)
from app.agent.nodes.critic import CriticDeps, critic_node
from app.agent.nodes.draft import DraftDeps, draft_node
from app.agent.nodes.gate import evaluate_gate
from app.agent.nodes.plan import PlanDeps, plan_node
from app.agent.nodes.refuse import RefuseDeps, refuse_node
from app.agent.nodes.respond import RespondDeps, final_event_fields, respond_node
from app.agent.nodes.tools import ToolsDeps, tools_node
from app.agent.state import AgentState, CriticReport
from app.ai.base import Embedder, LLMClient
from app.ai.tools.search_docs import ChunkSearcher
from app.domain.loader import LoadedDomain
from app.services.records import ReadOnlyRunner

RECURSION_LIMIT = 25

NodeFn = Callable[[Any], Awaitable[dict[str, Any]]]


class GraphState(AgentState):
    """AgentState plus the drafts the critic rejected (appended by `revise`)."""

    rejected_drafts: Annotated[list[str], operator.add]


class ToolFailure(Exception):
    """Every tool step of an iteration failed (API.md: stream error `tool_error`)."""


@dataclass(frozen=True)
class GraphDeps:
    llm: LLMClient
    domain: LoadedDomain
    searcher: ChunkSearcher
    embedder: Embedder
    records: ReadOnlyRunner
    allow_fault_injection: bool = False
    tool_timeout_s: float = 10.0
    now: Callable[[], datetime] | None = None


def emit(cls: type[SseEnvelope], /, **fields: Any) -> None:
    """Event sink handed to the nodes: write to the LangGraph stream writer (custom mode)."""
    get_stream_writer()({"type": cls.event, **fields})


# ---------- routing (pure) ----------


def route_after_plan(state: AgentState) -> str:
    plan = state["plan"]
    return "draft" if plan is not None and plan.action == "redraft" else "tools"


def route_after_gate(state: AgentState, domain: LoadedDomain) -> str:
    gate = evaluate_gate(
        state["evidence"], min_similarity=domain.pack.agent.retrieval.min_similarity
    )
    return gate.route


def route_after_critic(state: AgentState, max_iterations: int) -> str:
    report = state["critic"]
    if report is not None and report.action == "replan" and state["iteration"] < max_iterations:
        return "revise"
    return "respond"


def reset_reason(report: CriticReport | None) -> str:
    """Short human reason for the draft_reset event, e.g. "critic: 1 unsupported number"."""
    if report is None:
        return "critic: draft rejected"
    parts: list[str] = []
    n = len(report.mismatches)
    if n:
        parts.append(f"{n} unsupported number{'s' if n != 1 else ''}")
    m = len(report.invalid_refs)
    if m:
        parts.append(f"{m} invalid reference{'s' if m != 1 else ''}")
    if report.missing_citations:
        parts.append("missing citations")
    return "critic: " + (", ".join(parts) or "draft rejected")


# ---------- node wrappers ----------


def _visible(name: NodeName, fn: NodeFn) -> NodeFn:
    """node_start / node_end (with duration_ms) around a node. No node_end on failure: the run
    wrapper reports the error instead."""

    async def run(state: Any) -> dict[str, Any]:
        iteration = state["iteration"]
        emit(NodeStartEvent, node=name, iteration=iteration)
        t0 = time.monotonic()
        update = await fn(state)
        emit(
            NodeEndEvent,
            node=name,
            iteration=iteration,
            duration_ms=int((time.monotonic() - t0) * 1000),
        )
        return update

    return run


def build_graph(deps: GraphDeps) -> Any:
    """Compile the agent graph. Cheap (no I/O); the runner builds one per run so the injected
    LLM can be a per-run usage tracker."""
    domain = deps.domain
    max_iterations = domain.pack.agent.max_iterations
    plan_deps = PlanDeps(llm=deps.llm, domain=domain)
    tools_deps = ToolsDeps(
        runner=deps.records,
        searcher=deps.searcher,
        embedder=deps.embedder,
        domain=domain,
        emit=emit,
        tool_timeout_s=deps.tool_timeout_s,
        now=deps.now,
    )
    draft_deps = DraftDeps(
        llm=deps.llm,
        domain=domain,
        emit=emit,
        allow_fault_injection=deps.allow_fault_injection,
    )
    critic_deps = CriticDeps(domain=domain, emit=emit)
    respond_deps = RespondDeps(domain=domain, emit=emit)
    refuse_deps = RefuseDeps(domain=domain, emit=emit)

    async def plan(state: GraphState) -> dict[str, Any]:
        outcome = await plan_node(state, plan_deps)
        emit(PlanEvent, iteration=state["iteration"], plan=outcome.plan)
        return {"plan": outcome.plan}

    async def tools(state: GraphState) -> dict[str, Any]:
        update = await tools_node(state, tools_deps)
        new_steps = update["steps"]
        if new_steps and not any(s.ok for s in new_steps):
            raise ToolFailure(
                "every tool step failed: "
                + "; ".join(f"{s.step_id}: {s.error}" for s in new_steps[:3])
            )
        return update

    async def gate(state: GraphState) -> dict[str, Any]:
        return {}  # the decision is route_after_gate; the node only brackets it with events

    async def draft(state: GraphState) -> dict[str, Any]:
        return await draft_node(state, draft_deps)

    async def critic(state: GraphState) -> dict[str, Any]:
        return await critic_node(state, critic_deps)

    async def respond(state: GraphState) -> dict[str, Any]:
        update = await respond_node(state, respond_deps)
        final = update["final"]
        emit(FinalEvent, **final_event_fields(state, final))
        return update

    async def refuse(state: GraphState) -> dict[str, Any]:
        update = await refuse_node(state, refuse_deps)
        emit(FinalEvent, **final_event_fields(state, update["final"]))
        return update

    async def revise(state: GraphState) -> dict[str, Any]:
        version = state["draft_version"] + 1
        emit(DraftResetEvent, draft_version=version, reason=reset_reason(state["critic"]))
        return {
            "iteration": state["iteration"] + 1,
            "draft_version": version,
            "rejected_drafts": [state["draft"]],
            "draft": "",
        }

    g = StateGraph(GraphState)
    g.add_node("plan", _visible("plan", plan))
    g.add_node("tools", _visible("tools", tools))
    g.add_node("gate", _visible("gate", gate))
    g.add_node("draft", _visible("draft", draft))
    g.add_node("critic", _visible("critic", critic))
    g.add_node("respond", _visible("respond", respond))
    g.add_node("refuse", _visible("refuse", refuse))
    g.add_node("revise", revise)

    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", route_after_plan, {"tools": "tools", "draft": "draft"})
    g.add_edge("tools", "gate")
    g.add_conditional_edges(
        "gate",
        lambda s: route_after_gate(s, domain),
        {"draft": "draft", "refuse": "refuse"},
    )
    g.add_edge("draft", "critic")
    g.add_conditional_edges(
        "critic",
        lambda s: route_after_critic(s, max_iterations),
        {"revise": "revise", "respond": "respond"},
    )
    g.add_edge("revise", "plan")
    g.add_edge("respond", END)
    g.add_edge("refuse", END)
    return g.compile()
