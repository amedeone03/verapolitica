"""Add primary news classification on editorial posts.

Revision ID: i7d4e1f06a23
Revises: h5b2c9d84e01
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "i7d4e1f06a23"
down_revision: Union[str, Sequence[str], None] = "h5b2c9d84e01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "editorial_posts",
        sa.Column("classification_code", sa.String(length=40), nullable=True),
    )
    op.create_index(
        "ix_editorial_posts_classification_code",
        "editorial_posts",
        ["classification_code"],
    )


def downgrade() -> None:
    op.drop_index("ix_editorial_posts_classification_code", table_name="editorial_posts")
    op.drop_column("editorial_posts", "classification_code")
