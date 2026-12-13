"""Milestone 0 public API *contracts* for FE/BE alignment.

These schemas document public shapes and validate synthetic fixtures.
Several are wired to HTTP routes (topics, acts, feed, ask, …); others remain
planned. Public payloads must never include drafts, review notes, or admin-only
fields.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from pydantic import AnyHttpUrl, Field, field_validator

from backend.app.models import FeedScope, ProposalStatus
from backend.app.schemas.ask import AskRequest, AskResponse, AskResultItem, AskSource
from backend.app.schemas.candidate_profile import ImmutableSchema
from backend.app.schemas.feed import (
    FeedFilter,
    FeedItem,
    FeedItemKind,
    FeedPage,
    FeedSource,
    NewsClassification,
)


class ContractStatus(StrEnum):
    """Whether the route already exists in the running app."""

    EXISTING = "existing"
    PLANNED = "planned"


class CitationRef(ImmutableSchema):
    """Public citation: https URL + display title; optional short excerpt."""

    title: str = Field(min_length=1, max_length=300)
    url: AnyHttpUrl
    excerpt: str | None = Field(default=None, max_length=600)

    @field_validator("url")
    @classmethod
    def _https_only(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.scheme != "https":
            raise ValueError("citations must use https")
        return value


class OffsetPageMeta(ImmutableSchema):
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    has_more: bool
    total: int | None = Field(default=None, ge=0)


# --- Topics / timelines (planned) -------------------------------------------------


class TopicSummary(ImmutableSchema):
    slug: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=1, max_length=200)
    summary: str | None = Field(default=None, max_length=500)
    aliases: tuple[str, ...] = ()
    item_count: int = Field(ge=0, default=0)


class TopicDetail(TopicSummary):
    description: str | None = Field(default=None, max_length=2000)
    related_act_ids: tuple[int, ...] = ()
    related_news_ids: tuple[int, ...] = ()


class TopicTimelineEventKind(StrEnum):
    NEWS = "news"
    PROPOSAL_STATUS = "proposal_status"
    PLEDGE_VERDICT = "pledge_verdict"
    ACT = "act"


class TopicTimelineEvent(ImmutableSchema):
    key: str = Field(min_length=1, max_length=200)
    kind: TopicTimelineEventKind
    occurred_on: date
    title: str = Field(min_length=1, max_length=300)
    detail: str | None = Field(default=None, max_length=2000)
    url: str | None = None
    news_id: int | None = Field(default=None, gt=0)
    act_id: int | None = Field(default=None, gt=0)
    proposal_id: int | None = Field(default=None, gt=0)
    sources: tuple[CitationRef, ...] = ()


class TopicList(ImmutableSchema):
    items: tuple[TopicSummary, ...]
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    has_more: bool


class TopicTimelinePage(ImmutableSchema):
    topic: TopicSummary
    items: tuple[TopicTimelineEvent, ...]
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    has_more: bool


class TrendingTopicItem(ImmutableSchema):
    topic: TopicSummary
    score: float = Field(ge=0)
    window_days: int = Field(ge=1, le=90)


class TrendingTopicsPage(ImmutableSchema):
    items: tuple[TrendingTopicItem, ...]
    window_days: int = Field(ge=1, le=90)
    generated_at: datetime


# --- Parliamentary acts / votes (planned public read; proposals exist today) ------


class ParliamentaryChamber(StrEnum):
    CAMERA = "camera"
    SENATO = "senato"
    BICAMERAL = "bicameral"


class ParliamentaryActSummary(ImmutableSchema):
    id: int = Field(gt=0)
    chamber: ParliamentaryChamber
    official_identifier: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=1000)
    stage_label: str = Field(min_length=1, max_length=300)
    status: ProposalStatus | None = None
    official_url: AnyHttpUrl | None = None
    updated_on: date | None = None


class ParliamentaryVoteSummary(ImmutableSchema):
    """Verified chamber vote linked by official act identifier (empty when unknown)."""

    id: int = Field(gt=0)
    chamber: ParliamentaryChamber
    official_identifier: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=1000)
    vote_date: date | None = None
    favorevoli: int | None = None
    contrari: int | None = None
    astenuti: int | None = None
    presenti: int | None = None
    approved: bool | None = None
    final_vote: bool | None = None
    official_url: AnyHttpUrl | None = None


class ParliamentaryActDetail(ParliamentaryActSummary):
    summary: str | None = Field(default=None, max_length=4000)
    citations: tuple[CitationRef, ...] = ()
    related_topic_slugs: tuple[str, ...] = ()
    related_news_ids: tuple[int, ...] = ()
    linked_votes: tuple[ParliamentaryVoteSummary, ...] = ()


class ParliamentaryActList(ImmutableSchema):
    items: tuple[ParliamentaryActSummary, ...]
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    has_more: bool


# --- News summaries / details (planned public shapes; feed + classification exist) -


class NewsSummary(ImmutableSchema):
    id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=300)
    detail: str = Field(min_length=1, max_length=2000)
    occurred_on: date
    scope: FeedScope
    url: str
    classification: NewsClassification | None = None
    topic_slugs: tuple[str, ...] = ()
    linked_act_ids: tuple[int, ...] = ()
    sources: tuple[CitationRef, ...] = ()
    written_by: str | None = None
    verified_by: str | None = None


class NewsDetail(NewsSummary):
    body: str | None = Field(default=None, max_length=12000)
    blocks: dict[str, object] | None = None
    politicians: tuple[dict[str, object], ...] = ()
    parties: tuple[dict[str, object], ...] = ()
    linked_acts: tuple[ParliamentaryActSummary, ...] = ()


class NewsList(ImmutableSchema):
    items: tuple[NewsSummary, ...]
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    has_more: bool


# --- Civic profile (existing /auth/me shape, documented contract) -----------------


class CivicProfileContract(ImmutableSchema):
    """Public citizen profile cookie session payload (no password hashes)."""

    id: int = Field(gt=0)
    email: str | None = None
    display_name: str | None = Field(default=None, max_length=40)
    member: dict[str, object] | None = None
    zone: dict[str, object] | None = None
    favorites: tuple[dict[str, object], ...] = ()
    parties: tuple[dict[str, object], ...] = ()
    saved: tuple[dict[str, object], ...] = ()
    shared: tuple[dict[str, object], ...] = ()
    followed_topic_slugs: tuple[str, ...] = ()


class ContractFixtureManifest(ImmutableSchema):
    """Index of Milestone 0 fixtures under data/fixtures/api_contracts/."""

    version: str
    description: str
    fixtures: tuple[dict[str, str], ...]


__all__ = [
    "AskRequest",
    "AskResponse",
    "AskResultItem",
    "AskSource",
    "CitationRef",
    "CivicProfileContract",
    "ContractFixtureManifest",
    "ContractStatus",
    "FeedFilter",
    "FeedItem",
    "FeedItemKind",
    "FeedPage",
    "FeedSource",
    "NewsClassification",
    "NewsDetail",
    "NewsList",
    "NewsSummary",
    "OffsetPageMeta",
    "ParliamentaryActDetail",
    "ParliamentaryVoteSummary",
    "ParliamentaryActList",
    "ParliamentaryActSummary",
    "ParliamentaryChamber",
    "TopicDetail",
    "TopicList",
    "TopicSummary",
    "TopicTimelineEvent",
    "TopicTimelineEventKind",
    "TopicTimelinePage",
    "TrendingTopicItem",
    "TrendingTopicsPage",
]
