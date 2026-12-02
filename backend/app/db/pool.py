"""Async psycopg pool (ARCHITECTURE section 4). One pool per process, stored on app.state."""

import logging
import time

from fastapi import Request
from pgvector.psycopg import register_vector_async
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

logger = logging.getLogger(__name__)

PING_TIMEOUT_S = 3.0


async def _configure(conn: AsyncConnection) -> None:
    await register_vector_async(conn)
    # register_vector_async opens a transaction implicitly; end it so the connection is idle.
    await conn.commit()


def create_pool(database_url: str) -> AsyncConnectionPool | None:
    """Build the pool without connecting (open() is non-blocking), so a wrong URL never
    stops the app from booting; /health then reports degraded. Returns None if no URL."""
    if not database_url:
        return None
    return AsyncConnectionPool(
        database_url,
        min_size=1,
        max_size=5,
        open=False,
        configure=_configure,
        timeout=PING_TIMEOUT_S,
        kwargs={"connect_timeout": 5},
    )


def get_pool(request: Request) -> AsyncConnectionPool | None:
    return getattr(request.app.state, "pool", None)


async def ping(pool: AsyncConnectionPool | None) -> tuple[bool, int | None, str | None]:
    """Return (ok, latency_ms, error). The error is the exception class only: driver messages
    can echo the connection string."""
    if pool is None:
        return False, None, "DATABASE_URL not set"
    start = time.perf_counter()
    try:
        async with pool.connection(timeout=PING_TIMEOUT_S) as conn:
            await conn.execute("select 1")
    except Exception as exc:
        logger.warning("db_ping_failed", extra={"error_type": type(exc).__name__})
        return False, None, f"{type(exc).__name__}: database unreachable"
    return True, round((time.perf_counter() - start) * 1000), None
