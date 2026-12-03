"""POST /api/chat: SSE stream (API.md section 4). Modes direct, rag and agent."""

import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from psycopg_pool import AsyncConnectionPool

from app.agent.graph import GraphDeps
from app.agent.runner import RUN_TIMEOUT_S, AgentDeps
from app.ai.base import LLMClient, LLMError
from app.ai.cache import wrap_with_cache
from app.ai.factory import LLMConfigError, build_llm
from app.api import modes
from app.api.documents import EmbedderFactory, get_embedder_factory
from app.api.errors import ApiError
from app.api.schemas import ChatRequest
from app.api.sse import SSE_HEADERS, frames, with_pings
from app.config import Settings, get_settings
from app.db.pool import get_pool
from app.db.repos.agent_runs import AgentRunsRepo
from app.db.repos.documents import ChunksRepo
from app.db.repos.records import RecordsRepo
from app.services.chat import ChatService, RagConfig

router = APIRouter(prefix="/api")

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


def get_chunk_searcher(
    pool: Annotated[AsyncConnectionPool | None, Depends(get_pool)],
) -> ChunksRepo | None:
    return ChunksRepo(pool) if pool is not None else None


def get_records_runner(
    pool: Annotated[AsyncConnectionPool | None, Depends(get_pool)],
) -> RecordsRepo | None:
    return RecordsRepo(pool) if pool is not None else None


def get_run_timeout_s() -> float:
    """Agent run budget (API.md: run_timeout, 90 s). A dependency so tests can shrink it."""
    return RUN_TIMEOUT_S


@router.post("/chat")
async def chat(
    body: ChatRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    llm_factory: Annotated[LlmFactory, Depends(get_llm_factory)],
    repo: Annotated[AgentRunsRepo | None, Depends(get_runs_repo)],
    searcher: Annotated[ChunksRepo | None, Depends(get_chunk_searcher)],
    embedder_factory: Annotated[EmbedderFactory, Depends(get_embedder_factory)],
    records: Annotated[RecordsRepo | None, Depends(get_records_runner)],
    run_timeout_s: Annotated[float, Depends(get_run_timeout_s)],
) -> StreamingResponse:
    if body.mode is not None and not modes.is_available(body.mode):
        raise ApiError(
            "validation_error",
            f"mode '{body.mode}' is not available yet (max_mode={modes.MAX_MODE})",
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
    rag: RagConfig | None = None
    mode = body.mode or modes.MAX_MODE
    agent: AgentDeps | None = None
    if mode in ("rag", "agent"):
        if domain is None:
            raise ApiError("internal_error", "domain pack not loaded", 500)
        if searcher is None:
            raise ApiError("db_unavailable", "Database is not configured", 503)
        try:
            embedder = embedder_factory()
        except (LLMConfigError, LLMError) as exc:
            raise ApiError("llm_unavailable", f"Embedder unavailable: {exc}", 503) from exc
        if mode == "agent":
            if records is None:
                raise ApiError("db_unavailable", "Database is not configured", 503)
            agent = AgentDeps(
                graph=GraphDeps(
                    llm=llm,
                    domain=domain,
                    searcher=searcher,
                    embedder=embedder,
                    records=records,
                    allow_fault_injection=settings.allow_fault_injection,
                ),
                model=settings.llm_model,
                model_cheap=settings.llm_model_cheap,
                run_timeout_s=run_timeout_s,
            )
        retrieval = domain.pack.agent.retrieval
        rag = RagConfig(
            searcher=searcher,
            embedder=embedder,
            min_similarity=retrieval.min_similarity,
            strong_similarity=retrieval.strong_similarity,
            top_k=retrieval.top_k,
            refusal_template=domain.prompts.get("refusal", ""),
        )
    service = ChatService(llm, repo, settings, persona, rag, agent)
    run_id = str(uuid.uuid4())
    return StreamingResponse(
        with_pings(frames(service.stream(body, run_id))),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
