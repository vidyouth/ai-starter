"""Critic node (ARCHITECTURE section 7.4): pure code, no LLM. Runs `run_critic` over the draft,
emits the `critic` event and hands the routing decision to the graph.

Returned state keys (exactly these two; T46 wires them and owns draft_version / draft_reset):
  - "critic": the CriticReport (also the `critic` event payload). `report.action` is the routing
    value for the conditional edge: "accept" and "give_up" go to respond, "replan" goes back to
    the planner.
  - "critic_feedback": mismatch text for the planner when action == "replan", else None (so a
    stale value never leaks into a later draft).
The node does not touch iteration, draft, draft_version or final.

Observe-only: with options.critic=false the report is still computed (evals score it) but is
built with enforced=False, which always routes to "accept".
"""

from dataclasses import dataclass
from typing import Any

from app.agent.critic.verdict import run_critic
from app.agent.events import CriticEvent
from app.agent.nodes.tools import Emit
from app.agent.state import AgentState
from app.domain.loader import LoadedDomain


@dataclass(frozen=True)
class CriticDeps:
    domain: LoadedDomain
    emit: Emit


async def critic_node(state: AgentState, deps: CriticDeps) -> dict[str, Any]:
    pack = deps.domain.pack
    outcome = run_critic(
        state["draft"],
        state["evidence"],
        iteration=state["iteration"],
        max_iterations=pack.agent.max_iterations,
        question=state["question"],
        id_patterns=[e.id_pattern for e in pack.entities],
        enforced=state["options"].critic,
    )
    deps.emit(CriticEvent, report=outcome.report)
    return {"critic": outcome.report, "critic_feedback": outcome.feedback}
