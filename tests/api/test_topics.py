"""Milestone 1: public topics and keyword-thread timelines."""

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
    PledgeAssessment,
    PledgeAssessmentDraft,
    PledgeAssessmentDraftStatus,
    PledgeAssessmentOrigin,
    Proposal,
    ProposalStatus,
    ProposalStatusEvent,
    ProposalType,
    RawDocument,
    RawDocumentStatus,
    Source,
    Topic,
    TopicAlias,
    TopicEditorialPostLink,
    TopicProposalLink,
)
from backend.app.scoring.types import EvidenceLabel, FulfillmentVerdict
from backend.app.schemas.api_contracts import TopicDetail, TopicList, TopicTimelinePage

NOW = datetime(2026, 12, 12, 10, tzinfo=timezone.utc)


@pytest.fixture
def topics_world(tmp_path):
    url = f"sqlite:///{tmp_path / 'topics.db'}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)

    with factory.begin() as session:
        source = Source(
            key="senato-repubblica",
            name="Senato della Repubblica",
            base_url="https://dati.senato.it",
        )
        session.add(source)
        session.flush()
        raw = RawDocument(
            source_id=source.id,
            retrieved_at=NOW,
            source_url="https://dati.senato.it/sparql",
            content_type="application/sparql-results+json",
            storage_key="raw/topics-fixture.json",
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

        topic = Topic(
            slug="superbollo",
            title="Superbollo e manovra auto",
            summary="Novità fiscali auto.",
            description="Thread di prova Milestone 1.",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(topic)
        session.flush()
        session.add_all(
            [
                TopicAlias(topic_id=topic.id, alias="super bollo"),
                TopicAlias(topic_id=topic.id, alias="bollo auto"),
            ]
        )

        orphan = Topic(
            slug="liste-attesa",
            title="Liste d'attesa sanitarie",
            summary=None,
            description=None,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(orphan)
        session.flush()

        published = EditorialPost(
            title="Manovra: ipotesi di stop al superbollo",
            body="Testo pubblico della notizia pubblicata sul superbollo.",
            scope=FeedScope.NATIONAL,
            citations=[{"title": "Camera", "url": "https://dati.camera.it/"}],
            status=EditorialPostStatus.PUBLISHED,
            created_by="Redattore demo",
            reviewed_by="Verificatore demo",
            review_note="INTERNAL — must never leak",
            published_at=NOW,
            created_at=NOW,
            updated_at=NOW,
        )
        pending = EditorialPost(
            title="Bozza non pubblicata sul superbollo",
            body="Questa bozza non deve comparire nel timeline pubblico.",
            scope=FeedScope.NATIONAL,
            citations=[{"title": "Camera", "url": "https://dati.camera.it/"}],
            status=EditorialPostStatus.PENDING,
            created_by="Redattore demo",
            reviewed_by=None,
            review_note="pending note",
            published_at=None,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add_all([published, pending])
        session.flush()
        session.add_all(
            [
                TopicEditorialPostLink(topic_id=topic.id, editorial_post_id=published.id),
                TopicEditorialPostLink(topic_id=topic.id, editorial_post_id=pending.id),
            ]
        )

        bill = Proposal(
            canonical_title="Disposizioni fiscalità automobilistica",
            proposal_type=ProposalType.LEGISLATIVE_PROPOSAL,
            current_status=ProposalStatus.UNDER_REVIEW,
            published_at=NOW,
            introduced_at=date(2026, 11, 1),
        )
        unpublished_bill = Proposal(
            canonical_title="DDL non pubblicato",
            proposal_type=ProposalType.LEGISLATIVE_PROPOSAL,
            current_status=ProposalStatus.INTRODUCED,
            published_at=None,
        )
        pledge = Proposal(
            canonical_title="Ridurre il cuneo fiscale auto",
            exact_statement="Ridurremo il superbollo entro la legislatura.",
            proposal_type=ProposalType.EXPLICIT_PROMISE,
            published_at=NOW,
        )
        session.add_all([bill, unpublished_bill, pledge])
        session.flush()
        session.add_all(
            [
                TopicProposalLink(topic_id=topic.id, proposal_id=bill.id),
                TopicProposalLink(topic_id=topic.id, proposal_id=unpublished_bill.id),
                TopicProposalLink(topic_id=topic.id, proposal_id=pledge.id),
            ]
        )
        session.add(
            ProposalStatusEvent(
                proposal_id=bill.id,
                normalized_status=ProposalStatus.UNDER_REVIEW,
                source_status_label="in Commissione Bilancio",
                effective_at=date(2026, 12, 11),
                observed_at=NOW,
                source_id=source.id,
                raw_document_id=raw.id,
                source_url="https://dati.camera.it/sparql",
                source_field="stato",
                identity_key="b" * 64,
            )
        )
        draft = PledgeAssessmentDraft(
            proposal_id=pledge.id,
            origin=PledgeAssessmentOrigin.EDITOR,
            status=PledgeAssessmentDraftStatus.APPROVED,
            proposed_verdict=FulfillmentVerdict.IN_PROGRESS,
            evidence_label=EvidenceLabel.SUPPORTS,
            rationale="Valutazione di prova.",
            quoted_excerpt="stralcio ufficiale di prova",
            source_url="https://www.gazzettaufficiale.it/atto/1",
            raw_document_id=raw.id,
            effective_at=date(2026, 12, 10),
            created_by="editor",
            identity_key="c" * 64,
        )
        session.add(draft)
        session.flush()
        session.add(
            PledgeAssessment(
                proposal_id=pledge.id,
                draft_id=draft.id,
                verdict=FulfillmentVerdict.IN_PROGRESS,
                rationale="Valutazione di prova.",
                quoted_excerpt="stralcio ufficiale di prova",
                source_url="https://www.gazzettaufficiale.it/atto/1",
                raw_document_id=raw.id,
                effective_at=date(2026, 12, 10),
                approved_by=["editor"],
                methodology_version="test",
            )
        )
        ids = {
            "topic_id": topic.id,
            "orphan_slug": orphan.slug,
            "published_news_id": published.id,
            "pending_news_id": pending.id,
            "bill_id": bill.id,
            "unpublished_bill_id": unpublished_bill.id,
            "pledge_id": pledge.id,
        }

    settings = Settings(
        database_url=url,
        raw_storage_path=tmp_path / "raw",
        admin_api_key="topics-admin-key-not-secret",
    )
    with TestClient(create_app(settings)) as client:
        yield client, factory, ids
    engine.dispose()


def test_list_topics_and_empty_pagination(topics_world):
    client, _factory, _ids = topics_world
    page = client.get("/topics").json()
    TopicList.model_validate(page)
    assert [item["slug"] for item in page["items"]] == ["liste-attesa", "superbollo"]
    assert page["has_more"] is False

    empty = client.get("/topics", params={"offset": 10, "limit": 5}).json()
    assert empty["items"] == []
    assert empty["has_more"] is False


def test_topic_detail_published_links_only(topics_world):
    client, _factory, ids = topics_world
    detail = client.get("/topics/superbollo").json()
    TopicDetail.model_validate(detail)
    assert detail["slug"] == "superbollo"
    assert "super bollo" in detail["aliases"]
    assert detail["related_news_ids"] == [ids["published_news_id"]]
    assert ids["pending_news_id"] not in detail["related_news_ids"]
    assert detail["related_act_ids"] == [ids["bill_id"]]
    assert ids["pledge_id"] not in detail["related_act_ids"]
    assert ids["unpublished_bill_id"] not in detail["related_act_ids"]
    assert "INTERNAL" not in str(detail)
    assert "review_note" not in detail


def test_topic_timeline_order_dedup_pagination_and_kinds(topics_world):
    client, _factory, ids = topics_world
    timeline = client.get("/topics/superbollo/timeline").json()
    TopicTimelinePage.model_validate(timeline)
    kinds = {item["kind"] for item in timeline["items"]}
    assert "news" in kinds
    assert "act" in kinds
    assert "pledge_verdict" in kinds
    assert all(item["news_id"] != ids["pending_news_id"] for item in timeline["items"])
    assert all(
        item.get("proposal_id") != ids["unpublished_bill_id"] for item in timeline["items"]
    )
    dates = [item["occurred_on"] for item in timeline["items"]]
    assert dates == sorted(dates, reverse=True)
    keys = [item["key"] for item in timeline["items"]]
    assert len(keys) == len(set(keys))
    total = len(timeline["items"])
    assert total >= 2
    first_page = client.get(
        "/topics/superbollo/timeline", params={"offset": 0, "limit": 1}
    ).json()
    second_page = client.get(
        "/topics/superbollo/timeline", params={"offset": 1, "limit": 1}
    ).json()
    TopicTimelinePage.model_validate(first_page)
    TopicTimelinePage.model_validate(second_page)
    assert len(first_page["items"]) == 1
    assert len(second_page["items"]) == 1
    assert first_page["has_more"] is True
    assert first_page["items"][0]["key"] != second_page["items"][0]["key"]
    assert first_page["items"][0]["key"] == timeline["items"][0]["key"]
    assert second_page["items"][0]["key"] == timeline["items"][1]["key"]
    leaked = str(timeline)
    assert "INTERNAL" not in leaked
    assert "Bozza non pubblicata" not in leaked
    assert "review_note" not in leaked


def test_orphan_topic_empty_timeline_and_404(topics_world):
    client, _factory, ids = topics_world
    empty = client.get(f"/topics/{ids['orphan_slug']}/timeline").json()
    TopicTimelinePage.model_validate(empty)
    assert empty["items"] == []
    assert empty["topic"]["item_count"] == 0
    missing = client.get("/topics/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["message"] == "topic not found"
    missing_tl = client.get("/topics/does-not-exist/timeline")
    assert missing_tl.status_code == 404
    assert missing_tl.json()["error"]["message"] == "topic not found"


def test_alias_does_not_auto_link_without_explicit_row(topics_world):
    """Aliases are labels only; a matching title without a link stays off the topic."""

    client, factory, ids = topics_world
    with factory.begin() as session:
        stray = EditorialPost(
            title="Altro pezzo sul super bollo senza link esplicito",
            body="Contiene l'alias ma non è collegato al topic.",
            scope=FeedScope.NATIONAL,
            citations=[{"title": "Camera", "url": "https://dati.camera.it/"}],
            status=EditorialPostStatus.PUBLISHED,
            created_by="Redattore demo",
            reviewed_by="Verificatore demo",
            published_at=NOW,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(stray)
        session.flush()
        stray_id = stray.id
    detail = client.get("/topics/superbollo").json()
    assert stray_id not in detail["related_news_ids"]
    timeline = client.get("/topics/superbollo/timeline").json()
    assert all(item.get("news_id") != stray_id for item in timeline["items"])
