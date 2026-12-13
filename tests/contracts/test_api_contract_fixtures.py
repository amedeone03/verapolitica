"""Milestone 0: synthetic API contract fixtures validate against public schemas."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.app.schemas.api_contracts import (
    AskResponse,
    CivicProfileContract,
    ContractFixtureManifest,
    NewsDetail,
    NewsList,
    ParliamentaryActDetail,
    ParliamentaryActList,
    TopicDetail,
    TopicList,
    TopicTimelinePage,
    TrendingTopicsPage,
)
from backend.app.schemas.feed import FeedPage

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "data" / "fixtures" / "api_contracts"

SCHEMA_BY_NAME = {
    "TopicList": TopicList,
    "TopicDetail": TopicDetail,
    "TopicTimelinePage": TopicTimelinePage,
    "TrendingTopicsPage": TrendingTopicsPage,
    "ParliamentaryActList": ParliamentaryActList,
    "ParliamentaryActDetail": ParliamentaryActDetail,
    "NewsList": NewsList,
    "NewsDetail": NewsDetail,
    "AskResponse": AskResponse,
    "CivicProfileContract": CivicProfileContract,
    "FeedPage": FeedPage,
}

FORBIDDEN_PUBLIC_KEYS = frozenset(
    {
        "review_note",
        "raw_document_id",
        "admin_api_key",
        "password_hash",
        "draft_status",
        "pending_review",
    }
)


def _load(relative: str) -> object:
    path = FIXTURES / relative
    return json.loads(path.read_text(encoding="utf-8"))


def test_manifest_lists_readable_fixtures():
    manifest = ContractFixtureManifest.model_validate(_load("manifest.json"))
    assert manifest.version.startswith("api-contracts/")
    for entry in manifest.fixtures:
        path = FIXTURES / entry["path"]
        assert path.is_file(), path
        assert entry["schema"] in SCHEMA_BY_NAME


@pytest.mark.parametrize(
    "relative,schema_name",
    [
        ("topics/list.json", "TopicList"),
        ("topics/list_empty.json", "TopicList"),
        ("topics/superbollo_detail.json", "TopicDetail"),
        ("topics/superbollo_timeline.json", "TopicTimelinePage"),
        ("topics/superbollo_timeline_empty.json", "TopicTimelinePage"),
        ("trending/window_7d.json", "TrendingTopicsPage"),
        ("trending/empty.json", "TrendingTopicsPage"),
        ("acts/list.json", "ParliamentaryActList"),
        ("acts/detail_101.json", "ParliamentaryActDetail"),
        ("news/list.json", "NewsList"),
        ("news/detail_501.json", "NewsDetail"),
        ("news/detail_502_no_acts.json", "NewsDetail"),
        ("ask/response_published.json", "AskResponse"),
        ("ask/response_fallback.json", "AskResponse"),
        ("profile/me.json", "CivicProfileContract"),
        ("profile/me_minimal.json", "CivicProfileContract"),
        ("feed/page_sample.json", "FeedPage"),
    ],
)
def test_each_fixture_matches_schema(relative: str, schema_name: str):
    payload = _load(relative)
    model = SCHEMA_BY_NAME[schema_name].model_validate(payload)
    dumped = model.model_dump(mode="json")
    _assert_no_forbidden_keys(dumped)


def _assert_no_forbidden_keys(value: object) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            assert key not in FORBIDDEN_PUBLIC_KEYS, key
            _assert_no_forbidden_keys(child)
    elif isinstance(value, list):
        for child in value:
            _assert_no_forbidden_keys(child)


def test_superbollo_cross_entity_references():
    detail = TopicDetail.model_validate(_load("topics/superbollo_detail.json"))
    timeline = TopicTimelinePage.model_validate(_load("topics/superbollo_timeline.json"))
    news_list = NewsList.model_validate(_load("news/list.json"))
    act = ParliamentaryActDetail.model_validate(_load("acts/detail_101.json"))
    news_by_id = {item.id: item for item in news_list.items}
    acts_list = ParliamentaryActList.model_validate(_load("acts/list.json"))
    act_ids = {item.id for item in acts_list.items}

    assert detail.slug == timeline.topic.slug == "superbollo"
    assert set(detail.related_news_ids) <= set(news_by_id)
    assert set(detail.related_act_ids) <= act_ids
    assert act.id in detail.related_act_ids
    assert "superbollo" in act.related_topic_slugs

    for event in timeline.items:
        if event.news_id is not None:
            assert event.news_id in news_by_id
        if event.act_id is not None:
            assert event.act_id in act_ids

    rich = NewsDetail.model_validate(_load("news/detail_501.json"))
    bare = NewsDetail.model_validate(_load("news/detail_502_no_acts.json"))
    assert rich.linked_act_ids == (101,)
    assert {item.id for item in rich.linked_acts} == {101}
    assert bare.linked_act_ids == ()
    assert bare.linked_acts == ()
    assert "superbollo" in rich.topic_slugs


def test_ask_fallback_fixture_is_explicit():
    response = AskResponse.model_validate(_load("ask/response_fallback.json"))
    assert response.fallback is True
    assert response.generated_by_ai is False
    assert response.results == ()
    assert response.sources == ()


def test_empty_collection_fixtures():
    assert TopicList.model_validate(_load("topics/list_empty.json")).items == ()
    assert TrendingTopicsPage.model_validate(_load("trending/empty.json")).items == ()
    empty_timeline = TopicTimelinePage.model_validate(
        _load("topics/superbollo_timeline_empty.json")
    )
    assert empty_timeline.topic.slug == "superbollo"
    assert empty_timeline.items == ()


def test_error_fixture_is_public_detail_only():
    payload = _load("errors/not_found.json")
    assert payload == {"detail": "published post not found"}


def test_profile_follow_slugs_point_at_known_topics_when_present():
    topics = {item.slug for item in TopicList.model_validate(_load("topics/list.json")).items}
    me = CivicProfileContract.model_validate(_load("profile/me.json"))
    assert set(me.followed_topic_slugs) <= topics
