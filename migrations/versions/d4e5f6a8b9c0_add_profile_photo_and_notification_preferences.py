"""add profile photo and notification preferences to users

Revision ID: d4e5f6a8b9c0
Revises: b2c3d4e5f6a8
Create Date: 2026-12-23
"""
from alembic import op
import sqlalchemy as sa

revision = "d4e5f6a8b9c0"
down_revision = "b2c3d4e5f6a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("avatar_path", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("notification_preferences", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "notification_preferences")
    op.drop_column("users", "avatar_path")
