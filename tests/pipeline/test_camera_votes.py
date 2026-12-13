import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from backend.app.models import (
    ParliamentaryAct,
    ParliamentaryChamber,
    ParliamentaryVote,
    Proposal,
    ProposalType,
    RawDocument,
    RawDocumentStatus,
    Source,
)
from backend.app.pipeline.collectors import CameraVoteCollector, CollectorError
from backend.app.pipeline.parsers import CameraVoteParser, ParserError
from backend.app.services.parliamentary_vote_service import ParliamentaryVoteService


FIXTURES = Path("data/fixtures/votes")
NOW = datetime(2026, 2, 20, 12, tzinfo=timezone.utc)


def test_camera_vote_collector_bounded_query_and_source_failures():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200, json=json.loads((FIXTURES / "camera_votes.json").read_text())
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        document = CameraVoteCollector(
            "https://dati.camera.it/sparql", 19, record_limit=10, client=client
        ).collect()
    assert "ocd:votazione" in requests[0].url.params["query"]
    assert "LIMIT 10" in requests[0].url.params["query"]
    assert document.collector_version == "camera_vote_collector_v1"

    def fail(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="<html>forbidden</html>")

    with httpx.Client(transport=httpx.MockTransport(fail)) as client:
        with pytest.raises(CollectorError):
            CameraVoteCollector(
                "https://dati.camera.it/sparql", 19, client=client
            ).collect()


def test_vote_parser_normalizes_and_dedupes():
    parsed = CameraVoteParser().parse((FIXTURES / "camera_votes.json").read_bytes())
    assert len(parsed.structured_records) == 2
    first = parsed.structured_records[0]
    assert first["vote_date"] == "2026-02-15"
    assert first["approved"] is True
    assert first["act_uri"].endswith("ac19_synthetic_100")


def test_vote_upsert_identity_resolution_and_updates(session_factory, raw_storage):
    with session_factory() as session:
        act_source = Source(
            key="camera-ddl",
            name="Camera atti",
            base_url="https://dati.camera.it",
        )
        vote_source = Source(
            key="camera-voti",
            name="Camera voti",
            base_url="https://dati.camera.it",
        )
        session.add_all((act_source, vote_source))
        session.flush()
        document = RawDocument(
            source_id=act_source.id,
            retrieved_at=NOW,
            source_url="https://dati.camera.it/sparql",
            content_type="application/json",
            storage_key="acts/fixture.json",
            raw_sha256="c" * 64,
            normalized_sha256="d" * 64,
            structured_records=[],
            process_status=RawDocumentStatus.PARSED,
            change_detected=True,
            collector_version="v1",
            parser_version="v1",
        )
        session.add(document)
        session.flush()
        proposal = Proposal(
            canonical_title="Synthetic Camera housing reform",
            proposal_type=ProposalType.LEGISLATIVE_PROPOSAL,
            published_at=NOW,
        )
        session.add(proposal)
        session.flush()
        session.add(
            ParliamentaryAct(
                proposal_id=proposal.id,
                chamber=ParliamentaryChamber.CAMERA,
                official_identifier=(
                    "http://dati.camera.it/ocd/attocamera.rdf/ac19_synthetic_100"
                ),
                display_identifier="C.100",
                title="Synthetic Camera housing reform",
                stage_label="assegnato",
                status=None,
                official_url=(
                    "http://dati.camera.it/ocd/attocamera.rdf/ac19_synthetic_100"
                ),
                source_id=act_source.id,
                raw_document_id=document.id,
                source_url="https://dati.camera.it/sparql",
                retrieved_at=NOW,
            )
        )
        session.commit()
        vote_source_id = vote_source.id

    contents = [
        (FIXTURES / "camera_votes.json").read_bytes(),
        (FIXTURES / "camera_votes.json").read_bytes(),
        (FIXTURES / "camera_votes_updated.json").read_bytes(),
    ]

    class Collector:
        version = "fixture_camera_vote_collector_v1"

        def collect(self):
            from backend.app.pipeline.collectors import CollectedDocument

            return CollectedDocument(
                content=contents.pop(0),
                source_url="https://dati.camera.it/sparql",
                content_type="application/json",
                retrieved_at=NOW,
                collector_version=self.version,
            )

    service = ParliamentaryVoteService(
        session_factory,
        raw_storage,
        Collector(),
        CameraVoteParser(),
        chamber=ParliamentaryChamber.CAMERA,
    )
    first = service.run(source_id=vote_source_id, source_key="camera-voti")
    replay = service.run(source_id=vote_source_id, source_key="camera-voti")
    updated = service.run(source_id=vote_source_id, source_key="camera-voti")

    assert first.change_detected is True
    assert first.created == 2
    assert first.unresolved_acts == 0  # second vote has no act_uri
    assert replay.change_detected is False
    assert updated.change_detected is True
    assert updated.updated == 1

    with session_factory() as session:
        linked = session.scalar(
            select(ParliamentaryVote).where(
                ParliamentaryVote.official_identifier.endswith("synthetic_1")
            )
        )
        assert linked is not None
        assert linked.act_id is not None
        assert linked.favorevoli == 201
        orphan = session.scalar(
            select(ParliamentaryVote).where(
                ParliamentaryVote.official_identifier.endswith("synthetic_2")
            )
        )
        assert orphan is not None
        assert orphan.act_id is None


def test_vote_parser_failure_marks_raw_document(session_factory, raw_storage):
    with session_factory() as session:
        source = Source(
            key="camera-voti",
            name="Camera voti",
            base_url="https://dati.camera.it",
        )
        session.add(source)
        session.commit()
        source_id = source.id

    class Collector:
        version = "fixture_fail_v1"

        def collect(self):
            from backend.app.pipeline.collectors import CollectedDocument

            return CollectedDocument(
                content=b"not-json",
                source_url="https://dati.camera.it/sparql",
                content_type="application/json",
                retrieved_at=NOW,
                collector_version=self.version,
            )

    with pytest.raises(ParserError):
        ParliamentaryVoteService(
            session_factory,
            raw_storage,
            Collector(),
            CameraVoteParser(),
            chamber=ParliamentaryChamber.CAMERA,
        ).run(source_id=source_id, source_key="camera-voti")

    with session_factory() as session:
        failed = session.scalar(
            select(RawDocument)
            .where(RawDocument.source_id == source_id)
            .order_by(RawDocument.id.desc())
        )
        assert failed.process_status is RawDocumentStatus.FAILED
