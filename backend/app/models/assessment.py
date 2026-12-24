
import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from sqlalchemy.orm import Mapped, mapped_column, relationship

class AssessmentStatus(str, enum.Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    CLOSED = "closed"


class Assessment(Base):
    __tablename__ = "assessments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
    )

    status: Mapped[AssessmentStatus] = mapped_column(
        Enum(
            AssessmentStatus,
            name="assessment_status",
            native_enum=False,
            validate_strings=True,
        ),
        nullable=False,
        default=AssessmentStatus.DRAFT,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    vacancy: Mapped[str | None] = mapped_column(String(255))
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    minutes: Mapped[int | None] = mapped_column()
    max_steps: Mapped[int] = mapped_column(server_default="1", default=1)

    creator: Mapped["User"] = relationship(
        "User",
        back_populates="created_assessments",
    )
    assessment_tasks: Mapped[list["AssessmentTask"]] = relationship(
        "AssessmentTask",
        back_populates="assessment",
        cascade="all, delete-orphan",
    )
    invitations: Mapped[list["AssessmentInvitation"]] = relationship(
        "AssessmentInvitation",
        back_populates="assessment",
        cascade="all, delete-orphan",
    )
