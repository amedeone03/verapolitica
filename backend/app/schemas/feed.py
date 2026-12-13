from typing import Any
from datetime import date, datetime
from enum import StrEnum

from pydantic import AnyHttpUrl, Field, field_validator, model_validator

from backend.app.models import EditorialPostStatus, FeedScope, NEWS_CLASSIFICATIONS, ProposalStatus
from backend.app.schemas.candidate_profile import ImmutableSchema


class FeedLinkedActChamber(StrEnum):
    CAMERA = "camera"
    SENATO = "senato"
    BICAMERAL = "bicameral"


class FeedLinkedAct(ImmutableSchema):
    """Published parliamentary act summary embedded on feed/news payloads."""

    id: int = Field(gt=0)
    chamber: FeedLinkedActChamber
    official_identifier: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=1000)
    stage_label: str = Field(min_length=1, max_length=300)
    status: ProposalStatus | None = None
    official_url: AnyHttpUrl | None = None
    updated_on: date | None = None


class FeedItemKind(StrEnum):
    PROPOSAL_STATUS = "proposal_status"
    PLEDGE_VERDICT = "pledge_verdict"
    REFERENDUM = "referendum"
    EDITORIAL = "editorial"


class FeedFilter(StrEnum):
    ALL = "all"
    NATIONAL = "national"
    REGION = "region"
    PROVINCE = "province"
    MUNICIPALITY = "municipality"


class NewsClassification(ImmutableSchema):
    """Controlled taxonomy chip; unknown codes are rejected by write APIs."""

    code: str = Field(min_length=1, max_length=40, pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=1, max_length=80)


class FeedSource(ImmutableSchema):
    title: str
    url: str


class FeedItem(ImmutableSchema):
    """One verified fact; ``key`` is stable so clients can de-duplicate."""

    key: str
    kind: FeedItemKind
    occurred_on: date
    title: str
    detail: str
    url: str
    scope: FeedScope
    region_id: int | None = None
    region_name: str | None = None
    province_abbreviation: str | None = None
    municipality_id: int | None = None
    municipality_name: str | None = None
    sources: tuple[FeedSource, ...] = ()
    label: str | None = None
    # Card details for the feed layout: type, actors, institution, summary, stage.
    card: dict[str, Any] | None = None
    # Present for news written with the nine-block model in the redazione console.
    blocks: dict[str, Any] | None = None
    written_by: str | None = None
    verified_by: str | None = None
    # Milestone 3: optional for legacy / non-editorial items.
    classification: NewsClassification | None = None
    topic_slugs: tuple[str, ...] = ()
    # Milestone 5: explicit published act links (empty when none / non-editorial).
    linked_acts: tuple[FeedLinkedAct, ...] = ()


class FeedPage(ImmutableSchema):
    filter: FeedFilter
    region_id: int | None
    province_abbreviation: str | None
    municipality_id: int | None
    items: tuple[FeedItem, ...]
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    has_more: bool
    classification: str | None = None
    topic: str | None = None


class Citation(ImmutableSchema):
    title: str = Field(min_length=1, max_length=300)
    url: AnyHttpUrl

    @field_validator("url")
    @classmethod
    def _https_only(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.scheme != "https":
            raise ValueError("citations must use https")
        return value


class EditorialPostRequest(ImmutableSchema):
    title: str = Field(min_length=5, max_length=300)
    body: str = Field(min_length=20, max_length=12000)
    scope: FeedScope
    region_id: int | None = Field(default=None, gt=0)
    province_abbreviation: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    municipality_id: int | None = Field(default=None, gt=0)
    citations: tuple[Citation, ...] = Field(min_length=1, max_length=10)
    corrects_id: int | None = Field(default=None, gt=0)
    author: str | None = Field(default=None, min_length=1, max_length=100)
    classification_code: str | None = Field(
        default=None, min_length=1, max_length=40, pattern=r"^[a-z][a-z0-9_]*$"
    )
    topic_slugs: tuple[str, ...] = Field(default=(), max_length=20)
    linked_act_ids: tuple[int, ...] = Field(default=(), max_length=20)

    @model_validator(mode="after")
    def _scope_target(self) -> "EditorialPostRequest":
        targets = {
            FeedScope.REGION: self.region_id,
            FeedScope.PROVINCE: self.province_abbreviation,
            FeedScope.MUNICIPALITY: self.municipality_id,
        }
        if self.scope in targets and targets[self.scope] is None:
            raise ValueError(f"scope {self.scope.value} needs its territory")
        if self.classification_code is not None and (
            self.classification_code not in NEWS_CLASSIFICATIONS
        ):
            raise ValueError(
                f"unknown classification_code {self.classification_code!r}"
            )
        if len(set(self.topic_slugs)) != len(self.topic_slugs):
            raise ValueError("topic_slugs must be unique")
        for slug in self.topic_slugs:
            if not slug or len(slug) > 80:
                raise ValueError("invalid topic slug")
        if len(set(self.linked_act_ids)) != len(self.linked_act_ids):
            raise ValueError("linked_act_ids must be unique")
        for act_id in self.linked_act_ids:
            if act_id <= 0:
                raise ValueError("linked_act_ids must be positive")
        return self


class EditorialReviewRequest(ImmutableSchema):
    reviewer: str | None = Field(default=None, min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=2000)


class EditorialPostResponse(ImmutableSchema):
    id: int
    title: str
    body: str
    scope: FeedScope
    region_id: int | None
    province_abbreviation: str | None
    municipality_id: int | None
    citations: tuple[FeedSource, ...]
    corrects_id: int | None
    status: EditorialPostStatus
    created_by: str
    reviewed_by: str | None
    review_note: str | None
    published_at: datetime | None
    created_at: datetime
    classification: NewsClassification | None = None
    topic_slugs: tuple[str, ...] = ()
    linked_act_ids: tuple[int, ...] = ()


class EditorialPostList(ImmutableSchema):
    items: tuple[EditorialPostResponse, ...]
    total: int = Field(ge=0)
