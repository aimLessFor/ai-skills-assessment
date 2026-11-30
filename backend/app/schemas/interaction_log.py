
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class InteractionLogCreate(BaseModel):
    content: str = Field(min_length=1)


class InteractionLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    submission_id: uuid.UUID
    role: str
    content: str
    sequence_number: int
    created_at: datetime
