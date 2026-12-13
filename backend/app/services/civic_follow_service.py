"""Explicit citizen follows (politicians, parties, topics). Ownership-scoped."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models import PoliticalParty, Politician, Topic
from backend.app.models.civic_account import (
    FOLLOW_TARGET_TYPES,
    CivicAccount,
    CivicFollow,
    utc_now,
)

MAX_FOLLOWS_PER_TYPE = 24
_TOPIC_SLUG = re.compile(r"^[a-z][a-z0-9-]{0,79}$")
_DIGIT_KEY = re.compile(r"^\d{1,9}$")


class FollowError(Exception):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class FollowNotFound(FollowError):
    def __init__(self, message: str = "follow not found") -> None:
        super().__init__(message, status_code=404)


class FollowConflict(FollowError):
    def __init__(self, message: str = "already following") -> None:
        super().__init__(message, status_code=409)


@dataclass(frozen=True, slots=True)
class FollowSet:
    politicians: tuple[int, ...]
    parties: tuple[int, ...]
    topics: tuple[str, ...]

    @property
    def empty(self) -> bool:
        return not (self.politicians or self.parties or self.topics)


def _normalize_type(value: str) -> str:
    cleaned = value.strip().casefold()
    if cleaned not in FOLLOW_TARGET_TYPES:
        raise FollowError(f"unsupported follow type {value!r}")
    return cleaned


def _normalize_key(target_type: str, value: str) -> str:
    raw = value.strip()
    if target_type == "topic":
        key = raw.casefold()
        if not _TOPIC_SLUG.fullmatch(key):
            raise FollowError("invalid topic slug")
        return key
    if not _DIGIT_KEY.fullmatch(raw):
        raise FollowError(f"invalid {target_type} id")
    return str(int(raw))


class CivicFollowService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.session_factory = session_factory

    def list_follows(self, account_id: int) -> dict[str, Any]:
        with self.session_factory() as session:
            self._require_account(session, account_id)
            rows = list(
                session.scalars(
                    select(CivicFollow)
                    .where(CivicFollow.account_id == account_id)
                    .order_by(CivicFollow.target_type.asc(), CivicFollow.target_key.asc())
                )
            )
            return self._payload(session, rows)

    def follow_set(self, account_id: int) -> FollowSet:
        with self.session_factory() as session:
            self._require_account(session, account_id)
            return self._follow_set(session, account_id)

    def follow(self, account_id: int, *, target_type: str, target_key: str) -> dict[str, Any]:
        kind = _normalize_type(target_type)
        key = _normalize_key(kind, target_key)
        with self.session_factory.begin() as session:
            self._require_account(session, account_id)
            self._validate_target(session, kind, key)
            existing = session.scalar(
                select(CivicFollow).where(
                    CivicFollow.account_id == account_id,
                    CivicFollow.target_type == kind,
                    CivicFollow.target_key == key,
                )
            )
            if existing is not None:
                raise FollowConflict()
            count = len(
                list(
                    session.scalars(
                        select(CivicFollow).where(
                            CivicFollow.account_id == account_id,
                            CivicFollow.target_type == kind,
                        )
                    )
                )
            )
            if count >= MAX_FOLLOWS_PER_TYPE:
                raise FollowError(
                    f"at most {MAX_FOLLOWS_PER_TYPE} {kind} follows allowed",
                    status_code=422,
                )
            session.add(
                CivicFollow(
                    account_id=account_id,
                    target_type=kind,
                    target_key=key,
                    created_at=utc_now(),
                )
            )
            try:
                session.flush()
            except IntegrityError as exc:
                raise FollowConflict() from exc
            self._mirror_into_profile(session, account_id)
            rows = list(
                session.scalars(
                    select(CivicFollow)
                    .where(CivicFollow.account_id == account_id)
                    .order_by(CivicFollow.target_type.asc(), CivicFollow.target_key.asc())
                )
            )
            return self._payload(session, rows)

    def unfollow(self, account_id: int, *, target_type: str, target_key: str) -> dict[str, Any]:
        kind = _normalize_type(target_type)
        key = _normalize_key(kind, target_key)
        with self.session_factory.begin() as session:
            self._require_account(session, account_id)
            row = session.scalar(
                select(CivicFollow).where(
                    CivicFollow.account_id == account_id,
                    CivicFollow.target_type == kind,
                    CivicFollow.target_key == key,
                )
            )
            if row is None:
                raise FollowNotFound()
            session.delete(row)
            session.flush()
            self._mirror_into_profile(session, account_id)
            rows = list(
                session.scalars(
                    select(CivicFollow)
                    .where(CivicFollow.account_id == account_id)
                    .order_by(CivicFollow.target_type.asc(), CivicFollow.target_key.asc())
                )
            )
            return self._payload(session, rows)

    def sync_from_profile_bag(self, account_id: int, profile: dict[str, Any]) -> None:
        """Replace follow rows from profile favorites/parties/followed_topic_slugs."""

        politicians = []
        for item in profile.get("favorites") or []:
            if isinstance(item, dict) and str(item.get("id") or "").isdigit():
                politicians.append(str(int(item["id"])))
        parties = []
        for item in profile.get("parties") or []:
            if isinstance(item, dict):
                try:
                    parties.append(str(int(item["id"])))
                except (TypeError, ValueError):
                    continue
        topics = []
        for slug in profile.get("followed_topic_slugs") or []:
            text = str(slug or "").strip().casefold()
            if _TOPIC_SLUG.fullmatch(text):
                topics.append(text)

        with self.session_factory.begin() as session:
            self._require_account(session, account_id)
            for row in list(
                session.scalars(
                    select(CivicFollow).where(CivicFollow.account_id == account_id)
                )
            ):
                session.delete(row)
            session.flush()
            for key in politicians[:MAX_FOLLOWS_PER_TYPE]:
                if session.get(Politician, int(key)) is None:
                    continue
                session.add(
                    CivicFollow(
                        account_id=account_id,
                        target_type="politician",
                        target_key=key,
                    )
                )
            for key in parties[:MAX_FOLLOWS_PER_TYPE]:
                if session.get(PoliticalParty, int(key)) is None:
                    continue
                session.add(
                    CivicFollow(
                        account_id=account_id, target_type="party", target_key=key
                    )
                )
            for key in topics[:MAX_FOLLOWS_PER_TYPE]:
                if session.scalar(select(Topic.id).where(Topic.slug == key)) is None:
                    continue
                session.add(
                    CivicFollow(
                        account_id=account_id, target_type="topic", target_key=key
                    )
                )
            session.flush()

    def overlay_profile(self, account_id: int, profile: dict[str, Any]) -> dict[str, Any]:
        """Attach followed_topic_slugs (and keep favorites/parties aligned)."""

        payload = self.list_follows(account_id)
        out = dict(profile)
        out["followed_topic_slugs"] = [
            item["slug"] for item in payload["topics"]
        ]
        if payload["politicians"]:
            out["favorites"] = [
                {"id": str(item["id"]), "name": item["name"]}
                for item in payload["politicians"]
            ]
        if payload["parties"]:
            out["parties"] = [
                {
                    "id": item["id"],
                    "name": item["name"],
                    "abbreviation": item.get("abbreviation"),
                }
                for item in payload["parties"]
            ]
        return out

    def _follow_set(self, session: Session, account_id: int) -> FollowSet:
        rows = list(
            session.scalars(
                select(CivicFollow).where(CivicFollow.account_id == account_id)
            )
        )
        politicians = tuple(
            sorted(int(row.target_key) for row in rows if row.target_type == "politician")
        )
        parties = tuple(
            sorted(int(row.target_key) for row in rows if row.target_type == "party")
        )
        topics = tuple(
            sorted(row.target_key for row in rows if row.target_type == "topic")
        )
        return FollowSet(politicians=politicians, parties=parties, topics=topics)

    def _mirror_into_profile(self, session: Session, account_id: int) -> None:
        account = session.get(CivicAccount, account_id)
        if account is None:
            return
        payload = self._payload(
            session,
            list(
                session.scalars(
                    select(CivicFollow).where(CivicFollow.account_id == account_id)
                )
            ),
        )
        bag = dict(account.profile_json or {})
        bag["favorites"] = [
            {"id": str(item["id"]), "name": item["name"]}
            for item in payload["politicians"]
        ]
        bag["parties"] = [
            {
                "id": item["id"],
                "name": item["name"],
                "abbreviation": item.get("abbreviation"),
            }
            for item in payload["parties"]
        ]
        bag["followed_topic_slugs"] = [item["slug"] for item in payload["topics"]]
        account.profile_json = bag
        account.updated_at = utc_now()

    def _payload(self, session: Session, rows: list[CivicFollow]) -> dict[str, Any]:
        politician_ids = [
            int(row.target_key) for row in rows if row.target_type == "politician"
        ]
        party_ids = [int(row.target_key) for row in rows if row.target_type == "party"]
        topic_slugs = [row.target_key for row in rows if row.target_type == "topic"]
        names: dict[int, str] = {}
        if politician_ids:
            for row in session.scalars(
                select(Politician).where(Politician.id.in_(politician_ids))
            ):
                names[row.id] = f"{row.canonical_given_name} {row.canonical_family_name}".strip()
        parties: dict[int, PoliticalParty] = {}
        if party_ids:
            for row in session.scalars(
                select(PoliticalParty).where(PoliticalParty.id.in_(party_ids))
            ):
                parties[row.id] = row
        topics: dict[str, Topic] = {}
        if topic_slugs:
            for row in session.scalars(select(Topic).where(Topic.slug.in_(topic_slugs))):
                topics[row.slug] = row
        return {
            "politicians": [
                {"id": pid, "name": names.get(pid, str(pid))}
                for pid in sorted(politician_ids)
            ],
            "parties": [
                {
                    "id": pid,
                    "name": parties[pid].canonical_name if pid in parties else str(pid),
                    "abbreviation": (
                        parties[pid].abbreviation if pid in parties else None
                    ),
                }
                for pid in sorted(party_ids)
            ],
            "topics": [
                {
                    "slug": slug,
                    "title": topics[slug].title if slug in topics else slug,
                }
                for slug in sorted(topic_slugs)
            ],
        }

    @staticmethod
    def _require_account(session: Session, account_id: int) -> CivicAccount:
        account = session.get(CivicAccount, account_id)
        if account is None:
            raise FollowError("accesso non valido", status_code=401)
        return account

    @staticmethod
    def _validate_target(session: Session, kind: str, key: str) -> None:
        if kind == "politician":
            if session.get(Politician, int(key)) is None:
                raise FollowNotFound("politician not found")
            return
        if kind == "party":
            if session.get(PoliticalParty, int(key)) is None:
                raise FollowNotFound("party not found")
            return
        topic = session.scalar(select(Topic).where(Topic.slug == key))
        if topic is None:
            raise FollowNotFound("topic not found")
