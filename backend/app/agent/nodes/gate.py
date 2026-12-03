"""Gate node (ARCHITECTURE section 7.3): refuse when there is nothing to answer from.

Rule: retrieval is weak (no search ran, or its best similarity is below `min_similarity`) AND no
record rows came back. Either source alone is enough to continue to the draft.
"""

from dataclasses import dataclass

from app.agent.state import AgentState, Evidence
from app.domain.loader import LoadedDomain


@dataclass(frozen=True)
class GateResult:
    passed: bool
    reason: str  # "ok" | "weak_evidence"; the graph routes on `passed`

    @property
    def route(self) -> str:
        return "draft" if self.passed else "refuse"


def evaluate_gate(evidence: Evidence, *, min_similarity: float) -> GateResult:
    best = evidence.max_similarity
    retrieval_weak = not evidence.searched or best is None or best < min_similarity
    if retrieval_weak and not evidence.has_rows:
        return GateResult(False, "weak_evidence")
    return GateResult(True, "ok")


def gate_node(state: AgentState, domain: LoadedDomain) -> GateResult:
    return evaluate_gate(
        state["evidence"], min_similarity=domain.pack.agent.retrieval.min_similarity
    )
