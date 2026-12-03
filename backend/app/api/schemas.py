"""Pydantic models mirroring docs/API.md section 2 (same names as the TS types)."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

LlmProvider = Literal["gemini", "anthropic", "openai"]
ChatMode = Literal["direct", "rag", "agent"]


class DbHealth(BaseModel):
    ok: bool
    latency_ms: int | None
    error: str | None


class LlmHealth(BaseModel):
    provider: LlmProvider
    model: str
    model_cheap: str


class EmbeddingHealth(BaseModel):
    model: str
    dim: int


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    db: DbHealth
    llm: LlmHealth
    embedding: EmbeddingHealth
    domain: str
    demo_mode: bool
    recordings: int
    max_mode: ChatMode


# ---------- domain (API.md section 2) ----------
class Branding(BaseModel):
    app_name: str
    tagline: str
    accent: str
    icon: str


class KpiSpec(BaseModel):
    key: str
    label: str
    unit: str | None
    format: Literal["int", "0.0", "0.00", "pct"]
    better: Literal["lower", "higher"]
    display: Literal["value", "label"]


class ChartSpec(BaseModel):
    key: str
    title: str
    type: Literal["line", "bar", "area"]
    x: str
    y: list[str]
    series_by: str | None


class EntitySpec(BaseModel):
    name: str
    id_pattern: str
    label_template: str


class FeedSpec(BaseModel):
    table: str
    title_template: str
    severity_column: str | None


class RealtimeSpec(BaseModel):
    subscribe: list[str]
    feed: FeedSpec | None
    invalidate: dict[str, list[Literal["kpis", "charts", "documents", "evals"]]]


class DomainAgent(BaseModel):
    min_similarity: float
    strong_similarity: float
    max_iterations: int


class DomainPublic(BaseModel):
    id: str
    version: int
    branding: Branding
    vocabulary: dict[str, str]
    suggested_questions: list[str]
    kpis: list[KpiSpec]
    charts: list[ChartSpec]
    entities: list[EntitySpec]
    realtime: RealtimeSpec
    agent: DomainAgent


# ---------- chat (API.md section 2) ----------
class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatOptions(BaseModel):
    critic: bool = True
    fault_injection: bool = False
    deterministic: bool = False


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=10)
    mode: ChatMode | None = None  # None = server max_mode
    options: ChatOptions = Field(default_factory=ChatOptions)


# ---------- documents (API.md section 2) ----------
DocStatus = Literal["processing", "ready", "failed"]


class DocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    slug: str
    filename: str
    mime_type: str
    size_bytes: int
    status: DocStatus
    error: str | None
    page_count: int | None
    chunk_count: int
    source: Literal["seed", "upload"]
    embedding_model: str
    created_at: datetime
    updated_at: datetime


class DocumentList(BaseModel):
    items: list[DocumentOut]


class UploadRejection(BaseModel):
    filename: str
    code: str
    message: str


class UploadResponse(BaseModel):
    accepted: list[DocumentOut]
    rejected: list[UploadRejection]


class ChunkOut(BaseModel):
    id: uuid.UUID
    doc_id: uuid.UUID
    doc_title: str
    chunk_idx: int
    page: int | None
    heading_path: list[str]
    content: str
    char_count: int


class ChunkList(BaseModel):
    items: list[ChunkOut]
    total: int


JsonScalar = str | int | float | bool | None


class ParamSpec(BaseModel):
    name: str
    type: Literal["int", "float", "str", "bool", "date"]
    required: bool
    default: JsonScalar
    min: float | None
    max: float | None
    enum: list[JsonScalar] | None
    description: str | None


class RecordQueryInfo(BaseModel):
    name: str
    description: str
    agent: bool
    params: list[ParamSpec]
    returns: list[str]


class RecordQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # as_of (or anything else) beside params -> 422

    params: dict[str, str | int | float | bool] = Field(default_factory=dict)


class RecordDetail(BaseModel):
    ref: str
    entity: str
    label: str
    fields: dict[str, JsonScalar]


# ---------- runs (API.md section 2) ----------
class RunSummary(BaseModel):
    id: uuid.UUID
    created_at: datetime
    question: str
    mode: ChatMode
    # "running" is a stored status (DATA.md) that API.md's RunSummary type omits: CONTRACT ISSUE.
    status: Literal["running", "ok", "error", "cancelled"]
    refused: bool
    confidence_band: Literal["high", "medium", "low"] | None
    critic_verdict: Literal["pass", "fail"] | None
    iterations: int
    latency_ms: int | None
    source: Literal["chat", "eval"]


class RunEvent(BaseModel):
    event: str
    data: Any


class RunDetail(RunSummary):
    answer: str | None
    final: dict[str, Any] | None  # FinalEvent payload
    events: list[RunEvent]  # full trace minus token events
