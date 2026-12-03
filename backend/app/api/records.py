"""Records endpoints #15-#16 (API.md section 7). Thin: validate, call service, map errors."""

from typing import Annotated

import psycopg.errors
from fastapi import APIRouter, Depends, Request
from psycopg_pool import AsyncConnectionPool

from app.ai.tools.schemas import QueryRecordsResult
from app.api.errors import ApiError
from app.api.schemas import ParamSpec, RecordQueryInfo, RecordQueryRequest
from app.db.pool import get_pool
from app.db.repos.records import RecordsRepo
from app.domain.loader import LoadedDomain
from app.services import records as svc

router = APIRouter(prefix="/api/records", tags=["records"])


def get_runner(pool: Annotated[AsyncConnectionPool | None, Depends(get_pool)]) -> RecordsRepo:
    if pool is None:
        raise ApiError("db_unavailable", "Database is not configured", 503)
    return RecordsRepo(pool)


@router.get("/queries", response_model=list[RecordQueryInfo])
async def list_queries(request: Request) -> list[RecordQueryInfo]:
    loaded: LoadedDomain = request.app.state.domain
    return [
        RecordQueryInfo(
            name=name,
            description=q.description or "",
            agent=q.agent,
            returns=q.returns,
            params=[
                ParamSpec(
                    name=pn,
                    type=p.type,
                    required=p.required,
                    default=p.default,
                    min=p.min,
                    max=p.max,
                    enum=p.enum,
                    description=p.description,
                )
                for pn, p in q.params.items()
            ],
        )
        for name, q in loaded.pack.queries.items()
    ]


@router.post("/{query_name}", response_model=QueryRecordsResult)
async def run_record_query(
    query_name: str,
    body: RecordQueryRequest,
    request: Request,
    runner: Annotated[RecordsRepo, Depends(get_runner)],
) -> QueryRecordsResult:
    loaded: LoadedDomain = request.app.state.domain
    try:
        return await svc.run_query(runner, loaded.pack, query_name, body.params)
    except svc.QueryNotAllowed:
        raise ApiError("query_not_allowed", f"Unknown query {query_name!r}", 404) from None
    except svc.InvalidParams as e:
        raise ApiError(
            "validation_error",
            f"Invalid parameter {e.param}: {e.message}",
            422,
            {"fields": [{"loc": ["body", "params", e.param], "msg": e.message}]},
        ) from None
    except psycopg.errors.QueryCanceled:
        raise ApiError("internal_error", "Query exceeded the 3 s time limit", 504) from None
