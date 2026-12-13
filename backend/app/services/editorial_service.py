"""Newsroom posts: draft, review by someone else, publish, never edit.

The admin API still has one shared credential, so author and reviewer names are
attestations recorded next to it (``<credential>/<name>``), exactly like pledge
approvals. Per-user accounts are needed for real four-eyes control.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models import (
    EditorialPost,
    EditorialPostActLink,
    EditorialPostStatus,
    FeedScope,
    Municipality,
    NEWS_CLASSIFICATIONS,
    Proposal,
    Region,
    Topic,
    TopicEditorialPostLink,
)
from backend.app.schemas.feed import (
    EditorialPostList,
    EditorialPostRequest,
    EditorialPostResponse,
    FeedSource,
    NewsClassification,
)
from backend.app.services.parliamentary_act_service import ACT_PROPOSAL_TYPES


class EditorialError(RuntimeError):
    pass


class EditorialNotFoundError(EditorialError):
    pass


class EditorialValidationError(EditorialError):
    pass


class EditorialConflictError(EditorialError):
    pass


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def post_response(
    post: EditorialPost,
    topic_slugs: tuple[str, ...] = (),
    linked_act_ids: tuple[int, ...] = (),
) -> EditorialPostResponse:
    classification = None
    if post.classification_code and post.classification_code in NEWS_CLASSIFICATIONS:
        classification = NewsClassification(
            code=post.classification_code,
            label=NEWS_CLASSIFICATIONS[post.classification_code],
        )
    return EditorialPostResponse(
        id=post.id,
        title=post.title,
        body=post.body,
        scope=post.scope,
        region_id=post.region_id,
        province_abbreviation=post.province_abbreviation,
        municipality_id=post.municipality_id,
        citations=tuple(FeedSource(title=item["title"], url=item["url"]) for item in post.citations),
        corrects_id=post.corrects_id,
        status=post.status,
        created_by=post.created_by,
        reviewed_by=post.reviewed_by,
        review_note=post.review_note,
        published_at=post.published_at,
        created_at=post.created_at,
        classification=classification,
        topic_slugs=topic_slugs,
        linked_act_ids=linked_act_ids,
    )


class EditorialService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.session_factory = session_factory
        self.clock = clock

    @staticmethod
    def _territory(session: Session, payload: EditorialPostRequest) -> tuple[int | None, str | None, int | None]:
        """Return (region_id, province, municipality_id), filled upwards for filtering."""

        if payload.scope is FeedScope.NATIONAL:
            return None, None, None
        if payload.scope is FeedScope.REGION:
            if session.get(Region, payload.region_id) is None:
                raise EditorialValidationError("region not found")
            return payload.region_id, None, None
        if payload.scope is FeedScope.PROVINCE:
            region_id = session.scalar(
                select(Municipality.region_id)
                .where(Municipality.province_abbreviation == payload.province_abbreviation)
                .limit(1)
            )
            if region_id is None:
                raise EditorialValidationError("province not found")
            return region_id, payload.province_abbreviation, None
        municipality = session.get(Municipality, payload.municipality_id)
        if municipality is None:
            raise EditorialValidationError("municipality not found")
        return municipality.region_id, municipality.province_abbreviation, municipality.id

    @staticmethod
    def _topic_slugs(session: Session, post_id: int) -> tuple[str, ...]:
        return tuple(
            session.scalars(
                select(Topic.slug)
                .join(TopicEditorialPostLink, TopicEditorialPostLink.topic_id == Topic.id)
                .where(TopicEditorialPostLink.editorial_post_id == post_id)
                .order_by(Topic.slug.asc())
            )
        )

    @staticmethod
    def _set_topics(session: Session, post_id: int, slugs: tuple[str, ...]) -> tuple[str, ...]:
        unique = tuple(dict.fromkeys(slugs))
        topics = list(
            session.scalars(select(Topic).where(Topic.slug.in_(unique))) if unique else []
        )
        found = {topic.slug: topic for topic in topics}
        missing = [slug for slug in unique if slug not in found]
        if missing:
            raise EditorialValidationError(
                f"unknown topic slug(s): {', '.join(missing)}"
            )
        session.execute(
            delete(TopicEditorialPostLink).where(
                TopicEditorialPostLink.editorial_post_id == post_id
            )
        )
        for slug in unique:
            session.add(
                TopicEditorialPostLink(
                    topic_id=found[slug].id, editorial_post_id=post_id
                )
            )
        session.flush()
        return unique

    @staticmethod
    def _linked_act_ids(session: Session, post_id: int) -> tuple[int, ...]:
        return tuple(
            session.scalars(
                select(EditorialPostActLink.proposal_id)
                .where(EditorialPostActLink.editorial_post_id == post_id)
                .order_by(EditorialPostActLink.proposal_id.asc())
            )
        )

    @staticmethod
    def _set_acts(
        session: Session, post_id: int, act_ids: tuple[int, ...]
    ) -> tuple[int, ...]:
        """Associate published legislative/government Proposal ids (public act ids)."""

        unique = tuple(dict.fromkeys(act_ids))
        if unique:
            rows = list(
                session.scalars(
                    select(Proposal).where(
                        Proposal.id.in_(unique),
                        Proposal.published_at.is_not(None),
                        Proposal.proposal_type.in_(tuple(ACT_PROPOSAL_TYPES)),
                    )
                )
            )
            found = {row.id for row in rows}
            missing = [act_id for act_id in unique if act_id not in found]
            if missing:
                raise EditorialValidationError(
                    "unknown or unpublished act id(s): "
                    + ", ".join(str(item) for item in missing)
                )
        session.execute(
            delete(EditorialPostActLink).where(
                EditorialPostActLink.editorial_post_id == post_id
            )
        )
        for act_id in unique:
            session.add(
                EditorialPostActLink(editorial_post_id=post_id, proposal_id=act_id)
            )
        session.flush()
        return unique

    def create(self, payload: EditorialPostRequest, *, author: str) -> EditorialPostResponse:
        with self.session_factory.begin() as session:
            region_id, province, municipality_id = self._territory(session, payload)
            if payload.corrects_id is not None:
                corrected = session.get(EditorialPost, payload.corrects_id)
                if corrected is None or corrected.status is not EditorialPostStatus.PUBLISHED:
                    raise EditorialValidationError("a correction must point at a published post")
            post = EditorialPost(
                title=payload.title.strip(),
                body=payload.body.strip(),
                scope=payload.scope,
                region_id=region_id,
                province_abbreviation=province,
                municipality_id=municipality_id,
                citations=[
                    {"title": item.title.strip(), "url": str(item.url)} for item in payload.citations
                ],
                classification_code=payload.classification_code,
                corrects_id=payload.corrects_id,
                status=EditorialPostStatus.PENDING,
                created_by=author,
                created_at=self.clock(),
            )
            session.add(post)
            session.flush()
            topic_slugs = self._set_topics(session, post.id, payload.topic_slugs)
            linked_act_ids = self._set_acts(session, post.id, payload.linked_act_ids)
            return post_response(post, topic_slugs, linked_act_ids)

    def update_draft(
        self, post_id: int, payload: EditorialPostRequest, *, author: str
    ) -> EditorialPostResponse:
        """Update a pending draft's content, classification, topics and act links."""

        with self.session_factory.begin() as session:
            post = self._pending(session, post_id)
            region_id, province, municipality_id = self._territory(session, payload)
            if payload.corrects_id is not None:
                corrected = session.get(EditorialPost, payload.corrects_id)
                if corrected is None or corrected.status is not EditorialPostStatus.PUBLISHED:
                    raise EditorialValidationError("a correction must point at a published post")
            post.title = payload.title.strip()
            post.body = payload.body.strip()
            post.scope = payload.scope
            post.region_id = region_id
            post.province_abbreviation = province
            post.municipality_id = municipality_id
            post.citations = [
                {"title": item.title.strip(), "url": str(item.url)} for item in payload.citations
            ]
            post.classification_code = payload.classification_code
            post.corrects_id = payload.corrects_id
            post.created_by = author
            post.updated_at = self.clock()
            session.flush()
            topic_slugs = self._set_topics(session, post.id, payload.topic_slugs)
            linked_act_ids = self._set_acts(session, post.id, payload.linked_act_ids)
            return post_response(post, topic_slugs, linked_act_ids)

    def list(
        self, *, status: EditorialPostStatus | None = None, offset: int = 0, limit: int = 50
    ) -> EditorialPostList:
        with self.session_factory() as session:
            query = select(EditorialPost)
            count = select(func.count(EditorialPost.id))
            if status is not None:
                query = query.where(EditorialPost.status == status)
                count = count.where(EditorialPost.status == status)
            rows = list(
                session.scalars(
                    query.order_by(EditorialPost.created_at.desc(), EditorialPost.id.desc())
                    .offset(offset)
                    .limit(limit)
                )
            )
            return EditorialPostList(
                items=tuple(
                    post_response(
                        row,
                        self._topic_slugs(session, row.id),
                        self._linked_act_ids(session, row.id),
                    )
                    for row in rows
                ),
                total=session.scalar(count) or 0,
            )

    def _pending(self, session: Session, post_id: int) -> EditorialPost:
        post = session.scalar(
            select(EditorialPost).where(EditorialPost.id == post_id).with_for_update()
        )
        if post is None:
            raise EditorialNotFoundError("editorial post not found")
        if post.status is not EditorialPostStatus.PENDING:
            raise EditorialConflictError(f"post is {post.status.value}")
        return post

    def publish(
        self, post_id: int, *, reviewer: str, note: str | None = None, allow_author: bool = False
    ) -> EditorialPostResponse:
        """``allow_author`` is set only by the redazione for a capo squadra's own post."""

        with self.session_factory.begin() as session:
            post = self._pending(session, post_id)
            # Milestone 7: AI drafts never self-publish, even via redazione allow_author.
            if post.created_by == "Assistente AI":
                if reviewer == "Assistente AI" or allow_author:
                    raise EditorialConflictError(
                        "Assistente AI drafts require a human publisher"
                    )
            if post.created_by == reviewer and not allow_author:
                raise EditorialConflictError("the author cannot publish their own post")
            now = self.clock()
            post.status = EditorialPostStatus.PUBLISHED
            post.reviewed_by = reviewer
            post.review_note = note
            post.published_at = now
            post.updated_at = now
            session.flush()
            return post_response(
                post,
                self._topic_slugs(session, post.id),
                self._linked_act_ids(session, post.id),
            )

    def reject(self, post_id: int, *, reviewer: str, note: str) -> EditorialPostResponse:
        with self.session_factory.begin() as session:
            post = self._pending(session, post_id)
            post.status = EditorialPostStatus.REJECTED
            post.reviewed_by = reviewer
            post.review_note = note
            post.updated_at = self.clock()
            session.flush()
            return post_response(
                post,
                self._topic_slugs(session, post.id),
                self._linked_act_ids(session, post.id),
            )
