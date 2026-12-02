"""Gemini provider (google-genai): streaming text and schema-constrained JSON."""

import logging
from collections.abc import AsyncIterator

import httpx
from google import genai
from google.genai import errors, types

from app.ai.base import LLMError, Message, T, Usage
from app.ai.client import BaseLLM
from app.config import Settings

log = logging.getLogger("app.ai.gemini")


def _split(messages: list[Message]) -> tuple[str | None, list[types.Content]]:
    system = "\n\n".join(m.content for m in messages if m.role == "system") or None
    contents = [
        types.Content(
            role="model" if m.role == "assistant" else "user",
            parts=[types.Part(text=m.content)],
        )
        for m in messages
        if m.role != "system"
    ]
    return system, contents


def _read_usage(usage: Usage, meta: types.GenerateContentResponseUsageMetadata | None) -> None:
    if meta is None:
        return
    usage.input_tokens = meta.prompt_token_count or usage.input_tokens
    # thinking tokens are billed as output
    usage.output_tokens = (meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0)


def classify_gemini_error(exc: Exception) -> LLMError:
    """Map google-genai / httpx exceptions to LLMError (shared by LLM and embedder)."""
    if isinstance(exc, errors.APIError):
        code = exc.code or 0
        if code == 429:
            return LLMError("rate_limited", str(exc)[:200], retryable=True)
        if code in (408, 504):
            return LLMError("timeout", str(exc)[:200])
        return LLMError("provider_error", f"{code}: {str(exc)[:200]}", retryable=code >= 500)
    if isinstance(exc, httpx.TimeoutException):
        return LLMError("timeout", "provider timed out")
    if isinstance(exc, httpx.TransportError):
        return LLMError("provider_error", f"network: {type(exc).__name__}", retryable=True)
    return LLMError("provider_error", f"{type(exc).__name__}: {str(exc)[:200]}")


class GeminiLLM(BaseLLM):
    provider = "gemini"

    def __init__(self, api_key: str, *, model: str, model_cheap: str, **kw) -> None:
        super().__init__(model=model, model_cheap=model_cheap, **kw)
        if not api_key:
            raise LLMError("provider_error", "GEMINI_API_KEY is not set")
        # SDK-level timeout (ms) as a second line of defence next to asyncio.timeout.
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(self.timeout_s * 1000)),
        )

    @classmethod
    def from_settings(cls, s: Settings, **kw) -> "GeminiLLM":
        return cls(s.gemini_api_key, model=s.llm_model, model_cheap=s.llm_model_cheap, **kw)

    async def _stream_once(
        self,
        messages: list[Message],
        model: str,
        temperature: float,
        max_tokens: int,
        usage: Usage,
    ) -> AsyncIterator[str]:
        system, contents = _split(messages)
        config = types.GenerateContentConfig(
            system_instruction=system, temperature=temperature, max_output_tokens=max_tokens
        )
        stream = await self._client.aio.models.generate_content_stream(
            model=model, contents=contents, config=config
        )
        async for chunk in stream:
            _read_usage(usage, chunk.usage_metadata)
            if chunk.text:
                yield chunk.text

    async def _json_once(
        self,
        messages: list[Message],
        schema: type[T],
        model: str,
        temperature: float,
        usage: Usage,
    ) -> str:
        system, contents = _split(messages)
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            response_mime_type="application/json",
            response_schema=schema,
        )
        resp = await self._client.aio.models.generate_content(
            model=model, contents=contents, config=config
        )
        _read_usage(usage, resp.usage_metadata)
        return resp.text or ""

    def _classify(self, exc: Exception) -> LLMError:
        return classify_gemini_error(exc)
