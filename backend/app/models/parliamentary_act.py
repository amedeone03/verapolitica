"""Dedicated Camera/Senato act and vote spine (distinct from political promises)."""

from datetime import date, datetime, timezone
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base
from backend.app.models.proposal import ProposalStatus

if TYPE_CHECKING:
    from backend.app.models.proposal import Proposal
    from backend.app.models.raw_document import RawDocument
    from backend.app.models.source import Source


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ParliamentaryChamber(StrEnum):
    CAMERA = "camera"
    SENATO = "senato"
    BICAMERAL = "bicameral"


class ParliamentaryAct(Base):
    """Official legislative/government act identity, separate from EXPLICIT_PROMISE.

    Public `/acts/{id}` uses `proposal_id` so topic `related_act_ids` / timeline
    `act_id` stay compatible with published Proposal rows.
    """

    __tablename__ = "parliamentary_acts"
    __table_args__ = (
        UniqueConstraint(
            "source_id",
            "official_identifier",
            name="uq_parliamentary_act_source_identity",
        ),
        UniqueConstraint("proposal_id", name="uq_parliamentary_act_proposal"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int] = mapped_column(
        ForeignKey("proposals.id", ondelete="CASCADE"), index=True
    )
    chamber: Mapped[ParliamentaryChamber] = mapped_column(
        Enum(
            ParliamentaryChamber,
            values_callable=lambda enum: [item.value for item in enum],
            native_enum=False,
            length=32,
        ),
        index=True,
    )
    official_identifier: Mapped[str] = mapped_column(String(1000))
    display_identifier: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(1000))
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    stage_label: Mapped[str] = mapped_column(String(300))
    status: Mapped[ProposalStatus | None] = mapped_column(
        Enum(
            ProposalStatus,
            values_callable=lambda enum: [item.value for item in enum],
            native_enum=False,
            length=64,
        ),
        nullable=True,
        index=True,
    )
    official_url: Mapped[str] = mapped_column(Text)
    legislature: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"), index=True
    )
    raw_document_id: Mapped[int] = mapped_column(
        ForeignKey("raw_documents.id", ondelete="RESTRICT"), index=True
    )
    source_url: Mapped[str] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    proposal: Mapped["Proposal"] = relationship(back_populates="parliamentary_act")
    source: Mapped["Source"] = relationship(back_populates="parliamentary_acts")
    raw_document: Mapped["RawDocument"] = relationship(
        back_populates="parliamentary_acts"
    )
    votes: Mapped[list["ParliamentaryVote"]] = relationship(
        back_populates="act", cascade="all, delete-orphan"
    )


class ParliamentaryVote(Base):
    """Official chamber vote observation, optionally linked to a parliamentary act."""

    __tablename__ = "parliamentary_votes"
    __table_args__ = (
        UniqueConstraint(
            "source_id",
            "official_identifier",
            name="uq_parliamentary_vote_source_identity",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    act_id: Mapped[int | None] = mapped_column(
        ForeignKey("parliamentary_acts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    chamber: Mapped[ParliamentaryChamber] = mapped_column(
        Enum(
            ParliamentaryChamber,
            values_callable=lambda enum: [item.value for item in enum],
            native_enum=False,
            length=32,
        ),
        index=True,
    )
    official_identifier: Mapped[str] = mapped_column(String(1000))
    act_official_identifier: Mapped[str | None] = mapped_column(
        String(1000), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(1000))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    vote_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    favorevoli: Mapped[int | None] = mapped_column(Integer, nullable=True)
    contrari: Mapped[int | None] = mapped_column(Integer, nullable=True)
    astenuti: Mapped[int | None] = mapped_column(Integer, nullable=True)
    presenti: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    final_vote: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    official_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"), index=True
    )
    raw_document_id: Mapped[int] = mapped_column(
        ForeignKey("raw_documents.id", ondelete="RESTRICT"), index=True
    )
    source_url: Mapped[str] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    act: Mapped["ParliamentaryAct | None"] = relationship(back_populates="votes")
    source: Mapped["Source"] = relationship(back_populates="parliamentary_votes")
    raw_document: Mapped["RawDocument"] = relationship(
        back_populates="parliamentary_votes"
    )
