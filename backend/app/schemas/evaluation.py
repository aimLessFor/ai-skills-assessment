
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EvaluationCreate(BaseModel):
    submission_id: uuid.UUID
    scores: dict[str, Any]
    total_score: float = Field(ge=0, le=100)
    feedback: str
    evidence: dict[str, Any]
    recommendations: dict[str, Any]
    model_name: str | None = None
    rubric_version: str = Field(min_length=1, max_length=50)


class EvaluationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    submission_id: uuid.UUID
    scores: dict[str, Any]
    total_score: float
    feedback: str
    evidence: dict[str, Any]
    recommendations: dict[str, Any]
    model_name: str | None
    rubric_version: str
    created_at: datetime
