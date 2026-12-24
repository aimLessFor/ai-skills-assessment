"""Stage B routes. Authentication and ownership are enforced server-side."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.core.auth import Principal, get_current_user, require_candidate, require_hr
from app.core.database import get_db
from app.core.llm import create_client, propose_task
from app.core.tasks import candidate_tasks_query, publish_task, published_response
from app.core.reviews import ai_usage, decide_review
from app.schemas.review import AIUsageEntry, ReviewRequest, ReviewResponse
from app.core.submissions import (candidate_response, hr_report, hr_submissions_query, hr_summary,
                                  own_submission, process_submission, remove_hr_report, reserve_submission)
from app.models import Assessment, AssessmentStatus, AssessmentTask, Submission
from app.schemas.assessment import AssessmentResponse
from app.schemas.task import (CandidateTaskResponse, DraftTaskRequest, DraftTaskResponse,
                              PublishTaskRequest, PublishedTaskResponse, TaskContent)
from app.schemas.submission import (CandidateSubmissionResponse, HRSubmissionReport,
                                    HRSubmissionSummary, SubmissionCreate)

router = APIRouter(prefix="/api")


@router.get("/auth/me", tags=["Авторизация"])
def current_user(user: Principal = Depends(get_current_user)) -> Principal:
    return user


@router.get("/hr/assessments", tags=["HR"], response_model=list[AssessmentResponse])
def hr_assessments(user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    return list(db.scalars(select(Assessment).where(Assessment.created_by == user.id,
                                                    Assessment.status == AssessmentStatus.ACTIVE,
                                                    (Assessment.deadline.is_(None) | (Assessment.deadline > func.now())))))


@router.post("/hr/tasks/draft", tags=["HR"], response_model=DraftTaskResponse, response_model_exclude_none=True)
def draft_task(data: DraftTaskRequest, user: Principal = Depends(require_hr)):
    try:
        with create_client() as client:
            result = propose_task(client, data.brief)
            return DraftTaskResponse(title=data.title, brief=result["brief"], mode=client.mode,
                                     criteria=result.get("criteria"), reference=result.get("reference"),
                                     clarification=result.get("clarification"))
    except Exception:
        # Provider exception text can contain authentication details or input.
        raise HTTPException(502, "Не удалось подготовить черновик. Повторите запрос позже.") from None


@router.post("/hr/tasks", tags=["HR"], response_model=PublishedTaskResponse, status_code=201)
def create_task(data: PublishTaskRequest, user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    return publish_task(db, user.id, data.assessment_id, data)


@router.get("/hr/tasks/{assessment_task_id}", tags=["HR"], response_model=PublishedTaskResponse)
def hr_task(assessment_task_id: UUID, user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    assignment = db.scalar(select(AssessmentTask).join(Assessment).where(
        AssessmentTask.id == assessment_task_id, Assessment.created_by == user.id))
    if assignment is None:
        raise HTTPException(404, "Назначение не найдено")
    try:
        return published_response(assignment)
    except ValueError:
        raise HTTPException(409, "У задания отсутствует корректная утверждённая рубрика") from None


@router.post("/hr/tasks/{assessment_task_id}/versions", tags=["HR"], response_model=PublishedTaskResponse, status_code=201)
def revise_task(assessment_task_id: UUID, data: TaskContent, user: Principal = Depends(require_hr),
                db: Session = Depends(get_db)):
    assessment_id = db.scalar(select(AssessmentTask.assessment_id).join(Assessment).where(
        AssessmentTask.id == assessment_task_id, Assessment.created_by == user.id))
    if assessment_id is None:
        raise HTTPException(404, "Назначение не найдено")
    return publish_task(db, user.id, assessment_id, data, previous_assignment_id=assessment_task_id)


@router.get("/tasks", tags=["Кандидат"], response_model=list[CandidateTaskResponse])
def candidate_tasks(user: Principal = Depends(require_candidate), db: Session = Depends(get_db)):
    return [CandidateTaskResponse.model_validate(row) for row in db.execute(candidate_tasks_query(user.id)).mappings()]


@router.get("/tasks/{assessment_task_id}", tags=["Кандидат"], response_model=CandidateTaskResponse)
def candidate_task(assessment_task_id: UUID, user: Principal = Depends(require_candidate),
                   db: Session = Depends(get_db)):
    row = db.execute(candidate_tasks_query(user.id).where(AssessmentTask.id == assessment_task_id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Назначение не найдено")
    return CandidateTaskResponse.model_validate(row)


@router.post("/submissions", tags=["Кандидат"], response_model=CandidateSubmissionResponse, status_code=201,
             responses={200: {"model": CandidateSubmissionResponse, "description": "Повторная обработанная сдача"},
                        202: {"model": CandidateSubmissionResponse, "description": "Обработка уже выполняется"},
                        409: {"description": "Конфликт исходного промпта, рубрики или режима LLM"},
                        502: {"model": CandidateSubmissionResponse, "description": "Ошибка или отказ модели"},
                        503: {"model": CandidateSubmissionResponse, "description": "Ошибка настройки провайдера"},
                        504: {"model": CandidateSubmissionResponse, "description": "Тайм-аут модели"}})
def submit(data: SubmissionCreate, response: Response, user: Principal = Depends(require_candidate),
           db: Session = Depends(get_db)):
    submission_id, created = reserve_submission(db, user.id, data)
    result, response.status_code = process_submission(db, user.id, submission_id, created)
    return result


@router.get("/submissions", tags=["Кандидат"], response_model=list[CandidateSubmissionResponse])
def own_submissions(user: Principal = Depends(require_candidate), db: Session = Depends(get_db)):
    submissions = db.scalars(select(Submission).where(Submission.candidate_id == user.id)
                             .order_by(Submission.started_at.desc().nulls_last(), Submission.id))
    return [candidate_response(db, submission) for submission in submissions]


@router.get("/submissions/{submission_id}", tags=["Кандидат"], response_model=CandidateSubmissionResponse)
def read_submission(submission_id: UUID, user: Principal = Depends(require_candidate), db: Session = Depends(get_db)):
    return candidate_response(db, own_submission(db, user.id, submission_id))


@router.get("/hr/submissions", tags=["HR"], response_model=list[HRSubmissionSummary])
def hr_submissions(user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    submissions = db.scalars(hr_submissions_query(user.id).order_by(Submission.started_at.desc().nulls_last(), Submission.id))
    return [hr_summary(submission) for submission in submissions]


@router.get("/hr/submissions/{submission_id}/report", tags=["HR"], response_model=HRSubmissionReport)
def read_hr_report(submission_id: UUID, user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    return hr_report(db, user.id, submission_id)


@router.delete("/hr/submissions/{submission_id}/report", tags=["HR"])
def delete_report(submission_id: UUID, user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    """Удалить отчёт из кабинета HR с сохранением сдачи и решения."""
    return remove_hr_report(db, user.id, submission_id)


@router.post("/hr/submissions/{submission_id}/review", tags=["HR"], response_model=ReviewResponse)
def review_submission(submission_id: UUID, data: ReviewRequest, user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    return decide_review(db, user.id, submission_id, data)


@router.get("/profile/ai-usage", tags=["Кандидат"], response_model=list[AIUsageEntry])
def candidate_ai_usage(user: Principal = Depends(require_candidate), db: Session = Depends(get_db)):
    return ai_usage(db, user.id)
