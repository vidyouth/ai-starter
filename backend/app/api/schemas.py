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
