"""T47: mode=agent over /api/chat (SSE mapping, persistence, timeout, cancel) and /api/runs.
FakeLLM + in-memory fakes: no network, no DB."""

import asyncio
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient

from app.agent.graph import GraphDeps
from app.agent.runner import AgentDeps
from app.ai.fake import FakeEmbedder
from app.api.chat import (
    get_chunk_searcher,
    get_llm_factory,
    get_records_runner,
    get_run_timeout_s,
    get_runs_repo,
)
from app.api.documents import get_embedder_factory
from app.api.schemas import ChatRequest
from app.config import Settings, get_settings
from app.domain.loader import load_domain
from app.main import create_app
from app.services.chat import ChatService
from tests.agent.test_graph_runner import (
    GOOD,
    QUESTION,
    StreamingFakeLLM,
    execute_plan,
)
from tests.agent.test_tools_gate_refuse import FakeRunner, FakeSearcher, doc_row
from tests.test_chat import MemoryStore, parse


class SlowPlanLLM(StreamingFakeLLM):
    async def complete_json(self, *a, **kw):
        await asyncio.sleep(5)
        raise AssertionError("unreachable")


class MemoryRunsRepo(MemoryStore):
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        super().__init__()
        self.rows = rows or []

    async def list_runs(self, *, limit: int, source: str) -> list[dict[str, Any]]:
        self.last = (limit, source)
        return [r for r in self.rows if r["source"] == source][:limit]

    async def get_run(self, run_id: str) -> dict[str, Any] | None:
        return next((r for r in self.rows if str(r["id"]) == run_id), None)


def make_client(llm, store=None, *, settings=None, timeout: float | None = None):
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings or Settings(_env_file=None)
    app.dependency_overrides[get_llm_factory] = lambda: lambda: llm
    app.dependency_overrides[get_runs_repo] = lambda: store
    app.dependency_overrides[get_chunk_searcher] = lambda: FakeSearcher([doc_row("Manual A", 0.8)])
    app.dependency_overrides[get_records_runner] = lambda: FakeRunner()
    app.dependency_overrides[get_embedder_factory] = lambda: lambda: FakeEmbedder(dim=8)
    if timeout is not None:
        app.dependency_overrides[get_run_timeout_s] = lambda: timeout
    return TestClient(app)


def test_agent_event_order_and_persistence():
    store = MemoryStore()
    llm = StreamingFakeLLM(texts=[GOOD], json_responses=[execute_plan()])
    with make_client(llm, store) as c:  # no mode: the default is the server max_mode
        r = c.post("/api/chat", json={"message": QUESTION})
        assert c.get("/health").json()["max_mode"] == "agent"
    assert r.headers["content-type"].startswith("text/event-stream")
    evs = parse(r.text)
    n = [e[0] for e in evs]
    assert n[0] == "run_start" and n[-1] == "done" and n.count("run_start") == 1
    assert evs[0][2]["mode"] == "agent"
    assert n[1:4] == ["node_start", "plan", "node_end"]
    assert n.index("tool_call") < n.index("tool_result") < n.index("token") < n.index("critic")
    assert n[-4:] == ["node_start", "final", "node_end", "done"]
    assert [e[1] for e in evs] == list(range(1, len(evs) + 1))
    assert all("duration_ms" in e[2] for e in evs if e[0] == "node_end")
    final = next(e[2] for e in evs if e[0] == "final")
    assert final["answer"] == GOOD and final["critic"]["verdict"] == "pass"

    run_id = evs[0][2]["run_id"]
    assert store.created[0]["mode"] == "agent" and store.created[0]["run_id"] == run_id
    fin = store.finished[run_id]
    assert fin["status"] == "ok" and fin["answer"] == GOOD and fin["critic_verdict"] == "pass"
    assert fin["confidence_band"] == final["confidence"]["band"] and fin["iterations"] == 1
    assert "token" not in [e["event"] for e in fin["events"]]
    assert [e["event"] for e in fin["events"]] == [x for x in n if x != "token"]


def test_run_timeout_is_error_then_done():
    store = MemoryStore()
    with make_client(SlowPlanLLM(), store, timeout=0.2) as c:
        evs = parse(c.post("/api/chat", json={"message": QUESTION, "mode": "agent"}).text)
    n = [e[0] for e in evs]
    assert n[0] == "run_start" and n[-2:] == ["error", "done"]
    err = next(e[2] for e in evs if e[0] == "error")
    assert err["code"] == "run_timeout" and err["retryable"] is True
    assert evs[-1][2]["status"] == "error"
    fin = store.finished[evs[0][2]["run_id"]]
    assert fin["status"] == "error" and fin["error"].startswith("run_timeout")


