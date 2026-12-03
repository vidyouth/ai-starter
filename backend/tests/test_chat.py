import asyncio
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.ai.base import LLMError
from app.ai.fake import FakeLLM
from app.api.chat import get_llm_factory, get_runs_repo
from app.api.schemas import ChatRequest
from app.api.sse import PING_FRAME, with_pings
from app.config import Settings, get_settings
from app.main import create_app
from app.services.chat import ChatService


class MemoryStore:
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []
        self.finished: dict[str, dict[str, Any]] = {}

    async def create(self, **kw: Any) -> None:
        self.created.append(kw)

    async def finish(self, run_id: str, **kw: Any) -> None:
        self.finished[run_id] = kw


class ErrorLLM(FakeLLM):
    async def stream_text(self, *a, **kw):
        async for d in super().stream_text(*a, **kw):
            yield d
            raise LLMError("rate_limited", "429", retryable=True)


def parse(body: str) -> list[tuple[str, int, dict[str, Any]]]:
    out = []
    for frame in body.strip().split("\n\n"):
        if frame.startswith(":"):
            continue
        lines = dict(line.split(": ", 1) for line in frame.splitlines())
        out.append((lines["event"], int(lines["id"]), json.loads(lines["data"])))
    return out


def make_client(llm: FakeLLM, store: MemoryStore | None = None):
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    app.dependency_overrides[get_llm_factory] = lambda: lambda: llm
    app.dependency_overrides[get_runs_repo] = lambda: store
    return TestClient(app)


def test_direct_event_order_and_persistence():
    store = MemoryStore()
    with make_client(FakeLLM(texts=["Hello there, operator."]), store) as c:
        r = c.post("/api/chat", json={"message": "hello", "mode": "direct"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["x-accel-buffering"] == "no"
    evs = parse(r.text)
    names = [e[0] for e in evs]
    assert names[0] == "run_start" and names[-2:] == ["final", "done"]
    assert set(names[1:-2]) == {"token"} and len(names) > 4
    assert [e[1] for e in evs] == list(range(1, len(evs) + 1))
    final = evs[-2][2]
    assert final["answer"] == "Hello there, operator."
    assert "".join(e[2]["text"] for e in evs if e[0] == "token") == final["answer"]
    assert final["confidence"] is None and evs[-1][2]["status"] == "ok"
    run_id = evs[0][2]["run_id"]
    assert store.created[0]["run_id"] == run_id and store.created[0]["question"] == "hello"
    fin = store.finished[run_id]
    assert fin["status"] == "ok" and fin["answer"] == "Hello there, operator."
    assert [e["event"] for e in fin["events"]] == ["run_start", "final", "done"]  # no tokens


def test_persona_and_history_reach_llm():
    llm = FakeLLM(texts=["ok"])
    with make_client(llm) as c:
        c.post(
            "/api/chat",
            json={
                "message": "q",
                "mode": "direct",
                "history": [{"role": "user", "content": "earlier"}],
            },
        )
    roles = [m.role for m in llm.calls[0]["messages"]]
    assert roles == ["system", "user", "user"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"message": ""},
        {"message": "x" * 2001},
        {"message": "hi", "mode": "bogus"},
        {"message": "hi", "history": [{"role": "user", "content": "a"}] * 11},
        {"message": "hi", "history": [{"role": "user", "content": "a" * 4001}]},
    ],
)
def test_bad_body_is_422(body):
    with make_client(FakeLLM()) as c:
        r = c.post("/api/chat", json=body)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_unimplemented_mode_is_422(monkeypatch):
    monkeypatch.setattr("app.api.modes.MAX_MODE", "rag")
    with make_client(FakeLLM()) as c:
        r = c.post("/api/chat", json={"message": "hi", "mode": "agent"})
    assert r.status_code == 422


def test_llm_unavailable_is_503():
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, gemini_api_key="")
    with TestClient(app) as c:
        r = c.post("/api/chat", json={"message": "hi"})
        bad = c.post("/api/chat", json={})  # validation wins over provider config
    assert r.status_code == 503 and r.json()["error"]["code"] == "llm_unavailable"
    assert bad.status_code == 422


def test_llm_error_emits_error_then_done():
    store = MemoryStore()
    with make_client(ErrorLLM(texts=["abcdefgh"]), store) as c:
        r = c.post("/api/chat", json={"message": "hi", "mode": "direct"})
    evs = parse(r.text)
    names = [e[0] for e in evs]
    assert names == ["run_start", "token", "error", "done"]
    assert evs[2][2]["code"] == "llm_rate_limited" and evs[2][2]["retryable"] is True
    assert evs[3][2]["status"] == "error"
    fin = store.finished[evs[0][2]["run_id"]]
    assert fin["status"] == "error" and "rate_limited" in fin["error"]


def test_fault_injection_forbidden():
    with make_client(FakeLLM()) as c:
        r = c.post(
            "/api/chat",
            json={"message": "hi", "mode": "direct", "options": {"fault_injection": True}},
        )
    evs = parse(r.text)
    assert [e[0] for e in evs] == ["run_start", "error", "done"]
    assert evs[1][2]["code"] == "forbidden_option"


async def test_cancel_marks_run_cancelled():
    store = MemoryStore()
    svc = ChatService(FakeLLM(texts=["a long answer " * 5]), store, Settings(_env_file=None), "")
    gen = svc.stream(ChatRequest(message="hi", mode="direct"), "run-1")
    assert (await anext(gen)).event == "run_start"
    assert (await anext(gen)).event == "token"
    await gen.aclose()
    assert store.finished["run-1"]["status"] == "cancelled"
    assert store.finished["run-1"]["answer"]


async def test_cancelled_task_through_ping_wrapper_marks_cancelled():
    store = MemoryStore()

    class SlowLLM(FakeLLM):
        async def stream_text(self, *a, **kw):
            yield (await anext(super().stream_text(*a, **kw)))
            await asyncio.sleep(30)

    from app.api.sse import frames

    svc = ChatService(SlowLLM(texts=["abc"]), store, Settings(_env_file=None), "")
    stream = with_pings(
        frames(svc.stream(ChatRequest(message="hi", mode="direct"), "run-2")), interval=0.05
    )

    async def consume():
        async for _ in stream:
            pass

    task = asyncio.ensure_future(consume())
    await asyncio.sleep(0.3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.05)
    assert store.finished["run-2"]["status"] == "cancelled"


async def test_ping_emitted_when_idle():
    async def slow():
        await asyncio.sleep(0.2)
        yield "x"

    out = [i async for i in with_pings(slow(), interval=0.05)]
    assert out[-1] == "x" and PING_FRAME in out
