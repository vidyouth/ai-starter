import os

import pytest

from app.ai.fake import FakeEmbedder
from app.db.pool import create_pool
from app.db.repos.documents import ChunksRepo, DocumentsRepo
from app.services.ingest.extract import IngestError
from app.services.ingest.pipeline import (
    embed_text,
    ingest_bytes,
    ingest_seed_file,
    slugify,
)
from app.services.ingest.split import Chunk
from tests.services.memrepos import MemChunks, MemDocs

MD = (
    "# Pump Guide\n\n## Torque drift\n\n"
    + "The torque drifts when the clamp wears. " * 40
    + "\n\n## Cooling\n\n"
    + "Check the coolant level every shift. " * 40
).encode()


def _kw(docs, chunks, emb=None):
    return {
        "docs": docs,
        "chunks": chunks,
        "embedder": emb or FakeEmbedder(dim=8),
        "embedding_model": "fake-embedding",
    }


async def test_ready_with_chunks_and_prefix():
    docs = MemDocs()
    chunks = MemChunks(docs)
    emb = FakeEmbedder(dim=8)
    doc = await ingest_bytes(filename="pump.md", data=MD, source="seed", **_kw(docs, chunks, emb))
    assert doc["status"] == "ready"
    assert doc["title"] == "Pump Guide" and doc["slug"] == "pump-guide"
    assert doc["chunk_count"] == len(chunks.rows) > 0
    assert docs.rows[doc["id"]]["status"] == "ready"
    assert {m for _, _, m in chunks.rows} == {"fake-embedding"}
    assert emb.calls[0][1] == "document"
    assert chunks.rows[0][1].heading_path


def test_embed_text_prefix():
    c = Chunk(None, ["A", "B"], 0, "body")
    assert embed_text("T", c) == "T > A > B\n\nbody"
    assert embed_text("T", Chunk(None, [], 0, "body")) == "T\n\nbody"


async def test_failed_on_no_extractable_text_has_error():
    docs = MemDocs()
    doc = await ingest_bytes(filename="tiny.txt", data=b"too short", **_kw(docs, MemChunks(docs)))
    assert doc["status"] == "failed"
    assert doc["error"] == "no_extractable_text"
    assert docs.rows[doc["id"]]["status"] == "failed"


async def test_failed_on_insert_error_records_message():
    docs = MemDocs()
    doc = await ingest_bytes(filename="p.md", data=MD, **_kw(docs, MemChunks(docs, fail=True)))
    assert doc["status"] == "failed"
    assert "db exploded" in doc["error"]
    assert docs.rows[doc["id"]]["chunk_count"] == 0


async def test_duplicate_raises_before_row_and_slug_collision():
    docs = MemDocs()
    chunks = MemChunks(docs)
    await ingest_bytes(filename="p.md", data=MD, **_kw(docs, chunks))
    with pytest.raises(IngestError) as ei:
        await ingest_bytes(filename="p.md", data=MD, **_kw(docs, chunks))
    assert ei.value.code == "duplicate_document"
    other = await ingest_bytes(filename="p2.md", data=MD + b"\n\nextra words", **_kw(docs, chunks))
    assert other["slug"] == "pump-guide-2"
    assert slugify("!!!") == "document"


async def test_seed_file_idempotent_and_retries_failed(tmp_path):
    f = tmp_path / "pump.md"
    f.write_bytes(MD)
    docs = MemDocs()
    chunks = MemChunks(docs)
    o1, d1 = await ingest_seed_file(str(f), **_kw(docs, chunks))
    o2, _ = await ingest_seed_file(str(f), **_kw(docs, chunks))
    assert (o1, d1["source"], o2) == ("ingested", "seed", "skipped")
    assert len(docs.rows) == 1
    bad = MemChunks(MemDocs(), fail=True)
    o3, d3 = await ingest_seed_file(str(f), **_kw(bad.docs, bad))
    assert d3["status"] == "failed"
    good = MemChunks(bad.docs)
    o4, d4 = await ingest_seed_file(str(f), **_kw(bad.docs, good))
    assert (o3, o4, d4["status"]) == ("ingested", "retried", "ready")
    assert len(bad.docs.rows) == 1


@pytest.mark.db
async def test_real_repos_roundtrip_and_cascade():
    pool = create_pool(os.environ["DATABASE_URL_TEST"])
    assert pool is not None
    await pool.open(wait=True)
    docs, chunks = DocumentsRepo(pool), ChunksRepo(pool)
    doc = None
    try:
        doc = await ingest_bytes(
            filename="t23-pytest.md",
            data=MD + b"\n\nunique-t23-marker",
            docs=docs,
            chunks=chunks,
            embedder=FakeEmbedder(dim=1536),
            embedding_model="fake-embedding",
            source="seed",
        )
        assert doc["status"] == "ready"
        assert await chunks.count(doc["id"]) == doc["chunk_count"] > 0
        stored = await docs.get(doc["id"])
        assert stored["status"] == "ready" and stored["chunk_count"] == doc["chunk_count"]
    finally:
        if doc is not None:
            await docs.delete(doc["id"])
        await pool.close()
