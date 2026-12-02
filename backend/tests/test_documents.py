"""Documents endpoints #6-#11 with in-memory stores and a fake embedder (no DB, no network)."""

import uuid
from typing import Literal

import pytest
from fastapi.testclient import TestClient

from app.api.documents import Stores, get_embedder_factory, get_stores
from app.config import Settings, get_settings
from app.main import create_app
from tests.services.memrepos import MemChunks, MemDocs

MD = b"# Capper Manual\n\n## Torque\n\n" + b"Torque drift on the capper causes stoppages. " * 30


class FakeEmbedder:
    async def embed(self, texts: list[str], *, task: Literal["document", "query"]):
        return [[0.1] * 4 for _ in texts]


class BoomEmbedder:
    async def embed(self, texts, *, task):
        raise RuntimeError("embed down")


@pytest.fixture
def mem():
    docs = MemDocs()
    return Stores(docs, MemChunks(docs))


def make_client(mem: Stores, embedder=None) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    app.dependency_overrides[get_stores] = lambda: mem
    emb = embedder or FakeEmbedder()
    app.dependency_overrides[get_embedder_factory] = lambda: lambda: emb
    return TestClient(app)


@pytest.fixture
def client(mem):
    with make_client(mem) as c:
        yield c


def upload(client, files, **data):
    return client.post("/api/documents", files=files, data=data)


def md_file(name="a.md", body=MD):
    return ("files", (name, body, "text/markdown"))


def test_upload_202_then_ready_with_chunks(client):
    r = upload(client, [md_file()])
    assert r.status_code == 202
    body = r.json()
    assert body["rejected"] == []
    assert body["accepted"][0]["status"] == "processing"
    doc_id = body["accepted"][0]["id"]
    # TestClient runs BackgroundTasks before returning, so ingestion is already done.
    doc = client.get(f"/api/documents/{doc_id}").json()
    assert doc["status"] == "ready" and doc["chunk_count"] >= 1
    assert doc["title"] == "Capper Manual"
    items = client.get("/api/documents").json()["items"]
    assert [d["id"] for d in items] == [doc_id]


def test_upload_title_applies_to_single_file_only(client):
    r = upload(client, [md_file()], title="My Title")
    assert r.json()["accepted"][0]["title"] == "My Title"
    r = upload(
        client,
        [md_file("b.md", b"# Bee\n\n" + MD), md_file("c.md", b"# Sea\n\n" + MD)],
        title="Ignored",
    )
    assert {d["title"] for d in r.json()["accepted"]} == {"Bee", "Sea"}


def test_mixed_batch_returns_202_with_per_file_rejections(client):
    r = upload(client, [md_file(), ("files", ("x.docx", b"zzz", "application/octet-stream"))])
    assert r.status_code == 202
    body = r.json()
    assert len(body["accepted"]) == 1
    assert body["rejected"] == [
        {
            "filename": "x.docx",
            "code": "unsupported_type",
            "message": "Only .pdf, .md, .txt files are accepted",
        }
    ]


def test_all_rejected_uses_first_rejection_status(client):
    r = upload(
        client, [("files", ("x.docx", b"z", "x/y")), ("files", ("bad.md", b"\xff\xfe", "x/y"))]
    )
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_type"


def test_invalid_file_400(client):
    r = upload(client, [("files", ("bad.pdf", b"not a pdf", "application/pdf"))])
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_file"


def test_too_many_files_400(client):
    r = upload(client, [md_file(f"f{i}.md", MD + bytes([65 + i])) for i in range(6)])
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "too_many_files"


def test_file_too_large_413(client):
    r = upload(client, [("files", ("big.txt", b"a" * (10 * 1024 * 1024 + 1), "text/plain"))])
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "file_too_large"


def test_duplicate_409_with_existing_id(client):
    first = upload(client, [md_file()]).json()["accepted"][0]["id"]
    r = upload(client, [md_file("again.md")])
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "duplicate_document"
    assert err["details"]["existing_id"] == first


def test_duplicate_within_batch_is_a_per_file_rejection(client):
    r = upload(client, [md_file("a.md"), md_file("copy.md")])
    assert r.status_code == 202
    body = r.json()
    assert len(body["accepted"]) == 1
    assert body["rejected"][0]["code"] == "duplicate_document"


def test_no_extractable_text_becomes_failed_after_202(client):
    r = upload(client, [md_file("tiny.md", b"hi")])
    assert r.status_code == 202
    doc = client.get(f"/api/documents/{r.json()['accepted'][0]['id']}").json()
    assert doc["status"] == "failed" and doc["error"] == "no_extractable_text"


def test_embedder_failure_marks_failed(mem):
    with make_client(mem, BoomEmbedder()) as c:
        r = upload(c, [md_file()])
        assert r.status_code == 202
        doc = c.get(f"/api/documents/{r.json()['accepted'][0]['id']}").json()
    assert doc["status"] == "failed" and "embed down" in doc["error"]


def test_no_files_is_422(client):
    r = client.post("/api/documents")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_get_document_404_and_422(client):
    assert client.get(f"/api/documents/{uuid.uuid4()}").status_code == 404
    assert client.get("/api/documents/not-a-uuid").status_code == 422


def test_delete_204_cascades_then_404(client, mem):
    doc_id = upload(client, [md_file()]).json()["accepted"][0]["id"]
    assert client.delete(f"/api/documents/{doc_id}").status_code == 204
    assert client.get("/api/documents").json()["items"] == []
    assert client.delete(f"/api/documents/{doc_id}").status_code == 404
    assert client.get(f"/api/documents/{doc_id}/chunks").status_code == 404


def test_list_newest_first(client):
    a = upload(client, [md_file("a.md", b"# A\n\n" + MD)]).json()["accepted"][0]["id"]
    b = upload(client, [md_file("b.md", b"# B\n\n" + MD)]).json()["accepted"][0]["id"]
    assert [d["id"] for d in client.get("/api/documents").json()["items"]] == [b, a]


def test_chunks_paging_and_chunk_by_id(client):
    body = b"# Big\n\n" + b"\n\n".join(f"Paragraph {i}. ".encode() * 60 for i in range(8))
    doc_id = upload(client, [md_file("big.md", body)]).json()["accepted"][0]["id"]
    full = client.get(f"/api/documents/{doc_id}/chunks").json()
    assert full["total"] == len(full["items"]) >= 3
    page = client.get(f"/api/documents/{doc_id}/chunks?offset=1&limit=1").json()
    assert page["total"] == full["total"]
    assert [c["chunk_idx"] for c in page["items"]] == [full["items"][1]["chunk_idx"]]
    chunk = page["items"][0]
    one = client.get(f"/api/chunks/{chunk['id']}")
    assert one.status_code == 200 and one.json() == chunk
    assert one.json()["doc_title"] == "Big"


def test_chunks_validation_and_chunk_404(client):
    doc_id = upload(client, [md_file()]).json()["accepted"][0]["id"]
    assert client.get(f"/api/documents/{doc_id}/chunks?limit=0").status_code == 422
    assert client.get(f"/api/documents/{doc_id}/chunks?offset=-1").status_code == 422
    r = client.get(f"/api/chunks/{uuid.uuid4()}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_db_unavailable_503(client):
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    with TestClient(app) as c:  # no DATABASE_URL -> pool is None
        r = c.get("/api/documents")
    assert r.status_code == 503 and r.json()["error"]["code"] == "db_unavailable"
