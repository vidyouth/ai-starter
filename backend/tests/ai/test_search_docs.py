import os
import uuid

import pytest

from app.ai.fake import FakeEmbedder
from app.ai.tools.schemas import SearchDocsArgs
from app.ai.tools.search_docs import build_result, search_docs
from app.db.pool import create_pool
from app.db.repos.documents import ChunkRow, ChunksRepo, DocumentsRepo


def _row(sim: float, content: str = "c") -> dict:
    return {
        "id": uuid.uuid4(),
        "doc_id": uuid.uuid4(),
        "doc_title": "T",
        "doc_slug": "t",
        "page": None,
        "heading_path": ["A"],
        "content": content,
        "similarity": sim,
    }


def test_threshold_drops_and_counts():
    res = build_result([_row(0.9), _row(0.6), _row(0.4), _row(0.2)], min_similarity=0.55)
    assert [c.similarity for c in res.chunks] == [0.9, 0.6]
    assert res.dropped_below_threshold == 2
    assert res.max_similarity == 0.9


def test_threshold_is_inclusive():
    res = build_result([_row(0.55)], min_similarity=0.55)
    assert len(res.chunks) == 1 and res.dropped_below_threshold == 0


def test_refs_sequential_and_offset():
    rows = [_row(0.9), _row(0.8), _row(0.7)]
    assert [c.ref for c in build_result(rows, min_similarity=0).chunks] == ["S1", "S2", "S3"]
    offset = build_result(rows, min_similarity=0, ref_start=4)
    assert [c.ref for c in offset.chunks] == ["S4", "S5", "S6"]


def test_refs_skip_dropped_rows():
    res = build_result([_row(0.9), _row(0.1), _row(0.8)], min_similarity=0.5)
    assert [c.ref for c in res.chunks] == ["S1", "S2"]


def test_empty_result():
    res = build_result([], min_similarity=0.5)
    assert res.chunks == [] and res.max_similarity is None and res.dropped_below_threshold == 0


def test_all_dropped():
    res = build_result([_row(0.1), _row(0.2)], min_similarity=0.5)
    assert res.chunks == [] and res.max_similarity is None and res.dropped_below_threshold == 2


def test_args_validation():
    with pytest.raises(ValueError):
        SearchDocsArgs(query="ab")
    with pytest.raises(ValueError):
        SearchDocsArgs(query="valid query", k=11)
    assert SearchDocsArgs(query="valid query").k == 6


class _StubRepo:
    def __init__(self, rows):
        self.rows, self.kwargs = rows, None

    async def search(self, vec, **kw):
        self.kwargs = {"dim": len(vec), **kw}
        return self.rows


async def test_search_docs_uses_query_task_and_embedder_model():
    emb = FakeEmbedder(dim=8)
    repo = _StubRepo([_row(0.9), _row(0.3)])
    res = await search_docs(
        SearchDocsArgs(query="hello world", k=3), repo=repo, embedder=emb, min_similarity=0.5
    )
    assert emb.calls == [(1, "query")]
    assert repo.kwargs == {"dim": 8, "embedding_model": "fake-embedding", "k": 3, "doc_ids": None}
    assert len(res.chunks) == 1 and res.dropped_below_threshold == 1


_FIXTURE = [
    ("alpha", "Alpha section about pumps"),
    ("beta", "Beta section about valves"),
    ("gamma", "Gamma section about seals"),
]


@pytest.mark.db
async def test_search_returns_ordered_similarities_against_ingested_fixture():
    pool = create_pool(os.environ["DATABASE_URL_TEST"])
    assert pool is not None
    await pool.open(wait=True)
    emb = FakeEmbedder()
    docs, chunks = DocumentsRepo(pool), ChunksRepo(pool)
    doc = None
    try:
        tag = uuid.uuid4().hex
        doc = await docs.create(
            title="Search fixture",
            slug=f"search-fixture-{tag}",
            filename="f.md",
            mime_type="text/markdown",
            size_bytes=1,
            sha256=tag,
            source="seed",
            embedding_model=emb.model,
        )
        vecs = await emb.embed([t for _, t in _FIXTURE], task="document")
        pairs = zip(_FIXTURE, vecs, strict=True)
        rows = [ChunkRow(i, None, [n], t, v) for i, ((n, t), v) in enumerate(pairs)]
        await chunks.insert_and_mark_ready(
            doc["id"], rows, embedding_model=emb.model, page_count=None
        )
        res = await search_docs(
            SearchDocsArgs(query=_FIXTURE[1][1], k=3, doc_ids=[doc["id"]]),
            repo=chunks,
            embedder=emb,
            min_similarity=-1.0,
        )
        sims = [c.similarity for c in res.chunks]
        assert len(sims) == 3 and sims == sorted(sims, reverse=True)
        assert res.chunks[0].heading_path == ["beta"] and res.chunks[0].similarity > 0.999
        assert [c.ref for c in res.chunks] == ["S1", "S2", "S3"]
        # a model filter that matches nothing returns nothing
        assert await chunks.search(vecs[0], embedding_model="other", k=3) == []
    finally:
        if doc is not None:
            await docs.delete(doc["id"])
        await pool.close()
