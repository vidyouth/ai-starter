"""Anthropic provider + factory tests over a fake httpx transport (no network)."""

import json

import httpx2 as httpx
import pytest
from pydantic import BaseModel

from app.ai.anthropic import AnthropicLLM
from app.ai.base import LLMError, Message
from app.ai.factory import LLMConfigError, build_llm
from app.config import Settings

MSGS = [Message(role="system", content="S"), Message(role="user", content="hi")]


class Out(BaseModel):
    label: str
    score: int


def sse(events: list[tuple[str, dict]]) -> bytes:
    return "".join(f"event: {n}\ndata: {json.dumps(d)}\n\n" for n, d in events).encode()


def stream_body() -> bytes:
    msg = {
        "id": "m1",
        "type": "message",
        "role": "assistant",
        "model": "m",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 11, "output_tokens": 1},
    }
    block = {"type": "text", "text": ""}
    ev: list[tuple[str, dict]] = [
        ("message_start", {"type": "message_start", "message": msg}),
        (
            "content_block_start",
            {"type": "content_block_start", "index": 0, "content_block": block},
        ),
    ]
    for t in ("Hel", "lo"):
        delta = {"type": "text_delta", "text": t}
        ev.append(
            ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": delta})
        )
    ev.append(("content_block_stop", {"type": "content_block_stop", "index": 0}))
    ev.append(
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                "usage": {"output_tokens": 7},
            },
        )
    )
    ev.append(("message_stop", {"type": "message_stop"}))
    return sse(ev)


async def _nosleep(_: float) -> None:
    return None


def make(handler) -> AnthropicLLM:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return AnthropicLLM(
        "k", model="main-m", model_cheap="cheap-m", http_client=client, sleep=_nosleep
    )


def tool_resp(inp: dict) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "m",
            "type": "message",
            "role": "assistant",
            "model": "m",
            "content": [{"type": "tool_use", "id": "t1", "name": "emit_result", "input": inp}],
            "stop_reason": "tool_use",
            "stop_sequence": None,
            "usage": {"input_tokens": 5, "output_tokens": 3},
        },
    )


def err_resp(status: int, kind: str) -> httpx.Response:
    return httpx.Response(status, json={"type": "error", "error": {"type": kind, "message": "x"}})


async def test_stream_text_yields_deltas_and_usage():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(json.loads(req.content))
        return httpx.Response(
            200, content=stream_body(), headers={"content-type": "text/event-stream"}
        )

    llm = make(handler)
    out = [d.text async for d in llm.stream_text(MSGS, tier="main", purpose="t")]
    assert out == ["Hel", "lo"]
    assert seen["model"] == "main-m" and seen["system"] == "S"
    assert seen["messages"] == [{"role": "user", "content": "hi"}]
    u = llm.last_usage()
    assert (u.input_tokens, u.output_tokens, u.llm_calls) == (11, 7, 1)


async def test_complete_json_forces_tool_and_validates():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(json.loads(req.content))
        return tool_resp({"label": "ok", "score": 3})

    llm = make(handler)
    res = await llm.complete_json(MSGS, Out, purpose="t")
    assert res == Out(label="ok", score=3)
    assert seen["model"] == "cheap-m"
    assert seen["tool_choice"] == {"type": "tool", "name": "emit_result"}
    assert "score" in seen["tools"][0]["input_schema"]["properties"]
    assert llm.last_usage().input_tokens == 5


async def test_complete_json_repairs_once_then_fails():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(json.loads(req.content))
        return tool_resp({"label": "x"})  # missing score

    with pytest.raises(LLMError) as ei:
        await make(handler).complete_json(MSGS, Out, purpose="t")
    assert ei.value.code == "invalid_output" and len(calls) == 2
    assert "failed validation" in calls[1]["messages"][-1]["content"]


async def test_retries_on_429_then_succeeds():
    n = {"c": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        n["c"] += 1
        if n["c"] == 1:
            return err_resp(429, "rate_limit_error")
        return tool_resp({"label": "a", "score": 1})

    assert (await make(handler).complete_json(MSGS, Out, purpose="t")).score == 1
    assert n["c"] == 2


async def test_400_not_retried():
    n = {"c": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        n["c"] += 1
        return err_resp(400, "invalid_request_error")

    with pytest.raises(LLMError) as ei:
        await make(handler).complete_json(MSGS, Out, purpose="t")
    assert ei.value.code == "provider_error" and not ei.value.retryable and n["c"] == 1


def test_missing_key_raises():
    with pytest.raises(LLMError):
        AnthropicLLM("", model="m", model_cheap="c")


def test_factory_selects_provider_and_models():
    s = Settings(
        llm_provider="anthropic", anthropic_api_key="k", llm_model="big", llm_model_cheap="small"
    )
    llm = build_llm(s)
    assert isinstance(llm, AnthropicLLM)
    assert llm.models == {"main": "big", "cheap": "small"}
    assert build_llm(Settings(llm_provider="gemini", gemini_api_key="k")).provider == "gemini"


def test_factory_unknown_provider_raises_clear_error():
    with pytest.raises(LLMConfigError, match="LLM_PROVIDER"):
        build_llm(Settings(llm_provider="openai"))
