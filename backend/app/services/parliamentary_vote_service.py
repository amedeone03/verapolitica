"""Idempotent parliamentary vote upserts from normalized Camera/Senato records."""

from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models import (
    ParliamentaryAct,
    ParliamentaryChamber,
    ParliamentaryVote,
    RawDocument,
    RawDocumentStatus,
)
from backend.app.pipeline.collectors.base import Collector
from backend.app.pipeline.parsers.base import Parser, ParserError
from backend.app.storage.base import RawStorage


@dataclass(frozen=True, slots=True)
class ParliamentaryVoteSyncResult:
    raw_document_id: int
    process_status: RawDocumentStatus
    change_detected: bool | None
    created: int
    updated: int
    unchanged: int
    unresolved_acts: int


class ParliamentaryVoteServiceError(RuntimeError):
    pass


class ParliamentaryVoteService:
    """Persist one isolated vote feed and upsert vote rows by official identity."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        storage: RawStorage,
        collector: Collector,
        parser: Parser,
        *,
        chamber: ParliamentaryChamber,
    ) -> None:
        self.session_factory = session_factory
        self.storage = storage
        self.collector = collector
        self.parser = parser
        self.chamber = chamber

    def run(self, *, source_id: int, source_key: str) -> ParliamentaryVoteSyncResult:
        del source_key
        collected = self.collector.collect()
        raw_digest = sha256(collected.content).hexdigest()
        storage_key = self.storage.put(
            f"{self.chamber.value}-voti", raw_digest, collected.content
        )

        with self.session_factory() as session:
            document = RawDocument(
                source_id=source_id,
                retrieved_at=collected.retrieved_at,
                source_url=collected.source_url,
                content_type=collected.content_type,
                storage_key=storage_key,
                raw_sha256=raw_digest,
                process_status=RawDocumentStatus.COLLECTED,
                collector_version=collected.collector_version,
                parser_version=self.parser.version,
            )
            session.add(document)
            session.commit()
            raw_document_id = document.id

        try:
            parsed = self.parser.parse(collected.content)
        except ParserError as exc:
            with self.session_factory() as session:
                document = session.get(RawDocument, raw_document_id)
                if document is None:
                    raise ParliamentaryVoteServiceError(
                        "RawDocument disappeared during vote parsing"
                    ) from exc
                document.process_status = RawDocumentStatus.FAILED
                document.error_message = str(exc)
                session.commit()
            raise

        normalized_digest = sha256(parsed.canonical_json.encode("utf-8")).hexdigest()
        with self.session_factory() as session:
            previous_digest = session.scalar(
                select(RawDocument.normalized_sha256)
                .where(
                    RawDocument.source_id == source_id,
                    RawDocument.id != raw_document_id,
                    RawDocument.process_status == RawDocumentStatus.PARSED,
                )
                .order_by(RawDocument.retrieved_at.desc(), RawDocument.id.desc())
                .limit(1)
            )
            changed = previous_digest is None or previous_digest != normalized_digest
            document = session.get(RawDocument, raw_document_id)
            if document is None:
                raise ParliamentaryVoteServiceError(
                    "RawDocument disappeared before vote persistence"
                )
            document.structured_records = parsed.structured_records
            document.normalized_text = parsed.normalized_text
            document.normalized_sha256 = normalized_digest
            document.process_status = RawDocumentStatus.PARSED
            document.change_detected = changed
            document.parser_version = parsed.parser_version
            document.error_message = None
            session.commit()

        created = updated = unchanged = unresolved = 0
        if changed:
            created, updated, unchanged, unresolved = self._upsert_records(
                source_id=source_id,
                raw_document_id=raw_document_id,
                source_url=collected.source_url,
                retrieved_at=collected.retrieved_at,
                records=parsed.structured_records,
            )
        return ParliamentaryVoteSyncResult(
            raw_document_id=raw_document_id,
            process_status=RawDocumentStatus.PARSED,
            change_detected=changed,
            created=created,
            updated=updated,
            unchanged=unchanged,
            unresolved_acts=unresolved,
        )

    def _upsert_records(
        self,
        *,
        source_id: int,
        raw_document_id: int,
        source_url: str,
        retrieved_at: datetime,
        records: list[dict[str, Any]],
    ) -> tuple[int, int, int, int]:
        created = updated = unchanged = unresolved = 0
        with self.session_factory() as session:
            with session.begin():
                for record in records:
                    vote_uri = str(record["vote_uri"])
                    act_uri = record.get("act_uri")
                    act_id = None
                    if isinstance(act_uri, str) and act_uri:
                        act = session.scalar(
                            select(ParliamentaryAct).where(
                                ParliamentaryAct.source_id == source_id,
                                ParliamentaryAct.official_identifier == act_uri,
                            )
                        )
                        if act is None:
                            # Camera atti may live under camera-ddl while votes use
                            # camera-voti; resolve by official identifier alone.
                            act = session.scalar(
                                select(ParliamentaryAct).where(
                                    ParliamentaryAct.official_identifier == act_uri
                                )
                            )
                        if act is None:
                            unresolved += 1
                        else:
                            act_id = act.id
                    existing = session.scalar(
                        select(ParliamentaryVote).where(
                            ParliamentaryVote.source_id == source_id,
                            ParliamentaryVote.official_identifier == vote_uri,
                        )
                    )
                    fields = {
                        "act_id": act_id,
                        "chamber": self.chamber,
                        "act_official_identifier": act_uri if isinstance(act_uri, str) else None,
                        "title": str(record["title"])[:1000],
                        "description": record.get("description"),
                        "vote_date": date.fromisoformat(str(record["vote_date"])),
                        "favorevoli": record.get("favorevoli"),
                        "contrari": record.get("contrari"),
                        "astenuti": record.get("astenuti"),
                        "presenti": record.get("presenti"),
                        "approved": record.get("approved"),
                        "final_vote": record.get("final_vote"),
                        "official_url": record.get("official_url"),
                        "raw_document_id": raw_document_id,
                        "source_url": source_url,
                        "retrieved_at": retrieved_at,
                    }
                    if existing is None:
                        session.add(
                            ParliamentaryVote(
                                source_id=source_id,
                                official_identifier=vote_uri,
                                **fields,
                            )
                        )
                        created += 1
                        continue
                    changed = False
                    for key, value in fields.items():
                        if getattr(existing, key) != value:
                            setattr(existing, key, value)
                            changed = True
                    if changed:
                        updated += 1
                    else:
                        unchanged += 1
                session.flush()
        return created, updated, unchanged, unresolved
