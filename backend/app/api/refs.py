"""GET /api/refs/{ref_id} (API.md #17): resolve a record id to its entity detail."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.errors import ApiError
from app.api.records import get_runner
from app.api.schemas import RecordDetail
from app.db.repos.records import RecordsRepo
from app.domain.loader import LoadedDomain
from app.services import records as svc

router = APIRouter(prefix="/api/refs", tags=["records"])


@router.get("/{ref_id}", response_model=RecordDetail)
async def get_ref(
    ref_id: str,
    request: Request,
    runner: Annotated[RecordsRepo, Depends(get_runner)],
) -> RecordDetail:
    loaded: LoadedDomain = request.app.state.domain
    try:
        return await svc.resolve_ref(runner, loaded.pack, ref_id)
    except svc.RefNotFound:
        raise ApiError("not_found", "Unknown record reference", 404) from None
