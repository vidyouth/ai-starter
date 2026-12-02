import asyncio
from collections.abc import AsyncIterator

import pytest
from pydantic import BaseModel

from app.ai.base import LLMError, Message, T, Usage
from app.ai.client import BaseLLM
from app.ai.fake import FakeLLM

MSGS = [Message(role="user", content="hi")]


class Plan(BaseModel):
    action: str
    n: int


class ScriptedLLM(BaseLLM):
    """BaseLLM with scripted attempts: each attempt is a list of chunks or an Exception.
    An Exception item inside a list is raised after the preceding chunks (mid-stream failure)."""

    provider = "gemini"

    def __init__(self, attempts, json_attempts=(), **kw):
        self.sleeps: list[float] = []

        async def fake_sleep(s: float) -> None:
            self.sleeps.append(s)

        super().__init__(model="m-main", model_cheap="m-cheap", sleep=fake_sleep, **kw)
        self.attempts = list(attempts)
        self.json_attempts = list(json_attempts)
        self.stream_calls = 0
        self.json_calls: list[list[Message]] = []

    async def _stream_once(
        self, messages, model, temperature, max_tokens, usage
    ) -> AsyncIterator[str]:
        self.stream_calls += 1
        for item in self.attempts.pop(0):
            if isinstance(item, Exception):
                raise item
            if item == "HANG":
                await asyncio.sleep(10)
            usage.input_tokens, usage.output_tokens = 7, usage.output_tokens + 1
            yield item

    async def _json_once(self, messages, schema: type[T], model, temperature, usage) -> str:
        self.json_calls.append(messages)
        item = self.json_attempts.pop(0)
        if isinstance(item, Exception):
            raise item
        usage.input_tokens += 5
        usage.output_tokens += 3
        return item

    def _classify(self, exc: Exception) -> LLMError:
        if isinstance(exc, ConnectionError):
            return LLMError("provider_error", "503", retryable=True)
        return LLMError("provider_error", str(exc))


RATE = LLMError("rate_limited", "429", retryable=True)


async def collect(llm, **kw) -> list[str]:
    return [d.text async for d in llm.stream_text(MSGS, tier="main", purpose="t", **kw)]


async def test_stream_chunks_in_order_and_usage():
    llm = ScriptedLLM([["a", "b", "c"]])
    assert await collect(llm) == ["a", "b", "c"]
    u = llm.last_usage()
    assert (u.input_tokens, u.output_tokens, u.llm_calls) == (7, 3, 1)


async def test_retry_then_success_with_backoff():
    llm = ScriptedLLM([[RATE], [ConnectionError()], ["ok"]])
    assert await collect(llm) == ["ok"]
    assert llm.stream_calls == 3
    assert llm.sleeps == [0.5, 1.0]
    assert llm.last_usage().llm_calls == 1  # failed attempts are not counted as calls


async def test_retries_exhausted_raises_last_error():
    llm = ScriptedLLM([[RATE], [RATE], [RATE]])
    with pytest.raises(LLMError) as ei:
        await collect(llm)
    assert ei.value.code == "rate_limited"
    assert llm.stream_calls == 3


async def test_non_retryable_error_raises_immediately():
    llm = ScriptedLLM([[ValueError("bad request")]])
    with pytest.raises(LLMError) as ei:
        await collect(llm)
    assert ei.value.code == "provider_error" and not ei.value.retryable
    assert llm.stream_calls == 1


async def test_no_retry_after_text_was_yielded():
    llm = ScriptedLLM([["partial", RATE], ["never"]])
    got = []
    with pytest.raises(LLMError):
        async for d in llm.stream_text(MSGS, tier="main", purpose="t"):
            got.append(d.text)
    assert got == ["partial"]
    assert llm.stream_calls == 1


async def test_timeout_raises_timeout_error_without_retry():
    llm = ScriptedLLM([["HANG"]], timeout_s=0.05)
    with pytest.raises(LLMError) as ei:
        await collect(llm)
    assert ei.value.code == "timeout"
    assert llm.stream_calls == 1


async def test_tier_maps_to_model():
    llm = ScriptedLLM([[]])
    assert llm.models == {"main": "m-main", "cheap": "m-cheap"}


async def test_complete_json_valid_and_usage():
    llm = ScriptedLLM([], ['{"action": "execute", "n": 2}'])
    out = await llm.complete_json(MSGS, Plan, purpose="plan")
    assert out == Plan(action="execute", n=2)
    assert llm.last_usage() == Usage(input_tokens=5, output_tokens=3, llm_calls=1)


async def test_complete_json_repairs_once_with_error_message():
    llm = ScriptedLLM([], ['{"action": "x"}', '{"action": "x", "n": 1}'])
    out = await llm.complete_json(MSGS, Plan, purpose="plan")
    assert out.n == 1
    repair = llm.json_calls[1]
    assert repair[-2].role == "assistant" and "validation" in repair[-1].content.lower()
    assert llm.last_usage().input_tokens == 10  # both attempts counted


async def test_complete_json_invalid_twice_raises():
    llm = ScriptedLLM([], ["not json", "still not"])
    with pytest.raises(LLMError) as ei:
        await llm.complete_json(MSGS, Plan, purpose="plan")
    assert ei.value.code == "invalid_output"


async def test_complete_json_retries_on_429():
    llm = ScriptedLLM([], [RATE, '{"action": "a", "n": 0}'])
    assert (await llm.complete_json(MSGS, Plan, purpose="plan")).action == "a"
    assert llm.sleeps == [0.5]


async def test_fake_llm_scripted():
    fake = FakeLLM(texts=["hello world"], json_responses=[{"action": "a", "n": 1}], chunk_size=4)
    assert [d.text async for d in fake.stream_text(MSGS, tier="main", purpose="x")] == [
        "hell",
        "o wo",
        "rld",
    ]
    assert (await fake.complete_json(MSGS, Plan, purpose="p")).n == 1
    assert [c["kind"] for c in fake.calls] == ["stream", "json"]
    with pytest.raises(LLMError):
        await fake.complete_json(MSGS, Plan, purpose="p")
