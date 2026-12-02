"""Call-level LLM cache wrapper (ARCHITECTURE section 8, DATA.md section 2.1).

`CachedLLM` wraps any LLMClient. Modes: off (bypass), read (hits only), read_write (hits + store).
DEMO_MODE turns an `off` cache into `read_write`, so a repeated question replays from the cache
and the demo survives a dead API. A cache failure (DB down) is logged and treated as a miss:
the cache must never break a live call.
"""

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from app.ai.base import LLMClient, LlmProvider, Message, T, TextDelta, Tier, Usage
from app.ai.client import _emit_token

log = logging.getLogger("app.ai.cache")

CacheMode = Literal["off", "read", "read_write"]
REPLAY_CHUNK_CHARS = 20
REPLAY_INTERVAL_S = 0.015


class CacheStore(Protocol):
    async def get(self, key: str) -> dict[str, Any] | None: ...

    async def put(
        self,
        *,
        key: str,
        provider: str,
        model: str,
        purpose: str,
        prompt_version: str,
        response: dict[str, Any],
        usage: dict[str, Any] | None,
    ) -> None: ...


def canonical_json(obj: Any) -> str:
    """Stable serialisation: sorted keys, no whitespace, so dict ordering never changes a key."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def cache_key(
    *,
    provider: str,
    model: str,
    purpose: str,
    prompt_version: str,
    messages: list[Message],
    schema: type[BaseModel] | None,
    temperature: float,
) -> str:
    body = canonical_json(
        {
            "messages": [m.model_dump() for m in messages],
            "schema": schema.model_json_schema() if schema is not None else None,
            "temperature": temperature,
        }
    )
    raw = "|".join([provider, model, purpose, prompt_version, body])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def effective_cache_mode(llm_cache: CacheMode, demo_mode: bool) -> CacheMode:
    """DEMO_MODE implies read_write unless a cache mode was set explicitly."""
    if llm_cache == "off" and demo_mode:
        return "read_write"
    return llm_cache


async def replay_chunks(
    text: str,
    *,
    chunk_chars: int = REPLAY_CHUNK_CHARS,
    interval_s: float = REPLAY_INTERVAL_S,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> AsyncIterator[str]:
    """Yield `text` in ~20-char chunks, one every ~15 ms. Chunks are scheduled against the start
    time (not sleep-after-sleep), so timer jitter does not accumulate."""
    start = clock()
    for n, i in enumerate(range(0, len(text), chunk_chars)):
        wait = start + n * interval_s - clock()
        if wait > 0:
            await sleep(wait)
        yield text[i : i + chunk_chars]


def _usage_from_row(row: dict[str, Any]) -> Usage:
    u = row.get("usage") or {}
    return Usage(
        input_tokens=u.get("input_tokens", 0),
        output_tokens=u.get("output_tokens", 0),
        cached_calls=1,
    )


class CachedLLM:
    def __init__(
        self,
        inner: LLMClient,
        store: CacheStore | None,
        mode: CacheMode,
        *,
        prompt_version: str = "v1",
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.inner = inner
        self.store = store
        self.mode: CacheMode = mode if store is not None else "off"
        self.prompt_version = prompt_version
        self._sleep = sleep
        self._last_usage = Usage()

    @property
    def provider(self) -> LlmProvider:
        return self.inner.provider

    def last_usage(self) -> Usage:
        return self._last_usage

    def _model(self, tier: Tier) -> str:
        models = getattr(self.inner, "models", None)
        return models[tier] if models else f"{self.inner.provider}-{tier}"

    def _key(
        self,
        messages: list[Message],
        schema: type[BaseModel] | None,
        tier: Tier,
        purpose: str,
        temperature: float,
    ) -> str:
        return cache_key(
            provider=self.inner.provider,
            model=self._model(tier),
            purpose=purpose,
            prompt_version=self.prompt_version,
            messages=messages,
            schema=schema,
            temperature=temperature,
        )

    async def _lookup(self, key: str) -> dict[str, Any] | None:
        if self.mode == "off" or self.store is None:
            return None
        try:
            return await self.store.get(key)
        except Exception as exc:
            log.warning("llm_cache get failed: %s", type(exc).__name__)
            return None

    async def _store(
        self, key: str, tier: Tier, purpose: str, response: dict[str, Any], usage: Usage
    ) -> None:
        if self.mode != "read_write" or self.store is None:
            return
        try:
            await self.store.put(
                key=key,
                provider=self.inner.provider,
                model=self._model(tier),
                purpose=purpose,
                prompt_version=self.prompt_version,
                response=response,
                usage={"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens},
            )
        except Exception as exc:
            log.warning("llm_cache put failed: %s", type(exc).__name__)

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
        key = self._key(messages, None, tier, purpose, temperature)
        row = await self._lookup(key)
        cached = row["response"].get("text") if row else None
        if cached is not None:
            self._last_usage = _usage_from_row(row)  # type: ignore[arg-type]
            async for chunk in replay_chunks(cached, sleep=self._sleep):
                if emit:
                    _emit_token(chunk)
                yield TextDelta(text=chunk)
            return

        parts: list[str] = []
        # emit is forwarded: the inner client emits tokens itself on a live call.
        async for d in self.inner.stream_text(
            messages,
            tier=tier,
            purpose=purpose,
            temperature=temperature,
            max_tokens=max_tokens,
            emit=emit,
        ):
            parts.append(d.text)
            yield d
        self._last_usage = self.inner.last_usage()
        # Reached only when the stream finished: a cancelled or failed stream is never cached.
        await self._store(key, tier, purpose, {"text": "".join(parts)}, self._last_usage)

    async def complete_json(
        self,
        messages: list[Message],
        schema: type[T],
        *,
        tier: Tier = "cheap",
        purpose: str,
        temperature: float = 0.0,
    ) -> T:
        key = self._key(messages, schema, tier, purpose, temperature)
        row = await self._lookup(key)
        if row is not None and "json" in row["response"]:
            try:
                result = schema.model_validate(row["response"]["json"])
            except Exception:
                log.warning("llm_cache entry failed validation; calling live")
            else:
                self._last_usage = _usage_from_row(row)
                return result

        result = await self.inner.complete_json(
            messages, schema, tier=tier, purpose=purpose, temperature=temperature
        )
        self._last_usage = self.inner.last_usage()
        await self._store(
            key, tier, purpose, {"json": result.model_dump(mode="json")}, self._last_usage
        )
        return result


def wrap_with_cache(
    llm: LLMClient,
    pool: Any,
    *,
    llm_cache: CacheMode,
    demo_mode: bool,
    prompt_version: str = "v1",
) -> LLMClient:
    """Apply the cache per settings; returns `llm` untouched when the effective mode is off."""
    mode = effective_cache_mode(llm_cache, demo_mode)
    if mode == "off" or pool is None:
        return llm
    from app.db.repos.cache import CacheRepo

    return CachedLLM(llm, CacheRepo(pool), mode, prompt_version=prompt_version)  # type: ignore[return-value]
