"""Milestone 4: GET /topics/trending ranking and leakage guards."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone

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
from backend.app.schemas.api_contracts import TrendingTopicsPage
from backend.app.services.topic_service import (
    DEFAULT_TRENDING_WINDOW_DAYS,
    TopicService,
    TRENDING_EVENT_WEIGHTS,
)
from backend.app.schemas.api_contracts import TopicTimelineEventKind

AS_OF = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
WINDOW_START = AS_OF.date() - timedelta(days=DEFAULT_TRENDING_WINDOW_DAYS - 1)


def _settings(url: str, tmp_path) -> Settings:
    return Settings(
        database_url=url,
        raw_storage_path=tmp_path / "raw",
        admin_api_key="trending-admin-key-not-secret",
    )


@pytest.fixture
def trending_db(tmp_path):
    url = f"sqlite:///{tmp_path / 'trending.db'}"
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
            retrieved_at=AS_OF,
            source_url="https://dati.senato.it/sparql",
            content_type="application/sparql-results+json",
            storage_key="raw/trending-fixture.json",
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
        ids = {"source_id": source.id, "raw_id": raw.id}

    settings = _settings(url, tmp_path)
    with TestClient(create_app(settings)) as client:
        yield client, factory, ids
    engine.dispose()


def _topic(session, *, slug: str, title: str | None = None) -> Topic:
    topic = Topic(
        slug=slug,
        title=title or slug.replace("-", " ").title(),
        summary=None,
        description=None,
        created_at=AS_OF,
        updated_at=AS_OF,
    )
    session.add(topic)
    session.flush()
    return topic


def _news(
    session,
    *,
    topic_id: int,
    title: str,
    published_at: datetime | None,
    status: EditorialPostStatus = EditorialPostStatus.PUBLISHED,
) -> EditorialPost:
    post = EditorialPost(
        title=title,
        body="Corpo notizia di prova.",
        scope=FeedScope.NATIONAL,
        citations=[{"title": "Camera", "url": "https://dati.camera.it/"}],
        status=status,
        created_by="Redattore demo",
        reviewed_by="Verificatore demo" if status is EditorialPostStatus.PUBLISHED else None,
        review_note="INTERNAL — must never leak",
        published_at=published_at,
        created_at=AS_OF,
        updated_at=AS_OF,
    )
    session.add(post)
    session.flush()
    session.add(
        TopicEditorialPostLink(topic_id=topic_id, editorial_post_id=post.id)
    )
    return post


def _act_event(
    session,
    *,
    topic_id: int,
    title: str,
    effective_at: date,
    source_id: int,
    raw_id: int,
    published: bool = True,
) -> Proposal:
    proposal = Proposal(
        canonical_title=title,
        proposal_type=ProposalType.LEGISLATIVE_PROPOSAL,
        current_status=ProposalStatus.UNDER_REVIEW,
        published_at=AS_OF if published else None,
        introduced_at=date(2026, 11, 1),
    )
    session.add(proposal)
    session.flush()
    session.add(TopicProposalLink(topic_id=topic_id, proposal_id=proposal.id))
    if published:
        session.add(
            ProposalStatusEvent(
                proposal_id=proposal.id,
                normalized_status=ProposalStatus.UNDER_REVIEW,
                source_status_label="in Commissione",
                effective_at=effective_at,
                observed_at=AS_OF,
                source_id=source_id,
                raw_document_id=raw_id,
                source_url="https://dati.camera.it/sparql",
                source_field="stato",
                identity_key=hashlib.sha256(
                    f"act:{title}:{effective_at}".encode()
                ).hexdigest(),
            )
        )
    return proposal


def _pledge_verdict(
    session,
    *,
    topic_id: int,
    title: str,
    effective_at: date,
    raw_id: int,
) -> Proposal:
    pledge = Proposal(
        canonical_title=title,
        exact_statement=title,
        proposal_type=ProposalType.EXPLICIT_PROMISE,
        published_at=AS_OF,
    )
    session.add(pledge)
    session.flush()
    session.add(TopicProposalLink(topic_id=topic_id, proposal_id=pledge.id))
    draft = PledgeAssessmentDraft(
        proposal_id=pledge.id,
        origin=PledgeAssessmentOrigin.EDITOR,
        status=PledgeAssessmentDraftStatus.APPROVED,
        proposed_verdict=FulfillmentVerdict.IN_PROGRESS,
        evidence_label=EvidenceLabel.SUPPORTS,
        rationale="Valutazione di prova.",
        quoted_excerpt="stralcio ufficiale",
        source_url="https://www.gazzettaufficiale.it/atto/1",
        raw_document_id=raw_id,
        effective_at=effective_at,
        created_by="editor",
        identity_key=hashlib.sha256(f"pledge:{title}".encode()).hexdigest(),
    )
    session.add(draft)
    session.flush()
    session.add(
        PledgeAssessment(
            proposal_id=pledge.id,
            draft_id=draft.id,
            verdict=FulfillmentVerdict.IN_PROGRESS,
            rationale="Valutazione di prova.",
            quoted_excerpt="stralcio ufficiale",
            source_url="https://www.gazzettaufficiale.it/atto/1",
            raw_document_id=raw_id,
            effective_at=effective_at,
            approved_by=["editor"],
            methodology_version="test",
        )
    )
    return pledge


def test_trending_weights_score_act_pledge_and_news(trending_db):
    client, factory, ids = trending_db
    with factory.begin() as session:
        topic = _topic(session, slug="superbollo")
        _act_event(
            session,
            topic_id=topic.id,
            title="DDL auto",
            effective_at=AS_OF.date(),
            source_id=ids["source_id"],
            raw_id=ids["raw_id"],
        )
        _pledge_verdict(
            session,
            topic_id=topic.id,
            title="Promessa bollo",
            effective_at=AS_OF.date() - timedelta(days=1),
            raw_id=ids["raw_id"],
        )
        _news(
            session,
            topic_id=topic.id,
            title="Notizia bollo",
            published_at=AS_OF - timedelta(days=2),
        )

    page = client.get("/topics/trending").json()
    TrendingTopicsPage.model_validate(page)
    assert page["window_days"] == 7
    assert len(page["items"]) == 1
    assert page["items"][0]["topic"]["slug"] == "superbollo"
    expected = (
        TRENDING_EVENT_WEIGHTS[TopicTimelineEventKind.ACT]
        + TRENDING_EVENT_WEIGHTS[TopicTimelineEventKind.PLEDGE_VERDICT]
        + TRENDING_EVENT_WEIGHTS[TopicTimelineEventKind.NEWS]
    )
    assert page["items"][0]["score"] == expected
    assert page["items"][0]["score"] == 6.0


def test_trending_date_boundaries_inclusive_window(trending_db):
    client, factory, ids = trending_db
    with factory.begin() as session:
        inside = _topic(session, slug="inside-window")
        edge = _topic(session, slug="window-edge")
        outside = _topic(session, slug="outside-window")
        _news(
            session,
            topic_id=inside.id,
            title="Dentro",
            published_at=AS_OF,
        )
        _news(
            session,
            topic_id=edge.id,
            title="Sul bordo",
            published_at=datetime(
                WINDOW_START.year,
                WINDOW_START.month,
                WINDOW_START.day,
                8,
                tzinfo=timezone.utc,
            ),
        )
        _news(
            session,
            topic_id=outside.id,
            title="Fuori",
            published_at=datetime(
                WINDOW_START.year,
                WINDOW_START.month,
                WINDOW_START.day,
                8,
                tzinfo=timezone.utc,
            )
            - timedelta(days=1),
        )
        # Future-dated relative to as_of should not count when scoring via service.
        future = _topic(session, slug="future-window")
        _news(
            session,
            topic_id=future.id,
            title="Futuro",
            published_at=AS_OF + timedelta(days=1),
        )

    # API uses wall clock; pin scoring with service as_of for boundary proof.
    with factory() as session:
        page = TopicService(session).trending(as_of=AS_OF, limit=50)
    slugs = [item.topic.slug for item in page.items]
    assert "inside-window" in slugs
    assert "window-edge" in slugs
    assert "outside-window" not in slugs
    assert "future-window" not in slugs

    # Live route still returns a valid contract page (clock may include/exclude
    # fixture dates differently; empty or non-empty both OK if schema holds).
    live = client.get("/topics/trending")
    assert live.status_code == 200
    TrendingTopicsPage.model_validate(live.json())


def test_trending_deduplicates_event_keys(trending_db):
    _client, factory, _ids = trending_db
    from backend.app.services.topic_service import _TimelineRow

    rows = [
        _TimelineRow(
            key="news:1",
            kind=TopicTimelineEventKind.NEWS,
            occurred_on=AS_OF.date(),
            sort_at=AS_OF,
            title="A",
            detail=None,
            url=None,
            news_id=1,
            act_id=None,
            proposal_id=None,
            sources=(),
        ),
        _TimelineRow(
            key="news:1",
            kind=TopicTimelineEventKind.NEWS,
            occurred_on=AS_OF.date(),
            sort_at=AS_OF,
            title="A duplicate",
            detail=None,
            url=None,
            news_id=1,
            act_id=None,
            proposal_id=None,
            sources=(),
        ),
        _TimelineRow(
            key="act:9:1",
            kind=TopicTimelineEventKind.ACT,
            occurred_on=AS_OF.date(),
            sort_at=AS_OF,
            title="B",
            detail=None,
            url=None,
            news_id=None,
            act_id=9,
            proposal_id=9,
            sources=(),
        ),
    ]
    score = TopicService._window_score(
        rows, window_start=WINDOW_START, window_end=AS_OF.date()
    )
    assert score == 4.0


def test_trending_ties_break_by_slug(trending_db):
    client, factory, _ids = trending_db
    with factory.begin() as session:
        zebra = _topic(session, slug="zebra-topic")
        alpha = _topic(session, slug="alpha-topic")
        _news(session, topic_id=zebra.id, title="Z news", published_at=AS_OF)
        _news(session, topic_id=alpha.id, title="A news", published_at=AS_OF)

    with factory() as session:
        page = TopicService(session).trending(as_of=AS_OF, limit=50)
    assert [item.topic.slug for item in page.items] == ["alpha-topic", "zebra-topic"]
    assert page.items[0].score == page.items[1].score == 1.0

    # HTTP path exists; order under live clock still deterministic for same-day news.
    live = client.get("/topics/trending").json()
    TrendingTopicsPage.model_validate(live)
    if len(live["items"]) >= 2 and live["items"][0]["score"] == live["items"][1]["score"]:
        assert live["items"][0]["topic"]["slug"] < live["items"][1]["topic"]["slug"]


def test_trending_limit_and_empty(trending_db):
    client, factory, ids = trending_db
    empty = client.get("/topics/trending").json()
    TrendingTopicsPage.model_validate(empty)
    assert empty["items"] == []
    assert empty["window_days"] == 7

    with factory.begin() as session:
        for slug in ("t-a", "t-b", "t-c"):
            topic = _topic(session, slug=slug)
            _act_event(
                session,
                topic_id=topic.id,
                title=f"Act {slug}",
                effective_at=AS_OF.date(),
                source_id=ids["source_id"],
                raw_id=ids["raw_id"],
            )

    with factory() as session:
        limited = TopicService(session).trending(as_of=AS_OF, limit=2)
    assert len(limited.items) == 2
    assert all(item.score == 3.0 for item in limited.items)

    live = client.get("/topics/trending", params={"limit": 2})
    assert live.status_code == 200
    payload = live.json()
    TrendingTopicsPage.model_validate(payload)
    assert len(payload["items"]) <= 2


def test_trending_excludes_drafts_and_unpublished(trending_db):
    client, factory, ids = trending_db
    with factory.begin() as session:
        topic = _topic(session, slug="drafty")
        session.add(
            TopicAlias(topic_id=topic.id, alias="bozza topic")
        )
        pending = _news(
            session,
            topic_id=topic.id,
            title="Bozza non pubblicata trending",
            published_at=None,
            status=EditorialPostStatus.PENDING,
        )
        _act_event(
            session,
            topic_id=topic.id,
            title="DDL bozza non pubblica",
            effective_at=AS_OF.date(),
            source_id=ids["source_id"],
            raw_id=ids["raw_id"],
            published=False,
        )
        pending_id = pending.id

    with factory() as session:
        page = TopicService(session).trending(as_of=AS_OF, limit=50)
    assert page.items == ()

    live = client.get("/topics/trending").json()
    assert live["items"] == []
    leaked = str(live)
    assert "INTERNAL" not in leaked
    assert "Bozza non pubblicata" not in leaked
    assert "review_note" not in leaked
    detail = client.get("/topics/drafty").json()
    assert pending_id not in detail["related_news_ids"]


def test_trending_static_route_beats_slug_and_ignores_inactive_topics(trending_db):
    client, factory, ids = trending_db
    with factory.begin() as session:
        # A topic literally named "trending" must not capture the static route.
        named = _topic(session, slug="trending", title="Topic named trending")
        _news(
            session,
            topic_id=named.id,
            title="News on trending slug",
            published_at=AS_OF,
        )
        active = _topic(session, slug="active-topic")
        _act_event(
            session,
            topic_id=active.id,
            title="DDL attivo",
            effective_at=AS_OF.date(),
            source_id=ids["source_id"],
            raw_id=ids["raw_id"],
        )
        idle = _topic(session, slug="idle-topic")
        _news(
            session,
            topic_id=idle.id,
            title="Vecchia notizia",
            published_at=AS_OF - timedelta(days=40),
        )

    response = client.get("/topics/trending")
    assert response.status_code == 200
    page = response.json()
    TrendingTopicsPage.model_validate(page)
    assert "window_days" in page
    assert "generated_at" in page
    # Must be the trending page shape, not TopicDetail.
    assert "related_news_ids" not in page

    with factory() as session:
        ranked = TopicService(session).trending(as_of=AS_OF, limit=50)
    slugs = [item.topic.slug for item in ranked.items]
    assert "active-topic" in slugs
    assert "trending" in slugs  # has in-window news
    assert "idle-topic" not in slugs
    assert slugs.index("active-topic") < slugs.index("trending")  # 3 > 1
