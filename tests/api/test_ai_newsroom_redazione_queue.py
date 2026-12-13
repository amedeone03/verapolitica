"""AI news drafts must appear in Redazione «Da fare» for human reviewers."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.ai.text_completion import FakeTextCompleter
from backend.app.core.config import Settings
from backend.app.db.base import Base
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.main import create_app
from backend.app.models import (
    EditorialPostStatus,
    PledgeAssessment,
    PledgeAssessmentDraft,
    PledgeAssessmentDraftStatus,
    PledgeAssessmentOrigin,
    Proposal,
    ProposalType,
    RawDocument,
    RawDocumentStatus,
    Source,
)
from backend.app.scoring.types import EvidenceLabel, FulfillmentVerdict
from backend.app.services.ai_newsroom import AI_NEWS_AUTHOR, AiNewsroomPipeline

NOW = datetime(2026, 12, 13, 15, tzinfo=timezone.utc)
SOURCE_URL = "https://www.gazzettaufficiale.it/eli/id/2024/06/07/24G00095/sg"
MEMBERS = (
    "Redattore demo=demo-redattore;"
    "Verificatore demo=demo-verificatore;"
    "Caporedattore demo=demo-caporedattore"
)
VERIFICATORE = {"Authorization": "Bearer demo-verificatore"}
CAPO = {"Authorization": "Bearer demo-caporedattore"}
REDATTORE = {"Authorization": "Bearer demo-redattore"}


@pytest.fixture
def ai_console(tmp_path):
    url = f"sqlite:///{tmp_path / 'ai_redazione.db'}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        source = Source(
            key="gazzetta",
            name="Gazzetta Ufficiale",
            base_url="https://www.gazzettaufficiale.it",
        )
        session.add(source)
        session.flush()
        raw = RawDocument(
            source_id=source.id,
            retrieved_at=NOW,
            source_url=SOURCE_URL,
            content_type="text/html",
            storage_key="raw/ai-redazione.html",
            raw_sha256="a" * 64,
            normalized_sha256="b" * 64,
            structured_records=[],
            normalized_text="liste di attesa",
            process_status=RawDocumentStatus.PARSED,
            change_detected=True,
            collector_version="v1",
            parser_version="v1",
        )
        session.add(raw)
        session.flush()
        pledge = Proposal(
            canonical_title="Abbattere le liste d'attesa nella sanità",
            exact_statement="Abbattere le liste d'attesa nella sanità",
            proposal_type=ProposalType.EXPLICIT_PROMISE,
            published_at=NOW,
        )
        session.add(pledge)
        session.flush()
        draft = PledgeAssessmentDraft(
            proposal_id=pledge.id,
            origin=PledgeAssessmentOrigin.EDITOR,
            status=PledgeAssessmentDraftStatus.APPROVED,
            proposed_verdict=FulfillmentVerdict.IN_PROGRESS,
            evidence_label=EvidenceLabel.SUPPORTS,
            rationale="Valutazione pubblicata.",
            quoted_excerpt="Misure urgenti per la riduzione delle liste di attesa.",
            source_url=SOURCE_URL,
            raw_document_id=raw.id,
            effective_at=date(2026, 12, 1),
            created_by="editor",
            identity_key="h" * 64,
        )
        session.add(draft)
        session.flush()
        session.add(
            PledgeAssessment(
                proposal_id=pledge.id,
                draft_id=draft.id,
                verdict=FulfillmentVerdict.IN_PROGRESS,
                rationale="Valutazione pubblicata.",
                quoted_excerpt="Misure urgenti per la riduzione delle liste di attesa.",
                source_url=SOURCE_URL,
                raw_document_id=raw.id,
                effective_at=date(2026, 12, 1),
                approved_by=["editor"],
                methodology_version="test",
            )
        )

    settings = Settings(
        database_url=url,
        raw_storage_path=tmp_path / "raw",
        admin_api_key="ai-redazione-admin-key-not-secret",
        redazione_members=MEMBERS,
        redazione_admins="Caporedattore demo",
        enable_demo_ui=True,
    )
    with TestClient(create_app(settings)) as client:
        yield client, factory
    engine.dispose()


def _ai_writer_payload() -> dict:
    return {
        "title": "Liste di attesa: misure urgenti nelle fonti già pubblicate",
        "sommario": "Dai documenti pubblicati risulta un punto sulle liste di attesa [pledge:1:1].",
        "perche": "I cittadini seguono i tempi di accesso alle cure e le schede già rese pubbliche.",
        "fatto": "VeraPolitica riporta solo quanto risulta dalle schede ufficiali già pubblicate sul tema.",
        "maggioranza": "",
        "opposizione": "",
        "cosa_cambia": "Resta disponibile la consultazione delle schede pubblicate.",
        "classification_code": "sanita",
        "topic_slugs": [],
        "linked_act_ids": [],
        "sources": [{"name": "Gazzetta Ufficiale", "url": SOURCE_URL}],
        "publish_now": False,
    }


def test_ai_pending_news_visible_to_verificatore_and_not_self_publishable(ai_console):
    client, factory = ai_console
    payload = json.dumps(_ai_writer_payload(), ensure_ascii=False)
    result = AiNewsroomPipeline(factory, completer=FakeTextCompleter(payload)).run(
        topic_query="liste di attesa sanita"
    )
    assert result.status == "saved"
    assert result.post_id is not None

    me = client.get("/redazione/api/me", headers=VERIFICATORE).json()
    assert me["name"] == "Verificatore demo"
    assert me["admin"] is False
    assert me["lead"] is False

    queue = client.get("/redazione/api/coda", headers=VERIFICATORE).json()
    news_items = [item for item in queue if item["kind"] == "news"]
    assert len(news_items) == 1
    item = news_items[0]
    assert item["id"] == result.post_id
    assert item["author"] == AI_NEWS_AUTHOR
    assert item["own"] is False
    assert item["blocked"] is True
    assert item["needs_human_fix"] is True
    assert item["can_approve"] is False  # style errors + non-admin cannot publish
    assert item["can_discard"] is True

    # Caporedattore also sees it for triage; still cannot publish while blocked.
    capo_item = next(
        item
        for item in client.get("/redazione/api/coda", headers=CAPO).json()
        if item["kind"] == "news" and item["id"] == result.post_id
    )
    assert capo_item["needs_human_fix"] is True
    assert capo_item["can_approve"] is False
    blocked_publish = client.post(
        f"/redazione/api/coda/news/{result.post_id}/approva",
        headers=CAPO,
        json={},
    )
    assert blocked_publish.status_code == 422

    # Manual news by a human stays «own» for the author; AI flag is false.
    manual = client.post(
        "/redazione/api/notizie",
        headers=REDATTORE,
        json={
            "title": "Bozza umana di confronto",
            "blocks": {"sommario": "Solo un sommario per confronto coda."},
            "sources": [],
        },
    ).json()
    human_queued = next(
        item
        for item in client.get("/redazione/api/coda", headers=REDATTORE).json()
        if item["kind"] == "news" and item["id"] == manual["id"]
    )
    assert human_queued["own"] is True
    assert human_queued["needs_human_fix"] is False
    assert human_queued["author"] == "Redattore demo"

    detail = client.get(f"/redazione/api/notizie/{result.post_id}", headers=VERIFICATORE)
    assert detail.status_code == 200
    assert detail.json()["status"] == EditorialPostStatus.PENDING.value
    assert detail.json()["created_by"] == AI_NEWS_AUTHOR
