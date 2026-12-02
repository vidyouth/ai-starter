"""Repository base: all SQL lives in repos; services never touch the pool."""

from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool


class BaseRepo:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def fetch_all(self, sql: str, params: Any = None) -> list[dict[str, Any]]:
        async with self._pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(sql, params)
            return await cur.fetchall()

    async def fetch_one(self, sql: str, params: Any = None) -> dict[str, Any] | None:
        async with self._pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(sql, params)
            return await cur.fetchone()

    async def execute(self, sql: str, params: Any = None) -> int:
        """Run a write statement (commits on exit); returns affected row count."""
        async with self._pool.connection() as conn:
            cur = await conn.execute(sql, params)
            return cur.rowcount
