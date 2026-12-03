"""DomainPack: strict schema for domain/<id>/domain.yaml (ARCHITECTURE section 6).

Generic by design: no domain vocabulary lives here, only the shape of a pack.
"""

import re
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_PLACEHOLDER = re.compile(r"%\((\w+)\)s")
# Defence in depth next to the READ ONLY transaction: a CTE can hide DML behind `with`.
_FORBIDDEN_SQL = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|copy|merge|call|do|"
    r"set|execute|lock|vacuum|refresh|pg_sleep)\b|--|/\*",
    re.IGNORECASE,
)
_TEMPLATE_FIELD = re.compile(r"\{(\w+)\}")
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
    type: Literal["int", "float", "str", "bool", "date"]
    min: float | None = None
    max: float | None = None
    default: int | float | str | bool | None = None
    required: bool = False
    description: str | None = None
    enum: list[int | float | str | bool] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _consistent(self) -> "ParamSpec":
        if (self.min is not None or self.max is not None) and self.type not in ("int", "float"):
            raise ValueError("min/max only apply to int and float params")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("min must be <= max")
        values = list(self.enum or [])
        if self.default is not None:
            values.append(self.default)
        for v in values:
            if not value_matches_type(v, self.type):
                raise ValueError(f"value {v!r} does not match param type {self.type}")
        if self.enum is not None and self.default is not None and self.default not in self.enum:
            raise ValueError("default must be one of enum")
        return self


def value_matches_type(v: object, type_: str) -> bool:
    """Strict type check (bool is not an int; dates are ISO yyyy-mm-dd strings)."""
    if type_ == "bool":
        return isinstance(v, bool)
    if isinstance(v, bool):
        return False
    if type_ == "int":
        return isinstance(v, int)
    if type_ == "float":
        return isinstance(v, int | float)
    if type_ == "str":
        return isinstance(v, str)
    if type_ == "date":
        try:
            return isinstance(v, str) and date.fromisoformat(v) is not None
        except ValueError:
            return False
    return False


class QuerySpec(Strict):
    sql: str
    agent: bool = False
    description: str | None = None
    params: dict[str, ParamSpec] = Field(default_factory=dict)
    returns: list[str] = Field(min_length=1)
    id_column: str | None = None

    @field_validator("sql")
    @classmethod
    def _sql_shape(cls, v: str) -> str:
        s = v.strip().lower()
        if not (s.startswith("select") or s.startswith("with")):
            raise ValueError("sql must start with select or with")
        if ";" in s:
            raise ValueError("sql must not contain ';'")
        if (bad := _FORBIDDEN_SQL.search(v)) is not None:
            raise ValueError(f"sql contains forbidden token {bad.group(0)!r}")
        return v

    @model_validator(mode="after")
    def _placeholders_declared(self) -> "QuerySpec":
        if RESERVED_PARAMS & set(self.params):
            raise ValueError("params must not declare reserved names (as_of is injected)")
        used = set(_PLACEHOLDER.findall(self.sql))
        unused = set(self.params) - used
        if unused:
            raise ValueError(f"params declared but not used in sql: {sorted(unused)}")
        if len(set(self.returns)) != len(self.returns):
            raise ValueError("returns has duplicate columns")
        if self.id_column is not None and self.id_column not in self.returns:
            raise ValueError("id_column must be one of returns")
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
            q = self.queries[c.query]
            missing_req = {
                n for n, p in q.params.items() if p.required and p.default is None
            } - set(c.params)
            if missing_req:
                raise ValueError(f"chart {c.key} lacks required params {sorted(missing_req)}")
            cols = {c.x, *c.y} | ({c.series_by} if c.series_by else set())
            if not cols <= set(q.returns):
                raise ValueError(
                    f"chart {c.key} uses columns not returned by {c.query}: "
                    f"{sorted(cols - set(q.returns))}"
                )
        for k in self.kpis:
            q = self.queries[k.query]
            if q.returns not in (["value"], ["value", "label"]):
                raise ValueError(
                    f"kpi {k.key}: query {k.query} must return [value] or [value, label]"
                )
            if any(p.required and p.default is None for p in q.params.values()):
                raise ValueError(f"kpi {k.key}: query {k.query} has required params")
            if k.display == "label" and "label" not in q.returns:
                raise ValueError(f"kpi {k.key}: display=label needs a label column")
        for e in self.entities:
            q = self.queries[e.detail_query]
            if "id" not in q.params:
                raise ValueError(f"entity {e.name}: detail query needs an 'id' param")
            fields = set(_TEMPLATE_FIELD.findall(e.label_template))
            if not fields <= set(q.returns):
                raise ValueError(
                    f"entity {e.name}: label_template uses fields not returned: "
                    f"{sorted(fields - set(q.returns))}"
                )
        rt = self.realtime
        if rt.feed and rt.feed.table not in rt.subscribe:
            raise ValueError("realtime.feed.table must be listed in realtime.subscribe")
        if set(rt.invalidate) - set(rt.subscribe):
            raise ValueError("realtime.invalidate keys must be listed in realtime.subscribe")
        return self
