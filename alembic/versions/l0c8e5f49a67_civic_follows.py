"""Persistent civic follows for politicians, parties and topics.

Revision ID: l0c8e5f49a67
Revises: k9a6b3c27d45
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "l0c8e5f49a67"
down_revision: Union[str, Sequence[str], None] = "k9a6b3c27d45"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "civic_follows",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Integer(),
            sa.ForeignKey("civic_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("target_type", sa.String(length=16), nullable=False),
        sa.Column("target_key", sa.String(length=80), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "account_id",
            "target_type",
            "target_key",
            name="uq_civic_follows_account_target",
        ),
        sa.CheckConstraint(
            "target_type IN ('politician', 'party', 'topic')",
            name="ck_civic_follows_target_type",
        ),
    )
    op.create_index("ix_civic_follows_account_id", "civic_follows", ["account_id"])
    op.create_index(
        "ix_civic_follows_target",
        "civic_follows",
        ["target_type", "target_key"],
    )


def downgrade() -> None:
    op.drop_index("ix_civic_follows_target", table_name="civic_follows")
    op.drop_index("ix_civic_follows_account_id", table_name="civic_follows")
    op.drop_table("civic_follows")
