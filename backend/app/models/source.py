from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base

if TYPE_CHECKING:
    from backend.app.models.identity_resolution_case import IdentityResolutionCase
    from backend.app.models.politician_source_identifier import (
        PoliticianSourceIdentifier,
    )
    from backend.app.models.raw_document import RawDocument
    from backend.app.models.parliamentary_group_membership import (
        ParliamentaryGroupMembership,
    )
    from backend.app.models.parliamentary_group_source_identifier import (
        ParliamentaryGroupSourceIdentifier,
    )
    from backend.app.models.political_party_affiliation import (
        PoliticalPartyAffiliation,
    )
    from backend.app.models.political_party_source_identifier import (
        PoliticalPartySourceIdentifier,
    )
    from backend.app.models.parliamentary_act import ParliamentaryAct, ParliamentaryVote
    from backend.app.models.proposal import (
        ProposalEvidence,
        ProposalSourceIdentifier,
        ProposalStatusEvent,
    )
    from backend.app.models.territorial_office_mandate import TerritorialOfficeMandate
    from backend.app.models.territory import Municipality, Region
    from backend.app.models.civic import (
        GlossaryTerm,
        ReferendumEvidence,
        ReferendumSourceIdentifier,
        VotingGuide,
    )


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    base_url: Mapped[str] = mapped_column(String(500))
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    raw_documents: Mapped[list["RawDocument"]] = relationship(
        back_populates="source"
    )
    politician_identifiers: Mapped[list["PoliticianSourceIdentifier"]] = relationship(
        back_populates="source"
    )
    identity_resolution_cases: Mapped[list["IdentityResolutionCase"]] = relationship(
        back_populates="source"
    )
    group_identifiers: Mapped[list["ParliamentaryGroupSourceIdentifier"]] = (
        relationship(back_populates="source")
    )
    group_memberships: Mapped[list["ParliamentaryGroupMembership"]] = relationship(
        back_populates="source"
    )
    party_identifiers: Mapped[list["PoliticalPartySourceIdentifier"]] = relationship(
        back_populates="source"
    )
    party_affiliations: Mapped[list["PoliticalPartyAffiliation"]] = relationship(
        back_populates="source"
    )
    proposal_identifiers: Mapped[list["ProposalSourceIdentifier"]] = relationship(
        back_populates="source"
    )
    proposal_status_events: Mapped[list["ProposalStatusEvent"]] = relationship(
        back_populates="source"
    )
    proposal_evidence: Mapped[list["ProposalEvidence"]] = relationship(
        back_populates="source"
    )
    parliamentary_acts: Mapped[list["ParliamentaryAct"]] = relationship(
        back_populates="source"
    )
    parliamentary_votes: Mapped[list["ParliamentaryVote"]] = relationship(
        back_populates="source"
    )
    regions: Mapped[list["Region"]] = relationship(back_populates="source")
    municipalities: Mapped[list["Municipality"]] = relationship(back_populates="source")
    territorial_mandates: Mapped[list["TerritorialOfficeMandate"]] = relationship(
        back_populates="source"
    )
    referendum_identifiers: Mapped[list["ReferendumSourceIdentifier"]] = relationship(
        back_populates="source"
    )
    referendum_evidence: Mapped[list["ReferendumEvidence"]] = relationship(
        back_populates="source"
    )
    voting_guides: Mapped[list["VotingGuide"]] = relationship(back_populates="source")
    glossary_terms: Mapped[list["GlossaryTerm"]] = relationship(back_populates="source")
