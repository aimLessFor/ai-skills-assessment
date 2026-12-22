"""Persist final HR review decisions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b7d4208f31ae"
down_revision = "a6c7315e9d20"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "hr_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("evaluation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("evaluations.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("approved_text", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("decision IN ('approved', 'rejected')", name="ck_hr_review_decision"),
        sa.CheckConstraint("(decision = 'approved' AND approved_text IS NOT NULL AND length(btrim(approved_text)) > 0) OR (decision = 'rejected' AND approved_text IS NULL)", name="ck_hr_review_text"),
    )


def downgrade():
    op.drop_table("hr_reviews")
