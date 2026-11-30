
import uuid

from sqlalchemy import ForeignKey, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class AssessmentTask(Base):
    __tablename__ = "assessment_tasks"

    __table_args__ = (
        UniqueConstraint(
            "assessment_id",
            "position",
            name="uq_assessment_task_position",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    assessment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assessments.id", ondelete="CASCADE"),
        nullable=False,
    )

    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tasks.id", ondelete="RESTRICT"),
        nullable=False,
    )

    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    assessment: Mapped["Assessment"] = relationship(
        "Assessment",
        back_populates="assessment_tasks",
    )

    task: Mapped["Task"] = relationship(
        "Task",
        back_populates="assessment_tasks",
    )
    submissions: Mapped[list["Submission"]] = relationship(
        "Submission",
        back_populates="assessment_task",
        cascade="all, delete-orphan",
    )
