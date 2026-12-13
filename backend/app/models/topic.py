"""Persistent keyword topics / threads for published civic content.

Public relatedness is only via explicit link rows. Aliases are controlled labels
for search/suggestion later; they never auto-attach news or proposals.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Topic(Base):
    __tablename__ = "topics"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    aliases: Mapped[list["TopicAlias"]] = relationship(
        back_populates="topic", cascade="all, delete-orphan", order_by="TopicAlias.alias"
    )
    editorial_links: Mapped[list["TopicEditorialPostLink"]] = relationship(
        back_populates="topic", cascade="all, delete-orphan"
    )
    proposal_links: Mapped[list["TopicProposalLink"]] = relationship(
        back_populates="topic", cascade="all, delete-orphan"
    )


class TopicAlias(Base):
    """Normalized alias string; globally unique so one phrase maps to one topic."""

    __tablename__ = "topic_aliases"
    __table_args__ = (UniqueConstraint("alias", name="uq_topic_aliases_alias"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(
        ForeignKey("topics.id", ondelete="CASCADE"), index=True
    )
    alias: Mapped[str] = mapped_column(String(120))

    topic: Mapped[Topic] = relationship(back_populates="aliases")


class TopicEditorialPostLink(Base):
    """Explicit topic ↔ editorial post association (public only if post published)."""

    __tablename__ = "topic_editorial_post_links"
    __table_args__ = (
        UniqueConstraint(
            "topic_id", "editorial_post_id", name="uq_topic_editorial_post_link"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(
        ForeignKey("topics.id", ondelete="CASCADE"), index=True
    )
    editorial_post_id: Mapped[int] = mapped_column(
        ForeignKey("editorial_posts.id", ondelete="CASCADE"), index=True
    )

    topic: Mapped[Topic] = relationship(back_populates="editorial_links")


class TopicProposalLink(Base):
    """Explicit topic ↔ proposal association (public only if proposal published)."""

    __tablename__ = "topic_proposal_links"
    __table_args__ = (
        UniqueConstraint("topic_id", "proposal_id", name="uq_topic_proposal_link"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(
        ForeignKey("topics.id", ondelete="CASCADE"), index=True
    )
    proposal_id: Mapped[int] = mapped_column(
        ForeignKey("proposals.id", ondelete="CASCADE"), index=True
    )

    topic: Mapped[Topic] = relationship(back_populates="proposal_links")
