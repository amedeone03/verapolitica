from datetime import date, datetime
from hashlib import sha256
from typing import Any

from backend.app.models import ProposalActorRole, ProposalStatus, ProposalType
from backend.app.pipeline.mappers.senato_proposals import ProposalMappingError
from backend.app.schemas import (
    ObservedActorType,
    ProposalActorObservation,
    ProposalEvidenceObservation,
    ProposalObservation,
)


class CameraProposalMapper:
    """Map Camera atto rows to generic proposal observations."""

    status_map = {
        "assegnato": ProposalStatus.ASSIGNED,
        "assegnato (no esame)": ProposalStatus.ASSIGNED,
        "da assegnare": ProposalStatus.INTRODUCED,
        "in commissione": ProposalStatus.UNDER_REVIEW,
        "esame in commissione": ProposalStatus.UNDER_REVIEW,
        "all'esame dell'assemblea": ProposalStatus.UNDER_REVIEW,
        "all'esame assemblea": ProposalStatus.UNDER_REVIEW,
        "approvato": ProposalStatus.APPROVED,
        "approvato definitivamente": ProposalStatus.ENACTED,
        "divenuto legge": ProposalStatus.ENACTED,
        "respinto": ProposalStatus.REJECTED,
        "ritirato": ProposalStatus.WITHDRAWN,
        "decaduto": ProposalStatus.LAPSED,
        "stralciato": ProposalStatus.WITHDRAWN,
        "assorbito": ProposalStatus.SUPERSEDED,
    }

    def map_records(
        self,
        records: list[dict[str, Any]],
        *,
        source_key: str,
        raw_document_id: int,
        observed_at: datetime,
    ) -> tuple[ProposalObservation, ...]:
        observations = []
        for index, record in enumerate(records):
            try:
                source_label = self._required(record, "source_status_label")
                normalized_status = self._status(source_label)
                proposal_uri = self._required(record, "proposal_uri")
                title = self._required(record, "title")
                introduced_at = date.fromisoformat(
                    self._required(record, "introduced_at")
                )
                status_at = date.fromisoformat(self._required(record, "status_at"))
                actors = self._actors(record.get("actors", []))
                proposal_type = (
                    ProposalType.GOVERNMENT_INITIATIVE
                    if any(
                        actor.role is ProposalActorRole.GOVERNMENT for actor in actors
                    )
                    else ProposalType.LEGISLATIVE_PROPOSAL
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise ProposalMappingError(
                    f"Camera proposal record {index} "
                    f"({record.get('proposal_uri', 'unknown')}) cannot be mapped: {exc}"
                ) from exc

            evidence = [
                ProposalEvidenceObservation(
                    field_path="title",
                    source_url=proposal_uri,
                    source_field="dc:title",
                    source_value=title,
                ),
                ProposalEvidenceObservation(
                    field_path="introduced_at",
                    source_url=proposal_uri,
                    source_field="dc:date",
                    source_value=introduced_at.isoformat(),
                ),
                ProposalEvidenceObservation(
                    field_path="proposal_type",
                    source_url=proposal_uri,
                    source_field="rdf:type",
                    source_value="ocd:atto",
                ),
                ProposalEvidenceObservation(
                    field_path="current_status",
                    source_url=proposal_uri,
                    source_field="ocd:rif_statoIter",
                    source_value=source_label,
                ),
            ]
            evidence.extend(
                ProposalEvidenceObservation(
                    field_path=f"actors[{actor_index}]",
                    source_url=proposal_uri,
                    source_field=actor.source_field,
                    source_value=actor.source_identifier or actor.display_name,
                )
                for actor_index, actor in enumerate(actors)
            )
            status_token = sha256(
                f"{source_label}\0{status_at.isoformat()}".encode("utf-8")
            ).hexdigest()[:16]
            observations.append(
                ProposalObservation(
                    source_key=source_key,
                    raw_document_id=raw_document_id,
                    proposal_identifier=proposal_uri,
                    title=title,
                    proposal_type=proposal_type,
                    introduced_at=introduced_at,
                    source_status_label=source_label,
                    normalized_status=normalized_status,
                    status_effective_at=status_at,
                    status_source_identifier=f"{proposal_uri}#status-{status_token}",
                    official_url=proposal_uri,
                    source_field="ocd:rif_statoIter",
                    observed_at=observed_at,
                    actors=actors,
                    evidence=tuple(evidence),
                    metadata={
                        "official_id": record.get("official_id"),
                        "chamber": "camera",
                        "initiative": record.get("initiative"),
                    },
                )
            )
        return tuple(observations)

    def _status(self, source_label: str) -> ProposalStatus:
        key = source_label.casefold().strip()
        if key in self.status_map:
            return self.status_map[key]
        for needle, status in self.status_map.items():
            if needle in key:
                return status
        raise ProposalMappingError(f"unknown new label: {source_label}")

    @staticmethod
    def _actors(records: Any) -> tuple[ProposalActorObservation, ...]:
        if not isinstance(records, list):
            raise ValueError("actors must be a list")
        mapped: list[ProposalActorObservation] = []
        for record in records:
            if not isinstance(record, dict):
                raise ValueError("actor record must be an object")
            initiative_type = str(record.get("initiative_type") or "").casefold()
            if initiative_type == "governativa":
                mapped.append(
                    ProposalActorObservation(
                        actor_type=ObservedActorType.INSTITUTION,
                        role=ProposalActorRole.GOVERNMENT,
                        display_name="Governo Italiano",
                        institution_name="Governo Italiano",
                        source_field="ocd:iniziativa",
                        source_identifier="governo-italiano",
                        authority_key="camera-ddl",
                    )
                )
        return tuple(mapped)

    @staticmethod
    def _required(record: dict[str, Any], field: str) -> str:
        value = record.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"missing {field}")
        return value.strip()
