from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.submissions import hr_submissions_query
from app.models import AssessmentTask, Evaluation, HRReview, Submission, SubmissionStatus, Task
from app.models.user import Activity
from app.schemas.review import AIUsageEntry, ReviewRequest, ReviewResponse


def decide_review(db: Session, hr_id: UUID, submission_id: UUID, data: ReviewRequest) -> ReviewResponse:
    # The same submission row is locked during evaluation persistence and HR review.
    submission = db.scalar(hr_submissions_query(hr_id).where(Submission.id == submission_id)
                           .with_for_update(of=Submission).execution_options(populate_existing=True))
    if submission is None:
        raise HTTPException(404, "Сдача не найдена")
    # A revision acquires the same previous-step lock before inserting its row.
    if db.scalar(select(Submission.id).where(Submission.candidate_id == submission.candidate_id,
                 Submission.assessment_task_id == submission.assessment_task_id,
                 Submission.step > submission.step).limit(1)):
        raise HTTPException(409, "Откройте последнюю попытку кандидата")
    evaluation = db.scalar(select(Evaluation).where(Evaluation.submission_id == submission.id))
    if evaluation is None or submission.status != SubmissionStatus.SUBMITTED or (submission.processing or {}).get("state") != "pending_hr":
        raise HTTPException(409, "Сдача ещё не готова к решению HR")
    existing = db.scalar(select(HRReview).where(HRReview.evaluation_id == evaluation.id))
    if existing is not None:
        if existing.decision != data.decision or existing.approved_text != data.approved_text:
            raise HTTPException(409, "Решение HR уже сохранено и не может быть изменено")
        result = ReviewResponse.model_validate(existing)
        db.commit()
        return result
    review = HRReview(evaluation_id=evaluation.id, author_id=hr_id, decision=data.decision, approved_text=data.approved_text)
    db.add(Activity(actor_id=hr_id, target_id=submission.id, event=data.decision))
    db.add(review)
    db.flush()
    result = ReviewResponse.model_validate(review)
    db.commit()
    return result


def ai_usage(db: Session, candidate_id: UUID) -> list[AIUsageEntry]:
    query = (select(HRReview, Task.title, Submission.processing)
             .join(Evaluation, Evaluation.id == HRReview.evaluation_id)
             .join(Submission, Submission.id == Evaluation.submission_id)
             .join(AssessmentTask, AssessmentTask.id == Submission.assessment_task_id)
             .join(Task, Task.id == AssessmentTask.task_id)
             .where(Submission.candidate_id == candidate_id, HRReview.decision == "approved")
             .order_by(HRReview.created_at.desc(), HRReview.id))
    return [AIUsageEntry(id=review.id, task_title=title, recommendation=review.approved_text,
                         approved_at=review.created_at, mode=(processing or {}).get("mode"))
            for review, title, processing in db.execute(query)]
