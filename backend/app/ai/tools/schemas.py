"""Tool arg/result models shared with the API contract (docs/API.md section 9)."""

from uuid import UUID

from pydantic import BaseModel, Field


class SearchDocsArgs(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    k: int = Field(default=6, ge=1, le=10)
    doc_ids: list[UUID] | None = None


class RetrievedChunk(BaseModel):
    ref: str
    chunk_id: UUID
    doc_id: UUID
    doc_title: str
    doc_slug: str
    page: int | None
    heading_path: list[str]
    content: str
    similarity: float


class SearchDocsResult(BaseModel):
    chunks: list[RetrievedChunk]
    max_similarity: float | None
    dropped_below_threshold: int


class QueryRecordsArgs(BaseModel):
    query_name: str
    params: dict[str, str | int | float | bool] = Field(default_factory=dict)


class QueryRecordsResult(BaseModel):
    dataset: str  # plan step id; "api" for the REST endpoint
    query_name: str
    columns: list[str]
    rows: list[dict[str, str | int | float | bool | None]]
    row_count: int
    truncated: bool
    id_column: str | None
