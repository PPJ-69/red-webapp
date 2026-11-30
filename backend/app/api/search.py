from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from backend.app.config import AppEnvironment
from backend.app.dependencies import get_upstream_provider
from backend.app.domain.models import SearchResult
from backend.app.observability.logging import log_event
from backend.app.services.search_service import SearchService
from backend.app.upstream.provider import UpstreamMediaProvider

router = APIRouter(tags=["search"])


@router.get("/api/search", response_model=SearchResult)
async def search(
    request: Request,
    q: str | None = Query(default=None, alias="q"),
    tags: list[str] | None = Query(default=None),
    creator: str | None = Query(default=None),
    mode: str | None = Query(default="search"),
    order: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    provider: UpstreamMediaProvider = Depends(get_upstream_provider),
) -> SearchResult:
    service = SearchService(provider)
    result = await service.search(
        query=q,
        tags=tags,
        creator=creator,
        mode=mode,
        order=order,
        page=page,
        limit=limit,
    )
    settings = getattr(request.app.state, "settings", None)
    if settings is not None and settings.app_env is AppEnvironment.DEVELOPMENT:
        requested_tags = {tag.casefold() for tag in tags or []}
        tag_match_count = sum(
            any(tag.casefold() in requested_tags for tag in item.tags)
            for item in result.items
        )
        log_event(
            "provider_search_completed",
            provider=type(provider).__name__,
            mode=mode,
            query=q,
            creator=creator,
            tags=tags or [],
            requested_page=page,
            requested_limit=limit,
            response_page=result.page,
            result_count=len(result.items),
            total=result.total,
            has_more=result.has_more,
            first_media_ids=[item.id for item in result.items[:5]],
            exact_tag_match_count=tag_match_count,
        )
    return result
