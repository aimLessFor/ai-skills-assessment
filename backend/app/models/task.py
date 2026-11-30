
import uuid
from typing import Any

from sqlalchemy import String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from sqlalchemy.orm import Mapped, mapped_column, relationship

class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    criteria: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
    )
    assessment_tasks: Mapped[list["AssessmentTask"]] = relationship(
        "AssessmentTask",
        back_populates="task",
    )
