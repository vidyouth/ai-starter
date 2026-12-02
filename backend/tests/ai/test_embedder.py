"""Embedder tests (no network): batching, normalisation, dim, 429 retry, FakeEmbedder."""

import math

import pytest
from google.genai import errors

from app.ai.base import LLMError
from app.ai.embeddings import BATCH_SIZE, GeminiEmbedder
from app.ai.fake import FakeEmbedder

DIM = 1536


class Stub(GeminiEmbedder):
    """Replaces the network call; `failures` are raised first, one per call."""

    def __init__(self, failures: list[Exception] | None = None, **kw) -> None:
        async def no_sleep(_: float) -> None:
            return None

        super().__init__("test-key", sleep=no_sleep, **kw)
        self.failures = list(failures or [])
        self.batches: list[tuple[int, str]] = []

    async def _embed_batch(self, batch, task_type):
        self.batches.append((len(batch), task_type))
        if self.failures:
            raise self.failures.pop(0)
        return [[3.0, 4.0] + [0.0] * (DIM - 2) for _ in batch]


def rate_limit() -> errors.APIError:
    return errors.APIError(429, {"error": {"message": "quota"}})


async def test_batches_of_100_and_task_type():
    e = Stub()
    out = await e.embed([f"t{i}" for i in range(250)], task="document")
    assert [n for n, _ in e.batches] == [100, 100, 50]
    assert {t for _, t in e.batches} == {"RETRIEVAL_DOCUMENT"}
    assert len(out) == 250
    assert BATCH_SIZE == 100


async def test_query_task_type():
    e = Stub()
    await e.embed(["q"], task="query")
    assert e.batches == [(1, "RETRIEVAL_QUERY")]


async def test_normalised_and_dim():
    out = await Stub().embed(["a", "b"], task="query")
    for v in out:
        assert len(v) == DIM
        assert abs(math.sqrt(sum(x * x for x in v)) - 1.0) < 1e-6
    assert out[0][:2] == pytest.approx([0.6, 0.8])


async def test_empty_input():
    e = Stub()
    assert await e.embed([], task="document") == []
    assert e.batches == []


async def test_retries_429_then_succeeds():
    e = Stub(failures=[rate_limit(), rate_limit()])
    out = await e.embed(["x"], task="query")
    assert len(out) == 1
    assert len(e.batches) == 3


async def test_429_exhausts_retries():
    e = Stub(failures=[rate_limit()] * 5)
    with pytest.raises(LLMError) as ei:
        await e.embed(["x"], task="query")
    assert ei.value.code == "rate_limited"
    assert len(e.batches) == 3  # 1 try + 2 retries


async def test_non_retryable_fails_fast():
    e = Stub(failures=[errors.APIError(400, {"error": {"message": "bad"}})])
    with pytest.raises(LLMError):
        await e.embed(["x"], task="query")
    assert len(e.batches) == 1


def test_missing_key_raises():
    with pytest.raises(LLMError):
        GeminiEmbedder("")


async def test_fake_embedder_stable_unit_and_distinct():
    f = FakeEmbedder()
    a1, b = await f.embed(["alpha", "beta"], task="document")
    (a2,) = await FakeEmbedder().embed(["alpha"], task="query")
    assert a1 == a2
    assert a1 != b
    assert len(a1) == f.dim == DIM
    assert abs(math.sqrt(sum(x * x for x in a1)) - 1.0) < 1e-6
