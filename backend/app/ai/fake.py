"""FakeLLM test double: scripted streams and JSON, no network."""

import hashlib
import math
from collections.abc import AsyncIterator
from typing import Any, Literal

from pydantic import BaseModel

from app.ai.base import LLMError, LlmProvider, Message, T, TextDelta, Tier, Usage


class FakeLLM:
    """Scripted LLMClient. `texts` feeds stream_text (one entry per call, split into chunks),
    `json_responses` feeds complete_json (a model, dict, or LLMError to raise).
    Every call is recorded in `calls` for assertions."""

    provider: LlmProvider = "gemini"

    def __init__(
        self,
        texts: list[str] | None = None,
        json_responses: list[BaseModel | dict[str, Any] | LLMError] | None = None,
        *,
        chunk_size: int = 5,
    ) -> None:
        self.texts = list(texts or [])
        self.json_responses = list(json_responses or [])
        self.chunk_size = chunk_size
        self.calls: list[dict[str, Any]] = []
        self._last_usage = Usage()

    def last_usage(self) -> Usage:
        return self._last_usage

    async def stream_text(
        self,
        messages: list[Message],
        *,
        tier: Tier,
        purpose: str,
        temperature: float = 0.2,
        max_tokens: int = 1200,
        emit: bool = False,
    ) -> AsyncIterator[TextDelta]:
        self.calls.append(
            {"kind": "stream", "purpose": purpose, "tier": tier, "messages": messages}
        )
        text = self.texts.pop(0) if self.texts else "fake answer"
        self._last_usage = Usage(
            input_tokens=sum(len(m.content) for m in messages) // 4,
            output_tokens=max(1, len(text) // 4),
            llm_calls=1,
        )
        for i in range(0, len(text), self.chunk_size):
            yield TextDelta(text=text[i : i + self.chunk_size])

    async def complete_json(
        self,
        messages: list[Message],
        schema: type[T],
        *,
        tier: Tier = "cheap",
        purpose: str,
        temperature: float = 0.0,
    ) -> T:
        self.calls.append({"kind": "json", "purpose": purpose, "tier": tier, "messages": messages})
        if not self.json_responses:
            raise LLMError("invalid_output", "FakeLLM has no scripted JSON response")
        item = self.json_responses.pop(0)
        if isinstance(item, LLMError):
            raise item
        self._last_usage = Usage(input_tokens=10, output_tokens=10, llm_calls=1)
        if isinstance(item, BaseModel):
            return schema.model_validate(item.model_dump())
        return schema.model_validate(item)


class FakeEmbedder:
    """Deterministic, network-free Embedder: unit vectors seeded from sha256(text).
    Same text gives the same vector for either task, so fake retrieval is predictable."""

    def __init__(self, dim: int = 1536, model: str = "fake-embedding") -> None:
        self.model = model
        self.dim = dim
        self.calls: list[tuple[int, str]] = []

    @staticmethod
    def _vector(text: str, dim: int) -> list[float]:
        seed = hashlib.sha256(text.encode("utf-8")).digest()
        vec: list[float] = []
        counter = 0
        while len(vec) < dim:
            block = hashlib.sha256(seed + counter.to_bytes(4, "big")).digest()
            vec.extend((b - 127.5) / 127.5 for b in block)
            counter += 1
        vec = vec[:dim]
        norm = math.sqrt(sum(x * x for x in vec))
        return [x / norm for x in vec]

    async def embed(
        self, texts: list[str], *, task: Literal["document", "query"]
    ) -> list[list[float]]:
        self.calls.append((len(texts), task))
        return [self._vector(t, self.dim) for t in texts]
