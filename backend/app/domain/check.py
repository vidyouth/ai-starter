"""Database half of `check-domain` (ARCHITECTURE section 6): EXPLAIN every pack query.

Generic: it only knows the shape of a pack. Probe parameters are bound as typed values
(never string-built), inside a READ ONLY transaction with a statement timeout.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime

import psycopg
from psycopg_pool import AsyncConnectionPool

from app.domain.models import DomainPack, ParamSpec, QuerySpec

FLOAT8_OID = 701
TEXT_OID = 25
_DEFAULTS: dict[str, int | float | str | bool | date] = {
    "int": 1,
    "float": 1.0,
    "str": "x",
    "bool": False,
    "date": date(2026, 1, 1),
}


@dataclass(frozen=True)
class QueryProbe:
    columns: list[tuple[str, int]]  # (name, type oid) as reported by the server
    kpi_rows: int | None  # row count of a real execution, only for KPI queries


def probe_value(spec: ParamSpec) -> int | float | str | bool | date:
    """A valid value for a declared param: default, else first enum value, else min, else a
    typed constant."""
    chosen = spec.default if spec.default is not None else (spec.enum or [None])[0]
    if chosen is not None:
        return date.fromisoformat(str(chosen)) if spec.type == "date" else chosen
    if spec.min is not None:
        return int(spec.min) if spec.type == "int" else spec.min
    return _DEFAULTS[spec.type]


def probe_params(spec: QuerySpec) -> dict[str, object]:
    params: dict[str, object] = {n: probe_value(p) for n, p in spec.params.items()}
    params["as_of"] = datetime.now(UTC)
    return params


def compare_probe(name: str, spec: QuerySpec, probe: QueryProbe, is_kpi: bool) -> list[str]:
    """Pure: compare what the server reported with what the pack declares."""
    errors: list[str] = []
    actual = [c for c, _ in probe.columns]
    if actual != spec.returns:
        errors.append(f"{name}: returns {spec.returns} != query columns {actual}")
    if is_kpi:
        types = dict(probe.columns)
        if types.get("value") != FLOAT8_OID:
            errors.append(f"{name}: kpi column 'value' must be float8")
        if "label" in types and types["label"] != TEXT_OID:
            errors.append(f"{name}: kpi column 'label' must be text")
        if probe.kpi_rows is not None and probe.kpi_rows > 1:
            errors.append(f"{name}: kpi query must return exactly one row, got {probe.kpi_rows}")
    return errors


async def _probe_query(conn: psycopg.AsyncConnection, spec: QuerySpec, is_kpi: bool) -> QueryProbe:
    params = probe_params(spec)
    async with conn.cursor() as cur:
        await cur.execute("set local statement_timeout = '3s'")
        await cur.execute(f"explain {spec.sql}", params)  # type: ignore[arg-type]
        await cur.execute(f"select * from (\n{spec.sql}\n) as _q limit 0", params)  # type: ignore[arg-type]
        desc = cur.description or []
        columns = [(d.name, d.type_code) for d in desc]
        kpi_rows = None
        if is_kpi:
            await cur.execute(spec.sql, params)  # type: ignore[arg-type]
            kpi_rows = len(await cur.fetchall())
    return QueryProbe(columns=columns, kpi_rows=kpi_rows)


async def check_pack_against_db(pool: AsyncConnectionPool, pack: DomainPack) -> list[str]:
    """Return a list of error strings (empty = pass). Connection problems propagate; per-query
    SQL errors become error strings."""
    kpi_queries = {k.query for k in pack.kpis}
    errors: list[str] = []
    async with pool.connection() as conn:
        await conn.set_read_only(True)
        try:
            for name, spec in pack.queries.items():
                try:
                    probe = await _probe_query(conn, spec, name in kpi_queries)
                except psycopg.Error as e:
                    msg = e.diag.message_primary or type(e).__name__
                    errors.append(f"{name}: SQL failed: {msg}")
                else:
                    errors.extend(compare_probe(name, spec, probe, name in kpi_queries))
                finally:
                    await conn.rollback()
            tables = set(pack.realtime.subscribe)
            if pack.realtime.feed:
                tables.add(pack.realtime.feed.table)
            for table in sorted(tables):
                cur = await conn.execute("select to_regclass(%s)", (f"public.{table}",))
                row = await cur.fetchone()
                if row is None or row[0] is None:
                    errors.append(f"realtime: table public.{table} does not exist")
            await conn.rollback()
        finally:
            await conn.set_read_only(False)
    return errors
