"""Merge M2 parliamentary spine with M3 news classification.

Revision ID: j8f5a2b16c34
Revises: i6c3d0e95f12, i7d4e1f06a23
Create Date: 2026-12-13
"""

from typing import Sequence, Union


revision: str = "j8f5a2b16c34"
down_revision: Union[str, Sequence[str], None] = ("i6c3d0e95f12", "i7d4e1f06a23")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
