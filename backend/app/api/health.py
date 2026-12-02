from importlib.metadata import PackageNotFoundError, version
from typing import Annotated

from fastapi import APIRouter, Depends
from psycopg_pool import AsyncConnectionPool

from app.api.schemas import DbHealth, EmbeddingHealth, HealthResponse, LlmHealth
from app.config import Settings, get_settings
from app.db.pool import get_pool, ping

router = APIRouter()


def _version() -> str:
    try:
        return version("ai-starter-backend")
    except PackageNotFoundError:
        return "0.0.0"


@router.get("/health", response_model=HealthResponse)
async def health(
    settings: Annotated[Settings, Depends(get_settings)],
    pool: Annotated[AsyncConnectionPool | None, Depends(get_pool)],
) -> HealthResponse:
    # TODO(stub): LLM reachability check lands in T11.
    db_ok, latency_ms, db_error = await ping(pool)
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        version=_version(),
        db=DbHealth(ok=db_ok, latency_ms=latency_ms, error=db_error),
        llm=LlmHealth(
            provider=settings.llm_provider,
            model=settings.llm_model,
            model_cheap=settings.llm_model_cheap,
        ),
        embedding=EmbeddingHealth(model=settings.embedding_model, dim=settings.embedding_dim),
        domain=settings.domain,
        demo_mode=settings.demo_mode,
        recordings=0,  # TODO(stub): recordings loader
        max_mode="direct",  # TODO(stub): bump as layers land
    )
