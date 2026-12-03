import uuid
from typing import Any

from fastapi.testclient import TestClient

from app.ai.base import LLMError
from app.ai.fake import FakeEmbedder, FakeLLM
from app.api.chat import get_chunk_searcher, get_llm_factory, get_runs_repo
from app.api.documents import get_embedder_factory
from app.config import Settings, get_settings
from app.main import create_app
from tests.test_chat import MemoryStore, parse


def row(sim: float, title: str = "Manual A", content: str = "Torque limit is 12 Nm.") -> dict:
    return {
        "id": uuid.uuid4(),
        "doc_id": uuid.uuid4(),
        "doc_title": title,
        "doc_slug": title.lower().replace(" ", "-"),
        "page": None,
        "heading_path": ["4 Troubleshooting"],
        "content": content,
        "similarity": sim,
    }


class FakeSearcher:
    def __init__(self, rows: list[dict[str, Any]] | Exception) -> None:
        self.rows = rows
        self.calls: list[dict[str, Any]] = []

    async def search(self, vec, *, embedding_model, k, doc_ids=None):
        self.calls.append({"k": k, "model": embedding_model, "dim": len(vec)})
        if isinstance(self.rows, Exception):
            raise self.rows
        return self.rows


def make_client(llm: FakeLLM, searcher: FakeSearcher, store: MemoryStore | None = None):
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    app.dependency_overrides[get_llm_factory] = lambda: lambda: llm
    app.dependency_overrides[get_runs_repo] = lambda: store
    app.dependency_overrides[get_chunk_searcher] = lambda: searcher
    app.dependency_overrides[get_embedder_factory] = lambda: lambda: FakeEmbedder(dim=8)
    return TestClient(app)


def names(evs) -> list[str]:
    return [e[0] for e in evs]


def test_strong_evidence_event_order_and_citations():
    llm = FakeLLM(texts=["Torque limit is 12 Nm [S1]. Check the head [S2] [S9]."])
    store = MemoryStore()
    searcher = FakeSearcher([row(0.85), row(0.8, "Manual B"), row(0.7, "Manual C"), row(0.3)])
    with make_client(llm, searcher, store) as c:
        r = c.post("/api/chat", json={"message": "What is the torque limit?", "mode": "rag"})
    evs = parse(r.text)
    n = names(evs)
    assert n[:3] == ["run_start", "tool_call", "tool_result"]
    assert n[-2:] == ["final", "done"] and set(n[3:-2]) == {"token"} and len(n) > 6
    assert evs[0][2]["mode"] == "rag"
    call, res = evs[1][2], evs[2][2]
    assert call["tool"] == "search_docs" and call["step_id"] == "s1" and call["iteration"] == 1
    assert call["args"] == {"query": "What is the torque limit?", "k": 6}
    assert res["ok"] and res["refs"] == ["S1", "S2", "S3"]
    assert res["summary"] == "3 chunks, max sim 0.85"
    assert res["preview"]["dropped_below_threshold"] == 1
    final = evs[-2][2]
    assert final["answer"] == "Torque limit is 12 Nm [S1]. Check the head [S2]."  # [S9] stripped
    assert [c["ref"] for c in final["citations"]] == ["S1", "S2"]
    assert final["refused"] is False and final["refusal_reason"] is None
    assert final["confidence"]["components"]["data"] is None
    assert final["confidence"]["components"]["retrieval"] is not None
    assert final["confidence"]["band"] in ("high", "medium", "low")
    assert final["critic"] is None and final["data_refs"] == [] and final["stats"] == []
    assert [e[1] for e in evs] == list(range(1, len(evs) + 1))
    # the model saw numbered evidence and the persona
    msgs = llm.calls[0]["messages"]
    assert llm.calls[0]["purpose"] == "rag_answer"
    assert "[S1] Manual A" in msgs[-1].content and msgs[0].role == "system"
    # persistence carries refused/confidence/iterations and no token events
    fin = store.finished[evs[0][2]["run_id"]]
    assert fin["status"] == "ok" and fin["refused"] is False and fin["iterations"] == 1
    assert fin["confidence_band"] == final["confidence"]["band"]
    assert fin["answer"] == final["answer"]
    assert [e["event"] for e in fin["events"]] == [
        "run_start",
        "tool_call",
        "tool_result",
        "final",
        "done",
    ]


