"""Parliamentary acts and votes spine.

Revision ID: i6c3d0e95f12
Revises: h5b2c9d84e01
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "i6c3d0e95f12"
down_revision: Union[str, Sequence[str], None] = "h5b2c9d84e01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "parliamentary_acts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "proposal_id",
            sa.Integer(),
            sa.ForeignKey("proposals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chamber", sa.String(length=32), nullable=False),
        sa.Column("official_identifier", sa.String(length=1000), nullable=False),
        sa.Column("display_identifier", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=1000), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("stage_label", sa.String(length=300), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=True),
        sa.Column("official_url", sa.Text(), nullable=False),
        sa.Column("legislature", sa.Integer(), nullable=True),
        sa.Column(
            "source_id",
            sa.Integer(),
            sa.ForeignKey("sources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "raw_document_id",
            sa.Integer(),
            sa.ForeignKey("raw_documents.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "source_id",
            "official_identifier",
            name="uq_parliamentary_act_source_identity",
        ),
        sa.UniqueConstraint("proposal_id", name="uq_parliamentary_act_proposal"),
    )
    op.create_index("ix_parliamentary_acts_proposal_id", "parliamentary_acts", ["proposal_id"])
    op.create_index("ix_parliamentary_acts_chamber", "parliamentary_acts", ["chamber"])
    op.create_index("ix_parliamentary_acts_status", "parliamentary_acts", ["status"])
    op.create_index("ix_parliamentary_acts_source_id", "parliamentary_acts", ["source_id"])
    op.create_index(
        "ix_parliamentary_acts_raw_document_id", "parliamentary_acts", ["raw_document_id"]
    )
    op.create_index("ix_parliamentary_acts_updated_on", "parliamentary_acts", ["updated_on"])

    op.create_table(
        "parliamentary_votes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "act_id",
            sa.Integer(),
            sa.ForeignKey("parliamentary_acts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("chamber", sa.String(length=32), nullable=False),
        sa.Column("official_identifier", sa.String(length=1000), nullable=False),
        sa.Column("act_official_identifier", sa.String(length=1000), nullable=True),
        sa.Column("title", sa.String(length=1000), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("vote_date", sa.Date(), nullable=True),
        sa.Column("favorevoli", sa.Integer(), nullable=True),
        sa.Column("contrari", sa.Integer(), nullable=True),
        sa.Column("astenuti", sa.Integer(), nullable=True),
        sa.Column("presenti", sa.Integer(), nullable=True),
        sa.Column("approved", sa.Boolean(), nullable=True),
        sa.Column("final_vote", sa.Boolean(), nullable=True),
        sa.Column("official_url", sa.Text(), nullable=True),
        sa.Column(
            "source_id",
            sa.Integer(),
            sa.ForeignKey("sources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "raw_document_id",
            sa.Integer(),
            sa.ForeignKey("raw_documents.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "source_id",
            "official_identifier",
            name="uq_parliamentary_vote_source_identity",
        ),
    )
    op.create_index("ix_parliamentary_votes_act_id", "parliamentary_votes", ["act_id"])
    op.create_index("ix_parliamentary_votes_chamber", "parliamentary_votes", ["chamber"])
    op.create_index(
        "ix_parliamentary_votes_act_official_identifier",
        "parliamentary_votes",
        ["act_official_identifier"],
    )
    op.create_index("ix_parliamentary_votes_vote_date", "parliamentary_votes", ["vote_date"])
    op.create_index("ix_parliamentary_votes_source_id", "parliamentary_votes", ["source_id"])
    op.create_index(
        "ix_parliamentary_votes_raw_document_id", "parliamentary_votes", ["raw_document_id"]
    )


def downgrade() -> None:
    op.drop_table("parliamentary_votes")
    op.drop_table("parliamentary_acts")
