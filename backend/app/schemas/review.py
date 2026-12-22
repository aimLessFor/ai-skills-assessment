from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    approved_text: str | None = None

    @model_validator(mode="after")
    def validate_text(self):
        if self.decision == "approved":
            if not self.approved_text or not self.approved_text.strip() or "\0" in self.approved_text:
                raise ValueError("Для подтверждения нужен корректный текст рекомендации")
            self.approved_text = self.approved_text.strip()
        elif self.approved_text is not None:
            raise ValueError("При отклонении утверждённый текст отсутствует")
        return self


class ReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    evaluation_id: UUID
    author_id: UUID
    decision: Literal["approved", "rejected"]
    approved_text: str | None
    created_at: datetime


class AIUsageEntry(BaseModel):
    id: UUID
    task_title: str
    recommendation: str
    approved_at: datetime
    mode: str | None
