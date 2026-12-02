"""Shared LLM client logic: retries, timeout, usage, JSON repair, token emit.

Providers subclass `BaseLLM` and implement only `_stream_once`, `_json_once` and `_classify`.
Why: retry/timeout/repair behaviour is identical across providers, so it lives once.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from pydantic import ValidationError

from app.ai.base import LLMError, LlmProvider, Message, T, TextDelta, Tier, Usage

log = logging.getLogger("app.ai")

DEFAULT_TIMEOUT_S = 30.0
MAX_RETRIES = 2
BACKOFF_BASE_S = 0.5


def _emit_token(text: str) -> None:
    """Write a token event to the LangGraph stream writer; no-op outside a graph run."""
    try:
        from langgraph.config import get_stream_writer

        get_stream_writer()({"type": "token", "text": text})
    except RuntimeError:
        pass


class BaseLLM:
    provider: LlmProvider

    def __init__(
        self,
        *,
        model: str,
        model_cheap: str,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_retries: int = MAX_RETRIES,
        backoff_s: float = BACKOFF_BASE_S,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.models: dict[Tier, str] = {"main": model, "cheap": model_cheap}
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.backoff_s = backoff_s
        self._sleep = sleep
        self._last_usage = Usage()
        self.total_usage = Usage()

    # ---- provider hooks -------------------------------------------------
    def _stream_once(
        self,
        messages: list[Message],
        model: str,
        temperature: float,
        max_tokens: int,
        usage: Usage,
    ) -> AsyncIterator[str]:
        raise NotImplementedError

    async def _json_once(
        self,
        messages: list[Message],
        schema: type[T],
        model: str,
        temperature: float,
        usage: Usage,
    ) -> str:
        raise NotImplementedError

    def _classify(self, exc: Exception) -> LLMError:
        raise NotImplementedError

    # ---- public API -----------------------------------------------------
    def last_usage(self) -> Usage:
        return self._last_usage

    def _record(self, usage: Usage, *, purpose: str, model: str, started: float) -> None:
        usage.llm_calls = 1
        self._last_usage = usage
        self.total_usage = self.total_usage + usage
        log.info(
            "llm_call provider=%s model=%s purpose=%s in=%d out=%d ms=%d",
            self.provider,
            model,
            purpose,
            usage.input_tokens,
            usage.output_tokens,
            int((time.monotonic() - started) * 1000),
        )

    def _to_llm_error(self, exc: Exception) -> LLMError:
        if isinstance(exc, LLMError):
            return exc
        if isinstance(exc, TimeoutError):
            # Not auto-retried: 3 x 30 s would blow the demo latency budget.
            return LLMError("timeout", f"no response within {self.timeout_s:.0f}s")
        return self._classify(exc)

    async def _backoff(self, attempt: int, err: LLMError) -> None:
        delay = self.backoff_s * (2**attempt)
        log.warning(
            "llm retry %d/%d after %s (%.1fs)", attempt + 1, self.max_retries, err.code, delay
        )
        await self._sleep(delay)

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
        """Yield text deltas. Retries only while nothing has been yielded yet, so the caller
        never sees duplicated text. The timeout applies to each wait for the next chunk."""
        model = self.models[tier]
        started = time.monotonic()
        attempt = 0
        while True:
            usage = Usage()
            yielded = False
            it = self._stream_once(messages, model, temperature, max_tokens, usage).__aiter__()
            try:
                while True:
                    try:
                        async with asyncio.timeout(self.timeout_s):
                            text = await anext(it)
                    except StopAsyncIteration:
                        break
                    if not text:
                        continue
                    yielded = True
                    if emit:
                        _emit_token(text)
                    yield TextDelta(text=text)
                self._record(usage, purpose=purpose, model=model, started=started)
                return
            except GeneratorExit:
                raise
            except Exception as exc:
                err = self._to_llm_error(exc)
                if err.retryable and not yielded and attempt < self.max_retries:
                    await self._backoff(attempt, err)
                    attempt += 1
                    continue
                raise err from exc
            finally:
                aclose = getattr(it, "aclose", None)
                if aclose:
                    await aclose()

    async def _with_retries(self, call: Callable[[], Awaitable[Any]]) -> Any:
        attempt = 0
        while True:
            try:
                async with asyncio.timeout(self.timeout_s):
                    return await call()
            except Exception as exc:
                err = self._to_llm_error(exc)
                if err.retryable and attempt < self.max_retries:
                    await self._backoff(attempt, err)
                    attempt += 1
                    continue
                raise err from exc

    async def complete_json(
        self,
        messages: list[Message],
        schema: type[T],
        *,
        tier: Tier = "cheap",
        purpose: str,
        temperature: float = 0.0,
    ) -> T:
        """Structured output validated against `schema`; one repair retry on invalid output."""
        model = self.models[tier]
        started = time.monotonic()
        usage = Usage()
        msgs = list(messages)
        last_error = ""
        for _ in range(2):
            raw = await self._with_retries(
                lambda m=msgs: self._json_once(m, schema, model, temperature, usage)
            )
            try:
                result = schema.model_validate_json(raw)
            except ValidationError as exc:
                last_error = str(exc)
                msgs = [
                    *messages,
                    Message(role="assistant", content=raw),
                    Message(
                        role="user",
                        content="Your JSON failed validation. Fix it and reply with valid JSON "
                        f"only.\nValidation error:\n{last_error[:1500]}",
                    ),
                ]
                continue
            self._record(usage, purpose=purpose, model=model, started=started)
            return result
        self._record(usage, purpose=purpose, model=model, started=started)
        raise LLMError("invalid_output", f"{schema.__name__}: {last_error[:300]}")
