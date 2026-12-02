"""GET /api/domain: DomainPublic projection of domain.yaml (no SQL, prompts or forbidden terms)."""

from fastapi import APIRouter, Request

from app.api.schemas import DomainPublic
from app.domain.loader import LoadedDomain

router = APIRouter(tags=["domain"])


def to_public(loaded: LoadedDomain) -> DomainPublic:
    p = loaded.pack
    return DomainPublic.model_validate(
        {
            "id": p.id,
            "version": p.version,
            "branding": p.branding.model_dump(),
            "vocabulary": p.vocabulary,
            "suggested_questions": p.suggested_questions,
            "kpis": [k.model_dump(exclude={"query"}) for k in p.kpis],
            "charts": [c.model_dump(exclude={"query", "params"}) for c in p.charts],
            "entities": [e.model_dump(exclude={"detail_query"}) for e in p.entities],
            "realtime": p.realtime.model_dump(),
            "agent": {
                "min_similarity": p.agent.retrieval.min_similarity,
                "strong_similarity": p.agent.retrieval.strong_similarity,
                "max_iterations": p.agent.max_iterations,
            },
        }
    )


@router.get("/api/domain", response_model=DomainPublic)
async def get_domain(request: Request) -> DomainPublic:
    return to_public(request.app.state.domain)
