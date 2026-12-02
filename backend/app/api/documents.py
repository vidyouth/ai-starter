"""Documents endpoints #6-#11 (API.md section 3). Thin: validate, call service, map errors."""

import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Query, Response, UploadFile
from fastapi.responses import JSONResponse
from psycopg_pool import AsyncConnectionPool

from app.ai.base import LLMError
from app.ai.factory import LLMConfigError, build_embedder
from app.api.errors import ApiError
from app.api.schemas import (
    ChunkList,
    ChunkOut,
    DocumentList,
    DocumentOut,
    UploadRejection,
    UploadResponse,
)
from app.config import Settings, get_settings
from app.db.pool import get_pool
from app.db.repos.documents import ChunksRepo, DocumentsRepo
from app.services import documents as svc
from app.services.ingest.pipeline import Embedder, process_upload

router = APIRouter(prefix="/api")

READ_BLOCK = 64 * 1024


@dataclass
class Stores:
    docs: Any  # DocsReadStore + delete
    chunks: Any  # ChunksReadStore + insert_and_mark_ready


def get_stores(pool: Annotated[AsyncConnectionPool | None, Depends(get_pool)]) -> Stores:
    if pool is None:
        raise ApiError("db_unavailable", "Database is not configured", 503)
    return Stores(DocumentsRepo(pool), ChunksRepo(pool))


EmbedderFactory = Callable[[], Embedder]


def get_embedder_factory(settings: Annotated[Settings, Depends(get_settings)]) -> EmbedderFactory:
    """Lazy, so a bad upload is a 4xx even when the embedding provider is misconfigured."""
    return lambda: build_embedder(settings)


def _not_found(what: str) -> ApiError:
    return ApiError("not_found", f"{what} not found", 404)


async def _read(file: UploadFile) -> AsyncIterator[bytes]:
    while block := await file.read(READ_BLOCK):
        yield block


@router.get("/documents", response_model=DocumentList)
async def list_documents(stores: Annotated[Stores, Depends(get_stores)]) -> DocumentList:
    return DocumentList(items=[DocumentOut(**d) for d in await stores.docs.list_all()])


@router.post("/documents", status_code=202, response_model=UploadResponse)
async def upload_documents(
    files: list[UploadFile],
    background: BackgroundTasks,
    stores: Annotated[Stores, Depends(get_stores)],
    settings: Annotated[Settings, Depends(get_settings)],
    embedder_factory: Annotated[EmbedderFactory, Depends(get_embedder_factory)],
    title: Annotated[str | None, Form(max_length=200)] = None,
) -> Response:
    try:
        outcome = await svc.register_files(
            [(f.filename or "", _read(f)) for f in files],
            docs=stores.docs,
            embedding_model=settings.embedding_model,
            title=title,
        )
    except svc.TooManyFiles:
        raise ApiError(
            "too_many_files" if len(files) > svc.MAX_FILES else "invalid_file",
            f"Upload between 1 and {svc.MAX_FILES} files",
            400,
        ) from None

    if not outcome.accepted:  # every file rejected: envelope with the first rejection
        first = outcome.rejected[0]
        details = {"existing_id": str(first.existing_id)} if first.existing_id else None
        raise ApiError(first.code, first.message, first.status_code, details)

    try:
        embedder = embedder_factory()
    except (LLMConfigError, LLMError) as exc:
        for doc, _ in outcome.accepted:
            await stores.docs.mark_failed(doc["id"], "embedder_unavailable")
        raise ApiError("llm_unavailable", f"Embedding provider unavailable: {exc}", 503) from exc
    for doc, upload in outcome.accepted:
        background.add_task(
            process_upload,
            doc,
            upload,
            docs=stores.docs,
            chunks=stores.chunks,
            embedder=embedder,
            embedding_model=settings.embedding_model,
        )
    body = UploadResponse(
        accepted=[DocumentOut(**d) for d, _ in outcome.accepted],
        rejected=[
            UploadRejection(filename=r.filename, code=r.code, message=r.message)
            for r in outcome.rejected
        ],
    )
    # An explicit Response does not run the injected BackgroundTasks: attach them.
    return JSONResponse(
        status_code=202, content=body.model_dump(mode="json"), background=background
    )


@router.get("/documents/{doc_id}", response_model=DocumentOut)
async def get_document(
    doc_id: uuid.UUID, stores: Annotated[Stores, Depends(get_stores)]
) -> DocumentOut:
    try:
        return DocumentOut(**await svc.get_document(stores.docs, doc_id))
    except svc.NotFound:
        raise _not_found("Document") from None


@router.delete("/documents/{doc_id}", status_code=204)
async def delete_document(
    doc_id: uuid.UUID, stores: Annotated[Stores, Depends(get_stores)]
) -> Response:
    if not await stores.docs.delete(doc_id):
        raise _not_found("Document")
    return Response(status_code=204)


@router.get("/documents/{doc_id}/chunks", response_model=ChunkList)
async def list_chunks(
    doc_id: uuid.UUID,
    stores: Annotated[Stores, Depends(get_stores)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ChunkList:
    try:
        rows, total = await svc.list_chunks(stores.docs, stores.chunks, doc_id, offset, limit)
    except svc.NotFound:
        raise _not_found("Document") from None
    return ChunkList(items=[ChunkOut(**r) for r in rows], total=total)


@router.get("/chunks/{chunk_id}", response_model=ChunkOut)
async def get_chunk(
    chunk_id: uuid.UUID, stores: Annotated[Stores, Depends(get_stores)]
) -> ChunkOut:
    row = await stores.chunks.get(chunk_id)
    if row is None:
        raise _not_found("Chunk")
    return ChunkOut(**row)
