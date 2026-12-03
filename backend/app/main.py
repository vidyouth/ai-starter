import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, documents, domain, health, records, refs, runs
from app.api.errors import register_error_handlers
from app.config import get_settings
from app.db.pool import create_pool
from app.domain.loader import load_domain
from app.logging_config import setup_logging

if sys.platform == "win32":  # psycopg async cannot run on the ProactorEventLoop
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.dependency_overrides.get(get_settings, get_settings)()
    app.state.domain = load_domain(settings.domain)  # fail fast on an invalid pack
    pool = create_pool(settings.database_url)
    app.state.pool = pool
    if pool is not None:
        await pool.open(wait=False)  # never blocks or fails boot; /health reports db state
    try:
        yield
    finally:
        if pool is not None:
            await pool.close()


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    app = FastAPI(title="AI Ops Copilot", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(domain.router)
    app.include_router(chat.router)
    app.include_router(runs.router)
    app.include_router(documents.router)
    app.include_router(records.router)
    app.include_router(refs.router)
    return app


app = create_app()