def test_fault_injection_forbidden_when_flag_off():
    store = MemoryStore()
    with make_client(StreamingFakeLLM(), store) as c:
        r = c.post(
            "/api/chat",
            json={"message": QUESTION, "mode": "agent", "options": {"fault_injection": True}},
        )
    evs = parse(r.text)
    assert [e[0] for e in evs] == ["run_start", "error", "done"]
    assert evs[1][2]["code"] == "forbidden_option" and evs[2][2]["status"] == "error"
    assert store.finished[evs[0][2]["run_id"]]["status"] == "error"


def test_agent_without_database_is_503():
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    app.dependency_overrides[get_llm_factory] = lambda: lambda: StreamingFakeLLM()
    with TestClient(app) as c:
        r = c.post("/api/chat", json={"message": "hello there", "mode": "agent"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "db_unavailable"


async def test_cancel_stores_cancelled_row():
    store = MemoryStore()
    llm = StreamingFakeLLM(texts=[GOOD], json_responses=[execute_plan()])
    graph = GraphDeps(
        llm=llm,
        domain=load_domain("manufacturing"),
        searcher=FakeSearcher([doc_row("Manual A", 0.8)]),
        embedder=FakeEmbedder(dim=8),
        records=FakeRunner(),
    )
    svc = ChatService(
        llm, store, Settings(_env_file=None), "", agent=AgentDeps(graph=graph, run_id="x")
    )
    gen = svc.stream(ChatRequest(message=QUESTION, mode="agent"), "run-c")
    assert (await anext(gen)).event == "run_start"
    assert (await anext(gen)).event == "node_start"
    await gen.aclose()
    assert store.created[0]["run_id"] == "run-c"
    assert store.finished["run-c"]["status"] == "cancelled"
    assert replace(svc.agent, run_id="y").run_id == "y"  # deps stay immutable


def run_row(**kw: Any) -> dict[str, Any]:
    row = {
        "id": uuid.uuid4(),
        "created_at": datetime(2026, 12, 3, 9, 0, tzinfo=UTC),
        "question": "q",
        "mode": "agent",
        "status": "ok",
        "refused": False,
        "confidence_band": "high",
        "critic_verdict": "pass",
        "iterations": 1,
        "latency_ms": 1200,
        "source": "chat",
    }
    row.update(kw)
    return row


def test_runs_list_and_detail_shapes():
    chat_row = run_row()
    detail_row = {
        **chat_row,
        "answer": "A [K1]",
        "final": {"answer": "A [K1]"},
        "events": [{"event": "run_start", "data": {"seq": 1}}],
    }
    repo = MemoryRunsRepo([detail_row, run_row(source="eval", id=uuid.uuid4())])
    with make_client(StreamingFakeLLM(), repo) as c:
        lst = c.get("/api/runs", params={"limit": 5})
        ev = c.get("/api/runs", params={"source": "eval"})
        one = c.get(f"/api/runs/{chat_row['id']}")
    assert lst.status_code == 200 and len(lst.json()) == 1
    assert set(lst.json()[0]) == {
        "id", "created_at", "question", "mode", "status", "refused", "confidence_band",
        "critic_verdict", "iterations", "latency_ms", "source",
    }  # fmt: skip
    assert len(ev.json()) == 1
    body = one.json()
    assert body["id"] == str(chat_row["id"]) and body["answer"] == "A [K1]"
    assert body["events"] == [{"event": "run_start", "data": {"seq": 1}}]
    assert body["final"] == {"answer": "A [K1]"}


def test_runs_errors():
    with make_client(StreamingFakeLLM(), MemoryRunsRepo()) as c:
        assert c.get(f"/api/runs/{uuid.uuid4()}").json()["error"]["code"] == "not_found"
        assert c.get("/api/runs/not-a-uuid").status_code == 404
        bad = c.get("/api/runs", params={"limit": 0})
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"
        assert c.get("/api/runs", params={"source": "x"}).status_code == 422
    with make_client(StreamingFakeLLM(), None) as c:
        assert c.get("/api/runs").status_code == 503
