"""Milestone 3: news classification, topic links, feed filters."""

from __future__ import annotations

from datetime import datetime, timezone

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
    NEWS_CLASSIFICATIONS,
    Topic,
    TopicEditorialPostLink,
)
from backend.app.schemas.feed import FeedItem, FeedPage, NewsClassification

NOW = datetime(2026, 12, 13, 10, tzinfo=timezone.utc)
ADMIN = "news-class-admin-key-not-secret-24"


@pytest.fixture
def world(tmp_path):
    url = f"sqlite:///{tmp_path / 'news-class.db'}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        topic = Topic(
            slug="superbollo",
            title="Superbollo",
            summary=None,
            description=None,
            created_at=NOW,
            updated_at=NOW,
        )
        other = Topic(
            slug="liste-attesa",
            title="Liste d'attesa",
            summary=None,
            description=None,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add_all((topic, other))
        session.flush()
        classified = EditorialPost(
            title="Manovra e superbollo nazionale",
            body="Testo pubblicato con classificazione economia e topic.",
            scope=FeedScope.NATIONAL,
            citations=[{"title": "Camera", "url": "https://dati.camera.it/"}],
            classification_code="economia",
            status=EditorialPostStatus.PUBLISHED,
            created_by="Redattore",
            reviewed_by="Verificatore",
            published_at=NOW,
            created_at=NOW,
            updated_at=NOW,
        )
        unclassified = EditorialPost(
            title="Notizia senza classificazione legacy",
            body="Compatibilità all'indietro: nessuna classificazione.",
            scope=FeedScope.NATIONAL,
            citations=[{"title": "Senato", "url": "https://dati.senato.it/"}],
            classification_code=None,
            status=EditorialPostStatus.PUBLISHED,
            created_by="Redattore",
            reviewed_by="Verificatore",
            published_at=NOW,
            created_at=NOW,
            updated_at=NOW,
        )
        draft = EditorialPost(
            title="Bozza INTERNAL non pubblicata",
            body="review_note secret draft body for leakage checks.",
            scope=FeedScope.NATIONAL,
            citations=[{"title": "Camera", "url": "https://dati.camera.it/"}],
            classification_code="sanita",
            status=EditorialPostStatus.PENDING,
            created_by="Redattore",
            reviewed_by=None,
            published_at=None,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add_all((classified, unclassified, draft))
        session.flush()
        session.add(
            TopicEditorialPostLink(topic_id=topic.id, editorial_post_id=classified.id)
        )
        session.add(
            TopicEditorialPostLink(topic_id=topic.id, editorial_post_id=draft.id)
        )
        ids = {
            "classified_id": classified.id,
            "unclassified_id": unclassified.id,
            "draft_id": draft.id,
        }
    settings = Settings(
        database_url=url,
        raw_storage_path=tmp_path / "raw",
        admin_api_key=ADMIN,
    )
    with TestClient(create_app(settings)) as client:
        yield client, factory, ids
    engine.dispose()


def test_taxonomy_covers_fixture_economia_code():
    assert NEWS_CLASSIFICATIONS["economia"] == "Economia"
    NewsClassification(code="economia", label="Economia")


def test_feed_includes_classification_and_topics_without_draft_leak(world):
    client, _factory, ids = world
    page = client.get("/feed", params={"redazione": True}).json()
    FeedPage.model_validate(page)
    keys = {item["key"] for item in page["items"]}
    assert f"editorial-{ids['classified_id']}" in keys
    assert f"editorial-{ids['unclassified_id']}" in keys
    assert f"editorial-{ids['draft_id']}" not in keys
    leaked = str(page)
    assert "INTERNAL" not in leaked
    assert "review_note" not in leaked

    classified = next(
        item for item in page["items"] if item["key"] == f"editorial-{ids['classified_id']}"
    )
    FeedItem.model_validate(classified)
    assert classified["classification"] == {"code": "economia", "label": "Economia"}
    assert classified["topic_slugs"] == ["superbollo"]

    legacy = next(
        item for item in page["items"] if item["key"] == f"editorial-{ids['unclassified_id']}"
    )
    assert legacy["classification"] is None
    assert legacy["topic_slugs"] == []

    detail = client.get(f"/feed/posts/{ids['classified_id']}").json()
    assert detail["classification"]["code"] == "economia"
    assert client.get(f"/feed/posts/{ids['draft_id']}").status_code == 404


def test_feed_classification_and_topic_filters_with_pagination(world):
    client, _factory, ids = world
    by_class = client.get(
        "/feed", params={"redazione": True, "classification": "economia"}
    ).json()
    assert {item["key"] for item in by_class["items"]} == {
        f"editorial-{ids['classified_id']}"
    }
    assert by_class["classification"] == "economia"
    assert by_class["has_more"] is False

    by_topic = client.get(
        "/feed", params={"redazione": True, "topic": "superbollo"}
    ).json()
    assert {item["key"] for item in by_topic["items"]} == {
        f"editorial-{ids['classified_id']}"
    }

    combined = client.get(
        "/feed",
        params={
            "redazione": True,
            "classification": "economia",
            "topic": "superbollo",
            "limit": 1,
        },
    ).json()
    assert len(combined["items"]) == 1
    assert combined["has_more"] is False

    empty = client.get(
        "/feed", params={"redazione": True, "classification": "sanita"}
    ).json()
    assert empty["items"] == []

    assert client.get("/feed", params={"classification": "not_a_real_code"}).status_code == 422
    assert client.get("/feed", params={"topic": "missing-topic"}).status_code == 404


def test_admin_draft_classify_topics_and_publish_immutability(world):
    client, factory, ids = world
    headers = {"Authorization": f"Bearer {ADMIN}"}
    created = client.post(
        "/admin/editorial/posts",
        headers=headers,
        json={
            "title": "Nuova bozza classificazione",
            "body": "Corpo della bozza abbastanza lungo per passare la validazione.",
            "scope": "national",
            "citations": [{"title": "ISTAT", "url": "https://www.istat.it/"}],
            "author": "Anna",
            "classification_code": "lavoro",
            "topic_slugs": ["liste-attesa"],
        },
    )
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["classification"]["code"] == "lavoro"
    assert payload["topic_slugs"] == ["liste-attesa"]
    post_id = payload["id"]

    bad = client.post(
        "/admin/editorial/posts",
        headers=headers,
        json={
            "title": "Codice sconosciuto",
            "body": "Corpo della bozza abbastanza lungo per passare la validazione.",
            "scope": "national",
            "citations": [{"title": "ISTAT", "url": "https://www.istat.it/"}],
            "classification_code": "non_esiste",
        },
    )
    assert bad.status_code == 422

    updated = client.put(
        f"/admin/editorial/posts/{post_id}",
        headers=headers,
        json={
            "title": "Nuova bozza classificazione",
            "body": "Corpo della bozza abbastanza lungo per passare la validazione.",
            "scope": "national",
            "citations": [{"title": "ISTAT", "url": "https://www.istat.it/"}],
            "author": "Anna",
            "classification_code": "sanita",
            "topic_slugs": ["superbollo", "liste-attesa"],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["classification"]["code"] == "sanita"
    assert updated.json()["topic_slugs"] == ["superbollo", "liste-attesa"]

    published = client.post(
        f"/admin/editorial/posts/{post_id}/publish",
        headers=headers,
        json={"reviewer": "Bruno"},
    )
    assert published.status_code == 200

    locked = client.put(
        f"/admin/editorial/posts/{post_id}",
        headers=headers,
        json={
            "title": "Tentativo di modifica",
            "body": "Corpo della bozza abbastanza lungo per passare la validazione.",
            "scope": "national",
            "citations": [{"title": "ISTAT", "url": "https://www.istat.it/"}],
            "classification_code": "economia",
            "topic_slugs": [],
        },
    )
    assert locked.status_code == 409

    from backend.app.models import ImmutableEditorialPostError

    with factory() as session:
        post = session.get(EditorialPost, post_id)
        assert post is not None
        post.classification_code = "economia"
        with pytest.raises(ImmutableEditorialPostError):
            session.flush()
        session.rollback()

    public = client.get(f"/feed/posts/{post_id}").json()
    assert public["classification"]["code"] == "sanita"
    assert set(public["topic_slugs"]) == {"superbollo", "liste-attesa"}


def test_unauthenticated_admin_write_rejected(world):
    client, _factory, _ids = world
    response = client.post(
        "/admin/editorial/posts",
        json={
            "title": "Senza permesso",
            "body": "Corpo della bozza abbastanza lungo per passare la validazione.",
            "scope": "national",
            "citations": [{"title": "ISTAT", "url": "https://www.istat.it/"}],
            "classification_code": "economia",
        },
    )
    assert response.status_code in {401, 403}
