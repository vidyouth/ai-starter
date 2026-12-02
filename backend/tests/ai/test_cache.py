import os
import time
import uuid
from typing import Any

import pytest
from pydantic import BaseModel

from app.ai.base import Message
from app.ai.cache import (
    CachedLLM,
    cache_key,
    canonical_json,
    effective_cache_mode,
    replay_chunks,
)
from app.ai.fake import FakeLLM

MSGS = [Message(role="user", content="Why did press 3 stop?")]


class Plan(BaseModel):
    action: str
    n: int


class MemoryStore:
    """In-memory CacheStore with the same hit_count semantics as CacheRepo."""

    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}
        self.fail = False

    async def get(self, key: str) -> dict[str, Any] | None:
        if self.fail:
            raise ConnectionError("db down")
        row = self.rows.get(key)
        if row:
            row["hit_count"] += 1
        return row

    async def put(self, *, key: str, **kw: Any) -> None:
        if self.fail:
            raise ConnectionError("db down")
        self.rows.setdefault(key, {**kw, "hit_count": 0})


async def collect(llm: CachedLLM, msgs: list[Message] = MSGS) -> str:
    return "".join([d.text async for d in llm.stream_text(msgs, tier="main", purpose="chat")])


async def no_sleep(_: float) -> None:
    return None


def make(mode: str, store: MemoryStore | None = None, texts: list[str] | None = None):
    store = store if store is not None else MemoryStore()
    fake = FakeLLM(texts=texts or ["The hydraulic pump overheated at 14:02."])
    return CachedLLM(fake, store, mode, sleep=no_sleep), fake, store  # type: ignore[arg-type]


def key(**over: Any) -> str:
    args: dict[str, Any] = dict(
        provider="gemini",
        model="m",
        purpose="chat",
        prompt_version="v1",
        messages=MSGS,
        schema=None,
        temperature=0.2,
    )
    return cache_key(**{**args, **over})


def test_canonical_json_stable_under_dict_ordering():
    assert canonical_json({"b": 1, "a": {"y": 2, "x": 3}}) == canonical_json(
        {"a": {"x": 3, "y": 2}, "b": 1}
    )


def test_key_stable_and_sensitive():
    assert key() == key()
    assert len(key()) == 64
    assert key() != key(model="m2")
    assert key() != key(purpose="plan")
    assert key() != key(prompt_version="v2")
    assert key() != key(temperature=0.0)
    assert key() != key(schema=Plan)
    assert key() != key(messages=[Message(role="user", content="other")])


def test_effective_mode():
    assert effective_cache_mode("off", True) == "read_write"
    assert effective_cache_mode("off", False) == "off"
    assert effective_cache_mode("read", True) == "read"


async def test_read_write_stores_then_hits_without_calling_llm():
    llm, fake, store = make("read_write")
    first = await collect(llm)
    assert len(store.rows) == 1 and len(fake.calls) == 1
    second = await collect(llm)
    assert second == first
    assert len(fake.calls) == 1  # served from cache
    assert llm.last_usage().cached_calls == 1
    assert next(iter(store.rows.values()))["hit_count"] == 1


async def test_read_hits_and_bumps_but_never_stores():
    seeded_llm, _, store = make("read_write")
    await collect(seeded_llm)
    llm, fake, _ = make("read", store)
    assert await collect(llm) == "The hydraulic pump overheated at 14:02."
    assert next(iter(store.rows.values()))["hit_count"] == 1
    assert fake.calls == []
    # a miss in read mode goes live and does not store
    other = [Message(role="user", content="new question")]
    await collect(llm, other)
    assert len(fake.calls) == 1 and len(store.rows) == 1


async def test_off_bypasses_cache_entirely():
    llm, fake, store = make("off")
    await collect(llm)
    await collect(llm)
    assert len(fake.calls) == 2
    assert store.rows == {}


async def test_no_store_means_off():
    llm = CachedLLM(FakeLLM(texts=["a", "b"]), None, "read_write", sleep=no_sleep)
    assert llm.mode == "off"
    assert await collect(llm) == "a"


async def test_complete_json_roundtrip():
    store = MemoryStore()
    fake = FakeLLM(json_responses=[{"action": "stop", "n": 3}])
    llm = CachedLLM(fake, store, "read_write", sleep=no_sleep)  # type: ignore[arg-type]
    a = await llm.complete_json(MSGS, Plan, purpose="plan")
    b = await llm.complete_json(MSGS, Plan, purpose="plan")  # FakeLLM has no 2nd response
    assert a == b == Plan(action="stop", n=3)
    assert len(fake.calls) == 1
    assert llm.last_usage().cached_calls == 1


async def test_cache_failure_degrades_to_live_call():
    store = MemoryStore()
    store.fail = True
    llm, fake, _ = make("read_write", store)
    assert await collect(llm) == "The hydraulic pump overheated at 14:02."
    assert len(fake.calls) == 1


async def test_partial_stream_is_not_cached():
    llm, _, store = make("read_write")
    gen = llm.stream_text(MSGS, tier="main", purpose="chat")
    await anext(gen)
    await gen.aclose()
    assert store.rows == {}


async def test_replay_chunk_sizes_and_timing_within_50_percent():
    text = "x" * 600  # 30 chunks -> last chunk due at 29 * 15 ms = 435 ms
    t0 = time.monotonic()
    stamps: list[float] = []
    chunks: list[str] = []
    async for c in replay_chunks(text):
        chunks.append(c)
        stamps.append(time.monotonic() - t0)
    assert "".join(chunks) == text
    assert all(len(c) == 20 for c in chunks) and len(chunks) == 30
    expected = 29 * 0.015
    assert expected * 0.5 <= stamps[-1] <= expected * 1.5
    gaps = [b - a for a, b in zip(stamps, stamps[1:], strict=False)]
    assert 0.015 * 0.5 <= sum(gaps) / len(gaps) <= 0.015 * 1.5


async def test_cached_stream_replays_in_chunks():
    llm, _, _ = make("read_write", texts=["y" * 100])
    await collect(llm)
    deltas = [d.text async for d in llm.stream_text(MSGS, tier="main", purpose="chat")]
    assert deltas == ["y" * 20] * 5


@pytest.mark.db
async def test_cache_repo_against_real_table():
    from app.db.pool import create_pool
    from app.db.repos.cache import CacheRepo

    pool = create_pool(os.environ["DATABASE_URL_TEST"])
    assert pool is not None
    await pool.open(wait=True)
    repo = CacheRepo(pool)
    k = f"test-{uuid.uuid4().hex}"
    try:
        assert await repo.get(k) is None
        await repo.put(
            key=k,
            provider="gemini",
            model="m",
            purpose="chat",
            prompt_version="v1",
            response={"text": "hello"},
            usage={"input_tokens": 1, "output_tokens": 2},
        )
        row = await repo.get(k)
        assert row is not None and row["response"] == {"text": "hello"}
        assert row["hit_count"] == 1
        assert (await repo.get(k))["hit_count"] == 2  # type: ignore[index]
        # direct-mode round trip through the wrapper against the real table
        llm = CachedLLM(FakeLLM(texts=["live"]), repo, "read_write", sleep=no_sleep)
        assert await collect(llm) == "live"
        assert await collect(llm) == "live"
        assert llm.last_usage().cached_calls == 1
    finally:
        await repo.execute(
            "delete from llm_cache where key = %s or provider = 'gemini' "
            "and model = 'gemini-main' and purpose = 'chat'",
            (k,),
        )
        await pool.close()
