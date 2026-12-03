"""search_docs tool: embed the query, HNSW top-k in SQL, threshold applied in Python.

Why threshold in Python: a `where similarity >= x` clause would stop Postgres from using the
HNSW index for ordering; top-k first keeps the index path, and we count what we drop.
"""

from typing import Any, Protocol

from app.ai.base import Embedder
from app.ai.tools.schemas import RetrievedChunk, SearchDocsArgs, SearchDocsResult


class ChunkSearcher(Protocol):
    async def search(
        self,
        query_embedding: list[float],
        *,
        embedding_model: str,
        k: int,
        doc_ids: list[Any] | None = None,
    ) -> list[dict[str, Any]]: ...


def build_result(
    rows: list[dict[str, Any]], *, min_similarity: float, ref_start: int = 1
) -> SearchDocsResult:
    """Pure part: drop rows below the threshold and assign S<n> refs from `ref_start`
    (refs are numbered globally across a run, so the caller passes the next free number).
    Rows are expected ordered by similarity descending, as the SQL returns them."""
    kept = [r for r in rows if float(r["similarity"]) >= min_similarity]
    chunks = [
        RetrievedChunk(
            ref=f"S{ref_start + i}",
            chunk_id=r["id"],
            doc_id=r["doc_id"],
            doc_title=r["doc_title"],
            doc_slug=r["doc_slug"],
            page=r["page"],
            heading_path=list(r["heading_path"] or []),
            content=r["content"],
            similarity=float(r["similarity"]),
        )
        for i, r in enumerate(kept)
    ]
    return SearchDocsResult(
        chunks=chunks,
        max_similarity=max((c.similarity for c in chunks), default=None),
        dropped_below_threshold=len(rows) - len(kept),
    )


async def search_docs_with_rows(
    args: SearchDocsArgs,
    *,
    repo: ChunkSearcher,
    embedder: Embedder,
    min_similarity: float,
    ref_start: int = 1,
) -> tuple[SearchDocsResult, list[dict[str, Any]]]:
    """Like `search_docs` but also returns the raw rows (before the threshold), so a refusal can
    name the nearest sources that were too weak to answer from."""
    [vec] = await embedder.embed([args.query], task="query")
    rows = await repo.search(
        vec,
        embedding_model=embedder.model,
        k=args.k,
        doc_ids=[str(d) for d in args.doc_ids] if args.doc_ids else None,
    )
    return build_result(rows, min_similarity=min_similarity, ref_start=ref_start), rows


async def search_docs(
    args: SearchDocsArgs,
    *,
    repo: ChunkSearcher,
    embedder: Embedder,
    min_similarity: float,
    ref_start: int = 1,
) -> SearchDocsResult:
    result, _ = await search_docs_with_rows(
        args, repo=repo, embedder=embedder, min_similarity=min_similarity, ref_start=ref_start
    )
    return result
