"""Bounded Camera/Senato parliamentary act (and optional Camera vote) import."""

from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy import select

from backend.app.core.config import get_settings
from backend.app.db.schema import prepare_runtime_schema
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.models import ParliamentaryChamber, Source
from backend.app.pipeline.collectors import (
    CameraProposalCollector,
    CameraVoteCollector,
    CollectorError,
    SenatoProposalCollector,
)
from backend.app.pipeline.mappers import (
    CameraProposalMapper,
    ProposalMappingError,
    SenatoProposalMapper,
)
from backend.app.pipeline.parsers import (
    CameraProposalParser,
    CameraVoteParser,
    ParserError,
    SenatoProposalParser,
)
from backend.app.pipeline.proposal_pipeline import ProposalIngestionPipeline
from backend.app.services import ProposalService, ProposalServiceError
from backend.app.services.parliamentary_act_service import ParliamentaryActService
from backend.app.services.parliamentary_vote_service import (
    ParliamentaryVoteService,
    ParliamentaryVoteServiceError,
)
from backend.app.storage import LocalRawStorage, StorageError


SOURCES = {
    "senato": (
        "senato-ddl",
        "Senato della Repubblica — Disegni di legge",
        "https://dati.senato.it",
    ),
    "camera": (
        "camera-ddl",
        "Camera dei Deputati — Atti",
        "https://dati.camera.it",
    ),
    "camera-votes": (
        "camera-voti",
        "Camera dei Deputati — Votazioni",
        "https://dati.camera.it",
    ),
}


def get_or_create_source(session_factory, key: str, name: str, base_url: str) -> Source:
    with session_factory() as session:
        source = session.scalar(select(Source).where(Source.key == key))
        if source is None:
            source = Source(key=key, name=name, base_url=base_url)
            session.add(source)
            session.commit()
            session.refresh(source)
        return source


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source",
        choices=sorted(SOURCES),
        help="Official source to import (bounded record_limit from settings)",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    prepare_runtime_schema(engine, settings)
    session_factory = create_session_factory(engine)
    key, name, base_url = SOURCES[args.source]
    source = get_or_create_source(session_factory, key, name, base_url)
    storage = LocalRawStorage(settings.raw_storage_path)

    try:
        if args.source == "camera-votes":
            result = ParliamentaryVoteService(
                session_factory=session_factory,
                storage=storage,
                collector=CameraVoteCollector(
                    endpoint=settings.camera_sparql_endpoint,
                    legislature=settings.camera_legislature,
                    record_limit=settings.camera_vote_record_limit,
                    timeout_seconds=settings.camera_request_timeout_seconds,
                ),
                parser=CameraVoteParser(),
                chamber=ParliamentaryChamber.CAMERA,
            ).run(source_id=source.id, source_key=source.key)
            payload = {
                "source": args.source,
                "source_key": source.key,
                "raw_document_id": result.raw_document_id,
                "process_status": result.process_status.value,
                "change_detected": result.change_detected,
                "votes_created": result.created,
                "votes_updated": result.updated,
                "votes_unchanged": result.unchanged,
                "unresolved_acts": result.unresolved_acts,
            }
        else:
            if args.source == "senato":
                collector = SenatoProposalCollector(
                    endpoint=settings.senato_sparql_endpoint,
                    legislature=settings.senato_legislature,
                    record_limit=settings.senato_proposal_record_limit,
                    timeout_seconds=settings.senato_request_timeout_seconds,
                )
                proposal_parser = SenatoProposalParser()
                mapper = SenatoProposalMapper()
            else:
                collector = CameraProposalCollector(
                    endpoint=settings.camera_sparql_endpoint,
                    legislature=settings.camera_legislature,
                    record_limit=settings.camera_proposal_record_limit,
                    timeout_seconds=settings.camera_request_timeout_seconds,
                )
                proposal_parser = CameraProposalParser()
                mapper = CameraProposalMapper()
            ingestion = ProposalIngestionPipeline(
                session_factory=session_factory,
                storage=storage,
                collector=collector,
                parser=proposal_parser,
                mapper=mapper,
            ).run(source_id=source.id, source_key=source.key)
            sync = ProposalService(session_factory).sync(ingestion.observations)
            acts = ParliamentaryActService(session_factory).sync_observations(
                ingestion.observations
            )
            payload = {
                "source": args.source,
                "source_key": source.key,
                "raw_document_id": ingestion.raw_document_id,
                "process_status": ingestion.process_status.value,
                "change_detected": ingestion.change_detected,
                "proposal_observation_count": len(ingestion.observations),
                "sync": sync.model_dump(mode="json"),
                "acts": {
                    "created": acts.created,
                    "updated": acts.updated,
                    "unchanged": acts.unchanged,
                },
            }
    except (
        CollectorError,
        ParserError,
        ProposalMappingError,
        ProposalServiceError,
        ParliamentaryVoteServiceError,
        StorageError,
    ) as exc:
        print(
            json.dumps(
                {
                    "source": args.source,
                    "ok": False,
                    "error": str(exc),
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1
    finally:
        engine.dispose()

    print(json.dumps({"ok": True, **payload}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
