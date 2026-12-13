"""Idempotent parliamentary act spine upserts from proposal observations."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models import (
    ParliamentaryAct,
    ParliamentaryChamber,
    Proposal,
    ProposalType,
    RawDocument,
    Source,
)
from backend.app.schemas import ProposalObservation


ACT_PROPOSAL_TYPES = frozenset(
    {
        ProposalType.LEGISLATIVE_PROPOSAL,
        ProposalType.GOVERNMENT_INITIATIVE,
    }
)

SOURCE_CHAMBER = {
    "camera-ddl": ParliamentaryChamber.CAMERA,
    "senato-ddl": ParliamentaryChamber.SENATO,
}


@dataclass(frozen=True, slots=True)
class ParliamentaryActSyncResult:
    created: int
    updated: int
    unchanged: int


class ParliamentaryActServiceError(RuntimeError):
    pass


class ParliamentaryActService:
    """Upsert dedicated act rows for legislative/government proposals."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.session_factory = session_factory

    def sync_observations(
        self, observations: tuple[ProposalObservation, ...]
    ) -> ParliamentaryActSyncResult:
        created = updated = unchanged = 0
        with self.session_factory() as session:
            with session.begin():
                for observation in observations:
                    if observation.proposal_type not in ACT_PROPOSAL_TYPES:
                        continue
                    disposition = self._upsert(session, observation)
                    if disposition == "created":
                        created += 1
                    elif disposition == "updated":
                        updated += 1
                    else:
                        unchanged += 1
        return ParliamentaryActSyncResult(
            created=created, updated=updated, unchanged=unchanged
        )

    def _upsert(self, session: Session, observation: ProposalObservation) -> str:
        source = session.scalar(select(Source).where(Source.key == observation.source_key))
        if source is None:
            raise ParliamentaryActServiceError(
                f"unknown act source {observation.source_key!r}"
            )
        document = session.get(RawDocument, observation.raw_document_id)
        if document is None:
            raise ParliamentaryActServiceError(
                f"RawDocument {observation.raw_document_id} missing for act upsert"
            )
        identifier = session.scalar(
            select(ParliamentaryAct).where(
                ParliamentaryAct.source_id == source.id,
                ParliamentaryAct.official_identifier == observation.proposal_identifier,
            )
        )
        chamber = self._chamber(observation)
        display = self._display_identifier(observation, chamber)
        updated_on = observation.status_effective_at or observation.introduced_at
        semantic = {
            "chamber": chamber,
            "display_identifier": display,
            "title": observation.title,
            "summary": observation.summary,
            "stage_label": observation.source_status_label[:300],
            "status": observation.normalized_status,
            "official_url": str(observation.official_url),
            "legislature": self._legislature(observation),
            "updated_on": updated_on,
        }
        provenance = {
            "raw_document_id": document.id,
            "source_url": document.source_url,
            "retrieved_at": observation.observed_at,
        }
        if identifier is None:
            proposal = self._proposal_for(session, source, observation)
            session.add(
                ParliamentaryAct(
                    proposal_id=proposal.id,
                    official_identifier=observation.proposal_identifier,
                    source_id=source.id,
                    **semantic,
                    **provenance,
                )
            )
            session.flush()
            return "created"

        changed = False
        for key, value in semantic.items():
            if getattr(identifier, key) != value:
                setattr(identifier, key, value)
                changed = True
        for key, value in provenance.items():
            setattr(identifier, key, value)
        session.flush()
        return "updated" if changed else "unchanged"

    @staticmethod
    def _proposal_for(
        session: Session, source: Source, observation: ProposalObservation
    ) -> Proposal:
        from backend.app.models import ProposalSourceIdentifier

        row = session.scalar(
            select(ProposalSourceIdentifier).where(
                ProposalSourceIdentifier.source_id == source.id,
                ProposalSourceIdentifier.official_identifier
                == observation.proposal_identifier,
            )
        )
        if row is None:
            raise ParliamentaryActServiceError(
                "proposal identity must exist before parliamentary act upsert"
            )
        return row.proposal

    @staticmethod
    def _chamber(observation: ProposalObservation) -> ParliamentaryChamber:
        meta = observation.metadata or {}
        raw = str(meta.get("chamber") or "").casefold()
        if raw in {item.value for item in ParliamentaryChamber}:
            return ParliamentaryChamber(raw)
        if observation.source_key in SOURCE_CHAMBER:
            return SOURCE_CHAMBER[observation.source_key]
        url = str(observation.official_url).casefold()
        if "camera.it" in url:
            return ParliamentaryChamber.CAMERA
        if "senato.it" in url:
            return ParliamentaryChamber.SENATO
        return ParliamentaryChamber.BICAMERAL

    @staticmethod
    def _display_identifier(
        observation: ProposalObservation, chamber: ParliamentaryChamber
    ) -> str:
        meta = observation.metadata or {}
        official_id = str(meta.get("official_id") or "").strip()
        if official_id:
            if chamber is ParliamentaryChamber.CAMERA and not official_id.upper().startswith(
                ("C.", "AC")
            ):
                return f"C.{official_id}"[:200]
            if chamber is ParliamentaryChamber.SENATO and not official_id.upper().startswith(
                ("S.", "DDL")
            ):
                return f"S.{official_id}"[:200]
            return official_id[:200]
        return observation.proposal_identifier[-200:]

    @staticmethod
    def _legislature(observation: ProposalObservation) -> int | None:
        meta: dict[str, Any] = observation.metadata or {}
        value = meta.get("legislature")
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
        return None
