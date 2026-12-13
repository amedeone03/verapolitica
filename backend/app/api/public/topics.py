"""Public topic / keyword-thread API (Milestones 1 and 4)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db_session
from backend.app.schemas.api_contracts import (
    TopicDetail,
    TopicList,
    TopicTimelinePage,
    TrendingTopicsPage,
)
from backend.app.services.topic_service import (
    DEFAULT_TRENDING_WINDOW_DAYS,
    TopicNotFoundError,
    TopicService,
)


router = APIRouter(prefix="/topics", tags=["topics"])


@router.get("", response_model=TopicList)
def list_topics(
    session: Annotated[Session, Depends(get_db_session)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> TopicList:
    """List topics ordered by slug. Empty list when none exist."""

    return TopicService(session).list(offset=offset, limit=limit)


@router.get("/trending", response_model=TrendingTopicsPage)
def get_trending_topics(
    session: Annotated[Session, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> TrendingTopicsPage:
    """Rank topics by weighted distinct published events in the last seven days.

    Static path registered before `/{slug}` so `trending` is never treated as a slug.
    """

    return TopicService(session).trending(
        window_days=DEFAULT_TRENDING_WINDOW_DAYS,
        limit=limit,
    )


@router.get("/{slug}", response_model=TopicDetail)
def get_topic(
    slug: Annotated[str, Path(min_length=1, max_length=80)],
    session: Annotated[Session, Depends(get_db_session)],
) -> TopicDetail:
    try:
        return TopicService(session).detail(slug)
    except TopicNotFoundError as error:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "topic not found"
        ) from error


@router.get("/{slug}/timeline", response_model=TopicTimelinePage)
def get_topic_timeline(
    slug: Annotated[str, Path(min_length=1, max_length=80)],
    session: Annotated[Session, Depends(get_db_session)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> TopicTimelinePage:
    """Chronological published events for a topic (newest first)."""

    try:
        return TopicService(session).timeline(slug, offset=offset, limit=limit)
    except TopicNotFoundError as error:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "topic not found"
        ) from error
