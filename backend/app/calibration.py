"""An HR reviewer scores the same frozen response without seeing the model grade here."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StrictInt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import Principal, require_hr
from app.core.database import get_db
from app.core.submissions import hr_submissions_query
from app.models import Evaluation, Submission

router = APIRouter(prefix="/api/hr/calibration", tags=["Сверка с экспертом"])


class Marks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scores: dict[str, StrictInt]


def card(sub, evaluation):
    state = sub.processing
    rubric = state["rubric"]
    item = dict(id=sub.id, title=sub.assessment_task.task.title, mode=state["mode"],
                brief=rubric["brief"], reference=rubric["reference"], criteria=rubric["criteria"],
                answer=sub.answer, version=rubric["version"])
    expert = evaluation.evidence.get("expert")
    if expert:
        item.update(expert=expert, model=evaluation.scores["items"], model_percent=evaluation.total_score)
    return item


@router.get("")
def samples(user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    query = hr_submissions_query(user.id).join(Evaluation).order_by(Submission.submitted_at.desc())
    return [card(s, s.evaluation) for s in db.scalars(query)
            if s.answer and (s.processing or {}).get("mode") in ("mock", "live")
            and s.processing.get("rubric") and s.evaluation.evidence and s.evaluation.scores.get("items")]


@router.post("/{submission_id}")
def compare(submission_id: UUID, data: Marks, user: Principal = Depends(require_hr),
            db: Session = Depends(get_db)):
    sub = db.scalar(hr_submissions_query(user.id).where(Submission.id == submission_id)
                    .with_for_update(of=Submission))
    if not sub:
        raise HTTPException(404, "Сдача не найдена")
    evaluation = db.scalar(select(Evaluation).where(Evaluation.submission_id == sub.id).with_for_update())
    rubric = (sub.processing or {}).get("rubric")
    if not evaluation or not rubric or not sub.answer or not evaluation.evidence:
        raise HTTPException(409, "Нет сохранённого ответа с оценкой")
    weights = {c["id"]: c["weight"] for c in rubric["criteria"]}
    if set(data.scores) != set(weights) or any(v not in (0, 1, 2) for v in data.scores.values()):
        raise HTTPException(422, "Оцените все критерии от 0 до 2")
    saved = evaluation.evidence.get("expert")
    if saved and saved["scores"] != data.scores:
        raise HTTPException(409, "Экспертная оценка уже зафиксирована")
    if not saved:
        raw = sum(data.scores[k] * w for k, w in weights.items())
        expert = {"scores": data.scores, "author": str(user.id), "raw": raw,
                  "percent": round(100 * raw / (2 * sum(weights.values())), 2),
                  "created_at": db.scalar(select(func.statement_timestamp())).isoformat()}
        evaluation.evidence = {**evaluation.evidence, "expert": expert}
    result = card(sub, evaluation)
    db.commit()
    return result
