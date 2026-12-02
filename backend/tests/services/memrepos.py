"""In-memory DocsStore / ChunksStore for pipeline tests."""

import uuid
from datetime import UTC, datetime
from typing import Any

from app.db.repos.documents import ChunkRow


class MemDocs:
    def __init__(self) -> None:
        self.rows: dict[Any, dict[str, Any]] = {}

    async def sha_exists(self, sha256: str) -> bool:
        return any(r["sha256"] == sha256 for r in self.rows.values())

    async def get_by_sha(self, sha256: str):
        return next((r for r in self.rows.values() if r["sha256"] == sha256), None)

    async def slug_exists(self, slug: str) -> bool:
        return any(r["slug"] == slug for r in self.rows.values())

    async def create(self, **fields: Any) -> dict[str, Any]:
        row = {
            "id": uuid.uuid4(),
            "status": "processing",
            "error": None,
            "page_count": None,
            "chunk_count": 0,
            "created_at": datetime.now(UTC),
            "updated_at": datetime.now(UTC),
            **fields,
        }
        self.rows[row["id"]] = row
        return dict(row)

    async def list_all(self) -> list[dict[str, Any]]:
        return sorted(self.rows.values(), key=lambda r: r["created_at"], reverse=True)

    async def get(self, doc_id: Any) -> dict[str, Any] | None:
        return self.rows.get(doc_id)

    async def mark_failed(self, doc_id: Any, error: str) -> None:
        self.rows[doc_id].update(status="failed", error=error)

    async def delete(self, doc_id: Any) -> int:
        return 1 if self.rows.pop(doc_id, None) else 0


class MemChunks:
    def __init__(self, docs: MemDocs, fail: bool = False) -> None:
        self.docs = docs
        self.fail = fail
        self.rows: list[tuple[Any, ChunkRow, str]] = []
        self.ids: list[Any] = []

    async def insert_and_mark_ready(
        self, doc_id: Any, rows: list[ChunkRow], *, embedding_model: str, page_count: int | None
    ) -> None:
        if self.fail:
            raise RuntimeError("db exploded")
        self.rows += [(doc_id, r, embedding_model) for r in rows]
        self.ids += [uuid.uuid4() for _ in rows]
        self.docs.rows[doc_id].update(status="ready", chunk_count=len(rows), page_count=page_count)

    def _out(self, i: int) -> dict[str, Any]:
        doc_id, r, _ = self.rows[i]
        return {
            "id": self.ids[i],
            "doc_id": doc_id,
            "doc_title": self.docs.rows[doc_id]["title"],
            "chunk_idx": r.chunk_idx,
            "page": r.page,
            "heading_path": r.heading_path,
            "content": r.content,
            "char_count": len(r.content),
        }

    async def count(self, doc_id: Any) -> int:
        return sum(1 for d, _, _ in self.rows if d == doc_id)

    async def list_for_doc(self, doc_id: Any, offset: int, limit: int) -> list[dict[str, Any]]:
        out = [self._out(i) for i, (d, _, _) in enumerate(self.rows) if d == doc_id]
        out.sort(key=lambda c: c["chunk_idx"])
        return out[offset : offset + limit]

    async def get(self, chunk_id: Any) -> dict[str, Any] | None:
        return next((self._out(i) for i, cid in enumerate(self.ids) if cid == chunk_id), None)
