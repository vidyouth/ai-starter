"""SSE event payloads (API.md section 2). Only the events used by mode=direct exist so far;
the rest (node_start, plan, tool_call, ...) land with the graph in L1/L2."""

from typing import ClassVar, Literal

from pydantic import BaseModel, Field

from app.ai.base import Usage
from app.api.schemas import ChatMode, LlmProvider

StreamErrorCode = Literal[
    "llm_rate_limited",
    "llm_error",
    "llm_timeout",
    "tool_error",
    "run_timeout",
    "forbidden_option",
    "internal_error",
]


class SseEnvelope(BaseModel):
    event: ClassVar[str]
    run_id: str
    seq: int
    ts: str


class RunStartEvent(SseEnvelope):
    event: ClassVar[str] = "run_start"
    mode: ChatMode
    provider: LlmProvider
    model: str
    model_cheap: str
    demo_replay: bool = False
    fault_injection: bool = False


class TokenEvent(SseEnvelope):
    event: ClassVar[str] = "token"
    text: str
    draft_version: int = 1


class FinalEvent(SseEnvelope):
    event: ClassVar[str] = "final"
    answer: str
    refused: bool = False
    refusal_reason: Literal["weak_evidence", "out_of_scope"] | None = None
    citations: list[dict] = Field(default_factory=list)
    data_refs: list[dict] = Field(default_factory=list)
    stats: list[dict] = Field(default_factory=list)
    confidence: dict | None = None
    critic: dict | None = None
    iterations: int = 0
    latency_ms: int
    first_token_ms: int | None
    demo_replay: bool
    usage: Usage


class ErrorEvent(SseEnvelope):
    event: ClassVar[str] = "error"
    code: StreamErrorCode
    message: str
    retryable: bool
    node: str | None = None


class DoneEvent(SseEnvelope):
    event: ClassVar[str] = "done"
    status: Literal["ok", "error", "cancelled"]
