"""Anthropic provider: streaming text and structured JSON via forced tool-use.

Why forced tool-use: the tool's input_schema is the Pydantic JSON schema, and tool_choice pins the
model to that one tool, so the reply is always a schema-shaped object (no prose to strip).
"""

import json
import logging
from collections.abc import AsyncIterator

import anthropic
import httpx2

from app.ai.base import LLMError, Message, T, Usage
from app.ai.client import BaseLLM
from app.config import Settings

log = logging.getLogger("app.ai.anthropic")

JSON_TOOL = "emit_result"
# NOTE: the installed SDK (2.x) exposes no `temperature` parameter, so the `temperature` hook
# argument is accepted for interface parity but not sent.


def _split(messages: list[Message]) -> tuple[str | anthropic.NotGiven, list[dict[str, str]]]:
    system = "\n\n".join(m.content for m in messages if m.role == "system")
    turns = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
    return (system or anthropic.NOT_GIVEN), turns


def _read_usage(usage: Usage, u: anthropic.types.Usage | None) -> None:
    if u is None:
        return
    # cache reads/writes are billed as input too
    usage.input_tokens += (
        (u.input_tokens or 0)
        + (getattr(u, "cache_read_input_tokens", 0) or 0)
        + (getattr(u, "cache_creation_input_tokens", 0) or 0)
    )
    usage.output_tokens += u.output_tokens or 0


class AnthropicLLM(BaseLLM):
    provider = "anthropic"

    def __init__(
        self,
        api_key: str,
        *,
        model: str,
        model_cheap: str,
        http_client: httpx2.AsyncClient | None = None,
        **kw,
    ) -> None:
        super().__init__(model=model, model_cheap=model_cheap, **kw)
        if not api_key:
            raise LLMError("provider_error", "ANTHROPIC_API_KEY is not set")
        # SDK retries off: BaseLLM owns retry/backoff so behaviour matches other providers.
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, timeout=self.timeout_s, max_retries=0, http_client=http_client
        )

    @classmethod
    def from_settings(cls, s: Settings, **kw) -> "AnthropicLLM":
        return cls(s.anthropic_api_key, model=s.llm_model, model_cheap=s.llm_model_cheap, **kw)

    async def _stream_once(
        self,
        messages: list[Message],
        model: str,
        temperature: float,
        max_tokens: int,
        usage: Usage,
    ) -> AsyncIterator[str]:
        system, turns = _split(messages)
        async with self._client.messages.stream(
            model=model,
            system=system,
            messages=turns,
            max_tokens=max_tokens,
        ) as stream:
            async for text in stream.text_stream:
                yield text
            final = await stream.get_final_message()
            _read_usage(usage, final.usage)

    async def _json_once(
        self,
        messages: list[Message],
        schema: type[T],
        model: str,
        temperature: float,
        usage: Usage,
    ) -> str:
        system, turns = _split(messages)
        resp = await self._client.messages.create(
            model=model,
            system=system,
            messages=turns,
            max_tokens=4096,
            tools=[
                {
                    "name": JSON_TOOL,
                    "description": f"Return the final {schema.__name__} result.",
                    "input_schema": schema.model_json_schema(),
                }
            ],
            tool_choice={"type": "tool", "name": JSON_TOOL},
        )
        _read_usage(usage, resp.usage)
        for block in resp.content:
            if block.type == "tool_use" and block.name == JSON_TOOL:
                return json.dumps(block.input)
        return ""  # fails validation -> BaseLLM's repair retry

    def _classify(self, exc: Exception) -> LLMError:
        if isinstance(exc, anthropic.APITimeoutError):
            return LLMError("timeout", "provider timed out")
        if isinstance(exc, anthropic.APIConnectionError):
            return LLMError("provider_error", "network error", retryable=True)
        if isinstance(exc, anthropic.APIStatusError):
            code = exc.status_code
            if code == 429:
                return LLMError("rate_limited", str(exc)[:200], retryable=True)
            if code in (408, 504):
                return LLMError("timeout", str(exc)[:200])
            # 529 = overloaded; retried like any 5xx
            return LLMError("provider_error", f"{code}: {str(exc)[:200]}", retryable=code >= 500)
        return LLMError("provider_error", f"{type(exc).__name__}: {str(exc)[:200]}")
