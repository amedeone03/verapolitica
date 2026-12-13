"""Public topic / keyword-thread reads (published content only)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.models import (
    EditorialPost,
    EditorialPostStatus,
    PledgeAssessment,
    Proposal,
    ProposalStatusEvent,
    ProposalType,
    Topic,
    TopicEditorialPostLink,
    TopicProposalLink,
)
from backend.app.schemas.api_contracts import (
    CitationRef,
    TopicDetail,
    TopicList,
    TopicSummary,
    TopicTimelineEvent,
    TopicTimelineEventKind,
    TopicTimelinePage,
    TrendingTopicItem,
    TrendingTopicsPage,
)

# Milestone 4: distinct published events in the trending window.
DEFAULT_TRENDING_WINDOW_DAYS = 7
TRENDING_EVENT_WEIGHTS: dict[TopicTimelineEventKind, float] = {
    TopicTimelineEventKind.ACT: 3.0,
    TopicTimelineEventKind.PLEDGE_VERDICT: 2.0,
    TopicTimelineEventKind.NEWS: 1.0,
}

PROPOSAL_STATUS_IT = {
    "announced": "annunciata",
    "introduced": "presentata",
    "assigned": "assegnata in commissione",
    "under_review": "in esame",
    "approved": "approvata",
    "rejected": "respinta",
    "withdrawn": "ritirata",
    "enacted": "promulgata",
    "completed": "conclusa",
    "superseded": "superata",
    "lapsed": "decaduta",
    "returned": "rinviata",
}
VERDICT_IT = {
    "kept": "mantenuta",
    "partially_kept": "mantenuta parzialmente",
    "in_progress": "in corso",
    "stalled": "con iter bloccato",
    "broken": "non mantenuta",
    "not_yet_rated": "non ancora valutata",
}


class TopicNotFoundError(LookupError):
    pass


def normalize_alias(value: str) -> str:
    return " ".join(value.strip().casefold().split())


@dataclass(frozen=True, slots=True)
class _TimelineRow:
    key: str
    kind: TopicTimelineEventKind
    occurred_on: date
    sort_at: datetime | date
    title: str
    detail: str | None
    url: str | None
    news_id: int | None
    act_id: int | None
    proposal_id: int | None
    sources: tuple[CitationRef, ...]


class TopicService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list(self, *, offset: int = 0, limit: int = 20) -> TopicList:
        total = self.session.scalar(select(func.count()).select_from(Topic)) or 0
        rows = self.session.scalars(
            select(Topic)
            .options(selectinload(Topic.aliases))
            .order_by(Topic.slug.asc(), Topic.id.asc())
            .offset(offset)
            .limit(limit)
        ).all()
        items = tuple(self._summary(topic) for topic in rows)
        return TopicList(
            items=items,
            offset=offset,
            limit=limit,
            has_more=offset + len(items) < total,
        )

    def detail(self, slug: str) -> TopicDetail:
        topic = self._topic(slug)
        news_ids = self._published_news_ids(topic.id)
        act_ids = self._published_act_ids(topic.id)
        summary = self._summary(topic)
        return TopicDetail(
            **summary.model_dump(),
            description=topic.description,
            related_act_ids=act_ids,
            related_news_ids=news_ids,
        )

    def timeline(
        self, slug: str, *, offset: int = 0, limit: int = 20
    ) -> TopicTimelinePage:
        topic = self._topic(slug)
        rows = self._timeline_rows(topic.id)
        # Deterministic: newest first, then stable key.
        rows.sort(key=lambda row: (row.occurred_on, row.key), reverse=True)
        # Deduplicate by key while preserving order.
        seen: set[str] = set()
        unique: list[_TimelineRow] = []
        for row in rows:
            if row.key in seen:
                continue
            seen.add(row.key)
            unique.append(row)
        page = unique[offset : offset + limit]
        return TopicTimelinePage(
            topic=self._summary(topic, item_count=len(unique)),
            items=tuple(
                TopicTimelineEvent(
                    key=row.key,
                    kind=row.kind,
                    occurred_on=row.occurred_on,
                    title=row.title,
                    detail=row.detail,
                    url=row.url,
                    news_id=row.news_id,
                    act_id=row.act_id,
                    proposal_id=row.proposal_id,
                    sources=row.sources,
                )
                for row in page
            ),
            offset=offset,
            limit=limit,
            has_more=offset + len(page) < len(unique),
        )

    def trending(
        self,
        *,
        window_days: int = DEFAULT_TRENDING_WINDOW_DAYS,
        limit: int = 20,
        as_of: datetime | None = None,
    ) -> TrendingTopicsPage:
        """Rank topics by weighted distinct published events in a calendar window.

        Weights (Milestone 4): act=3, pledge verdict=2, news=1. Proposal-status
        rows and drafts never contribute. Topics with no in-window activity are
        omitted. Ties break by slug, then id.
        """

        if window_days < 1:
            raise ValueError("window_days must be >= 1")
        generated_at = as_of or datetime.now(timezone.utc)
        if generated_at.tzinfo is None:
            generated_at = generated_at.replace(tzinfo=timezone.utc)
        as_of_date = generated_at.date()
        window_start = as_of_date - timedelta(days=window_days - 1)

        topics = self.session.scalars(
            select(Topic)
            .options(selectinload(Topic.aliases))
            .order_by(Topic.slug.asc(), Topic.id.asc())
        ).all()

        ranked: list[tuple[float, str, int, Topic, int]] = []
        for topic in topics:
            unique_rows = self._dedupe_timeline_rows(self._timeline_rows(topic.id))
            score = self._window_score(
                unique_rows, window_start=window_start, window_end=as_of_date
            )
            if score <= 0:
                continue
            ranked.append((score, topic.slug, topic.id, topic, len(unique_rows)))

        ranked.sort(key=lambda item: (-item[0], item[1], item[2]))
        page = ranked[:limit]
        return TrendingTopicsPage(
            items=tuple(
                TrendingTopicItem(
                    topic=self._summary(topic, item_count=item_count),
                    score=score,
                    window_days=window_days,
                )
                for score, _slug, _id, topic, item_count in page
            ),
            window_days=window_days,
            generated_at=generated_at,
        )

    @staticmethod
    def _dedupe_timeline_rows(rows: list[_TimelineRow]) -> list[_TimelineRow]:
        seen: set[str] = set()
        unique: list[_TimelineRow] = []
        for row in rows:
            if row.key in seen:
                continue
            seen.add(row.key)
            unique.append(row)
        return unique

    @staticmethod
    def _window_score(
        rows: list[_TimelineRow],
        *,
        window_start: date,
        window_end: date,
    ) -> float:
        score = 0.0
        seen: set[str] = set()
        for row in rows:
            if row.occurred_on < window_start or row.occurred_on > window_end:
                continue
            weight = TRENDING_EVENT_WEIGHTS.get(row.kind)
            if weight is None:
                continue
            if row.key in seen:
                continue
            seen.add(row.key)
            score += weight
        return score

    def _topic(self, slug: str) -> Topic:
        topic = self.session.scalar(
            select(Topic)
            .options(selectinload(Topic.aliases))
            .where(Topic.slug == slug)
        )
        if topic is None:
            raise TopicNotFoundError(slug)
        return topic

    def _summary(self, topic: Topic, *, item_count: int | None = None) -> TopicSummary:
        if item_count is None:
            item_count = len({row.key for row in self._timeline_rows(topic.id)})
        return TopicSummary(
            slug=topic.slug,
            title=topic.title,
            summary=topic.summary,
            aliases=tuple(alias.alias for alias in topic.aliases),
            item_count=item_count,
        )

    def _published_news_ids(self, topic_id: int) -> tuple[int, ...]:
        rows = self.session.scalars(
            select(EditorialPost.id)
            .join(
                TopicEditorialPostLink,
                TopicEditorialPostLink.editorial_post_id == EditorialPost.id,
            )
            .where(
                TopicEditorialPostLink.topic_id == topic_id,
                EditorialPost.status == EditorialPostStatus.PUBLISHED,
                EditorialPost.published_at.is_not(None),
            )
            .order_by(EditorialPost.id.asc())
        ).all()
        return tuple(rows)

    def _published_act_ids(self, topic_id: int) -> tuple[int, ...]:
        """Published legislative/government proposals linked to the topic."""

        rows = self.session.scalars(
            select(Proposal.id)
            .join(TopicProposalLink, TopicProposalLink.proposal_id == Proposal.id)
            .where(
                TopicProposalLink.topic_id == topic_id,
                Proposal.published_at.is_not(None),
                Proposal.proposal_type.in_(
                    (
                        ProposalType.LEGISLATIVE_PROPOSAL,
                        ProposalType.GOVERNMENT_INITIATIVE,
                    )
                ),
            )
            .order_by(Proposal.id.asc())
        ).all()
        return tuple(rows)

    def _timeline_rows(self, topic_id: int) -> list[_TimelineRow]:
        rows: list[_TimelineRow] = []
        posts = self.session.scalars(
            select(EditorialPost)
            .join(
                TopicEditorialPostLink,
                TopicEditorialPostLink.editorial_post_id == EditorialPost.id,
            )
            .where(
                TopicEditorialPostLink.topic_id == topic_id,
                EditorialPost.status == EditorialPostStatus.PUBLISHED,
                EditorialPost.published_at.is_not(None),
            )
        ).all()
        for post in posts:
            occurred = (post.published_at or post.created_at).date()
            sources = tuple(
                CitationRef(title=str(item.get("title") or "Fonte"), url=str(item["url"]))
                for item in (post.citations or [])
                if item.get("url")
            )
            rows.append(
                _TimelineRow(
                    key=f"news:{post.id}",
                    kind=TopicTimelineEventKind.NEWS,
                    occurred_on=occurred,
                    sort_at=post.published_at or post.created_at,
                    title=post.title,
                    detail=post.body[:500] if post.body else None,
                    url=f"/app/?post={post.id}",
                    news_id=post.id,
                    act_id=None,
                    proposal_id=None,
                    sources=sources,
                )
            )

        proposals = self.session.scalars(
            select(Proposal)
            .join(TopicProposalLink, TopicProposalLink.proposal_id == Proposal.id)
            .where(
                TopicProposalLink.topic_id == topic_id,
                Proposal.published_at.is_not(None),
            )
        ).all()
        for proposal in proposals:
            event = self.session.scalar(
                select(ProposalStatusEvent)
                .where(ProposalStatusEvent.proposal_id == proposal.id)
                .order_by(
                    ProposalStatusEvent.effective_at.desc(),
                    ProposalStatusEvent.id.desc(),
                )
                .limit(1)
            )
            if event is not None:
                status_value = event.normalized_status.value
                label = PROPOSAL_STATUS_IT.get(status_value, status_value)
                is_act = proposal.proposal_type in {
                    ProposalType.LEGISLATIVE_PROPOSAL,
                    ProposalType.GOVERNMENT_INITIATIVE,
                }
                kind = (
                    TopicTimelineEventKind.ACT
                    if is_act
                    else TopicTimelineEventKind.PROPOSAL_STATUS
                )
                source_url = None
                if event.source_url:
                    source_url = event.source_url
                sources: tuple[CitationRef, ...] = ()
                if source_url and str(source_url).startswith("https://"):
                    sources = (
                        CitationRef(
                            title=event.source_status_label or "Fonte ufficiale",
                            url=source_url,
                            excerpt=None,
                        ),
                    )
                rows.append(
                    _TimelineRow(
                        key=f"{kind.value}:{proposal.id}:{event.id}",
                        kind=kind,
                        occurred_on=event.effective_at or proposal.published_at.date(),
                        sort_at=event.effective_at or proposal.published_at,
                        title=proposal.canonical_title,
                        detail=f"Stato: {label}",
                        url=f"/app/?proposal={proposal.id}",
                        news_id=None,
                        act_id=proposal.id if is_act else None,
                        proposal_id=proposal.id,
                        sources=sources,
                    )
                )

            assessment = self.session.scalar(
                select(PledgeAssessment)
                .where(PledgeAssessment.proposal_id == proposal.id)
                .order_by(PledgeAssessment.created_at.desc(), PledgeAssessment.id.desc())
                .limit(1)
            )
            if assessment is not None and proposal.proposal_type is ProposalType.EXPLICIT_PROMISE:
                verdict = assessment.verdict.value
                occurred = assessment.effective_at or assessment.created_at.date()
                sources = ()
                if assessment.source_url.startswith("https://"):
                    sources = (
                        CitationRef(
                            title="Fonte della valutazione",
                            url=assessment.source_url,
                            excerpt=(assessment.quoted_excerpt or "")[:600] or None,
                        ),
                    )
                rows.append(
                    _TimelineRow(
                        key=f"pledge_verdict:{proposal.id}:{assessment.id}",
                        kind=TopicTimelineEventKind.PLEDGE_VERDICT,
                        occurred_on=occurred,
                        sort_at=assessment.created_at,
                        title=proposal.canonical_title,
                        detail=VERDICT_IT.get(verdict, verdict),
                        url=f"/app/?proposal={proposal.id}",
                        news_id=None,
                        act_id=None,
                        proposal_id=proposal.id,
                        sources=sources,
                    )
                )
        return rows
