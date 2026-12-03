"""Computed confidence (ARCHITECTURE section 7.5). Pure: never self-reported by the model."""

from app.agent.critic.refs import extract_markers
from app.agent.state import Confidence, ConfidenceComponents, CriticReport, Evidence
from app.ai.rag import band_for, retrieval_score

WEIGHTS = {"retrieval": 0.35, "data": 0.25, "critic": 0.40}
REVISION_FACTOR = 0.9
FAIL_CAP = 0.35
MISSING_CITATION_FACTOR = 0.8


def _retrieval(
    evidence: Evidence, cited: list[str], min_sim: float, strong_sim: float
) -> tuple[float | None, float | None]:
    """(r, s_bar). Cited chunks, else the top 3 retrieved; no search at all -> n/a."""
    pool = [evidence.chunks[r] for r in cited if r in evidence.chunks]
    if not pool:
        pool = sorted(evidence.chunks.values(), key=lambda c: -c.similarity)[:3]
    if not pool:
        return (0.0, None) if evidence.searched else (None, None)
    s_bar = sum(c.similarity for c in pool) / len(pool)
    return retrieval_score(s_bar, min_similarity=min_sim, strong_similarity=strong_sim), s_bar


def _data(evidence: Evidence, cited_data: bool) -> float | None:
    if not evidence.datasets:
        return None
    if not evidence.has_rows:
        return 0.0
    return 1.0 if cited_data else 0.5


def _critic(report: CriticReport | None) -> float | None:
    if report is None:
        return None
    # No numbers stated -> nothing to disprove (ratio 1.0); the formula's max(1, n) only guards /0.
    ratio = report.numbers_verified / report.numbers_checked if report.numbers_checked else 1.0
    c = ratio * (0.0 if report.invalid_refs else 1.0)
    return c * (MISSING_CITATION_FACTOR if report.missing_citations else 1.0)


def _explain(
    report: CriticReport | None, s_bar: float | None, revisions: int, unverified: bool
) -> str:
    parts: list[str] = []
    if report is not None and report.numbers_checked:
        parts.append(f"{report.numbers_verified}/{report.numbers_checked} numbers verified")
    if s_bar is not None:
        parts.append(f"sources {s_bar:.2f} avg similarity")
    if revisions:
        parts.append(f"{revisions} revision{'s' if revisions != 1 else ''}")
    if unverified:
        parts.append("unverified")
    return " · ".join(parts) or "no checkable evidence"


def compute_confidence(
    *,
    answer: str,
    evidence: Evidence,
    report: CriticReport | None,
    draft_version: int,
    min_similarity: float,
    strong_similarity: float,
    refused: bool = False,
) -> Confidence:
    markers = extract_markers(answer)
    revisions = max(0, draft_version - 1)
    r, s_bar = _retrieval(evidence, markers.s, min_similarity, strong_similarity)
    if refused:
        return Confidence(
            score=0.0,
            band="low",
            components=ConfidenceComponents(retrieval=r, data=None, critic=None),
            revisions=revisions,
            unverified_cap=False,
            explanation="refused: not enough evidence",
        )
    d = _data(evidence, bool(markers.r or markers.k))
    c = _critic(report)
    comps = {"retrieval": r, "data": d, "critic": c}
    applicable = {k: v for k, v in comps.items() if v is not None}
    total_w = sum(WEIGHTS[k] for k in applicable)
    raw = sum(WEIGHTS[k] * v for k, v in applicable.items()) / total_w if total_w else 0.0
    score = raw * REVISION_FACTOR**revisions
    failed = report is not None and report.verdict == "fail"
    if failed:
        score = min(score, FAIL_CAP)
    score = round(min(1.0, max(0.0, score)), 3)
    band = band_for(score)
    return Confidence(
        score=score,
        band="high" if band == "high" else "medium" if band == "medium" else "low",
        components=ConfidenceComponents(
            retrieval=None if r is None else round(r, 3),
            data=d,
            critic=None if c is None else round(c, 3),
        ),
        revisions=revisions,
        unverified_cap=failed,
        explanation=_explain(report, s_bar, revisions, failed),
    )
