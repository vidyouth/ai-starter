"""Ingestion pipeline (ARCHITECTURE section 9): validate, row(processing), extract, split,
embed, one-transaction insert, ready. Any failure after the row exists marks it failed with
the error text. No FastAPI imports; repos are injected (Protocols) so tests use in-memory ones.
"""

import asyncio
import hashlib
import io
import logging
import re
from collections.abc import AsyncIterable, AsyncIterator, Sequence
from pathlib import Path, PurePath
from typing import Any, Literal, Protocol

from pypdf import PdfReader

from app.db.repos.documents import ChunkRow
from app.services.ingest.extract import (
    IngestError,
    ValidatedUpload,
    extract_pages,
    validate_upload,
)
from app.services.ingest.split import Chunk, OutlineEntry, split_pages

log = logging.getLogger("app.services.ingest.pipeline")

MIME_BY_EXT = {".pdf": "application/pdf", ".md": "text/markdown", ".txt": "text/plain"}
ERROR_MAX = 500


class Embedder(Protocol):
    async def embed(
        self, texts: list[str], *, task: Literal["document", "query"]
    ) -> list[list[float]]: ...


class DocsStore(Protocol):
    async def sha_exists(self, sha256: str) -> bool: ...
    async def get_by_sha(self, sha256: str) -> dict[str, Any] | None: ...
    async def slug_exists(self, slug: str) -> bool: ...
    async def create(self, **fields: Any) -> dict[str, Any]: ...
    async def mark_failed(self, doc_id: Any, error: str) -> None: ...
    async def delete(self, doc_id: Any) -> int: ...


class ChunksStore(Protocol):
    async def insert_and_mark_ready(
        self, doc_id: Any, rows: list[ChunkRow], *, embedding_model: str, page_count: int | None
    ) -> None: ...


