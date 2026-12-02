"""Gemini embedder: gemini-embedding-001, task types, batches of 100, L2-normalised.

Why normalise: with output_dimensionality < 3072 the API returns un-normalised vectors,
and pgvector cosine/inner-product search assumes unit length.
"""

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable
from typing import Literal

from google import genai
from google.genai import types

from app.ai.base import LLMError
from app.ai.gemini import classify_gemini_error
from app.config import Settings

log = logging.getLogger("app.ai.embeddings")

BATCH_SIZE = 100
_TASK_TYPES = {"document": "RETRIEVAL_DOCUMENT", "query": "RETRIEVAL_QUERY"}


def l2_normalise(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0:
        return list(vec)
    return [x / norm for x in vec]


def _to_llm_error(exc: Exception, timeout_s: float) -> LLMError:
    if isinstance(exc, LLMError):
        return exc
    if isinstance(exc, TimeoutError):
        return LLMError("timeout", f"no response within {timeout_s:.0f}s")
    return classify_gemini_error(exc)


class GeminiEmbedder:
    def __init__(
        self,
        api_key: str,
        *,
        model: str = "gemini-embedding-001",
        dim: int = 1536,
        timeout_s: float = 30.0,
        max_retries: int = 2,
        backoff_s: float = 0.5,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not api_key:
            raise LLMError("provider_error", "GEMINI_API_KEY is not set")
        self.model = model
        self.dim = dim
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.backoff_s = backoff_s
        self._sleep = sleep
        self._client = genai.Client(
            api_key=api_key, http_options=types.HttpOptions(timeout=int(timeout_s * 1000))
        )

    @classmethod
    def from_settings(cls, s: Settings, **kw) -> "GeminiEmbedder":
        return cls(s.gemini_api_key, model=s.embedding_model, dim=s.embedding_dim, **kw)

    async def _embed_batch(self, batch: list[str], task_type: str) -> list[list[float]]:
        resp = await self._client.aio.models.embed_content(
            model=self.model,
            contents=batch,
            config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=self.dim),
        )
        return [list(e.values or []) for e in resp.embeddings or []]

    async def _embed_batch_retrying(self, batch: list[str], task_type: str) -> list[list[float]]:
        attempt = 0
        while True:
            try:
                async with asyncio.timeout(self.timeout_s):
                    vectors = await self._embed_batch(batch, task_type)
                break
            except Exception as exc:
                err = _to_llm_error(exc, self.timeout_s)
                if err.retryable and attempt < self.max_retries:
                    delay = self.backoff_s * (2**attempt)
                    log.warning("embed retry %d after %s (%.1fs)", attempt + 1, err.code, delay)
                    await self._sleep(delay)
                    attempt += 1
                    continue
                raise err from exc
        if len(vectors) != len(batch) or any(len(v) != self.dim for v in vectors):
            raise LLMError("provider_error", "embedding count or dimension mismatch")
        return [l2_normalise(v) for v in vectors]

    async def embed(
        self, texts: list[str], *, task: Literal["document", "query"]
    ) -> list[list[float]]:
        task_type = _TASK_TYPES[task]
        out: list[list[float]] = []
        for i in range(0, len(texts), BATCH_SIZE):
            out.extend(await self._embed_batch_retrying(texts[i : i + BATCH_SIZE], task_type))
        return out
