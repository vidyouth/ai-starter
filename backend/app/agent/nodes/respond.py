"""Respond node (ARCHITECTURE sections 7.4-7.5): no LLM. Turns the last draft into a FinalAnswer.

- Unknown markers ([S9], [R:nope], [K7]) are stripped from the answer text, like rag does.
- citations: only the S refs actually used in the answer. data_refs: R refs actually used, with
  entity and label resolved from the evidence row via the pack's entity templates. stats: K refs
  used.
- confidence: `compute_confidence` over the stripped answer and the critic report. A "fail"
  verdict (give_up) yields unverified_cap=True and the score cap.
- A `notice(give_up)` is emitted when the critic gave up.

The `final` SSE event also needs latency, first-token time, usage and demo_replay, which only the
run wrapper knows (same split as the refuse node). `final_event_fields` returns everything the
node knows (including `iterations`) as FinalEvent kwargs; the wrapper adds the rest.
The node returns {"final": FinalAnswer} only.
"""

import re
from dataclasses import dataclass
from typing import Any

from app.agent.confidence import compute_confidence
from app.agent.critic.refs import _parse_body, extract_markers
from app.agent.events import NoticeEvent
from app.agent.nodes.tools import Emit
from app.agent.state import AgentState, Citation, DataRef, Evidence, FinalAnswer
from app.ai.rag import citation_dict
from app.domain.loader import LoadedDomain

_BRACKET = re.compile(r"([ \t]*)\[([^\[\]\n]*)\]")


@dataclass(frozen=True)
class RespondDeps:
    domain: LoadedDomain
    emit: Emit


def _known(kind: str, ref: str, evidence: Evidence) -> bool:
    if kind == "S":
        return ref in evidence.chunks
    if kind == "K":
        return ref in evidence.stats
    return ref in evidence.rows


def strip_unknown_markers(answer: str, evidence: Evidence) -> str:
    """Drop marker refs that point at nothing in the evidence; keep the valid ones of a group."""

    def fix(m: re.Match[str]) -> str:
        space, body = m.group(1), m.group(2)
        parsed = _parse_body(body)
        if parsed is None:
            return m.group(0)
        kept = [(k, r) for k, r in parsed if _known(k, r, evidence)]
        if len(kept) == len(parsed):
            return m.group(0)
        if not kept:
            return ""
        return f"{space}[{', '.join(f'R:{r}' if k == 'R' else r for k, r in kept)}]"

    return _BRACKET.sub(fix, answer)


def resolve_data_ref(ref: DataRef, domain: LoadedDomain) -> DataRef:
    """Copy of the row with entity and label from the first entity whose id_pattern matches."""
    for ent in domain.pack.entities:
        if re.fullmatch(ent.id_pattern, ref.record_id):
            try:
                label = ent.label_template.format_map(ref.fields)
            except (KeyError, IndexError, ValueError):
                label = ref.label
            return ref.model_copy(update={"entity": ent.name, "label": label})
    return ref.model_copy()


async def respond_node(state: AgentState, deps: RespondDeps) -> dict[str, Any]:
    evidence = state["evidence"]
    report = state["critic"]
    answer = strip_unknown_markers(state["draft"], evidence)
    markers = extract_markers(answer)

    retrieval = deps.domain.pack.agent.retrieval
    confidence = compute_confidence(
        answer=answer,
        evidence=evidence,
        report=report,
        draft_version=state["draft_version"],
        min_similarity=retrieval.min_similarity,
        strong_similarity=retrieval.strong_similarity,
    )
    if report is not None and report.action == "give_up":
        deps.emit(
            NoticeEvent,
            level="warning",
            code="give_up",
            message="The verifier could not confirm every number after "
            f"{report.iteration} attempt{'s' if report.iteration != 1 else ''}; "
            "the answer is marked unverified.",
        )
    final = FinalAnswer(
        answer=answer,
        citations=[Citation(**citation_dict(evidence.chunks[r])) for r in markers.s],
        data_refs=[resolve_data_ref(evidence.rows[r], deps.domain) for r in markers.r],
        stats=[evidence.stats[r] for r in markers.k],
        confidence=confidence,
        critic=report,
    )
    return {"final": final}


def final_event_fields(state: AgentState, final: FinalAnswer) -> dict[str, Any]:
    """FinalEvent kwargs known to the graph. The wrapper adds latency_ms, first_token_ms,
    demo_replay and usage. draft_version is not a FinalEvent field; it lives in
    final.confidence.revisions (= draft_version - 1)."""
    dump = final.model_dump(mode="json")
    return {
        "answer": dump["answer"],
        "refused": dump["refused"],
        "refusal_reason": dump["refusal_reason"],
        "citations": dump["citations"],
        "data_refs": dump["data_refs"],
        "stats": dump["stats"],
        "confidence": dump["confidence"],
        "critic": dump["critic"],
        "iterations": state["iteration"],
    }
