"""Refuse node (ARCHITECTURE section 7.3): no LLM. Streams the domain refusal text, naming the
nearest sources (titles only), and produces a refused FinalAnswer (score 0, band low).

The `final` SSE event (latency, usage) is emitted by the run wrapper, not here.
"""

from dataclasses import dataclass
from typing import Any

from app.agent.events import TokenEvent
from app.agent.nodes.tools import Emit
from app.agent.state import AgentState, Confidence, ConfidenceComponents, FinalAnswer
from app.ai.rag import render_refusal
from app.domain.loader import LoadedDomain

NEAREST_SOURCES = 3


@dataclass(frozen=True)
class RefuseDeps:
    domain: LoadedDomain
    emit: Emit


def refusal_text(state: AgentState, domain: LoadedDomain) -> str:
    titles = state["evidence"].nearest_sources[:NEAREST_SOURCES]
    return render_refusal(domain.prompts["refusal"], titles)


def _lines(text: str) -> list[str]:
    return text.splitlines(keepends=True)


async def refuse_node(state: AgentState, deps: RefuseDeps) -> dict[str, Any]:
    text = refusal_text(state, deps.domain)
    version = state["draft_version"]
    for piece in _lines(text):
        deps.emit(TokenEvent, text=piece, draft_version=version)
    final = FinalAnswer(
        answer=text,
        refused=True,
        refusal_reason="weak_evidence",
        confidence=Confidence(
            score=0.0,
            band="low",
            components=ConfidenceComponents(retrieval=0.0, data=None, critic=None),
            revisions=0,
            unverified_cap=False,
            explanation="refused: weak evidence",
        ),
    )
    return {"final": final, "draft": text}
