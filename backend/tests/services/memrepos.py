"""In-memory DocsStore / ChunksStore for pipeline tests."""

import uuid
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
            **fields,
        }
        self.rows[row["id"]] = row
        return dict(row)

    async def mark_failed(self, doc_id: Any, error: str) -> None:
        self.rows[doc_id].update(status="failed", error=error)

    async def delete(self, doc_id: Any) -> int:
        return 1 if self.rows.pop(doc_id, None) else 0


class MemChunks:
    def __init__(self, docs: MemDocs, fail: bool = False) -> None:
        self.docs = docs
        self.fail = fail
        self.rows: list[tuple[Any, ChunkRow, str]] = []

    async def insert_and_mark_ready(
        self, doc_id: Any, rows: list[ChunkRow], *, embedding_model: str, page_count: int | None
    ) -> None:
        if self.fail:
            raise RuntimeError("db exploded")
        self.rows += [(doc_id, r, embedding_model) for r in rows]
        self.docs.rows[doc_id].update(status="ready", chunk_count=len(rows), page_count=page_count)
