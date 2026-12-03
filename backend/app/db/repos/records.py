"""Executes allow-listed, parameterized SELECTs in a READ ONLY transaction (API.md section 9)."""

from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

STATEMENT_TIMEOUT = "3s"


class RecordsRepo:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def run_readonly(
        self, sql: str, params: dict[str, Any], limit: int
    ) -> tuple[list[str], list[dict[str, Any]]]:
        """Return (columns, at most `limit` rows). `params` are bound by the driver, never
        interpolated. Any write raises psycopg.errors.ReadOnlySqlTransaction; a slow query
        raises psycopg.errors.QueryCanceled."""
        async with self._pool.connection() as conn:
            await conn.set_read_only(True)  # next transaction starts as BEGIN READ ONLY
            try:
                return await self._execute(conn, sql, params, limit)
            finally:
                await conn.rollback()  # always end the txn; nothing is ever committed
                await conn.set_read_only(False)  # the pool reuses this connection

    @staticmethod
    async def _execute(
        conn: AsyncConnection, sql: str, params: dict[str, Any], limit: int
    ) -> tuple[list[str], list[dict[str, Any]]]:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(f"set local statement_timeout = '{STATEMENT_TIMEOUT}'")
            await cur.execute(sql, params)  # type: ignore[arg-type]
            columns = [d.name for d in cur.description or []]
            return columns, await cur.fetchmany(limit)
