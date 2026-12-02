"""documents + doc_chunks access (DATA.md section 2.1). The only place that writes SQL for them."""

from dataclasses import dataclass
from typing import Any

from pgvector import Vector

from app.db.repos.base import BaseRepo

_DOC_COLS = (
    "id, title, slug, filename, mime_type, size_bytes, sha256, status, error, page_count, "
    "chunk_count, source, embedding_model, created_at, updated_at"
)

_CHUNK_SELECT = (
    "select c.id, c.doc_id, d.title as doc_title, c.chunk_idx, c.page, c.heading_path, "
    "c.content, c.char_count from doc_chunks c join documents d on d.id = c.doc_id"
)


@dataclass(frozen=True)
class ChunkRow:
    chunk_idx: int
    page: int | None
    heading_path: list[str]
    content: str
    embedding: list[float]


class DocumentsRepo(BaseRepo):
    async def sha_exists(self, sha256: str) -> bool:
        row = await self.fetch_one("select 1 as x from documents where sha256 = %s", (sha256,))
        return row is not None

    async def get_by_sha(self, sha256: str) -> dict[str, Any] | None:
        return await self.fetch_one(
            f"select {_DOC_COLS} from documents where sha256 = %s", (sha256,)
        )

    async def get(self, doc_id: Any) -> dict[str, Any] | None:
        return await self.fetch_one(f"select {_DOC_COLS} from documents where id = %s", (doc_id,))

    async def list_all(self) -> list[dict[str, Any]]:
        return await self.fetch_all(
            f"select {_DOC_COLS} from documents order by created_at desc, id"
        )

    async def slug_exists(self, slug: str) -> bool:
        row = await self.fetch_one("select 1 as x from documents where slug = %s", (slug,))
        return row is not None

    async def create(
        self,
        *,
        title: str,
        slug: str,
        filename: str,
        mime_type: str,
        size_bytes: int,
        sha256: str,
        source: str,
        embedding_model: str,
    ) -> dict[str, Any]:
        row = await self.fetch_one(
            "insert into documents (title, slug, filename, mime_type, size_bytes, sha256, "
            "source, embedding_model) values (%s,%s,%s,%s,%s,%s,%s,%s) "
            f"returning {_DOC_COLS}",
            (title, slug, filename, mime_type, size_bytes, sha256, source, embedding_model),
        )
        assert row is not None
        return row

    async def mark_failed(self, doc_id: Any, error: str) -> None:
        await self.execute(
            "update documents set status = 'failed', error = %s where id = %s", (error, doc_id)
        )

    async def delete(self, doc_id: Any) -> int:
        """Chunks go with it (on delete cascade)."""
        return await self.execute("delete from documents where id = %s", (doc_id,))


class ChunksRepo(BaseRepo):
    async def insert_and_mark_ready(
        self,
        doc_id: Any,
        rows: list[ChunkRow],
        *,
        embedding_model: str,
        page_count: int | None,
    ) -> None:
        """All chunks plus the status flip in ONE transaction: a document is never ready
        with partial chunks."""
        async with self._pool.connection() as conn, conn.transaction():
            async with conn.cursor() as cur:
                await cur.executemany(
                    "insert into doc_chunks (doc_id, chunk_idx, page, heading_path, content, "
                    "char_count, embedding, embedding_model) values (%s,%s,%s,%s,%s,%s,%s,%s)",
                    [
                        (
                            doc_id,
                            r.chunk_idx,
                            r.page,
                            r.heading_path,
                            r.content,
                            len(r.content),
                            Vector(r.embedding),
                            embedding_model,
                        )
                        for r in rows
                    ],
                )
            await conn.execute(
                "update documents set status = 'ready', error = null, chunk_count = %s, "
                "page_count = %s where id = %s",
                (len(rows), page_count, doc_id),
            )

    async def count(self, doc_id: Any) -> int:
        row = await self.fetch_one(
            "select count(*) as n from doc_chunks where doc_id = %s", (doc_id,)
        )
        return int(row["n"]) if row else 0

    async def list_for_doc(self, doc_id: Any, offset: int, limit: int) -> list[dict[str, Any]]:
        return await self.fetch_all(
            f"{_CHUNK_SELECT} where c.doc_id = %s order by c.chunk_idx offset %s limit %s",
            (doc_id, offset, limit),
        )

    async def get(self, chunk_id: Any) -> dict[str, Any] | None:
        return await self.fetch_one(f"{_CHUNK_SELECT} where c.id = %s", (chunk_id,))
