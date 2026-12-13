"""Public read projection for editorially approved parliamentary acts."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import (
    EditorialPost,
    EditorialPostStatus,
    ParliamentaryAct,
    Proposal,
    ProposalSourceIdentifier,
    ProposalStatusEvent,
    Topic,
    TopicEditorialPostLink,
    TopicProposalLink,
)
from backend.app.schemas.api_contracts import (
    CitationRef,
    ParliamentaryActDetail,
    ParliamentaryActList,
    ParliamentaryActSummary,
    ParliamentaryChamber,
)
from backend.app.services.parliamentary_act_service import ACT_PROPOSAL_TYPES


def public_https_url(url: str | None) -> str | None:
    """Prefer https for public citations; upgrade known official http hosts."""

    if not url:
        return None
    if url.startswith("https://"):
        return url
    if url.startswith("http://dati.camera.it/") or url.startswith("http://dati.senato.it/"):
        return "https://" + url.removeprefix("http://")
    return None


class PublicParliamentaryActService:
    """Expose only published legislative/government acts (never promises/drafts)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def list(self, *, offset: int, limit: int) -> ParliamentaryActList:
        rows = list(
            self.session.execute(
                select(Proposal, ParliamentaryAct)
                .outerjoin(
                    ParliamentaryAct, ParliamentaryAct.proposal_id == Proposal.id
                )
                .where(
                    Proposal.published_at.is_not(None),
                    Proposal.proposal_type.in_(tuple(ACT_PROPOSAL_TYPES)),
                )
                .order_by(
                    Proposal.introduced_at.desc(),
                    Proposal.published_at.desc(),
                    Proposal.id.desc(),
                )
                .offset(offset)
                .limit(limit + 1)
            )
        )
        has_more = len(rows) > limit
        page = rows[:limit]
        return ParliamentaryActList(
            items=tuple(self._summary(proposal, act) for proposal, act in page),
            offset=offset,
            limit=limit,
            has_more=has_more,
        )

    def get(self, act_id: int) -> ParliamentaryActDetail | None:
        row = self.session.execute(
            select(Proposal, ParliamentaryAct)
            .outerjoin(ParliamentaryAct, ParliamentaryAct.proposal_id == Proposal.id)
            .where(
                Proposal.id == act_id,
                Proposal.published_at.is_not(None),
                Proposal.proposal_type.in_(tuple(ACT_PROPOSAL_TYPES)),
            )
        ).one_or_none()
        if row is None:
            return None
        proposal, act = row
        summary = self._summary(proposal, act)
        topic_slugs = tuple(
            self.session.scalars(
                select(Topic.slug)
                .join(TopicProposalLink, TopicProposalLink.topic_id == Topic.id)
                .where(TopicProposalLink.proposal_id == proposal.id)
                .order_by(Topic.slug.asc())
            )
        )
        news_ids = tuple(
            self.session.scalars(
                select(EditorialPost.id)
                .join(
                    TopicEditorialPostLink,
                    TopicEditorialPostLink.editorial_post_id == EditorialPost.id,
                )
                .join(
                    TopicProposalLink,
                    TopicProposalLink.topic_id == TopicEditorialPostLink.topic_id,
                )
                .where(
                    TopicProposalLink.proposal_id == proposal.id,
                    EditorialPost.status == EditorialPostStatus.PUBLISHED,
                    EditorialPost.published_at.is_not(None),
                )
                .order_by(EditorialPost.id.asc())
                .distinct()
            )
        )
        return ParliamentaryActDetail(
            **summary.model_dump(),
            summary=act.summary if act is not None else proposal.summary,
            citations=self._citations(proposal, act),
            related_topic_slugs=topic_slugs,
            related_news_ids=news_ids,
        )

    def _summary(
        self, proposal: Proposal, act: ParliamentaryAct | None
    ) -> ParliamentaryActSummary:
        if act is not None:
            chamber = ParliamentaryChamber(act.chamber.value)
            official_identifier = act.display_identifier
            stage_label = act.stage_label
            official_url = public_https_url(act.official_url)
            updated_on = act.updated_on
            status = act.status or proposal.current_status
            title = act.title
        else:
            chamber = self._chamber_from_proposal(proposal)
            official_identifier = self._identifier_from_proposal(proposal)
            stage_label = self._stage_from_proposal(proposal)
            official_url = self._url_from_proposal(proposal)
            updated_on = proposal.introduced_at
            status = proposal.current_status
            title = proposal.canonical_title
        return ParliamentaryActSummary(
            id=proposal.id,
            chamber=chamber,
            official_identifier=official_identifier,
            title=title,
            stage_label=stage_label,
            status=status,
            official_url=official_url,
            updated_on=updated_on,
        )

    def _citations(
        self, proposal: Proposal, act: ParliamentaryAct | None
    ) -> tuple[CitationRef, ...]:
        citations: list[CitationRef] = []
        if act is not None:
            url = public_https_url(act.official_url)
            if url:
                citations.append(
                    CitationRef(
                        title=act.stage_label or "Fonte ufficiale",
                        url=url,
                        excerpt=None,
                    )
                )
        else:
            for identifier in self.session.scalars(
                select(ProposalSourceIdentifier)
                .where(ProposalSourceIdentifier.proposal_id == proposal.id)
                .order_by(ProposalSourceIdentifier.id.asc())
            ):
                url = public_https_url(identifier.source_url)
                if url:
                    citations.append(
                        CitationRef(
                            title="Fonte ufficiale",
                            url=url,
                            excerpt=None,
                        )
                    )
                    break
        return tuple(citations)

    def _chamber_from_proposal(self, proposal: Proposal) -> ParliamentaryChamber:
        identifier = self.session.scalar(
            select(ProposalSourceIdentifier)
            .where(ProposalSourceIdentifier.proposal_id == proposal.id)
            .order_by(ProposalSourceIdentifier.id.asc())
            .limit(1)
        )
        if identifier is None:
            return ParliamentaryChamber.BICAMERAL
        url = identifier.source_url.casefold()
        if "camera.it" in url:
            return ParliamentaryChamber.CAMERA
        if "senato.it" in url:
            return ParliamentaryChamber.SENATO
        return ParliamentaryChamber.BICAMERAL

    def _identifier_from_proposal(self, proposal: Proposal) -> str:
        identifier = self.session.scalar(
            select(ProposalSourceIdentifier)
            .where(ProposalSourceIdentifier.proposal_id == proposal.id)
            .order_by(ProposalSourceIdentifier.id.asc())
            .limit(1)
        )
        if identifier is None:
            return str(proposal.id)
        return identifier.official_identifier[-200:]

    def _stage_from_proposal(self, proposal: Proposal) -> str:
        event = self.session.scalar(
            select(ProposalStatusEvent)
            .where(ProposalStatusEvent.proposal_id == proposal.id)
            .order_by(
                ProposalStatusEvent.effective_at.desc(),
                ProposalStatusEvent.id.desc(),
            )
            .limit(1)
        )
        if event is not None and event.source_status_label:
            return event.source_status_label[:300]
        if proposal.current_status is not None:
            return proposal.current_status.value
        return "unknown"

    def _url_from_proposal(self, proposal: Proposal) -> str | None:
        identifier = self.session.scalar(
            select(ProposalSourceIdentifier)
            .where(ProposalSourceIdentifier.proposal_id == proposal.id)
            .order_by(ProposalSourceIdentifier.id.asc())
            .limit(1)
        )
        if identifier is None:
            return None
        return public_https_url(identifier.source_url)
