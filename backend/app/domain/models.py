"""DomainPack: strict schema for domain/<id>/domain.yaml (ARCHITECTURE section 6).

Generic by design: no domain vocabulary lives here, only the shape of a pack.
"""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_PLACEHOLDER = re.compile(r"%\((\w+)\)s")
RESERVED_PARAMS = frozenset({"as_of"})  # injected by the core, never settable by the LLM

Accent = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
Key = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Branding(Strict):
    app_name: str = Field(min_length=1)
    tagline: str
    accent: Accent
    icon: str = Field(min_length=1)


class Prompts(Strict):
    persona: str
    planner_hints: str
    refusal: str


class Retrieval(Strict):
    top_k: int = Field(ge=1, le=50)
    min_similarity: float = Field(ge=0, le=1)
    strong_similarity: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self) -> "Retrieval":
        if self.strong_similarity < self.min_similarity:
            raise ValueError("strong_similarity must be >= min_similarity")
        return self


class AgentConfig(Strict):
    retrieval: Retrieval
    max_iterations: int = Field(ge=1, le=10)
    max_tool_calls: int = Field(ge=1, le=30)


class ParamSpec(Strict):
    type: Literal["int", "float", "str", "bool"]
    min: float | None = None
    max: float | None = None
    default: int | float | str | bool | None = None
    required: bool = False
    description: str | None = None


class QuerySpec(Strict):
    sql: str
    agent: bool = False
    description: str | None = None
    params: dict[str, ParamSpec] = Field(default_factory=dict)
    returns: list[str] | None = None
    id_column: str | None = None

    @field_validator("sql")
    @classmethod
    def _sql_shape(cls, v: str) -> str:
        s = v.strip().lower()
        if not (s.startswith("select") or s.startswith("with")):
            raise ValueError("sql must start with select or with")
        if ";" in s:
            raise ValueError("sql must not contain ';'")
        return v

    @model_validator(mode="after")
    def _placeholders_declared(self) -> "QuerySpec":
        used = set(_PLACEHOLDER.findall(self.sql))
        unknown = used - set(self.params) - RESERVED_PARAMS
        if unknown:
            raise ValueError(f"sql uses undeclared placeholders: {sorted(unknown)}")
        if self.agent and not self.description:
            raise ValueError("agent queries need a description")
        return self


class KpiSpec(Strict):
    key: Key
    label: str
    query: str
    format: Literal["int", "0.0", "0.00", "pct"]
    better: Literal["lower", "higher"]
    unit: str | None = None
    display: Literal["value", "label"] = "value"


class ChartSpec(Strict):
    key: Key
    title: str
    type: Literal["line", "bar", "area"]
    query: str
    x: str
    y: list[str] = Field(min_length=1)
    params: dict[str, int | float | str | bool] = Field(default_factory=dict)
    series_by: str | None = None


class EntitySpec(Strict):
    name: str
    id_pattern: str
    detail_query: str
    label_template: str

    @field_validator("id_pattern")
    @classmethod
    def _regex(cls, v: str) -> str:
        re.compile(v)
        return v


Invalidate = Literal["kpis", "charts", "documents", "evals"]


class FeedSpec(Strict):
    table: str
    title_template: str
    severity_column: str | None = None


class RealtimeSpec(Strict):
    subscribe: list[str]
    feed: FeedSpec | None = None
    invalidate: dict[str, list[Invalidate]] = Field(default_factory=dict)


class SeedSpec(Strict):
    random_seed: int


class SimulatorSpec(Strict):
    interval_s: int = Field(ge=1)
    scenarios: list[str] = Field(default_factory=list)


class DomainPack(Strict):
    id: Key
    version: int = Field(ge=1)
    branding: Branding
    vocabulary: dict[str, str]
    prompts: Prompts  # paths relative to the pack folder; existence is checked by the loader
    agent: AgentConfig
    suggested_questions: list[str] = Field(min_length=1)
    queries: dict[str, QuerySpec]
    kpis: list[KpiSpec]
    charts: list[ChartSpec]
    entities: list[EntitySpec]
    realtime: RealtimeSpec
    seed: SeedSpec
    simulator: SimulatorSpec
    forbidden_in_core: list[str]

    @model_validator(mode="after")
    def _references(self) -> "DomainPack":
        names = set(self.queries)
        refs = (
            [("kpi " + k.key, k.query) for k in self.kpis]
            + [("chart " + c.key, c.query) for c in self.charts]
            + [("entity " + e.name, e.detail_query) for e in self.entities]
        )
        missing = [f"{who} -> {q}" for who, q in refs if q not in names]
        if missing:
            raise ValueError(f"unknown query reference: {missing}")
        for c in self.charts:
            bad = set(c.params) - set(self.queries[c.query].params)
            if bad:
                raise ValueError(f"chart {c.key} passes undeclared params {sorted(bad)}")
        return self