def slugify(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s or "document"


async def unique_slug(docs: DocsStore, title: str) -> str:
    base = slugify(title)
    slug, n = base, 1
    while await docs.slug_exists(slug):
        n += 1
        slug = f"{base}-{n}"
    return slug


def derive_title(filename: str, extension: str, data: bytes) -> str:
    """First markdown H1 if present, else the filename stem."""
    if extension == ".md":
        for line in data.decode("utf-8", errors="replace").splitlines():
            m = re.match(r"^#\s+(.+?)\s*#*\s*$", line)
            if m:
                return m.group(1).strip()
    stem = PurePath(filename).stem.replace("_", " ").replace("-", " ").strip()
    return stem or "Untitled"


def _flatten_outline(reader: PdfReader, items: Sequence[Any], level: int) -> list[OutlineEntry]:
    out: list[OutlineEntry] = []
    for item in items:
        if isinstance(item, list):
            out.extend(_flatten_outline(reader, item, level + 1))
            continue
        try:
            page = reader.get_destination_page_number(item) + 1
            title = str(item.title or "").strip()
        except Exception:  # broken destination: skip the entry, never fail the document
            continue
        if title and page >= 1:
            out.append(OutlineEntry(level=level, page=page, title=title))
    return out


def read_pdf_outline(data: bytes) -> list[OutlineEntry]:
    try:
        reader = PdfReader(io.BytesIO(data))
        return _flatten_outline(reader, reader.outline, 1)
    except Exception:
        return []


def embed_text(title: str, chunk: Chunk) -> str:
    """Title, then heading path joined with ' > ', a blank line, then the content."""
    prefix = " > ".join([title, *chunk.heading_path])
    return f"{prefix}\n\n{chunk.content}"


def _error_text(exc: Exception) -> str:
    text = exc.code if isinstance(exc, IngestError) else f"{type(exc).__name__}: {exc}"
    return text[:ERROR_MAX]


async def _one(data: bytes) -> AsyncIterator[bytes]:
    yield data


async def register_upload(
    *,
    filename: str,
    chunks: AsyncIterable[bytes],
    docs: DocsStore,
    embedding_model: str,
    source: Literal["seed", "upload"] = "upload",
    title: str | None = None,
) -> tuple[dict[str, Any], ValidatedUpload]:
    """Synchronous half: validate, then insert the documents row (status processing).
    Raises IngestError (before any row exists) for invalid or duplicate uploads."""
    upload = await validate_upload(filename, chunks, docs.sha_exists)
    doc_title = title or derive_title(filename, upload.extension, upload.data)
    doc = await docs.create(
        title=doc_title,
        slug=await unique_slug(docs, doc_title),
        filename=PurePath(filename).name,
        mime_type=MIME_BY_EXT[upload.extension],
        size_bytes=len(upload.data),
        sha256=upload.sha256,
        source=source,
        embedding_model=embedding_model,
    )
    return doc, upload


async def ingest_bytes(
    *,
    filename: str,
    data: bytes,
    docs: DocsStore,
    chunks: ChunksStore,
    embedder: Embedder,
    embedding_model: str,
    source: Literal["seed", "upload"] = "upload",
    title: str | None = None,
) -> dict[str, Any]:
    """Run the whole pipeline; returns the final document row (status ready or failed).
    Raises IngestError (before any row exists) for invalid or duplicate uploads."""
    doc, upload = await register_upload(
        filename=filename,
        chunks=_one(data),
        docs=docs,
        embedding_model=embedding_model,
        source=source,
        title=title,
    )
    return await process_upload(
        doc, upload, docs=docs, chunks=chunks, embedder=embedder, embedding_model=embedding_model
    )


async def process_upload(
    doc: dict[str, Any],
    upload: ValidatedUpload,
    *,
    docs: DocsStore,
    chunks: ChunksStore,
    embedder: Embedder,
    embedding_model: str,
) -> dict[str, Any]:
    """Background half: extract, split, embed, one-transaction insert. Never raises: any
    failure marks the document failed. Returns the final row (status ready or failed)."""
    doc_title = doc["title"]
    try:
        pages = await extract_pages(upload)
        outline = (
            await asyncio.to_thread(read_pdf_outline, upload.data)
            if upload.extension == ".pdf"
            else None
        )
        parts = split_pages(pages, outline or None)
        if not parts:
            raise IngestError("no_extractable_text", "No chunks produced from the document")
        vectors = await embedder.embed([embed_text(doc_title, c) for c in parts], task="document")
        if len(vectors) != len(parts):
            raise RuntimeError("embedder returned a wrong number of vectors")
        page_count = len(pages) if upload.extension == ".pdf" else None
        rows = [
            ChunkRow(c.chunk_idx, c.page, c.heading_path, c.content, v)
            for c, v in zip(parts, vectors, strict=True)
        ]
        await chunks.insert_and_mark_ready(
            doc["id"], rows, embedding_model=embedding_model, page_count=page_count
        )
    except Exception as exc:
        error = _error_text(exc)
        log.warning("ingest_failed", extra={"slug": doc["slug"], "error_type": type(exc).__name__})
        await docs.mark_failed(doc["id"], error)
        return {**doc, "status": "failed", "error": error, "chunk_count": 0}
    return {
        **doc,
        "status": "ready",
        "error": None,
        "chunk_count": len(rows),
        "page_count": page_count,
    }


async def ingest_seed_file(
    path: str,
    *,
    docs: DocsStore,
    chunks: ChunksStore,
    embedder: Embedder,
    embedding_model: str,
) -> tuple[str, dict[str, Any]]:
    """Idempotent by sha256. Returns (outcome, doc) with outcome 'ingested' | 'skipped' |
    'retried'. A previously failed doc with the same hash is deleted and re-ingested."""
    p = Path(path)
    data = await asyncio.to_thread(p.read_bytes)
    existing = await docs.get_by_sha(hashlib.sha256(data).hexdigest())
    outcome = "ingested"
    if existing is not None:
        if existing["status"] != "failed":
            return "skipped", existing
        await docs.delete(existing["id"])
        outcome = "retried"
    doc = await ingest_bytes(
        filename=p.name,
        data=data,
        docs=docs,
        chunks=chunks,
        embedder=embedder,
        embedding_model=embedding_model,
        source="seed",
    )
    return outcome, doc
