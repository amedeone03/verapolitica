"""Milestone 8: persistent civic follows and personalized following feed."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.core.config import Settings
from backend.app.db.base import Base
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.main import create_app
from backend.app.models import (
    CivicFollow,
    EditorialPost,
    EditorialPostStatus,
    FeedScope,
    PoliticalParty,
    Politician,
    PoliticianVersion,
    Topic,
    TopicEditorialPostLink,
)
from backend.app.services import normalize_person_name

PASSWORD = "civic-follows-password"
NOW = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)


@pytest.fixture
def world(tmp_path):
    url = f"sqlite:///{tmp_path / 'follows.db'}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        politician = Politician(
            canonical_given_name="Mario",
            canonical_family_name="Esempio",
            normalized_name=normalize_person_name("Mario", "Esempio"),
            birth_date=date(1970, 1, 1),
        )
        other = Politician(
            canonical_given_name="Luigi",
            canonical_family_name="Altro",
            normalized_name=normalize_person_name("Luigi", "Altro"),
            birth_date=date(1975, 1, 1),
        )
        party = PoliticalParty(canonical_name="Partito Prova", abbreviation="PP")
        topic = Topic(
            slug="liste-attesa",
            title="Liste d'attesa",
            summary="Sanità",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add_all([politician, other, party, topic])
        session.flush()
        for person in (politician, other):
            version = PoliticianVersion(
                politician_id=person.id,
                version_number=1,
                profile_schema_version=1,
                profile_data={
                    "given_name": person.canonical_given_name,
                    "family_name": person.canonical_family_name,
                    "mandates": [],
                },
                published_at=NOW,
            )
            session.add(version)
            session.flush()
            person.current_version = version
        published = EditorialPost(
            title="Notizie sulle liste di attesa sanitarie",
            body="Corpo pubblicato sulle liste di attesa per i cittadini.",
            scope=FeedScope.NATIONAL,
            citations=[{"title": "GU", "url": "https://www.gazzettaufficiale.it/x"}],
            status=EditorialPostStatus.PUBLISHED,
            created_by="editor",
            reviewed_by="reviewer",
            published_at=NOW,
            created_at=NOW,
            classification_code="sanita",
            blocks={"sommario": "Liste di attesa sotto osservazione."},
        )
        pending = EditorialPost(
            title="Bozza non pubblicata sulle liste",
            body="Questa bozza non deve entrare nel feed personalizzato.",
            scope=FeedScope.NATIONAL,
            citations=[{"title": "GU", "url": "https://www.gazzettaufficiale.it/y"}],
            status=EditorialPostStatus.PENDING,
            created_by="editor",
            created_at=NOW,
            classification_code="sanita",
            blocks={"sommario": "Bozza."},
        )
        unrelated = EditorialPost(
            title="Altro tema economico",
            body="Economia senza legami con i follows del lettore.",
            scope=FeedScope.NATIONAL,
            citations=[{"title": "GU", "url": "https://www.gazzettaufficiale.it/z"}],
            status=EditorialPostStatus.PUBLISHED,
            created_by="editor",
            reviewed_by="reviewer",
            published_at=NOW,
            created_at=NOW,
            classification_code="economia",
            blocks={"sommario": "Economia."},
        )
        session.add_all([published, pending, unrelated])
        session.flush()
        session.add(
            TopicEditorialPostLink(topic_id=topic.id, editorial_post_id=published.id)
        )
        session.add(
            TopicEditorialPostLink(topic_id=topic.id, editorial_post_id=pending.id)
        )
        ids = {
            "politician_id": politician.id,
            "other_id": other.id,
            "party_id": party.id,
            "topic_slug": topic.slug,
            "published_id": published.id,
            "pending_id": pending.id,
            "unrelated_id": unrelated.id,
        }
    settings = Settings(
        database_url=url,
        raw_storage_path=tmp_path / "raw",
        admin_api_key="follows-admin-key-not-secret",
        session_secret="follows-session-secret-32chars-min!!",
    )
    with TestClient(create_app(settings)) as client:
        yield client, factory, ids
    engine.dispose()


def _register(client, email: str = "reader@example.com") -> None:
    response = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text


def test_follow_persist_and_duplicate(world):
    client, factory, ids = world
    _register(client)
    created = client.put(
        "/auth/follows",
        json={"target_type": "politician", "target_key": str(ids["politician_id"])},
    )
    assert created.status_code == 200, created.text
    assert created.json()["politicians"][0]["id"] == ids["politician_id"]
    again = client.put(
        "/auth/follows",
        json={"target_type": "politician", "target_key": str(ids["politician_id"])},
    )
    assert again.status_code == 409
    with factory() as session:
        rows = list(session.scalars(select(CivicFollow)))
        assert len(rows) == 1
        assert rows[0].target_type == "politician"


def test_cross_user_and_anonymous_access(world):
    client, _factory, ids = world
    assert client.get("/auth/follows").status_code == 401
    assert client.get("/feed/following").status_code == 401
    _register(client, "one@example.com")
    client.put(
        "/auth/follows",
        json={"target_type": "topic", "target_key": ids["topic_slug"]},
    )
    client.post("/auth/logout")
    _register(client, "two@example.com")
    mine = client.get("/auth/follows").json()
    assert mine["topics"] == []
    assert mine["politicians"] == []
    # Cannot delete another user's follow by guessing — own empty set 404s.
    missing = client.delete(f"/auth/follows/topic/{ids['topic_slug']}")
    assert missing.status_code == 404


def test_following_feed_excludes_unpublished_and_unrelated(world):
    client, _factory, ids = world
    _register(client)
    client.put(
        "/auth/follows",
        json={"target_type": "topic", "target_key": ids["topic_slug"]},
    )
    page = client.get("/feed/following").json()
    keys = [item["key"] for item in page["items"]]
    assert f"editorial-{ids['published_id']}" in keys
    assert f"editorial-{ids['pending_id']}" not in keys
    assert f"editorial-{ids['unrelated_id']}" not in keys
    # Public feed still lists unrelated published news.
    public = client.get("/feed", params={"redazione": "true"}).json()
    public_keys = [item["key"] for item in public["items"]]
    assert f"editorial-{ids['unrelated_id']}" in public_keys


def test_profile_syncs_followed_topic_slugs(world):
    client, factory, ids = world
    _register(client)
    updated = client.put(
        "/auth/profile",
        json={
            "display_name": "Giulia",
            "followed_topic_slugs": [ids["topic_slug"]],
            "favorites": [{"id": str(ids["politician_id"]), "name": "Mario Esempio"}],
        },
    )
    assert updated.status_code == 200, updated.text
    profile = updated.json()["profile"]
    assert ids["topic_slug"] in profile["followed_topic_slugs"]
    assert profile["favorites"][0]["id"] == str(ids["politician_id"])
    with factory() as session:
        kinds = {
            (row.target_type, row.target_key)
            for row in session.scalars(select(CivicFollow))
        }
        assert ("topic", ids["topic_slug"]) in kinds
        assert ("politician", str(ids["politician_id"])) in kinds


def test_unfollow_and_empty_following_feed(world):
    client, _factory, ids = world
    _register(client)
    client.put(
        "/auth/follows",
        json={"target_type": "party", "target_key": str(ids["party_id"])},
    )
    removed = client.delete(f"/auth/follows/party/{ids['party_id']}")
    assert removed.status_code == 200
    assert removed.json()["parties"] == []
    empty = client.get("/feed/following").json()
    assert empty["items"] == []
    assert empty["has_more"] is False
