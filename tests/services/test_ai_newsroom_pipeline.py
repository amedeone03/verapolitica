"""Milestone 7: Scout → Writer → Auditor drafting (mocked provider)."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import func, select

from backend.app.ai.text_completion import FakeTextCompleter
from backend.app.db.base import Base
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.models import (
    EditorialPost,
    EditorialPostStatus,
    ParliamentaryAct,
    ParliamentaryChamber,
    PledgeAssessment,
    PledgeAssessmentDraft,
    PledgeAssessmentDraftStatus,
    PledgeAssessmentOrigin,
    Proposal,
    ProposalStatus,
    ProposalType,
    RawDocument,
    RawDocumentStatus,
    Source,
    Topic,
)
from backend.app.scoring.types import EvidenceLabel, FulfillmentVerdict
from backend.app.services.ai_newsroom import (
    AI_NEWS_AUTHOR,
    AiNewsroomError,
    AiNewsroomPipeline,
)
from backend.app.services.ai_newsroom.auditor import NewsroomAuditor
from backend.app.services.ai_newsroom.scout import NewsroomScout
from backend.app.services.ai_newsroom.types import WriterNewsDraft
from backend.app.services.editorial_service import EditorialConflictError, EditorialService

NOW = datetime(2026, 12, 13, 15, tzinfo=timezone.utc)
SOURCE_URL = "https://www.gazzettaufficiale.it/atto/ai-newsroom-fixture"


@pytest.fixture
def world(tmp_path):
    url = f"sqlite:///{tmp_path / 'ai_newsroom.db'}"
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
            storage_key="raw/ai-newsroom.html",
            raw_sha256="a" * 64,
            normalized_sha256="b" * 64,
            structured_records=[],
            normalized_text="liste di attesa sanita",
            process_status=RawDocumentStatus.PARSED,
            change_detected=True,
            collector_version="v1",
            parser_version="v1",
        )
        session.add(raw)
        session.flush()
        topic = Topic(
            slug="liste-attesa",
            title="Liste d'attesa sanitarie",
            summary="Tempi di accesso alle cure.",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(topic)
        pledge = Proposal(
            canonical_title="Ridurre le liste di attesa ospedaliere",
            exact_statement="Ridurremo i tempi di attesa in ospedale.",
            proposal_type=ProposalType.EXPLICIT_PROMISE,
            published_at=NOW,
        )
        act = Proposal(
            canonical_title="Disposizioni sulle liste di attesa",
            proposal_type=ProposalType.LEGISLATIVE_PROPOSAL,
            current_status=ProposalStatus.UNDER_REVIEW,
            published_at=NOW,
            introduced_at=date(2026, 11, 1),
            summary="DDL di prova sulle liste di attesa.",
        )
        session.add_all([pledge, act])
        session.flush()
        draft = PledgeAssessmentDraft(
            proposal_id=pledge.id,
            origin=PledgeAssessmentOrigin.EDITOR,
            status=PledgeAssessmentDraftStatus.APPROVED,
            proposed_verdict=FulfillmentVerdict.IN_PROGRESS,
            evidence_label=EvidenceLabel.SUPPORTS,
            rationale="Valutazione pubblicata di prova.",
            quoted_excerpt="stralcio ufficiale sulle liste di attesa",
            source_url=SOURCE_URL,
            raw_document_id=raw.id,
            effective_at=date(2026, 12, 1),
            created_by="editor",
            identity_key="d" * 64,
        )
        session.add(draft)
        session.flush()
        session.add(
            PledgeAssessment(
                proposal_id=pledge.id,
                draft_id=draft.id,
                verdict=FulfillmentVerdict.IN_PROGRESS,
                rationale="Valutazione pubblicata di prova.",
                quoted_excerpt="stralcio ufficiale sulle liste di attesa",
                source_url=SOURCE_URL,
                raw_document_id=raw.id,
                effective_at=date(2026, 12, 1),
                approved_by=["editor"],
                methodology_version="test",
            )
        )
        session.add(
            ParliamentaryAct(
                proposal_id=act.id,
                chamber=ParliamentaryChamber.CAMERA,
                official_identifier="http://dati.camera.it/ocd/atto.rdf/ai_newsroom",
                display_identifier="ai-newsroom-act",
                title=act.canonical_title,
                summary=act.summary,
                stage_label="in Commissione",
                status=ProposalStatus.UNDER_REVIEW,
                official_url="https://dati.camera.it/",
                legislature=19,
                source_id=source.id,
                raw_document_id=raw.id,
                source_url="https://dati.camera.it/sparql",
                retrieved_at=NOW,
                updated_on=date(2026, 12, 10),
            )
        )
        ids = {"act_id": act.id, "pledge_id": pledge.id, "topic_slug": topic.slug}
    yield factory, ids
    engine.dispose()


def _writer_payload(*, act_id: int | None = None, **overrides) -> dict:
    body = {
        "title": "Liste di attesa: i dati pubblicati sulla sanità restano sotto osservazione",
        "sommario": "Dai documenti già pubblicati emerge il punto sullo stato delle promesse sanitarie.",
        "perche": "I cittadini seguono i tempi di accesso alle cure e le valutazioni già rese pubbliche.",
        "fatto": "VeraPolitica riporta solo quanto risulta dalle schede e dalle fonti ufficiali già pubblicate sul tema.",
        "maggioranza": "Nelle fonti autorizzate non compare una dichiarazione di maggioranza aggiuntiva.",
        "opposizione": "Nelle fonti autorizzate non compare una dichiarazione di opposizione aggiuntiva.",
        "cosa_cambia": "Resta disponibile la consultazione delle schede pubblicate.",
        "classification_code": "sanita",
        "topic_slugs": ["liste-attesa"],
        "linked_act_ids": [act_id] if act_id else [],
        "sources": [{"name": "Fonte ufficiale di prova", "url": SOURCE_URL}],
        "publish_now": False,
    }
    body.update(overrides)
    return body


def test_pipeline_saves_pending_assistente_ai_draft(world):
    factory, ids = world
    completer = FakeTextCompleter(json.dumps(_writer_payload(act_id=ids["act_id"]), ensure_ascii=False))
    pipeline = AiNewsroomPipeline(factory, completer=completer)
    result = pipeline.run(topic_query="liste di attesa", act_ids=(ids["act_id"],))
    assert result.status == "saved"
    assert result.post_id is not None
    with factory() as session:
        post = session.get(EditorialPost, result.post_id)
        assert post is not None
        assert post.created_by == AI_NEWS_AUTHOR
        assert post.status is EditorialPostStatus.PENDING
        assert post.published_at is None
        assert post.classification_code == "sanita"
        meta = (post.blocks or {})["ai_pipeline"]
        assert meta["publish_now"] is False
        assert meta["fingerprint"] == result.fingerprint


def test_pipeline_dedupes_same_fingerprint(world):
    factory, ids = world
    payload = json.dumps(_writer_payload(act_id=ids["act_id"]), ensure_ascii=False)
    pipeline = AiNewsroomPipeline(factory, completer=FakeTextCompleter(payload))
    first = pipeline.run(topic_query="liste di attesa", act_ids=(ids["act_id"],))
    second = pipeline.run(topic_query="liste di attesa", act_ids=(ids["act_id"],))
    assert first.status == "saved"
    assert second.status == "duplicate"
    assert second.duplicate_of == first.post_id


def test_auditor_rejects_fabricated_source_and_publish_bypass(world):
    factory, ids = world
    with factory() as session:
        bundle = NewsroomScout(session).gather(
            topic_query="liste di attesa", act_ids=(ids["act_id"],)
        )

    fabricated = WriterNewsDraft.model_validate(
        _writer_payload(
            act_id=ids["act_id"],
            sources=[{"name": "Fake", "url": "https://evil.example/made-up"}],
        )
    )
    bad = NewsroomAuditor().audit(fabricated, bundle)
    assert bad.ok is False
    assert any(item.code == "fabricated_source" for item in bad.findings)

    with pytest.raises(ValueError, match="publish_now"):
        WriterNewsDraft.model_validate(_writer_payload(publish_now=True))


def test_pipeline_rejects_adversarial_writer_output(world):
    factory, ids = world
    evil = _writer_payload(
        act_id=ids["act_id"],
        sources=[{"name": "Inventata", "url": "https://example.com/not-in-bundle"}],
        linked_act_ids=[999999],
        topic_slugs=["topic-inesistente"],
    )
    pipeline = AiNewsroomPipeline(
        factory, completer=FakeTextCompleter(json.dumps(evil, ensure_ascii=False))
    )
    with pytest.raises(AiNewsroomError, match="auditor rejected"):
        pipeline.run(topic_query="liste di attesa", act_ids=(ids["act_id"],))


def test_ai_author_cannot_publish_own_draft(world):
    factory, ids = world
    completer = FakeTextCompleter(json.dumps(_writer_payload(act_id=ids["act_id"]), ensure_ascii=False))
    result = AiNewsroomPipeline(factory, completer=completer).run(
        topic_query="liste di attesa", act_ids=(ids["act_id"],)
    )
    editorial = EditorialService(factory)
    with pytest.raises(EditorialConflictError, match="require a human publisher"):
        editorial.publish(result.post_id, reviewer=AI_NEWS_AUTHOR)
    with pytest.raises(EditorialConflictError, match="require a human publisher"):
        editorial.publish(result.post_id, reviewer="capo-redattore", allow_author=True)
    published = editorial.publish(result.post_id, reviewer="capo-redattore")
    assert published.status.value == "published"
    assert published.reviewed_by == "capo-redattore"


def test_production_refuses_persisting_fake_response(world):
    from backend.app.core.config import AppEnvironment, Settings

    factory, ids = world
    settings = Settings(
        env=AppEnvironment.PRODUCTION,
        database_url="postgresql+psycopg://verapolitica:x@localhost:5432/verapolitica",
        admin_api_key="a-sufficiently-long-admin-token",
        session_secret="a-sufficiently-long-session-secret",
        cors_origins="https://verapolitica.it",
        trusted_hosts="verapolitica.it",
        public_base_url="https://verapolitica.it",
        raw_storage_path="/var/lib/verapolitica/raw",
    )
    assert settings.is_production
    completer = FakeTextCompleter(json.dumps(_writer_payload(act_id=ids["act_id"]), ensure_ascii=False))
    pipeline = AiNewsroomPipeline(factory, completer=completer, settings=settings)
    with pytest.raises(AiNewsroomError, match="cannot be persisted in production"):
        pipeline.run(topic_query="liste di attesa", act_ids=(ids["act_id"],))
    result = pipeline.run(
        topic_query="liste di attesa", act_ids=(ids["act_id"],), dry_run=True
    )
    assert result.status == "validated"
    assert result.post_id is None


def test_scout_insufficient_evidence(tmp_path):
    url = f"sqlite:///{tmp_path / 'empty.db'}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    pipeline = AiNewsroomPipeline(
        factory, completer=FakeTextCompleter(json.dumps(_writer_payload()))
    )
    with pytest.raises(AiNewsroomError, match="insufficient published evidence"):
        pipeline.run(topic_query="argomento senza dati")
    engine.dispose()


def test_dry_run_does_not_persist(world):
    factory, ids = world
    completer = FakeTextCompleter(json.dumps(_writer_payload(act_id=ids["act_id"]), ensure_ascii=False))
    result = AiNewsroomPipeline(factory, completer=completer).run(
        topic_query="liste di attesa", act_ids=(ids["act_id"],), dry_run=True
    )
    assert result.status == "validated"
    assert result.post_id is None
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(EditorialPost)) == 0


def _add_pledge(
    session,
    *,
    source_id: int,
    raw_id: int,
    title: str,
    statement: str,
    excerpt: str,
    source_url: str,
    identity: str,
):
    pledge = Proposal(
        canonical_title=title,
        exact_statement=statement,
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
        rationale="Valutazione di prova.",
        quoted_excerpt=excerpt,
        source_url=source_url,
        raw_document_id=raw_id,
        effective_at=date(2026, 12, 1),
        created_by="editor",
        identity_key=identity,
    )
    session.add(draft)
    session.flush()
    session.add(
        PledgeAssessment(
            proposal_id=pledge.id,
            draft_id=draft.id,
            verdict=FulfillmentVerdict.IN_PROGRESS,
            rationale="Valutazione di prova.",
            quoted_excerpt=excerpt,
            source_url=source_url,
            raw_document_id=raw_id,
            effective_at=date(2026, 12, 1),
            approved_by=["editor"],
            methodology_version="test",
        )
    )
    return pledge


@pytest.fixture
def healthcare_noise_world(tmp_path):
    """Mirrors the observed weak-keyword noise around «liste di attesa»."""

    url = f"sqlite:///{tmp_path / 'ai_newsroom_noise.db'}"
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
            storage_key="raw/noise.html",
            raw_sha256="c" * 64,
            normalized_sha256="d" * 64,
            structured_records=[],
            normalized_text="noise",
            process_status=RawDocumentStatus.PARSED,
            change_detected=True,
            collector_version="v1",
            parser_version="v1",
        )
        session.add(raw)
        session.flush()
        health = _add_pledge(
            session,
            source_id=source.id,
            raw_id=raw.id,
            title="Abbattere le liste d'attesa nella sanità",
            statement="Abbattere le liste d'attesa nella sanità",
            excerpt="Misure urgenti per la riduzione delle liste di attesa delle prestazioni sanitarie.",
            source_url="https://www.gazzettaufficiale.it/eli/id/2024/06/07/24G00095/sg",
            identity="e" * 64,
        )
        _add_pledge(
            session,
            source_id=source.id,
            raw_id=raw.id,
            title="Rivedere la legge Fornero correggendone gli effetti negativi",
            statement="Rivedere la legge Fornero",
            excerpt="In attesa di una riforma organica, e' confermata in via sperimentale la possibilita'.",
            source_url="https://www.gazzettaufficiale.it/eli/id/2022/12/29/22G00211/sg",
            identity="f" * 64,
        )
        _add_pledge(
            session,
            source_id=source.id,
            raw_id=raw.id,
            title="Introdurre l'elezione diretta del Presidente del Consiglio",
            statement="Introdurre l'elezione diretta del Presidente del Consiglio",
            excerpt="opposizioni, non ha accolto uno degli emendamenti del MoVimento 5 Stelle",
            source_url="https://www.senato.it/leggi-e-documenti/disegni-di-legge/scheda-ddl?did=60485",
            identity="g" * 64,
        )
        ids = {"health_id": health.id}
    yield factory, ids
    engine.dispose()


def test_scout_rejects_healthcare_keyword_noise(healthcare_noise_world):
    factory, ids = healthcare_noise_world
    with factory() as session:
        bundle = NewsroomScout(session).gather(topic_query="liste di attesa sanita")
    titles = [item.title for item in bundle.citations]
    assert len(bundle.citations) == 1
    assert ids["health_id"] == int(bundle.citations[0].evidence_id.split(":")[1])
    assert "Fornero" not in bundle.citations[0].title
    assert "Presidente del Consiglio" not in bundle.citations[0].title


def test_invalid_topic_slug_from_classification_is_rejected_then_correctable(healthcare_noise_world):
    factory, ids = healthcare_noise_world
    health_url = "https://www.gazzettaufficiale.it/eli/id/2024/06/07/24G00095/sg"
    bad = _writer_payload(
        topic_slugs=["sanita"],  # classification code wrongly used as topic
        linked_act_ids=[],
        sources=[{"name": "GU", "url": health_url}],
        fatto="Misure urgenti [pledge:x] per le liste di attesa.",
    )
    # Fix evidence_id in fatto after scout (unknown until run); keep structural bad topics.
    good = _writer_payload(
        topic_slugs=[],
        linked_act_ids=[],
        sources=[{"name": "GU", "url": health_url}],
    )
    outputs = [
        json.dumps(bad, ensure_ascii=False),
        json.dumps(good, ensure_ascii=False),
    ]

    def respond(_system: str, _user: str) -> str:
        return outputs.pop(0)

    result = AiNewsroomPipeline(factory, completer=FakeTextCompleter(respond)).run(
        topic_query="liste di attesa sanita", dry_run=True
    )
    assert result.status == "validated"
    assert "structural_correction_applied" in result.findings


def test_invalid_topic_slug_still_rejected_after_one_retry(healthcare_noise_world):
    factory, _ids = healthcare_noise_world
    health_url = "https://www.gazzettaufficiale.it/eli/id/2024/06/07/24G00095/sg"
    bad = json.dumps(
        _writer_payload(
            topic_slugs=["sanita"],
            linked_act_ids=[],
            sources=[{"name": "GU", "url": health_url}],
        ),
        ensure_ascii=False,
    )
    pipeline = AiNewsroomPipeline(factory, completer=FakeTextCompleter(bad))
    with pytest.raises(AiNewsroomError, match="auditor rejected|topic_slugs"):
        pipeline.run(topic_query="liste di attesa sanita", dry_run=True)
