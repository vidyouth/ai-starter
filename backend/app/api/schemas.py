"""Pydantic models mirroring docs/API.md section 2 (same names as the TS types)."""

from typing import Literal

from pydantic import BaseModel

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
