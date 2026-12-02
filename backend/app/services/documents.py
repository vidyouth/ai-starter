"""Document use-cases (API.md section 3 #6-#11). No FastAPI imports; stores are injected."""

import hashlib
from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.services.ingest.extract import IngestError, ValidatedUpload
from app.services.ingest.pipeline import DocsStore, register_upload

MAX_FILES = 5


class DocsReadStore(DocsStore, Protocol):
    async def list_all(self) -> list[dict[str, Any]]: ...
    async def get(self, doc_id: Any) -> dict[str, Any] | None: ...


class ChunksReadStore(Protocol):
    async def count(self, doc_id: Any) -> int: ...
    async def list_for_doc(self, doc_id: Any, offset: int, limit: int) -> list[dict[str, Any]]: ...
    async def get(self, chunk_id: Any) -> dict[str, Any] | None: ...


@dataclass
class Rejection:
    filename: str
    code: str
    message: str
    status_code: int
    existing_id: Any = None


@dataclass
class UploadOutcome:
    accepted: list[tuple[dict[str, Any], ValidatedUpload]] = field(default_factory=list)
    rejected: list[Rejection] = field(default_factory=list)


class TooManyFiles(Exception):
    """File count outside 1..MAX_FILES."""


class NotFound(Exception):
    pass


async def _tee_hash(chunks: AsyncIterable[bytes], hasher: "hashlib._Hash") -> AsyncIterator[bytes]:
    async for chunk in chunks:
        hasher.update(chunk)
        yield chunk


async def register_files(
    files: list[tuple[str, AsyncIterable[bytes]]],
    *,
    docs: DocsStore,
    embedding_model: str,
    title: str | None,
) -> UploadOutcome:
    """Validate each file in order and insert its processing row. Per-file failures become
    rejections and the rest of the batch continues. `title` applies to a single file only."""
    if not 1 <= len(files) <= MAX_FILES:
        raise TooManyFiles(len(files))
    out = UploadOutcome()
    for filename, chunks in files:
        hasher = hashlib.sha256()
        try:
            doc, upload = await register_upload(
                filename=filename,
                chunks=_tee_hash(chunks, hasher),
                docs=docs,
                embedding_model=embedding_model,
                title=title if len(files) == 1 and title else None,
            )
        except IngestError as exc:
            existing_id = None
            if exc.code == "duplicate_document":  # IngestError carries no id: look it up
                existing = await docs.get_by_sha(hasher.hexdigest())
                existing_id = existing["id"] if existing else None
            out.rejected.append(
                Rejection(filename, exc.code, exc.message, exc.status_code, existing_id)
            )
            continue
        out.accepted.append((doc, upload))
    return out


async def get_document(docs: DocsReadStore, doc_id: Any) -> dict[str, Any]:
    doc = await docs.get(doc_id)
    if doc is None:
        raise NotFound
    return doc


async def list_chunks(
    docs: DocsReadStore, chunks: ChunksReadStore, doc_id: Any, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    await get_document(docs, doc_id)
    return await chunks.list_for_doc(doc_id, offset, limit), await chunks.count(doc_id)
