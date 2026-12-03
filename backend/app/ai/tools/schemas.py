"""Tool arg/result models shared with the API contract (docs/API.md section 9)."""

from typing import Literal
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


StatOp = Literal[
    "count",
    "sum",
    "mean",
    "median",
    "min",
    "max",
    "p90",
    "share",
    "rate_per_day",
    "trend",
    "delta_pct",
]


class ComputeStatsArgs(BaseModel):
    dataset: str  # step id of a query_records step
    op: StatOp
    column: str | None = None
    group_by: str | None = None
    time_column: str | None = None
    top_n: int | None = Field(default=None, ge=1, le=20)
    window_days: int | None = Field(default=None, ge=1, le=90)


class StatGroup(BaseModel):
    key: str
    value: float
    n: int


class StatRef(BaseModel):
    ref: str  # "K1"
    op: StatOp
    dataset: str
    column: str | None
    group_by: str | None
    value: float | None
    groups: list[StatGroup] | None
    n: int
    unit: str | None
    description: str


class ComputeStatsResult(StatRef):
    pass
