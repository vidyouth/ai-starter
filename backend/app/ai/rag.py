"""Pure RAG logic (no I/O): prompt assembly, marker parsing, citations, retrieval-only confidence.

ARCHITECTURE section 7.5: confidence is computed from retrieval similarity, never self-reported.
"""

import re
from dataclasses import dataclass

from app.ai.base import Message
from app.ai.prompts import load_prompt
from app.ai.tools.schemas import RetrievedChunk

RAG_PROMPT_VERSION = "v1"
EXCERPT_CHARS = 400
_BRACKET = re.compile(r"\[([^\[\]]*)\]")
_REF = re.compile(r"S(\d+)")
_GROUP = re.compile(r"^\s*S\d+(?:\s*[,;]\s*S\d+)*\s*$")
_NEAREST_PLACEHOLDER = "{nearest_sources}"


def format_evidence(chunks: list[RetrievedChunk]) -> str:
    blocks = []
    for c in chunks:
        where = " > ".join([c.doc_title, *c.heading_path])
        blocks.append(f"[{c.ref}] {where}\n{c.content.strip()}")
    return "\n\n".join(blocks)


def build_messages(
    persona: str, history: list[tuple[str, str]], question: str, chunks: list[RetrievedChunk]
) -> list[Message]:
    system = load_prompt("rag_answer", RAG_PROMPT_VERSION).replace("{persona}", persona.strip())
    msgs = [Message(role="system", content=system.strip())]
    msgs += [Message(role=r, content=c) for r, c in history]  # type: ignore[arg-type]
    msgs.append(
        Message(
            role="user",
            content=f"<evidence>\n{format_evidence(chunks)}\n</evidence>\n\nQuestion: {question}",
        )
    )
    return msgs


def markers_used(answer: str) -> list[str]:
    """Refs like 'S2' in order of first use. Accepts [S1], [S1][S2] and [S1, S2]."""
    seen: list[str] = []
    for m in _BRACKET.finditer(answer):
        if _GROUP.match(m.group(1)):
            for r in _REF.finditer(m.group(1)):
                ref = f"S{r.group(1)}"
                if ref not in seen:
                    seen.append(ref)
    return seen


def strip_invalid_markers(answer: str, valid: set[str]) -> str:
    """Remove citation markers that point at no retrieved passage (a hallucinated source)."""

    def fix(m: re.Match[str]) -> str:
        space, body = m.group(1), m.group(2)
        if not _GROUP.match(body):
            return m.group(0)
        refs = [f"S{r.group(1)}" for r in _REF.finditer(body)]
        kept = [r for r in refs if r in valid]
        if len(kept) == len(refs):
            return m.group(0)
        return f"{space}[{', '.join(kept)}]" if kept else ""

    return re.sub(r"([ \t]*)\[([^\[\]]*)\]", fix, answer)


def excerpt(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= EXCERPT_CHARS else flat[: EXCERPT_CHARS - 1].rstrip() + "…"


def citation_dict(c: RetrievedChunk) -> dict:
    return {
        "ref": c.ref,
        "chunk_id": str(c.chunk_id),
        "doc_id": str(c.doc_id),
        "doc_title": c.doc_title,
        "doc_slug": c.doc_slug,
        "page": c.page,
        "heading_path": c.heading_path,
        "excerpt": excerpt(c.content),
        "similarity": round(c.similarity, 4),
    }


def citations_for(answer: str, chunks: list[RetrievedChunk]) -> list[dict]:
    by_ref = {c.ref: c for c in chunks}
    return [citation_dict(by_ref[r]) for r in markers_used(answer) if r in by_ref]


@dataclass(frozen=True)
class RetrievalConfidence:
    score: float
    band: str
    retrieval: float
    explanation: str

    def as_dict(self) -> dict:
        return {
            "score": self.score,
            "band": self.band,
            "components": {"retrieval": self.retrieval, "data": None, "critic": None},
            "revisions": 0,
            "unverified_cap": False,
            "explanation": self.explanation,
        }


def band_for(score: float) -> str:
    return "high" if score >= 0.75 else "medium" if score >= 0.5 else "low"


def retrieval_score(s_bar: float, *, min_similarity: float, strong_similarity: float) -> float:
    """r = clamp((s_bar - min) / (strong - min), 0, 1), rounded to 3 places."""
    span = strong_similarity - min_similarity
    r = 1.0 if span <= 0 else min(1.0, max(0.0, (s_bar - min_similarity) / span))
    return round(r, 3)


def retrieval_confidence(
    chunks: list[RetrievedChunk],
    cited_refs: list[str],
    *,
    min_similarity: float,
    strong_similarity: float,
) -> RetrievalConfidence:
    """r = clamp((s_bar - min) / (strong - min), 0, 1); s_bar = mean similarity of cited chunks,
    or of the top 3 retrieved when none is cited. Retrieval is the only applicable component in
    rag mode, so score = r (weights re-normalise)."""
    by_ref = {c.ref: c for c in chunks}
    pool = [by_ref[r] for r in cited_refs if r in by_ref] or sorted(
        chunks, key=lambda c: -c.similarity
    )[:3]
    if not pool:
        return RetrievalConfidence(0.0, "low", 0.0, "no sources")
    s_bar = sum(c.similarity for c in pool) / len(pool)
    r = retrieval_score(s_bar, min_similarity=min_similarity, strong_similarity=strong_similarity)
    return RetrievalConfidence(
        score=r,
        band=band_for(r),
        retrieval=r,
        explanation=f"sources {s_bar:.2f} avg similarity · retrieval only",
    )


def render_refusal(template: str, nearest_titles: list[str]) -> str:
    """Fill the domain refusal text. The line holding {nearest_sources} is dropped when nothing
    was retrieved, so the text never lists an empty set."""
    if nearest_titles:
        return template.replace(_NEAREST_PLACEHOLDER, ", ".join(nearest_titles)).strip()
    lines = [ln for ln in template.splitlines() if _NEAREST_PLACEHOLDER not in ln]
    return "\n".join(lines).strip()
