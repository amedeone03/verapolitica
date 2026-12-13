"""Explicit editorial post to parliamentary act links.

Revision ID: k9a6b3c27d45
Revises: j8f5a2b16c34
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "k9a6b3c27d45"
down_revision: Union[str, Sequence[str], None] = "j8f5a2b16c34"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "editorial_post_act_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "editorial_post_id",
            sa.Integer(),
            sa.ForeignKey("editorial_posts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "proposal_id",
            sa.Integer(),
            sa.ForeignKey("proposals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "editorial_post_id",
            "proposal_id",
            name="uq_editorial_post_act_link",
        ),
    )
    op.create_index(
        "ix_editorial_post_act_links_editorial_post_id",
        "editorial_post_act_links",
        ["editorial_post_id"],
    )
    op.create_index(
        "ix_editorial_post_act_links_proposal_id",
        "editorial_post_act_links",
        ["proposal_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_editorial_post_act_links_proposal_id",
        table_name="editorial_post_act_links",
    )
    op.drop_index(
        "ix_editorial_post_act_links_editorial_post_id",
        table_name="editorial_post_act_links",
    )
    op.drop_table("editorial_post_act_links")
