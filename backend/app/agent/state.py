"""Agent state and evidence (ARCHITECTURE section 7.2). Pure data: no I/O, no graph wiring.

`Evidence` is the single store the critic, the drafter and the responder read: document chunks by
S-ref, record rows by record id, computed stats by K-ref and whole datasets by plan step id.
Ref numbering is global across a run (a replan continues S/K counters instead of restarting).
"""

import operator
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field

from app.ai.tools.schemas import (
    ComputeStatsResult,
    Plan,
    QueryRecordsResult,
    RetrievedChunk,
    SearchDocsResult,
    StatRef,
    ToolName,
)
from app.api.schemas import ChatOptions, ChatTurn, JsonScalar

# ---------- answer-side models (API.md section 2) ----------


class Citation(BaseModel):
    ref: str  # "S1"
    chunk_id: str
    doc_id: str
    doc_title: str
    doc_slug: str
    page: int | None
    heading_path: list[str]
    excerpt: str  # <= 400 chars
    similarity: float  # cosine similarity 0..1


class DataRef(BaseModel):
    ref: str  # "R:<record id>"
    record_id: str
    entity: str | None
    label: str
    dataset: str  # plan step id that produced it
    fields: dict[str, JsonScalar]


class ConfidenceComponents(BaseModel):
    retrieval: float | None
    data: float | None
    critic: float | None


class Confidence(BaseModel):
    score: float = Field(ge=0, le=1)
    band: Literal["high", "medium", "low"]
    components: ConfidenceComponents
    revisions: int
    unverified_cap: bool
    explanation: str


class NumberMismatch(BaseModel):
    value: str
    context: str
    closest_value: float | None
    closest_ref: str | None


class CriticReport(BaseModel):
    iteration: int
    verdict: Literal["pass", "fail"]
    numbers_checked: int
    numbers_verified: int
    mismatches: list[NumberMismatch] = Field(default_factory=list)
    invalid_refs: list[str] = Field(default_factory=list)
    missing_citations: bool = False
    action: Literal["accept", "replan", "give_up"]
    enforced: bool = True  # False when options.critic=false (observe-only)


# ---------- evidence ----------


class Evidence(BaseModel):
    chunks: dict[str, RetrievedChunk] = Field(default_factory=dict)  # by S-ref
    rows: dict[str, DataRef] = Field(default_factory=dict)  # by record id (no "R:" prefix)
    stats: dict[str, StatRef] = Field(default_factory=dict)  # by K-ref
    datasets: dict[str, QueryRecordsResult] = Field(default_factory=dict)  # by plan step id
    nearest_sources: list[str] = Field(default_factory=list)  # titles too weak to answer from
    searched: bool = False  # a search_docs step ran (the gate needs this)

    def next_chunk_ref(self) -> int:
        return len(self.chunks) + 1

    def next_stat_ref(self) -> int:
        return len(self.stats) + 1

    def add_search(self, result: SearchDocsResult) -> None:
        self.searched = True
        for c in result.chunks:
            self.chunks[c.ref] = c

    def add_dataset(
        self, result: QueryRecordsResult, *, entity: str | None = None
    ) -> list[DataRef]:
        """Store a dataset and register one DataRef per row that has an id column."""
        self.datasets[result.dataset] = result
        added: list[DataRef] = []
        if result.id_column is None:
            return added
        for row in result.rows:
            rid = row.get(result.id_column)
            if rid is None:
                continue
            record_id = str(rid)
            ref = DataRef(
                ref=f"R:{record_id}",
                record_id=record_id,
                entity=entity,
                label=record_id,
                dataset=result.dataset,
                fields=dict(row),
            )
            self.rows.setdefault(record_id, ref)
            added.append(ref)
        return added

    def add_stat(self, result: ComputeStatsResult) -> None:
        self.stats[result.ref] = result

    @property
    def max_similarity(self) -> float | None:
        sims = [c.similarity for c in self.chunks.values()]
        return max(sims) if sims else None

    @property
    def has_rows(self) -> bool:
        return any(d.row_count > 0 for d in self.datasets.values())

    def render(self, *, max_rows_per_dataset: int = 15) -> str:
        """Evidence block for the draft prompt: [S#] passages, [R:id] records, [K#] stats."""
        blocks: list[str] = []
        for c in self.chunks.values():
            where = " > ".join([c.doc_title, *c.heading_path])
            blocks.append(f"[{c.ref}] {where}\n{c.content.strip()}")
        for ds_id, ds in self.datasets.items():
            blocks.append(f"Dataset {ds_id} ({ds.query_name}): {ds.row_count} rows")
            for row in ds.rows[:max_rows_per_dataset]:
                rid = row.get(ds.id_column) if ds.id_column else None
                tag = f"[R:{rid}] " if rid is not None else ""
                blocks.append(tag + "; ".join(f"{k}={v}" for k, v in row.items()))
            if ds.row_count > max_rows_per_dataset:
                blocks.append(f"... {ds.row_count - max_rows_per_dataset} more rows not shown")
        for s in self.stats.values():
            line = f"[{s.ref}] {s.description}"
            if s.value is not None:
                line += f": {s.value}" + (f" {s.unit}" if s.unit else "")
            for g in s.groups or []:
                line += f"\n  {g.key}: {g.value} (n={g.n})"
            blocks.append(line)
        return "\n\n".join(blocks) if blocks else "(no evidence)"


# ---------- run state ----------


class ToolStep(BaseModel):
    """One executed tool call (kept across iterations for the trace)."""

    iteration: int
    step_id: str
    tool: ToolName
    ok: bool
    summary: str
    refs: list[str] = Field(default_factory=list)
    duration_ms: int = 0
    error: str | None = None


class FinalAnswer(BaseModel):
    answer: str
    refused: bool = False
    refusal_reason: Literal["weak_evidence", "out_of_scope"] | None = None
    citations: list[Citation] = Field(default_factory=list)
    data_refs: list[DataRef] = Field(default_factory=list)
    stats: list[StatRef] = Field(default_factory=list)
    confidence: Confidence | None = None
    critic: CriticReport | None = None


class AgentState(TypedDict):
    run_id: str
    question: str
    history: list[ChatTurn]  # last <= 10 turns, client-supplied (stateless API)
    options: ChatOptions
    iteration: int  # plan cycles, starts at 1
    plan: Plan | None
    steps: Annotated[list[ToolStep], operator.add]  # every tool call across iterations
    evidence: Evidence
    draft: str
    draft_version: int
    critic: CriticReport | None
    critic_feedback: str | None  # mismatch list fed back to the planner
    tool_calls_total: int
    final: FinalAnswer | None


def initial_state(
    run_id: str,
    question: str,
    history: list[ChatTurn] | None = None,
    options: ChatOptions | None = None,
) -> AgentState:
    return AgentState(
        run_id=run_id,
        question=question,
        history=history or [],
        options=options or ChatOptions(),
        iteration=1,
        plan=None,
        steps=[],
        evidence=Evidence(),
        draft="",
        draft_version=1,
        critic=None,
        critic_feedback=None,
        tool_calls_total=0,
        final=None,
    )
