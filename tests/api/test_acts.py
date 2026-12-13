"""Milestone 2: public parliamentary acts API."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.db.base import Base
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.main import create_app
from backend.app.models import (
    EditorialPost,
    EditorialPostStatus,
    FeedScope,
    ParliamentaryAct,
    ParliamentaryChamber,
    Proposal,
    ProposalSourceIdentifier,
    ProposalStatus,
    ProposalStatusEvent,
    ProposalType,
    RawDocument,
    RawDocumentStatus,
    Source,
    Topic,
    TopicEditorialPostLink,
    TopicProposalLink,
)
from backend.app.schemas.api_contracts import ParliamentaryActDetail, ParliamentaryActList

NOW = datetime(2026, 12, 12, 10, tzinfo=timezone.utc)


@pytest.fixture
def acts_world(tmp_path):
    url = f"sqlite:///{tmp_path / 'acts.db'}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)

    with factory.begin() as session:
        source = Source(
            key="camera-ddl",
            name="Camera dei Deputati — Atti",
            base_url="https://dati.camera.it",
        )
        senato = Source(
            key="senato-ddl",
            name="Senato DDL",
            base_url="https://dati.senato.it",
        )
        session.add_all((source, senato))
        session.flush()
        raw = RawDocument(
            source_id=source.id,
            retrieved_at=NOW,
            source_url="https://dati.camera.it/sparql",
            content_type="application/sparql-results+json",
            storage_key="raw/acts-fixture.json",
            raw_sha256="a" * 64,
            normalized_sha256="b" * 64,
            structured_records=[],
            normalized_text="fixture",
            process_status=RawDocumentStatus.PARSED,
            change_detected=True,
            collector_version="v1",
            parser_version="v1",
        )
        session.add(raw)
        session.flush()

        published = Proposal(
            canonical_title="Disposizioni fiscalità auto",
            summary="Atto pubblicato di prova.",
            proposal_type=ProposalType.LEGISLATIVE_PROPOSAL,
            introduced_at=date(2026, 12, 1),
            current_status=ProposalStatus.UNDER_REVIEW,
            published_at=NOW,
        )
        draft = Proposal(
            canonical_title="Bozza non pubblicata",
            summary="INTERNAL draft act",
            proposal_type=ProposalType.LEGISLATIVE_PROPOSAL,
            introduced_at=date(2026, 12, 2),
            current_status=ProposalStatus.INTRODUCED,
            published_at=None,
        )
        promise = Proposal(
            canonical_title="Promessa elettorale",
            exact_statement="Prometto case",
            proposal_type=ProposalType.EXPLICIT_PROMISE,
            introduced_at=date(2026, 11, 1),
            current_status=ProposalStatus.ANNOUNCED,
            published_at=NOW,
        )
        senato_act = Proposal(
            canonical_title="Misure cybersecurity",
            summary="Senato published act",
            proposal_type=ProposalType.GOVERNMENT_INITIATIVE,
            introduced_at=date(2026, 12, 9),
            current_status=ProposalStatus.ASSIGNED,
            published_at=NOW,
        )
        session.add_all((published, draft, promise, senato_act))
        session.flush()

        session.add_all(
            [
                ProposalSourceIdentifier(
                    proposal_id=published.id,
                    source_id=source.id,
                    official_identifier=(
                        "http://dati.camera.it/ocd/attocamera.rdf/ac19_101"
                    ),
                    source_url="https://dati.camera.it/ocd/attocamera.rdf/ac19_101",
                ),
                ProposalSourceIdentifier(
                    proposal_id=draft.id,
                    source_id=source.id,
                    official_identifier=(
                        "http://dati.camera.it/ocd/attocamera.rdf/ac19_draft"
                    ),
                    source_url="https://dati.camera.it/ocd/attocamera.rdf/ac19_draft",
                ),
                ProposalSourceIdentifier(
                    proposal_id=promise.id,
                    source_id=senato.id,
                    official_identifier="promise-1",
                    source_url="https://example.org/promise",
                ),
                ProposalSourceIdentifier(
                    proposal_id=senato_act.id,
                    source_id=senato.id,
                    official_identifier="https://dati.senato.it/ddl/102",
                    source_url="https://dati.senato.it/ddl/102",
                ),
            ]
        )
        session.add(
            ProposalStatusEvent(
                proposal_id=published.id,
                normalized_status=ProposalStatus.UNDER_REVIEW,
                source_status_label="in Commissione Bilancio",
                effective_at=date(2026, 12, 11),
                observed_at=NOW,
                source_id=source.id,
                raw_document_id=raw.id,
                source_url="https://dati.camera.it/ocd/attocamera.rdf/ac19_101",
                source_field="ocd:rif_statoIter",
                identity_key="status-published",
            )
        )
        session.add(
            ParliamentaryAct(
                proposal_id=published.id,
                chamber=ParliamentaryChamber.CAMERA,
                official_identifier=(
                    "http://dati.camera.it/ocd/attocamera.rdf/ac19_101"
                ),
                display_identifier="C.101",
                title="Disposizioni fiscalità auto",
                summary="Atto pubblicato di prova.",
                stage_label="in Commissione Bilancio",
                status=ProposalStatus.UNDER_REVIEW,
                official_url="https://dati.camera.it/ocd/attocamera.rdf/ac19_101",
                source_id=source.id,
                raw_document_id=raw.id,
                source_url="https://dati.camera.it/sparql",
                retrieved_at=NOW,
                updated_on=date(2026, 12, 11),
            )
        )
        session.add(
            ParliamentaryAct(
                proposal_id=draft.id,
                chamber=ParliamentaryChamber.CAMERA,
                official_identifier=(
                    "http://dati.camera.it/ocd/attocamera.rdf/ac19_draft"
                ),
                display_identifier="C.draft",
                title="Bozza non pubblicata",
                summary="INTERNAL draft act",
                stage_label="da assegnare",
                status=ProposalStatus.INTRODUCED,
                official_url="https://dati.camera.it/ocd/attocamera.rdf/ac19_draft",
                source_id=source.id,
                raw_document_id=raw.id,
                source_url="https://dati.camera.it/sparql",
                retrieved_at=NOW,
                updated_on=date(2026, 12, 2),
            )
        )

        topic = Topic(
            slug="superbollo",
            title="Superbollo",
            summary=None,
            description=None,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(topic)
        session.flush()
        session.add(TopicProposalLink(topic_id=topic.id, proposal_id=published.id))
        news = EditorialPost(
            title="Notizia collegata",
            body="Pubblicata.",
            scope=FeedScope.NATIONAL,
            citations=[{"title": "Camera", "url": "https://dati.camera.it/"}],
            status=EditorialPostStatus.PUBLISHED,
            created_by="Redattore",
            reviewed_by="Verificatore",
            published_at=NOW,
            created_at=NOW,
            updated_at=NOW,
        )
        pending = EditorialPost(
            title="Bozza notizia INTERNAL",
            body="review_note secret",
            scope=FeedScope.NATIONAL,
            citations=[],
            status=EditorialPostStatus.PENDING,
            created_by="Redattore",
            reviewed_by=None,
            published_at=None,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add_all((news, pending))
        session.flush()
        session.add(
            TopicEditorialPostLink(topic_id=topic.id, editorial_post_id=news.id)
        )
        session.add(
            TopicEditorialPostLink(topic_id=topic.id, editorial_post_id=pending.id)
        )
        ids = {
            "published_id": published.id,
            "draft_id": draft.id,
            "promise_id": promise.id,
            "senato_id": senato_act.id,
            "news_id": news.id,
        }

    settings = Settings(
        database_url=url,
        raw_storage_path=tmp_path / "raw",
        admin_api_key="acts-admin-key-not-secret",
    )
    with TestClient(create_app(settings)) as client:
        yield client, ids
    engine.dispose()


def test_list_acts_published_only_excludes_promises_and_drafts(acts_world):
    client, ids = acts_world
    payload = client.get("/acts", params={"limit": 20}).json()
    ParliamentaryActList.model_validate(payload)
    returned = {item["id"] for item in payload["items"]}
    assert ids["published_id"] in returned
    assert ids["senato_id"] in returned
    assert ids["draft_id"] not in returned
    assert ids["promise_id"] not in returned
    leaked = str(payload)
    assert "INTERNAL" not in leaked
    assert "Bozza non pubblicata" not in leaked
    assert "review_note" not in leaked


def test_act_detail_and_404_and_pagination(acts_world):
    client, ids = acts_world
    detail = client.get(f"/acts/{ids['published_id']}").json()
    ParliamentaryActDetail.model_validate(detail)
    assert detail["chamber"] == "camera"
    assert detail["official_identifier"] == "C.101"
    assert detail["stage_label"] == "in Commissione Bilancio"
    assert "superbollo" in detail["related_topic_slugs"]
    assert ids["news_id"] in detail["related_news_ids"]
    assert "INTERNAL" not in str(detail)

    missing = client.get(f"/acts/{ids['draft_id']}")
    assert missing.status_code == 404
    assert missing.json()["error"]["message"] == "act not found"

    promise = client.get(f"/acts/{ids['promise_id']}")
    assert promise.status_code == 404

    page = client.get("/acts", params={"offset": 0, "limit": 1}).json()
    assert len(page["items"]) == 1
    assert page["has_more"] is True
    second = client.get("/acts", params={"offset": 1, "limit": 1}).json()
    assert len(second["items"]) == 1
    assert page["items"][0]["id"] != second["items"][0]["id"]


def test_senato_act_without_spine_row_still_lists(acts_world):
    client, ids = acts_world
    detail = client.get(f"/acts/{ids['senato_id']}").json()
    ParliamentaryActDetail.model_validate(detail)
    assert detail["chamber"] == "senato"
    assert detail["title"] == "Misure cybersecurity"
