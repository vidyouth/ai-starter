"""POST /api/chat: SSE stream (API.md section 4). Only mode=direct is implemented so far."""

import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from psycopg_pool import AsyncConnectionPool

from app.ai.base import LLMClient, LLMError
from app.ai.cache import wrap_with_cache
from app.ai.factory import LLMConfigError, build_llm
from app.api.errors import ApiError
from app.api.schemas import ChatRequest
from app.api.sse import SSE_HEADERS, frames, with_pings
from app.config import Settings, get_settings
from app.db.pool import get_pool
from app.db.repos.agent_runs import AgentRunsRepo
from app.services.chat import ChatService

router = APIRouter(prefix="/api")

MAX_MODE = "direct"  # TODO(stub): bump as layers land (keep in sync with /health max_mode)

LlmFactory = Callable[[], LLMClient]


def get_llm_factory(
    settings: Annotated[Settings, Depends(get_settings)],
    pool: Annotated[AsyncConnectionPool | None, Depends(get_pool)],
) -> LlmFactory:
    """Returns a callable so the route builds the client only after the body validated
    (a bad body must be 422 even when the provider is misconfigured). Tests override this."""

    def build() -> LLMClient:
        llm = build_llm(settings)
        return wrap_with_cache(
            llm, pool, llm_cache=settings.llm_cache, demo_mode=settings.demo_mode
        )

    return build


def get_runs_repo(
    pool: Annotated[AsyncConnectionPool | None, Depends(get_pool)],
) -> AgentRunsRepo | None:
    return AgentRunsRepo(pool) if pool is not None else None


@router.post("/chat")
async def chat(
    body: ChatRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    llm_factory: Annotated[LlmFactory, Depends(get_llm_factory)],
    repo: Annotated[AgentRunsRepo | None, Depends(get_runs_repo)],
) -> StreamingResponse:
    if body.mode is not None and body.mode != MAX_MODE:
        raise ApiError(
            "validation_error",
            f"mode '{body.mode}' is not available yet (max_mode={MAX_MODE})",
            422,
            {
                "fields": [
                    {"loc": ["body", "mode"], "msg": "mode not implemented", "type": "value_error"}
                ]
            },
        )
    try:
        llm = llm_factory()
    except (LLMConfigError, LLMError) as exc:
        raise ApiError("llm_unavailable", f"LLM provider unavailable: {exc}", 503) from exc

    domain = getattr(request.app.state, "domain", None)
    persona = domain.prompts.get("persona", "") if domain else ""
    service = ChatService(llm, repo, settings, persona)
    run_id = str(uuid.uuid4())
    return StreamingResponse(
        with_pings(frames(service.stream(body, run_id))),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
