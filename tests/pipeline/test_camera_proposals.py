import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from backend.app.models import (
    ParliamentaryAct,
    Proposal,
    ProposalDraft,
    ProposalReviewDecision,
    ProposalType,
    RawDocument,
    RawDocumentStatus,
    Source,
)
from backend.app.pipeline.collectors import CameraProposalCollector, CollectorError
from backend.app.pipeline.mappers import CameraProposalMapper, ProposalMappingError
from backend.app.pipeline.parsers import CameraProposalParser, ParserError
from backend.app.pipeline.proposal_pipeline import ProposalIngestionPipeline
from backend.app.services import ProposalReviewService, ProposalService
from backend.app.services.parliamentary_act_service import ParliamentaryActService


FIXTURES = Path("data/fixtures/proposals")


def test_camera_proposal_collector_uses_bounded_official_query():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200, json=json.loads((FIXTURES / "camera_proposals.json").read_text())
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        document = CameraProposalCollector(
            "https://dati.camera.it/sparql",
            19,
            record_limit=25,
            client=client,
        ).collect()

    query = requests[0].url.params["query"]
    assert "ocd:atto" in query
    assert "LIMIT 25" in query
    assert document.collector_version == "camera_proposal_collector_v1"


def test_camera_collector_rejects_html_and_http_failures():
    def html_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>blocked</html>", headers={"content-type": "text/html"})

    with httpx.Client(transport=httpx.MockTransport(html_handler)) as client:
        with pytest.raises(CollectorError, match="non-SPARQL"):
            CameraProposalCollector(
                "https://dati.camera.it/sparql", 19, client=client
            ).collect()

    def fail_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="maintenance")

    with httpx.Client(transport=httpx.MockTransport(fail_handler)) as client:
        with pytest.raises(CollectorError, match="Camera proposal collection failed"):
            CameraProposalCollector(
                "https://dati.camera.it/sparql", 19, client=client
            ).collect()


def test_parser_dedupes_iter_rows_and_mapper_maps_status():
    parsed = CameraProposalParser().parse(
        (FIXTURES / "camera_proposals.json").read_bytes()
    )
    assert len(parsed.structured_records) == 1
    record = parsed.structured_records[0]
    assert record["official_id"] == "100"
    assert record["source_status_label"] == "assegnato"
    assert record["status_at"] == "2026-01-12"

    observation = CameraProposalMapper().map_records(
        parsed.structured_records,
        source_key="camera-ddl",
        raw_document_id=1,
        observed_at=datetime(2026, 2, 4, tzinfo=timezone.utc),
    )[0]
    assert observation.proposal_type is ProposalType.LEGISLATIVE_PROPOSAL
    assert observation.normalized_status.value == "assigned"
    assert observation.metadata["chamber"] == "camera"


def test_unknown_camera_status_is_rejected():
    parsed = CameraProposalParser().parse(
        (FIXTURES / "camera_proposals.json").read_bytes()
    )
    parsed.structured_records[0]["source_status_label"] = "fase inventata"
    with pytest.raises(ProposalMappingError, match="unknown new label"):
        CameraProposalMapper().map_records(
            parsed.structured_records,
            source_key="camera-ddl",
            raw_document_id=1,
            observed_at=datetime.now(timezone.utc),
        )


def test_camera_pipeline_idempotent_update_and_act_upsert(
    session_factory, raw_storage
):
    with session_factory() as session:
        source = Source(
            key="camera-ddl",
            name="Camera atti",
            base_url="https://dati.camera.it",
        )
        session.add(source)
        session.commit()
        source_id = source.id

    contents = [
        (FIXTURES / "camera_proposals.json").read_bytes(),
        (FIXTURES / "camera_proposals.json").read_bytes(),
        (FIXTURES / "camera_proposals_updated.json").read_bytes(),
    ]

    class Collector:
        version = "fixture_camera_proposal_collector_v1"

        def collect(self):
            from backend.app.pipeline.collectors import CollectedDocument

            return CollectedDocument(
                content=contents.pop(0),
                source_url="https://dati.camera.it/sparql",
                content_type="application/json",
                retrieved_at=datetime.now(timezone.utc),
                collector_version=self.version,
            )

    pipeline = ProposalIngestionPipeline(
        session_factory,
        raw_storage,
        Collector(),
        CameraProposalParser(),
        CameraProposalMapper(),
    )
    first = pipeline.run(source_id=source_id, source_key="camera-ddl")
    replay = pipeline.run(source_id=source_id, source_key="camera-ddl")
    updated = pipeline.run(source_id=source_id, source_key="camera-ddl")

    assert first.change_detected is True and len(first.observations) == 1
    assert replay.change_detected is False and replay.observations == ()
    assert updated.change_detected is True
    assert updated.observations[0].normalized_status.value == "under_review"

    sync = ProposalService(session_factory).sync(first.observations)
    acts = ParliamentaryActService(session_factory).sync_observations(first.observations)
    assert sync.proposals_created == 1
    assert acts.created == 1
    acts_again = ParliamentaryActService(session_factory).sync_observations(
        first.observations
    )
    assert acts_again.unchanged == 1

    with session_factory() as session:
        act = session.scalar(select(ParliamentaryAct))
        assert act is not None
        assert act.display_identifier == "C.100"
        assert act.chamber.value == "camera"
        draft = session.scalar(select(ProposalDraft))
        assert draft is not None
        draft_id = draft.id

    ProposalReviewService(session_factory).start_review(draft_id)
    approved = ProposalReviewService(session_factory).approve(
        draft_id, reviewer="editor-demo", note="ok"
    )
    assert approved.decision is ProposalReviewDecision.APPROVED

    sync_update = ProposalService(session_factory).sync(updated.observations)
    assert sync_update.drafts_created == 1
    acts_update = ParliamentaryActService(session_factory).sync_observations(
        updated.observations
    )
    assert acts_update.updated == 1

    with session_factory() as session:
        act = session.scalar(select(ParliamentaryAct))
        assert act.stage_label == "in commissione"
        assert act.status.value == "under_review"
        proposal = session.get(Proposal, act.proposal_id)
        assert proposal.published_at is not None


def test_empty_camera_bindings_are_valid():
    empty = {
        "head": {"vars": ["atto"]},
        "results": {"bindings": []},
    }
    parsed = CameraProposalParser().parse(json.dumps(empty).encode("utf-8"))
    assert parsed.structured_records == []
