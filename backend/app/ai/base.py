"""Protocols, message and usage models, and error types (API.md section 10)."""

from collections.abc import AsyncIterator
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel

Tier = Literal["main", "cheap"]
LlmProvider = Literal["gemini", "anthropic", "openai"]
ErrorCode = Literal["rate_limited", "timeout", "provider_error", "invalid_output"]

T = TypeVar("T", bound=BaseModel)


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class TextDelta(BaseModel):
    text: str


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    llm_calls: int = 0
    cached_calls: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            llm_calls=self.llm_calls + other.llm_calls,
            cached_calls=self.cached_calls + other.cached_calls,
        )


class LLMError(Exception):
    def __init__(self, code: ErrorCode, message: str = "", *, retryable: bool = False):
        super().__init__(message or code)
        self.code: ErrorCode = code
        self.retryable = retryable


class LLMClient(Protocol):
    provider: LlmProvider

    def stream_text(
        self,
        messages: list[Message],
        *,
        tier: Tier,
        purpose: str,
        temperature: float = 0.2,
        max_tokens: int = 1200,
        emit: bool = False,
    ) -> AsyncIterator[TextDelta]: ...

    async def complete_json(
        self,
        messages: list[Message],
        schema: type[T],
        *,
        tier: Tier = "cheap",
        purpose: str,
        temperature: float = 0.0,
    ) -> T: ...

    def last_usage(self) -> Usage: ...


class Embedder(Protocol):
    model: str
    dim: int

    async def embed(
        self, texts: list[str], *, task: Literal["document", "query"]
    ) -> list[list[float]]: ...
