
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.submission import SubmissionStatus


class SubmissionCreate(BaseModel):
    assessment_task_id: uuid.UUID


class SubmissionUpdate(BaseModel):
    answer: str | None = None


class SubmissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    assessment_task_id: uuid.UUID
    candidate_id: uuid.UUID
    answer: str | None
    status: SubmissionStatus
    started_at: datetime | None
    submitted_at: datetime | None
