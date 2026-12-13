"""Milestone 5: explicit news↔act links and verified act votes."""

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
    EditorialPostActLink,
    EditorialPostStatus,
    FeedScope,
    ParliamentaryAct,
    ParliamentaryChamber,
    ParliamentaryVote,
    Proposal,
    ProposalStatus,
    ProposalType,
    RawDocument,
    RawDocumentStatus,
    Source,
)
from backend.app.schemas.api_contracts import ParliamentaryActDetail
from backend.app.schemas.feed import FeedItem

NOW = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
ADMIN = "parliamentary-context-admin-key"


@pytest.fixture
def world(tmp_path):
    url = f"sqlite:///{tmp_path / 'm5.db'}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory.begin() as session:
        source = Source(
            key="camera-ddl",
            name="Camera dei Deputati",
            base_url="https://dati.camera.it",
        )
        session.add(source)
        session.flush()
        raw = RawDocument(
            source_id=source.id,
            retrieved_at=NOW,
            source_url="https://dati.camera.it/sparql",
            content_type="application/sparql-results+json",
            storage_key="raw/m5.json",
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

        published_act = Proposal(
            canonical_title="DDL fiscalità auto",
            proposal_type=ProposalType.LEGISLATIVE_PROPOSAL,
            current_status=ProposalStatus.UNDER_REVIEW,
            published_at=NOW,
            introduced_at=date(2026, 11, 1),
            summary="Atto pubblicato di prova.",
        )
        unpublished_act = Proposal(
            canonical_title="DDL non pubblicato",
            proposal_type=ProposalType.LEGISLATIVE_PROPOSAL,
            current_status=ProposalStatus.INTRODUCED,
            published_at=None,
        )
        promise = Proposal(
            canonical_title="Promessa non atto",
            exact_statement="Promessa",
            proposal_type=ProposalType.EXPLICIT_PROMISE,
            published_at=NOW,
        )
        session.add_all([published_act, unpublished_act, promise])
        session.flush()

        act_uri = "http://dati.camera.it/ocd/atto.rdf/fixture_m5_act"
        spine = ParliamentaryAct(
            proposal_id=published_act.id,
            chamber=ParliamentaryChamber.CAMERA,
            official_identifier=act_uri,
            display_identifier="fixture-m5-act",
            title=published_act.canonical_title,
            summary=published_act.summary,
            stage_label="in Commissione",
            status=ProposalStatus.UNDER_REVIEW,
            official_url="https://dati.camera.it/",
            legislature=19,
            source_id=source.id,
            raw_document_id=raw.id,
            source_url="https://dati.camera.it/sparql",
            retrieved_at=NOW,
            updated_on=date(2026, 12, 11),
        )
        session.add(spine)
        session.flush()

        matched_vote = ParliamentaryVote(
            act_id=spine.id,
            chamber=ParliamentaryChamber.CAMERA,
            official_identifier="http://dati.camera.it/ocd/votazione.rdf/fixture_m5_vote",
            act_official_identifier=act_uri,
            title="Voto finale di prova",
            vote_date=date(2026, 12, 10),
            favorevoli=200,
            contrari=100,
            astenuti=10,
            presenti=310,
            approved=True,
            final_vote=True,
            official_url="https://dati.camera.it/",
            source_id=source.id,
            raw_document_id=raw.id,
            source_url="https://dati.camera.it/sparql",
            retrieved_at=NOW,
        )
        mismatched_vote = ParliamentaryVote(
            act_id=None,
            chamber=ParliamentaryChamber.CAMERA,
            official_identifier="http://dati.camera.it/ocd/votazione.rdf/fixture_other",
            act_official_identifier="http://dati.camera.it/ocd/atto.rdf/other_act",
            title="Voto di un altro atto",
            vote_date=date(2026, 12, 9),
            source_id=source.id,
            raw_document_id=raw.id,
            source_url="https://dati.camera.it/sparql",
            retrieved_at=NOW,
        )
        # Same vote URI would be impossible (unique); duplicate identity via
        # second row with same act URI but different vote id is fine.
        session.add_all([matched_vote, mismatched_vote])

        published_news = EditorialPost(
            title="Notizia pubblicata senza atti ancora",
            body="Corpo della notizia pubblicata senza collegamenti parlamentari.",
            scope=FeedScope.NATIONAL,
            citations=[{"title": "Camera", "url": "https://dati.camera.it/"}],
            status=EditorialPostStatus.PUBLISHED,
            created_by="autore",
            reviewed_by="revisore",
            review_note="INTERNAL",
            published_at=NOW,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(published_news)
        session.flush()
        ids = {
            "published_act_id": published_act.id,
            "unpublished_act_id": unpublished_act.id,
            "promise_id": promise.id,
            "published_news_id": published_news.id,
            "matched_vote_id": matched_vote.id,
            "spine_id": spine.id,
            "act_uri": act_uri,
        }

    settings = Settings(
        database_url=url,
        raw_storage_path=tmp_path / "raw",
        admin_api_key=ADMIN,
    )
    with TestClient(create_app(settings)) as client:
        yield client, factory, ids
    engine.dispose()


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN}"}


def _draft_payload(**extra):
    body = {
        "title": "Manovra e collegamenti parlamentari",
        "body": "Testo di bozza abbastanza lungo per superare il minimo editoriale.",
        "scope": "national",
        "citations": [{"title": "Camera", "url": "https://dati.camera.it/"}],
        "author": "redattore",
    }
    body.update(extra)
    return body


def test_editor_can_link_published_acts_on_draft_only(world):
    client, factory, ids = world
    created = client.post(
        "/admin/editorial/posts",
        headers=_auth(),
        json=_draft_payload(linked_act_ids=[ids["published_act_id"]]),
    )
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["linked_act_ids"] == [ids["published_act_id"]]

    dup = client.post(
        "/admin/editorial/posts",
        headers=_auth(),
        json=_draft_payload(
            title="Bozza con linked_act_ids duplicati",
            linked_act_ids=[ids["published_act_id"], ids["published_act_id"]],
        ),
    )
    assert dup.status_code == 422

    bad = client.post(
        "/admin/editorial/posts",
        headers=_auth(),
        json=_draft_payload(
            title="Bozza con atti invalidi",
            linked_act_ids=[ids["unpublished_act_id"], ids["promise_id"]],
        ),
    )
    assert bad.status_code == 422

    published = client.post(
        f"/admin/editorial/posts/{payload['id']}/publish",
        headers=_auth(),
        json={"reviewer": "revisore"},
    )
    assert published.status_code == 200
    assert published.json()["linked_act_ids"] == [ids["published_act_id"]]

    blocked = client.put(
        f"/admin/editorial/posts/{payload['id']}",
        headers=_auth(),
        json=_draft_payload(linked_act_ids=[]),
    )
    assert blocked.status_code == 409

    with factory.begin() as session:
        # Direct mutation of links on a published post must not be exposed publicly
        # if somehow inserted; public read still requires published post + published act.
        session.add(
            EditorialPostActLink(
                editorial_post_id=ids["published_news_id"],
                proposal_id=ids["published_act_id"],
            )
        )

    detail = client.get(f"/feed/posts/{payload['id']}")
    assert detail.status_code == 200
    item = FeedItem.model_validate(detail.json())
    assert [act.id for act in item.linked_acts] == [ids["published_act_id"]]
    assert "INTERNAL" not in detail.text


def test_feed_post_linked_acts_empty_and_gates(world):
    client, _factory, ids = world
    empty = client.get(f"/feed/posts/{ids['published_news_id']}")
    assert empty.status_code == 200
    item = FeedItem.model_validate(empty.json())
    assert item.linked_acts == ()

    # Unpublished draft must not appear as a public post even with links.
    draft = client.post(
        "/admin/editorial/posts",
        headers=_auth(),
        json=_draft_payload(
            title="Bozza collegata ma non pubblica",
            linked_act_ids=[ids["published_act_id"]],
        ),
    ).json()
    assert client.get(f"/feed/posts/{draft['id']}").status_code == 404


def test_act_detail_linked_votes_by_official_identifier(world):
    client, factory, ids = world
    detail = client.get(f"/acts/{ids['published_act_id']}")
    assert detail.status_code == 200
    payload = ParliamentaryActDetail.model_validate(detail.json())
    assert [vote.id for vote in payload.linked_votes] == [ids["matched_vote_id"]]
    assert payload.linked_votes[0].official_identifier.endswith("fixture_m5_vote")

    # Act without spine → empty votes list.
    with factory.begin() as session:
        orphan = Proposal(
            canonical_title="Atto senza spine",
            proposal_type=ProposalType.GOVERNMENT_INITIATIVE,
            current_status=ProposalStatus.INTRODUCED,
            published_at=NOW,
            introduced_at=date(2026, 12, 1),
        )
        session.add(orphan)
        session.flush()
        orphan_id = orphan.id
    bare = client.get(f"/acts/{orphan_id}").json()
    ParliamentaryActDetail.model_validate(bare)
    assert bare["linked_votes"] == []
    assert bare["related_news_ids"] == []


def test_related_news_includes_explicit_links_not_drafts(world):
    client, factory, ids = world
    created = client.post(
        "/admin/editorial/posts",
        headers=_auth(),
        json=_draft_payload(linked_act_ids=[ids["published_act_id"]]),
    ).json()
    client.post(
        f"/admin/editorial/posts/{created['id']}/publish",
        headers=_auth(),
        json={"reviewer": "revisore"},
    )
    # Pending draft with same act must not leak into related_news_ids.
    client.post(
        "/admin/editorial/posts",
        headers=_auth(),
        json=_draft_payload(
            title="Bozza che non deve comparire sull'atto",
            linked_act_ids=[ids["published_act_id"]],
        ),
    )

    detail = client.get(f"/acts/{ids['published_act_id']}").json()
    assert created["id"] in detail["related_news_ids"]
    assert ids["published_news_id"] not in detail["related_news_ids"]
    leaked = str(detail)
    assert "Bozza che non deve comparire" not in leaked
    assert "INTERNAL" not in leaked

    # Identity mismatch: vote with wrong act_official_identifier stays out.
    with factory.begin() as session:
        vote = session.get(
            ParliamentaryVote,
            ids["matched_vote_id"],
        )
        assert vote is not None
        vote.act_official_identifier = "http://dati.camera.it/ocd/atto.rdf/wrong"
        vote.act_id = ids["spine_id"]
    filtered = client.get(f"/acts/{ids['published_act_id']}").json()
    assert filtered["linked_votes"] == []


def test_unauthorized_editorial_write_rejected(world):
    client, _factory, ids = world
    response = client.post(
        "/admin/editorial/posts",
        json=_draft_payload(linked_act_ids=[ids["published_act_id"]]),
    )
    assert response.status_code in {401, 403}
