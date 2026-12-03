"""Tool arg/result models shared with the API contract (docs/API.md section 9)."""

from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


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


# ---------- plan (API.md section 2: Plan / PlanStep) ----------
ToolName = Literal["search_docs", "query_records", "compute_stats"]
ToolArgs = SearchDocsArgs | QueryRecordsArgs | ComputeStatsArgs
ARGS_MODELS: dict[str, type[BaseModel]] = {
    "search_docs": SearchDocsArgs,
    "query_records": QueryRecordsArgs,
    "compute_stats": ComputeStatsArgs,
}
MAX_PLAN_STEPS = 6
StepId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,15}$")]


class PlanStep(BaseModel):
    id: StepId
    tool: ToolName
    args: ToolArgs
    depends_on: list[StepId] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _args_by_tool(cls, data: Any) -> Any:
        """Discriminate `args` on `tool` (a plain union would guess from the fields present)."""
        if isinstance(data, dict) and isinstance(data.get("args"), dict):
            model = ARGS_MODELS.get(data.get("tool", ""))
            if model is not None:
                data = {**data, "args": model.model_validate(data["args"])}
        return data

    @model_validator(mode="after")
    def _args_match_tool(self) -> "PlanStep":
        if not isinstance(self.args, ARGS_MODELS[self.tool]):
            raise ValueError(f"args do not match tool {self.tool}")
        return self


class Plan(BaseModel):
    action: Literal["execute", "redraft"]
    steps: list[PlanStep] = Field(default_factory=list, max_length=MAX_PLAN_STEPS)
    rationale: str
