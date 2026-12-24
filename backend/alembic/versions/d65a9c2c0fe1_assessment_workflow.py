"""Session windows, immutable candidate steps, admin controls and activity."""
from alembic import op
import sqlalchemy as sa

revision = "d65a9c2c0fe1"
down_revision = "b7d4208f31ae"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("assessments", sa.Column("vacancy", sa.String(255)))
    op.add_column("assessments", sa.Column("deadline", sa.DateTime(timezone=True)))
    op.add_column("assessments", sa.Column("minutes", sa.Integer()))
    op.add_column("assessments", sa.Column("max_steps", sa.Integer(), server_default="1", nullable=False))
    op.add_column("assessment_invitations", sa.Column("timer_start", sa.DateTime(timezone=True)))
    op.add_column("submissions", sa.Column("step", sa.Integer(), server_default="1", nullable=False))
    op.create_unique_constraint("uq_submission_candidate_step", "submissions",
                                ["assessment_task_id", "candidate_id", "step"])
    op.drop_constraint("uq_submission_candidate_task", "submissions", type_="unique")
    op.add_column("users", sa.Column("blocked", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("users", sa.Column("reset_digest", sa.String(64)))
    op.add_column("users", sa.Column("reset_until", sa.DateTime(timezone=True)))
    op.create_table("activities",
                    sa.Column("id", sa.Uuid(), primary_key=True),
                    sa.Column("actor_id", sa.Uuid(), nullable=False),
                    sa.Column("event", sa.String(60), nullable=False),
                    sa.Column("target_id", sa.Uuid(), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM submissions WHERE step > 1)")):
        raise RuntimeError("Нельзя откатить схему с несколькими попытками.")
    op.create_unique_constraint("uq_submission_candidate_task", "submissions", ["assessment_task_id", "candidate_id"])
    op.drop_constraint("uq_submission_candidate_step", "submissions", type_="unique")
    op.drop_table("activities")
    for field in ("reset_until", "reset_digest", "blocked"):
        op.drop_column("users", field)
    op.drop_column("submissions", "step")
    op.drop_column("assessment_invitations", "timer_start")
    for field in ("max_steps", "minutes", "deadline", "vacancy"):
        op.drop_column("assessments", field)
