"""Explicit editorial post ↔ parliamentary act associations.

Public act identity is ``Proposal.id`` (same as ``GET /acts/{id}``). Links are
writable only on pending drafts; published posts stay immutable.
"""

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import Base


class EditorialPostActLink(Base):
    __tablename__ = "editorial_post_act_links"
    __table_args__ = (
        UniqueConstraint(
            "editorial_post_id",
            "proposal_id",
            name="uq_editorial_post_act_link",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    editorial_post_id: Mapped[int] = mapped_column(
        ForeignKey("editorial_posts.id", ondelete="CASCADE"), index=True
    )
    proposal_id: Mapped[int] = mapped_column(
        ForeignKey("proposals.id", ondelete="CASCADE"), index=True
    )
