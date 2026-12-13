"""Persistent topics and explicit content links.

Revision ID: h5b2c9d84e01
Revises: g4e8c1a92b70
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "h5b2c9d84e01"
down_revision: Union[str, Sequence[str], None] = "g4e8c1a92b70"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("summary", sa.String(length=500), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("slug", name="uq_topics_slug"),
    )
    op.create_index("ix_topics_slug", "topics", ["slug"])

    op.create_table(
        "topic_aliases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "topic_id",
            sa.Integer(),
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("alias", sa.String(length=120), nullable=False),
        sa.UniqueConstraint("alias", name="uq_topic_aliases_alias"),
    )
    op.create_index("ix_topic_aliases_topic_id", "topic_aliases", ["topic_id"])

    op.create_table(
        "topic_editorial_post_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "topic_id",
            sa.Integer(),
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "editorial_post_id",
            sa.Integer(),
            sa.ForeignKey("editorial_posts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "topic_id", "editorial_post_id", name="uq_topic_editorial_post_link"
        ),
    )
    op.create_index(
        "ix_topic_editorial_post_links_topic_id",
        "topic_editorial_post_links",
        ["topic_id"],
    )
    op.create_index(
        "ix_topic_editorial_post_links_editorial_post_id",
        "topic_editorial_post_links",
        ["editorial_post_id"],
    )

    op.create_table(
        "topic_proposal_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "topic_id",
            sa.Integer(),
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "proposal_id",
            sa.Integer(),
            sa.ForeignKey("proposals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.UniqueConstraint("topic_id", "proposal_id", name="uq_topic_proposal_link"),
    )
    op.create_index(
        "ix_topic_proposal_links_topic_id", "topic_proposal_links", ["topic_id"]
    )
    op.create_index(
        "ix_topic_proposal_links_proposal_id", "topic_proposal_links", ["proposal_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_topic_proposal_links_proposal_id", table_name="topic_proposal_links")
    op.drop_index("ix_topic_proposal_links_topic_id", table_name="topic_proposal_links")
    op.drop_table("topic_proposal_links")
    op.drop_index(
        "ix_topic_editorial_post_links_editorial_post_id",
        table_name="topic_editorial_post_links",
    )
    op.drop_index(
        "ix_topic_editorial_post_links_topic_id",
        table_name="topic_editorial_post_links",
    )
    op.drop_table("topic_editorial_post_links")
    op.drop_index("ix_topic_aliases_topic_id", table_name="topic_aliases")
    op.drop_table("topic_aliases")
    op.drop_index("ix_topics_slug", table_name="topics")
    op.drop_table("topics")
