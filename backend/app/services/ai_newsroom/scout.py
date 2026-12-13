"""Scout: retrieve a bounded bundle of published facts and evidence."""

from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.text import normalize_search_text, search_tokens
from backend.app.models import (
    NEWS_CLASSIFICATIONS,
    ParliamentaryAct,
    PledgeAssessment,
    Proposal,
    ProposalType,
    Topic,
    TopicProposalLink,
)
from backend.app.services.ai_newsroom.types import (
    EvidenceAct,
    EvidenceBundle,
    EvidenceCitation,
    EvidenceTopic,
)
from backend.app.services.parliamentary_act_service import ACT_PROPOSAL_TYPES
from backend.app.services.public_parliamentary_act_service import public_https_url

MAX_CITATIONS = 12
MAX_ACTS = 8
MAX_TOPICS = 8
# Reject weak single-token excerpt hits (e.g. bare «attesa» in unrelated pledges).
MIN_RELEVANCE = 10
PHRASE_TITLE = 100
PHRASE_CORE = 24
PHRASE_EXCERPT = 8
TOKEN_CORE = 5
TOKEN_EXCERPT = 1
RELATIONSHIP_BONUS = 40


class ScoutError(RuntimeError):
    pass


def _https_only(url: str | None) -> str | None:
    cleaned = public_https_url(url)
    if not cleaned or not cleaned.startswith("https://"):
        return None
    return cleaned


def _phrases(normalized_query: str) -> tuple[str, ...]:
    """Exact query plus contiguous bigrams/trigrams; longest first."""

    tokens = list(search_tokens(normalized_query))
    phrases: list[str] = []
    if normalized_query:
        phrases.append(normalized_query)
    for width in (3, 2):
        if len(tokens) < width:
            continue
        for start in range(0, len(tokens) - width + 1):
            phrases.append(" ".join(tokens[start : start + width]))
    # Preserve order, drop duplicates / single-token "phrases".
    out: list[str] = []
    seen: set[str] = set()
    for phrase in phrases:
        if " " not in phrase:
            continue
        if phrase in seen:
            continue
        seen.add(phrase)
        out.append(phrase)
    return tuple(out)


def _contains_phrase(haystack: str, phrase: str) -> bool:
    if not phrase:
        return False
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", haystack) is not None


def _relevance(
    *,
    query: str,
    core: str,
    excerpt: str = "",
    linked: bool = False,
) -> int:
    """Score exact phrases and title/statement hits above weak excerpt tokens."""

    normalized_query = normalize_search_text(query)
    tokens = search_tokens(normalized_query)
    core_n = normalize_search_text(core)
    excerpt_n = normalize_search_text(excerpt)
    score = 0
    if linked:
        score += RELATIONSHIP_BONUS
    for phrase in _phrases(normalized_query):
        if _contains_phrase(core_n, phrase):
            score += PHRASE_TITLE if phrase == normalized_query else PHRASE_CORE
        elif _contains_phrase(excerpt_n, phrase):
            score += PHRASE_EXCERPT
    core_tokens = set(search_tokens(core_n))
    excerpt_tokens = set(search_tokens(excerpt_n))
    for token in tokens:
        if token in core_tokens:
            score += TOKEN_CORE
        elif token in excerpt_tokens:
            score += TOKEN_EXCERPT
    return score


