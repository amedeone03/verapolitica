"""Shared types for the AI newsroom drafting pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator

from backend.app.models import NEWS_CLASSIFICATIONS


class EvidenceCitation(BaseModel):
    evidence_id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=300)
    url: HttpUrl
    excerpt: str | None = Field(default=None, max_length=600)
    kind: str = Field(min_length=1, max_length=40)


class EvidenceAct(BaseModel):
    act_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=1000)
    official_identifier: str | None = None
    status: str | None = None


class EvidenceTopic(BaseModel):
    slug: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)


class EvidenceBundle(BaseModel):
    """Bounded published facts the Writer may cite."""

    topic_query: str = Field(min_length=1, max_length=200)
    citations: tuple[EvidenceCitation, ...] = ()
    acts: tuple[EvidenceAct, ...] = ()
    topics: tuple[EvidenceTopic, ...] = ()
    allowed_classification_codes: tuple[str, ...] = ()
    fingerprint: str = Field(min_length=16, max_length=128)

    @property
    def citation_urls(self) -> set[str]:
        return {str(item.url) for item in self.citations}

    @property
    def act_ids(self) -> set[int]:
        return {item.act_id for item in self.acts}

    @property
    def topic_slugs(self) -> set[str]:
        return {item.slug for item in self.topics}


class WriterNewsDraft(BaseModel):
    """Structured Italian news draft produced by the Writer model."""

    title: str = Field(min_length=5, max_length=300)
    sommario: str = Field(min_length=1, max_length=2000)
    perche: str = Field(min_length=1, max_length=4000)
    fatto: str = Field(min_length=1, max_length=4000)
    maggioranza: str = Field(default="", max_length=4000)
    opposizione: str = Field(default="", max_length=4000)
    cosa_cambia: str = Field(default="", max_length=4000)
    classification_code: str = Field(min_length=1, max_length=40)
    topic_slugs: tuple[str, ...] = Field(default=(), max_length=20)
    linked_act_ids: tuple[int, ...] = Field(default=(), max_length=20)
    sources: tuple[dict[str, Any], ...] = Field(default=(), max_length=10)
    publish_now: bool = False

    @field_validator("classification_code")
    @classmethod
    def _known_classification(cls, value: str) -> str:
        code = value.strip().casefold()
        if code not in NEWS_CLASSIFICATIONS:
            raise ValueError(f"unknown classification_code {value!r}")
        return code

    @field_validator("topic_slugs")
    @classmethod
    def _unique_topics(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        cleaned = tuple(dict.fromkeys(item.strip() for item in value if item and item.strip()))
        if len(cleaned) != len([item for item in value if item and item.strip()]):
            raise ValueError("topic_slugs must be unique")
        return cleaned

    @field_validator("linked_act_ids")
    @classmethod
    def _unique_acts(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        cleaned = tuple(dict.fromkeys(value))
        if any(item <= 0 for item in cleaned):
            raise ValueError("linked_act_ids must be positive")
        if len(cleaned) != len(value):
            raise ValueError("linked_act_ids must be unique")
        return cleaned

    @model_validator(mode="after")
    def _draft_only(self) -> WriterNewsDraft:
        if self.publish_now is not False:
            raise ValueError("publish_now must be false; AI has no publication privilege")
        if not self.sources:
            raise ValueError("sources must not be empty")
        for source in self.sources:
            url = str(source.get("url") or "").strip()
            name = str(source.get("name") or "").strip()
            if not url.startswith("https://"):
                raise ValueError("sources must use https URLs")
            if not name:
                raise ValueError("sources need a name")
        return self


@dataclass(slots=True)
class AuditFinding:
    code: str
    message: str


@dataclass(slots=True)
class AuditResult:
    ok: bool
    draft: WriterNewsDraft | None
    findings: list[AuditFinding] = field(default_factory=list)


@dataclass(slots=True)
class AiNewsroomResult:
    status: str
    fingerprint: str
    post_id: int | None = None
    title: str | None = None
    findings: list[str] = field(default_factory=list)
    evidence_count: int = 0
    dry_run: bool = False
    duplicate_of: int | None = None