def test_weak_evidence_refuses_without_llm_call():
    llm = FakeLLM(texts=["SHOULD NOT BE USED"])
    searcher = FakeSearcher([row(0.4, "Manual A"), row(0.35, "Manual B"), row(0.3, "Manual A")])
    store = MemoryStore()
    with make_client(llm, searcher, store) as c:
        r = c.post("/api/chat", json={"message": "Who won the football game?", "mode": "rag"})
    evs = parse(r.text)
    assert names(evs)[:3] == ["run_start", "tool_call", "tool_result"]
    assert names(evs)[-2:] == ["final", "done"]
    assert llm.calls == []
    assert evs[2][2]["summary"] == "0 chunks" and evs[2][2]["refs"] == []
    final = evs[-2][2]
    assert final["refused"] is True and final["refusal_reason"] == "weak_evidence"
    assert final["citations"] == [] and final["usage"]["llm_calls"] == 0
    assert "Manual A, Manual B" in final["answer"] and "{nearest_sources}" not in final["answer"]
    assert final["confidence"]["score"] == 0 and final["confidence"]["band"] == "low"
    assert "SHOULD NOT" not in r.text
    fin = store.finished[evs[0][2]["run_id"]]
    assert fin["refused"] is True and fin["confidence_band"] == "low" and fin["status"] == "ok"


def test_no_documents_refuses_without_listing_sources():
    with make_client(FakeLLM(), FakeSearcher([])) as c:
        r = c.post("/api/chat", json={"message": "anything at all", "mode": "rag"})
    final = parse(r.text)[-2][2]
    assert final["refused"] is True and "Closest" not in final["answer"]


def test_default_mode_follows_max_mode(monkeypatch):
    monkeypatch.setattr("app.api.modes.MAX_MODE", "rag")
    llm = FakeLLM(texts=["ok [S1]"])
    with make_client(llm, FakeSearcher([row(0.9)])) as c:
        evs = parse(c.post("/api/chat", json={"message": "question here"}).text)
        health = c.get("/health").json()
    assert evs[0][2]["mode"] == "rag" and health["max_mode"] == "rag"


def test_direct_mode_still_skips_retrieval():
    searcher = FakeSearcher([row(0.9)])
    with make_client(FakeLLM(texts=["hello"]), searcher) as c:
        evs = parse(c.post("/api/chat", json={"message": "hi", "mode": "direct"}).text)
    assert names(evs)[0] == "run_start" and "tool_call" not in names(evs)
    assert searcher.calls == []


def test_agent_mode_422_when_not_implemented(monkeypatch):
    monkeypatch.setattr("app.api.modes.MAX_MODE", "rag")
    with make_client(FakeLLM(), FakeSearcher([])) as c:
        r = c.post("/api/chat", json={"message": "hi", "mode": "agent"})
    assert r.status_code == 422


def test_search_failure_is_tool_error():
    with make_client(FakeLLM(), FakeSearcher(RuntimeError("db down"))) as c:
        evs = parse(c.post("/api/chat", json={"message": "question here", "mode": "rag"}).text)
    assert names(evs) == ["run_start", "tool_call", "tool_result", "error", "done"]
    assert evs[2][2]["ok"] is False and evs[3][2]["code"] == "tool_error"
    assert evs[3][2]["retryable"] is True and evs[4][2]["status"] == "error"


def test_llm_failure_during_answer_is_error_then_done():
    class Boom(FakeLLM):
        async def stream_text(self, *a, **kw):
            raise LLMError("rate_limited", "429", retryable=True)
            yield  # pragma: no cover

    with make_client(Boom(), FakeSearcher([row(0.9)])) as c:
        evs = parse(c.post("/api/chat", json={"message": "question here", "mode": "rag"}).text)
    assert names(evs)[-2:] == ["error", "done"] and evs[-2][2]["code"] == "llm_rate_limited"


def test_very_short_message_refuses_without_searching():
    searcher = FakeSearcher([row(0.9)])
    with make_client(FakeLLM(), searcher) as c:
        evs = parse(c.post("/api/chat", json={"message": "hi", "mode": "rag"}).text)
    assert names(evs) == ["run_start", "token", "final", "done"] and searcher.calls == []
    assert evs[2][2]["refused"] is True
