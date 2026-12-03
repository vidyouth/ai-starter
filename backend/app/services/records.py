"""query_records use-case: allow-list lookup, param validation, as_of injection, row cap.

Shared by POST /api/records/{name} and the agent tool. The caller never supplies SQL: only a
query name from the domain pack and params validated against its ParamSpec.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Protocol

from app.ai.tools.schemas import QueryRecordsResult
from app.domain.models import DomainPack, QuerySpec
from app.domain.params import ParamError, validate_params

ROW_CAP = 200


class QueryNotAllowed(Exception):
    pass


class InvalidParams(Exception):
    def __init__(self, err: ParamError) -> None:
        super().__init__(str(err))
        self.param = err.param
        self.message = err.message


class ReadOnlyRunner(Protocol):
    async def run_readonly(
        self, sql: str, params: dict[str, Any], limit: int
    ) -> tuple[list[str], list[dict[str, Any]]]: ...


def lookup(pack: DomainPack, name: str) -> QuerySpec:
    spec = pack.queries.get(name)
    if spec is None:
        raise QueryNotAllowed(name)
    return spec


def _scalar(v: Any) -> str | int | float | bool | None:
    if v is None or isinstance(v, str | int | float | bool):
        return v
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, datetime | date):
        return v.isoformat()
    return str(v)


async def run_query(
    runner: ReadOnlyRunner,
    pack: DomainPack,
    name: str,
    supplied: dict[str, Any],
    dataset: str = "api",
    now: datetime | None = None,
) -> QueryRecordsResult:
    spec = lookup(pack, name)
    try:
        values = validate_params(spec, supplied)
    except ParamError as e:
        raise InvalidParams(e) from e
    bound: dict[str, Any] = {**values, "as_of": now or datetime.now(UTC)}
    columns, rows = await runner.run_readonly(spec.sql, bound, ROW_CAP + 1)
    truncated = len(rows) > ROW_CAP
    rows = rows[:ROW_CAP]
    return QueryRecordsResult(
        dataset=dataset,
        query_name=name,
        columns=columns,
        rows=[{k: _scalar(v) for k, v in r.items()} for r in rows],
        row_count=len(rows),
        truncated=truncated,
        id_column=spec.id_column,
    )
