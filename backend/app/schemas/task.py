
import uuid
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str
    criteria: dict[str, Any] = Field(default_factory=dict)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    criteria: dict[str, Any] | None = None


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str
    criteria: dict[str, Any]


NonemptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
TaskTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class RubricCriterionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: NonemptyText | None = None
    text: NonemptyText
    weight: int = Field(default=1, strict=True, ge=1)


class RubricCriterion(BaseModel):
    id: str
    text: str
    weight: int


class DraftTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: TaskTitle
    brief: NonemptyText


class DraftTaskResponse(BaseModel):
    title: str
    brief: str
    mode: str
    criteria: list[RubricCriterion] | None = None
    reference: str | None = None
    clarification: str | None = None


class TaskContent(DraftTaskRequest):
    criteria: list[NonemptyText | RubricCriterionInput] = Field(min_length=1)
    reference: NonemptyText


class PublishTaskRequest(TaskContent):
    assessment_id: uuid.UUID


class PublishedTaskResponse(BaseModel):
    assessment_task_id: uuid.UUID
    assessment_id: uuid.UUID
    task_id: uuid.UUID
    title: str
    brief: str
    version: str
    criteria: list[RubricCriterion]
    reference: str


class CandidateTaskResponse(BaseModel):
    """The public assignment projection intentionally contains only three fields."""
    assessment_task_id: uuid.UUID
    title: str
    brief: str
