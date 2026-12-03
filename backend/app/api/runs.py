"""Run history endpoints #4-#5 (API.md section 3): the stored agent_runs trace."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.api.chat import get_runs_repo
from app.api.errors import ApiError
from app.api.schemas import RunDetail, RunSummary
from app.db.repos.agent_runs import AgentRunsRepo

router = APIRouter(prefix="/api/runs", tags=["runs"])


def _repo(repo: AgentRunsRepo | None) -> AgentRunsRepo:
    if repo is None:
        raise ApiError("db_unavailable", "Database is not configured", 503)
    return repo


@router.get("", response_model=list[RunSummary])
async def list_runs(
    repo: Annotated[AgentRunsRepo | None, Depends(get_runs_repo)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    source: Literal["chat", "eval"] = "chat",
) -> list[RunSummary]:
    rows = await _repo(repo).list_runs(limit=limit, source=source)
    return [RunSummary.model_validate(r) for r in rows]


@router.get("/{run_id}", response_model=RunDetail)
async def get_run(
    run_id: str,
    repo: Annotated[AgentRunsRepo | None, Depends(get_runs_repo)],
) -> RunDetail:
    try:
        uuid.UUID(run_id)
    except ValueError:
        raise ApiError("not_found", f"Run {run_id!r} not found", 404) from None
    row = await _repo(repo).get_run(run_id)
    if row is None:
        raise ApiError("not_found", f"Run {run_id!r} not found", 404)
    return RunDetail.model_validate(row)
