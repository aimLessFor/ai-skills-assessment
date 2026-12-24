"""HR task library and read-only skills reports."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.auth import Principal, require_hr
from app.core.database import get_db
from app.core.submissions import hr_submissions_query, processing_status
from app.core.tasks import published_response, superseded_assignment
from app.models import Assessment, AssessmentTask, Evaluation, Submission
from app.models.user import Activity

router = APIRouter(prefix="/api/hr", tags=["HR"])

# One permanent event per removed template. The assignment remains available in its session.
LIBRARY_REMOVED = "library_removed"


def removed_from_library(hr_id: UUID):
    return select(Activity.id).where(
        Activity.actor_id == hr_id, Activity.event == LIBRARY_REMOVED,
        Activity.target_id == AssessmentTask.id,
    ).correlate(AssessmentTask).exists()


@router.delete("/library/{assessment_task_id}")
def remove_template(assessment_task_id: UUID, user: Principal = Depends(require_hr),
                    db: Session = Depends(get_db)):
    # Serialize retries on this assignment before checking the event log.
    owned = (select(AssessmentTask.id).join(Assessment)
             .where(AssessmentTask.id == assessment_task_id, Assessment.created_by == user.id))
    if db.scalar(owned.with_for_update(of=AssessmentTask)) is None:
        raise HTTPException(404, "Задание не найдено")
    if db.scalar(owned.where(~removed_from_library(user.id))) is not None:
        db.add(Activity(actor_id=user.id, event=LIBRARY_REMOVED, target_id=assessment_task_id))
    db.commit()
    return {"removed": True}


@router.get("/library")
def library(user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    query = (select(AssessmentTask, Assessment.title).join(Assessment)
             .where(Assessment.created_by == user.id, ~superseded_assignment(), ~removed_from_library(user.id))
             .options(joinedload(AssessmentTask.task))
             .order_by(Assessment.title, AssessmentTask.position.desc(), AssessmentTask.id))
    items, skipped = [], 0
    for assignment, session in db.execute(query):
        try:
            card = published_response(assignment)
        except ValueError:
            # Old assignments without an approved rubric cannot be used as templates.
            skipped += 1
            continue
        items.append(dict(session=session, **card.model_dump()))
    return {"items": items, "skipped": skipped}


@router.get("/submissions/{submission_id}/skills")
def skills(submission_id: UUID, user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    owned = hr_submissions_query(user.id)
    selected = db.scalar(owned.where(Submission.id == submission_id))
    if selected is None:
        raise HTTPException(404, "Сдача не найдена")
    mode = (selected.processing or {}).get("mode")
    if mode not in ("live", "mock"):
        return []
    query = (owned.join(Evaluation).where(Submission.candidate_id == selected.candidate_id,
                                         Submission.processing["mode"].astext == mode)
             .options(joinedload(Submission.assessment_task).joinedload(AssessmentTask.task),
                      joinedload(Submission.evaluation).joinedload(Evaluation.review))
             .order_by(Submission.submitted_at.desc(), Submission.id))
    results = []
    for sub in db.scalars(query):
        analysis = sub.processing.get("prompt_analysis") or {}
        quality = analysis.get("quality") or {}
        items = quality.get("items") or {}
        axes = ("goal", "facts", "limits", "output")
        scores = {key: items[key]["score"] for key in axes} if (
            quality.get("version") == "prompt-v1" and all(
                isinstance(items.get(k), dict) and type(items[k].get("score")) is int
                and items[k]["score"] in (0, 1, 2) for k in axes)) else None
        results.append(dict(id=sub.id, step=sub.step, assignment=sub.assessment_task_id, title=sub.assessment_task.task.title, mode=mode,
                            status=processing_status(sub), date=sub.submitted_at,
                            answer=sub.evaluation.total_score, axes=scores,
                            prompt=quality.get("percent") if scores else None))
    return results
