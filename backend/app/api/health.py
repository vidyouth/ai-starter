from importlib.metadata import PackageNotFoundError, version
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.schemas import DbHealth, EmbeddingHealth, HealthResponse, LlmHealth
from app.config import Settings, get_settings

router = APIRouter()


def _version() -> str:
    try:
        return version("ai-starter-backend")
    except PackageNotFoundError:
        return "0.0.0"


@router.get("/health", response_model=HealthResponse)
async def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    # TODO(stub): real DB ping lands in T09 and LLM check in T11; reported as unknown until then.
    return HealthResponse(
        status="ok",
        version=_version(),
        db=DbHealth(ok=False, latency_ms=None, error="unknown"),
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
