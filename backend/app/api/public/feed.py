from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status
from sqlalchemy.orm import Session, sessionmaker

from backend.app.api.civic_auth import _account_id_from_cookie, _run
from backend.app.api.deps import get_api_settings, get_db_session, get_session_factory
from backend.app.core.config import Settings
from backend.app.models import EditorialImage
from backend.app.schemas.feed import FeedFilter, FeedItem, FeedPage
from backend.app.services.civic_follow_service import CivicFollowService
from backend.app.services.feed_service import FeedService, FeedValidationError


router = APIRouter(prefix="/feed", tags=["feed"])


@router.get("", response_model=FeedPage)
def get_feed(
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_api_settings)],
    scope: FeedFilter = FeedFilter.ALL,
    region: Annotated[int | None, Query(gt=0)] = None,
    province: Annotated[str | None, Query(pattern=r"^[A-Z]{2}$")] = None,
    municipality: Annotated[int | None, Query(gt=0)] = None,
    offset: Annotated[int, Query(ge=0, le=500)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    redazione: bool = False,
    politicians: Annotated[str | None, Query(pattern=r"^\d{1,9}(,\d{1,9}){0,23}$")] = None,
    parties: Annotated[str | None, Query(pattern=r"^\d{1,9}(,\d{1,9}){0,23}$")] = None,
    classification: Annotated[
        str | None, Query(min_length=1, max_length=40, pattern=r"^[a-z][a-z0-9_]*$")
    ] = None,
    topic: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
) -> FeedPage:
    """Verified facts, newest first. The zone is the reader's own territory."""

    service = FeedService(
        session, public_names=frozenset(settings.redazione_member_tokens.values())
    )
    try:
        zone = service.resolve_zone(
            region_id=region, province=province, municipality_id=municipality
        )
        return service.page(
            feed_filter=scope,
            zone=zone,
            offset=offset,
            limit=limit,
            redazione_only=redazione,
            follow_politicians=_ids(politicians),
            follow_parties=_ids(parties),
            classification=classification,
            topic_slug=topic,
        )
    except FeedValidationError as error:
        message = str(error)
        code = (
            status.HTTP_422_UNPROCESSABLE_CONTENT
            if "unknown classification" in message
            else status.HTTP_404_NOT_FOUND
        )
        raise HTTPException(code, message) from error


@router.get("/following", response_model=FeedPage)
def get_following_feed(
    request: Request,
    session: Annotated[Session, Depends(get_db_session)],
    factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
    settings: Annotated[Settings, Depends(get_api_settings)],
    offset: Annotated[int, Query(ge=0, le=500)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    redazione: bool = False,
) -> FeedPage:
    """Personalized feed from stored explicit follows only (auth required).

    Does not use zone, browser-sent follow query params, or recommendations.
    """

    account_id = _run(_account_id_from_cookie, request, settings)
    follows = CivicFollowService(factory).follow_set(account_id)
    service = FeedService(
        session, public_names=frozenset(settings.redazione_member_tokens.values())
    )
    try:
        return service.page(
            feed_filter=FeedFilter.ALL,
            zone=service.resolve_zone(),
            offset=offset,
            limit=limit,
            redazione_only=redazione,
            follow_politicians=frozenset(follows.politicians),
            follow_parties=frozenset(follows.parties),
            follow_topics=frozenset(follows.topics),
            follows_only=True,
        )
    except FeedValidationError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from error


def _ids(value: str | None) -> frozenset[int]:
    """The reader's follows ("Per te"); sent by the browser, never stored."""

    return frozenset(int(part) for part in value.split(",")) if value else frozenset()


@router.get("/posts/{post_id}", response_model=FeedItem)
def get_post(
    post_id: Annotated[int, Path(gt=0)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_api_settings)],
) -> FeedItem:
    item = FeedService(session, public_names=frozenset(settings.redazione_member_tokens.values())).post(post_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "published post not found")
    return item


media_router = APIRouter(tags=["media"])


@media_router.get("/media/{image_id}", include_in_schema=False)
def media(
    image_id: Annotated[int, Path(gt=0)],
    session: Annotated[Session, Depends(get_db_session)],
) -> Response:
    """Images uploaded by the redazione for feed cards (round portraits)."""

    image = session.get(EditorialImage, image_id)
    if image is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "image not found")
    return Response(
        content=image.data,
        media_type=image.content_type,
        headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"},
    )
