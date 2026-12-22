"""Persist submission processing state separately from its lifecycle status.

Revision ID: a6c7315e9d20
Revises: 608e4cfc062e
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "a6c7315e9d20"
down_revision = "608e4cfc062e"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("submissions", sa.Column("processing", postgresql.JSONB(),
                                          server_default=sa.text("'{}'::jsonb"), nullable=False))


def downgrade():
    op.drop_column("submissions", "processing")
