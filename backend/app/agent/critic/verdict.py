"""Critic verdict, action and replan feedback (ARCHITECTURE section 7.4 steps 6-7). Pure functions.

`run_critic` is the whole deterministic critic: refs (T40 refs.py) + numbers (T40 numbers.py) +
verdict + action + feedback. The graph node only calls this and routes on `report.action`.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from app.agent.critic.numbers import check_numbers, extract_numbers, normalise
from app.agent.critic.refs import extract_markers, invalid_refs, missing_citations
from app.agent.state import CriticReport, Evidence, NumberMismatch

DEFAULT_MAX_ITERATIONS = 3
MAX_LISTED = 5  # mismatches spelled out in the feedback; the rest are counted

Action = Literal["accept", "replan", "give_up"]


@dataclass(frozen=True)
class CriticOutcome:
    report: CriticReport
    feedback: str | None  # None unless the action is "replan"


def decide_action(
    verdict: str, iteration: int, max_iterations: int, *, enforced: bool = True
) -> Action:
    """pass -> accept; fail below the limit -> replan; fail at the limit -> give_up.
    Observe-only mode (enforced=False) always routes to respond, i.e. accept."""
    if verdict == "pass" or not enforced:
        return "accept"
    return "replan" if iteration < max_iterations else "give_up"


def _describe(m: NumberMismatch) -> str:
    if m.closest_ref is not None and m.closest_value is not None:
        return f"'{m.value}' (closest {m.closest_ref}={m.closest_value:.1f})"
    return f"'{m.value}' (no similar value in the evidence)"


def build_feedback(
    mismatches: Iterable[NumberMismatch],
    bad_refs: Iterable[str] = (),
    missing: bool = False,
) -> str | None:
    """Planner-facing text. Example: "Unsupported: '186 min' (closest K1=124.0). Either call a
    tool that produces it or use the evidence value." Returns None when nothing is wrong."""
    ms = list(mismatches)
    refs = list(bad_refs)
    parts: list[str] = []
    if ms:
        listed = ", ".join(_describe(m) for m in ms[:MAX_LISTED])
        more = f" and {len(ms) - MAX_LISTED} more" if len(ms) > MAX_LISTED else ""
        parts.append(
            f"Unsupported: {listed}{more}. "
            "Either call a tool that produces it or use the evidence value."
        )
    if refs:
        parts.append(
            f"Unknown references: {', '.join(refs)}. Cite only references present in the evidence."
        )
    if missing:
        parts.append("Numbers were stated without any citation. Cite the source of every number.")
    return " ".join(parts) if parts else None


def run_critic(
    draft: str,
    evidence: Evidence,
    *,
    iteration: int,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
    question: str = "",
    id_patterns: Iterable[str] = (),
    enforced: bool = True,
) -> CriticOutcome:
    patterns = list(id_patterns)
    markers = extract_markers(draft)
    bad_refs = invalid_refs(markers, evidence)
    check = check_numbers(draft, evidence, question=question, id_patterns=patterns)
    found = len(
        extract_numbers(
            normalise(draft).text,
            id_patterns=patterns,
            evidence_ids=list(evidence.rows) + list(evidence.stats),
        )
    )
    missing = missing_citations(markers, found)
    verdict: Literal["pass", "fail"] = (
        "fail" if (check.mismatches or bad_refs or missing) else "pass"
    )
    action = decide_action(verdict, iteration, max_iterations, enforced=enforced)
    report = CriticReport(
        iteration=iteration,
        verdict=verdict,
        numbers_checked=check.checked,
        numbers_verified=check.verified,
        mismatches=check.mismatches,
        invalid_refs=bad_refs,
        missing_citations=missing,
        action=action,
        enforced=enforced,
    )
    feedback = build_feedback(check.mismatches, bad_refs, missing) if action == "replan" else None
    return CriticOutcome(report=report, feedback=feedback)
