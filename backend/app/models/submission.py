
import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class SubmissionStatus(str, enum.Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"


class Submission(Base):
    __tablename__ = "submissions"

    __table_args__ = (
        UniqueConstraint(
            "assessment_task_id",
            "candidate_id",
            "step",
            name="uq_submission_candidate_step",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    assessment_task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assessment_tasks.id", ondelete="CASCADE"),
        nullable=False,
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    step: Mapped[int] = mapped_column(server_default="1", default=1)

    answer: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    processing: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"),
    )

    status: Mapped[SubmissionStatus] = mapped_column(
        Enum(
            SubmissionStatus,
            name="submission_status",
            native_enum=False,
            validate_strings=True,
        ),
        nullable=False,
        default=SubmissionStatus.NOT_STARTED,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    assessment_task: Mapped["AssessmentTask"] = relationship(
        "AssessmentTask",
        back_populates="submissions",
    )

    candidate: Mapped["User"] = relationship(
        "User",
        back_populates="submissions",
    )
    interaction_logs: Mapped[list["InteractionLog"]] = relationship(
        "InteractionLog",
        back_populates="submission",
        cascade="all, delete-orphan",
        order_by="InteractionLog.sequence_number",
    )
    evaluation: Mapped["Evaluation | None"] = relationship(
        "Evaluation",
        back_populates="submission",
        cascade="all, delete-orphan",
        uselist=False,
    )