class NewsroomScout:
    """Collect published pledges, acts and topics matching a manual topic query."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def gather(
        self,
        *,
        topic_query: str,
        politician_id: int | None = None,
        act_ids: tuple[int, ...] = (),
    ) -> EvidenceBundle:
        query = " ".join(topic_query.strip().split())
        if len(query) < 3:
            raise ScoutError("topic query is too short")

        citations: list[EvidenceCitation] = []
        acts: list[EvidenceAct] = []
        topics: list[EvidenceTopic] = []
        seen_urls: set[str] = set()
        seen_acts: set[int] = set()

        for topic in self._match_topics(query):
            topics.append(EvidenceTopic(slug=topic.slug, title=topic.title))
            if len(topics) >= MAX_TOPICS:
                break

        linked_proposal_ids = self._linked_proposal_ids([topic.slug for topic in topics])

        for proposal, assessment in self._match_pledges(
            query,
            politician_id=politician_id,
            linked_proposal_ids=linked_proposal_ids,
        ):
            url = _https_only(assessment.source_url)
            if url is None or url in seen_urls:
                continue
            seen_urls.add(url)
            citations.append(
                EvidenceCitation(
                    evidence_id=f"pledge:{proposal.id}:{assessment.id}",
                    title=proposal.canonical_title[:300],
                    url=url,
                    excerpt=(assessment.quoted_excerpt or "")[:600] or None,
                    kind="pledge_assessment",
                )
            )
            if len(citations) >= MAX_CITATIONS:
                break

        requested_acts = tuple(dict.fromkeys(act_ids))
        for proposal, act in self._match_acts(
            query,
            requested_ids=requested_acts,
            linked_proposal_ids=linked_proposal_ids,
        ):
            if proposal.id in seen_acts:
                continue
            seen_acts.add(proposal.id)
            acts.append(
                EvidenceAct(
                    act_id=proposal.id,
                    title=(act.title if act is not None else proposal.canonical_title)[:1000],
                    official_identifier=(
                        act.display_identifier if act is not None else None
                    ),
                    status=(
                        (act.status.value if act and act.status else None)
                        or (
                            proposal.current_status.value
                            if proposal.current_status
                            else None
                        )
                    ),
                )
            )
            url = None
            if act is not None:
                url = _https_only(act.official_url)
            if url and url not in seen_urls and len(citations) < MAX_CITATIONS:
                seen_urls.add(url)
                citations.append(
                    EvidenceCitation(
                        evidence_id=f"act:{proposal.id}",
                        title=acts[-1].title[:300],
                        url=url,
                        excerpt=None,
                        kind="parliamentary_act",
                    )
                )
            if len(acts) >= MAX_ACTS:
                break

        if not citations and not acts:
            raise ScoutError("insufficient published evidence for this topic")

        allowed = tuple(sorted(NEWS_CLASSIFICATIONS))
        fingerprint = self._fingerprint(
            query=query,
            citation_ids=[item.evidence_id for item in citations],
            act_ids=[item.act_id for item in acts],
            topic_slugs=[item.slug for item in topics],
            politician_id=politician_id,
        )
        return EvidenceBundle(
            topic_query=query,
            citations=tuple(citations),
            acts=tuple(acts),
            topics=tuple(topics),
            allowed_classification_codes=allowed,
            fingerprint=fingerprint,
        )

    def _linked_proposal_ids(self, topic_slugs: list[str]) -> set[int]:
        if not topic_slugs:
            return set()
        return set(
            self.session.scalars(
                select(TopicProposalLink.proposal_id)
                .join(Topic, Topic.id == TopicProposalLink.topic_id)
                .where(Topic.slug.in_(topic_slugs))
            )
        )

    def _match_topics(self, query: str) -> list[Topic]:
        rows = list(
            self.session.scalars(select(Topic).order_by(Topic.slug.asc()).limit(200))
        )
        scored: list[tuple[int, Topic]] = []
        for topic in rows:
            core = f"{topic.slug.replace('-', ' ')} {topic.title} {topic.summary or ''}"
            score = _relevance(query=query, core=core)
            # Slug equality / containment after normalize.
            slug_n = normalize_search_text(topic.slug.replace("-", " "))
            query_n = normalize_search_text(query)
            if slug_n and slug_n == query_n:
                score += PHRASE_TITLE
            elif slug_n and _contains_phrase(query_n, slug_n):
                score += PHRASE_CORE
            if score >= MIN_RELEVANCE:
                scored.append((score, topic))
        scored.sort(key=lambda item: (-item[0], item[1].slug))
        return [topic for _score, topic in scored[:MAX_TOPICS]]

    def _match_pledges(
        self,
        query: str,
        *,
        politician_id: int | None,
        linked_proposal_ids: set[int],
    ) -> list[tuple[Proposal, PledgeAssessment]]:
        stmt = (
            select(Proposal, PledgeAssessment)
            .join(PledgeAssessment, PledgeAssessment.proposal_id == Proposal.id)
            .where(
                Proposal.published_at.is_not(None),
                Proposal.proposal_type == ProposalType.EXPLICIT_PROMISE,
            )
            .order_by(PledgeAssessment.created_at.desc(), PledgeAssessment.id.desc())
            .limit(80)
        )
        rows = list(self.session.execute(stmt))
        matched: list[tuple[int, Proposal, PledgeAssessment]] = []
        for proposal, assessment in rows:
            if politician_id is not None:
                # Soft filter reserved; actor joins stay out of M7.1 scope.
                pass
            url = urlsplit(assessment.source_url or "")
            if url.scheme != "https":
                continue
            core = " ".join(
                part
                for part in (proposal.canonical_title, proposal.exact_statement or "")
                if part
            )
            excerpt = " ".join(
                part
                for part in (assessment.quoted_excerpt or "", assessment.rationale or "")
                if part
            )
            score = _relevance(
                query=query,
                core=core,
                excerpt=excerpt,
                linked=proposal.id in linked_proposal_ids,
            )
            if score < MIN_RELEVANCE:
                continue
            matched.append((score, proposal, assessment))
        matched.sort(key=lambda item: (-item[0], item[1].id))
        seen: set[int] = set()
        out: list[tuple[Proposal, PledgeAssessment]] = []
        for _score, proposal, assessment in matched:
            if proposal.id in seen:
                continue
            seen.add(proposal.id)
            out.append((proposal, assessment))
            if len(out) >= MAX_CITATIONS:
                break
        return out

    def _match_acts(
        self,
        query: str,
        *,
        requested_ids: tuple[int, ...],
        linked_proposal_ids: set[int],
    ) -> list[tuple[Proposal, ParliamentaryAct | None]]:
        out: list[tuple[Proposal, ParliamentaryAct | None]] = []
        scored: list[tuple[int, Proposal, ParliamentaryAct | None]] = []
        if requested_ids:
            for act_id in requested_ids:
                row = self.session.execute(
                    select(Proposal, ParliamentaryAct)
                    .outerjoin(
                        ParliamentaryAct, ParliamentaryAct.proposal_id == Proposal.id
                    )
                    .where(
                        Proposal.id == act_id,
                        Proposal.published_at.is_not(None),
                        Proposal.proposal_type.in_(tuple(ACT_PROPOSAL_TYPES)),
                    )
                ).one_or_none()
                if row is not None:
                    # Explicit --act-id is an authorized relationship.
                    out.append((row[0], row[1]))
        stmt = (
            select(Proposal, ParliamentaryAct)
            .outerjoin(ParliamentaryAct, ParliamentaryAct.proposal_id == Proposal.id)
            .where(
                Proposal.published_at.is_not(None),
                Proposal.proposal_type.in_(tuple(ACT_PROPOSAL_TYPES)),
            )
            .order_by(Proposal.published_at.desc(), Proposal.id.desc())
            .limit(60)
        )
        for proposal, act in self.session.execute(stmt):
            if any(existing.id == proposal.id for existing, _ in out):
                continue
            core = f"{proposal.canonical_title} {proposal.summary or ''}"
            if act is not None:
                core = f"{core} {act.title} {act.stage_label}"
            score = _relevance(
                query=query,
                core=core,
                linked=proposal.id in linked_proposal_ids,
            )
            if score < MIN_RELEVANCE:
                continue
            scored.append((score, proposal, act))
        scored.sort(key=lambda item: (-item[0], item[1].id))
        for _score, proposal, act in scored:
            out.append((proposal, act))
            if len(out) >= MAX_ACTS:
                break
        return out

    @staticmethod
    def _fingerprint(
        *,
        query: str,
        citation_ids: list[str],
        act_ids: list[int],
        topic_slugs: list[str],
        politician_id: int | None,
    ) -> str:
        payload = {
            "query": query.casefold(),
            "citations": sorted(citation_ids),
            "acts": sorted(act_ids),
            "topics": sorted(topic_slugs),
            "politician_id": politician_id,
        }
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        return digest
