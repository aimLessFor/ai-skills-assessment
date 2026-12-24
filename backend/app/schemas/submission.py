
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.submission import SubmissionStatus
from app.schemas.evaluation import EvaluationResponse
from app.schemas.review import ReviewResponse


class SubmissionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessment_task_id: uuid.UUID
    step: int = Field(default=1, ge=1, le=10, strict=True)
    prompt: str = Field(min_length=1)

    @field_validator("prompt")
    @classmethod
    def reject_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Промпт не может быть пустым")
        return value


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


class ProcessingError(BaseModel):
    code: str
    message: str
    stage: str


ProcessingStatus = Literal["queued", "running", "failed", "pending_hr", "not_started", "legacy", "approved", "rejected"]
LLMMode = Literal["mock", "live"]


class CandidateSubmissionResponse(BaseModel):
    step: int = 1
    id: uuid.UUID
    assessment_task_id: uuid.UUID
    prompt: str | None
    answer: str | None
    status: SubmissionStatus
    processing_status: ProcessingStatus
    stage: str | None = None
    mode: LLMMode | None = None
    attempt: int = 0
    timings_ms: dict[str, float] = Field(default_factory=dict)
    error: ProcessingError | None = None
    started_at: datetime | None
    submitted_at: datetime | None


class PromptFeature(BaseModel):
    fragment: str | None
    explanation: str


class PromptFeatures(BaseModel):
    task: PromptFeature
    role: PromptFeature
    context: PromptFeature
    constraints: PromptFeature
    format: PromptFeature


class PromptAnalysisResponse(BaseModel):
    mode: LLMMode
    features: PromptFeatures
    quality: dict[str, Any] | None = None


class ReportLog(BaseModel):
    role: str
    content: str
    sequence_number: int
    metadata: dict[str, Any] | None = None


class HRSubmissionSummary(BaseModel):
    candidate_id: uuid.UUID
    step: int = 1
    id: uuid.UUID
    assessment_task_id: uuid.UUID
    candidate_name: str
    task_title: str
    status: SubmissionStatus
    processing_status: ProcessingStatus
    mode: LLMMode | None = None
    started_at: datetime | None
    submitted_at: datetime | None


class HRSubmissionReport(CandidateSubmissionResponse):
    candidate_id: uuid.UUID
    candidate_name: str
    task_title: str
    rubric: dict[str, Any] | None = None
    prompt_analysis: PromptAnalysisResponse | None = None
    evaluation: EvaluationResponse | None = None
    interactions: list[ReportLog]
    review: ReviewResponse | None = None
