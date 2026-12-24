"""Task publication, immutable rubric versions and candidate access."""
import re
from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import String, cast, exists, func, select
from sqlalchemy.orm import Session, aliased

from app.core.llm import manual_task, task_card
from app.models import Assessment, AssessmentInvitation, AssessmentStatus, AssessmentTask, Task
from app.models.user import Activity
from app.schemas.task import PublishedTaskResponse, TaskContent


def assessment_pack(task: Task) -> dict:
    """Convert a server-selected, persisted rubric into the stage A input."""
    if not isinstance(task.criteria, dict):
        raise ValueError("Некорректная рубрика задания")
    return task_card({"task_id": str(task.id), "brief": task.description,
                      "version": task.criteria.get("version"),
                      "criteria": task.criteria.get("items"),
                      "reference": task.criteria.get("reference")})


def published_response(assignment: AssessmentTask) -> PublishedTaskResponse:
    card = assessment_pack(assignment.task)
    return PublishedTaskResponse(assessment_task_id=assignment.id, assessment_id=assignment.assessment_id,
                                 task_id=assignment.task_id, title=assignment.task.title,
                                 brief=card["brief"], version=card["version"],
                                 criteria=card["criteria"], reference=card["reference"])


def owned_active_assessment(db: Session, assessment_id: UUID, hr_id: UUID) -> Assessment:
    assessment = db.scalar(select(Assessment).where(Assessment.id == assessment_id,
                                                    Assessment.created_by == hr_id).with_for_update())
    if assessment is None:
        raise HTTPException(404, "Сессия не найдена")
    if assessment.deadline and assessment.deadline <= db.scalar(select(func.clock_timestamp())):
        raise HTTPException(409, "Срок сессии истёк")
    if assessment.status != AssessmentStatus.ACTIVE:
        raise HTTPException(409, "Сессия не активна")
    return assessment


def superseded_assignment():
    """A new assignment replaces the old one for future work, preserving history."""
    replacement = aliased(AssessmentTask)
    new_task = aliased(Task)
    return exists(select(replacement.id).join(new_task, new_task.id == replacement.task_id).where(
        replacement.assessment_id == AssessmentTask.assessment_id,
        new_task.criteria["supersedes_assignment_id"].astext == cast(AssessmentTask.id, String),
    )).correlate(AssessmentTask)


def publish_task(db: Session, hr_id: UUID, assessment_id: UUID, content: TaskContent,
                 previous_assignment_id: UUID | None = None) -> PublishedTaskResponse:
    # Serialize position allocation and version creation per assessment.
    owned_active_assessment(db, assessment_id, hr_id)
    version = "v1"
    if previous_assignment_id is not None:
        previous = db.scalar(select(AssessmentTask).where(AssessmentTask.id == previous_assignment_id,
                                                         AssessmentTask.assessment_id == assessment_id))
        if previous is None:
            raise HTTPException(404, "Назначение не найдено")
        replaced = db.scalar(select(AssessmentTask.id).where(AssessmentTask.id == previous.id,
                                                             superseded_assignment()))
        if replaced is not None:
            raise HTTPException(409, "Уже существует новая версия задания")
        old_version = previous.task.criteria.get("version", "v1") if isinstance(previous.task.criteria, dict) else "v1"
        match = re.fullmatch(r"v([1-9][0-9]*)", old_version) if isinstance(old_version, str) else None
        if match is None or len(match[1]) > 9:
            raise HTTPException(409, "Неизвестный формат версии задания")
        version = f"v{int(match[1]) + 1}"

    criteria = [item if isinstance(item, str) else item.model_dump(exclude_none=True)
                for item in content.criteria]
    try:
        card = manual_task(content.brief, criteria, content.reference, version=version)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None

    stored_rubric = {"version": card["version"], "items": card["criteria"], "reference": card["reference"]}
    if previous_assignment_id is not None:
        stored_rubric["supersedes_assignment_id"] = str(previous_assignment_id)
    task = Task(id=UUID(card["task_id"]), title=content.title, description=card["brief"], criteria=stored_rubric)
    position = db.scalar(select(func.max(AssessmentTask.position)).where(AssessmentTask.assessment_id == assessment_id))
    assignment = AssessmentTask(assessment_id=assessment_id, task=task, position=(position or 0) + 1)
    db.add(assignment)
    db.flush()
    db.add(Activity(actor_id=hr_id, target_id=assignment.id, event='published'))
    result = published_response(assignment)
    db.commit()
    return result


def candidate_tasks_query(candidate_id: UUID, *, include_superseded: bool = False):
    # An accepted invitation grants access to the assessment. Its expiry is the
    # acceptance deadline; revocation and assessment closure terminate access.
    membership = exists(select(AssessmentInvitation.id).where(
        AssessmentInvitation.assessment_id == AssessmentTask.assessment_id,
        AssessmentInvitation.candidate_id == candidate_id,
        AssessmentInvitation.accepted_at.is_not(None),
        AssessmentInvitation.accepted_at <= AssessmentInvitation.expires_at,
        AssessmentInvitation.accepted_at <= func.statement_timestamp(),
        AssessmentInvitation.revoked_at.is_(None),
        (Assessment.minutes.is_(None) | AssessmentInvitation.timer_start.is_not(None)),
    )).correlate(AssessmentTask, Assessment)
    query = (select(AssessmentTask.id.label("assessment_task_id"), Task.title, Task.description.label("brief"))
            .join(Task, Task.id == AssessmentTask.task_id)
            .join(Assessment, Assessment.id == AssessmentTask.assessment_id)
            .where(Assessment.status == AssessmentStatus.ACTIVE, membership)
            .order_by(AssessmentTask.assessment_id, AssessmentTask.position))
    return query if include_superseded else query.where(~superseded_assignment())


def active_invites(candidate_id):
    inv = AssessmentInvitation
    return (select(inv, Assessment).join(Assessment)
            .where(inv.candidate_id == candidate_id, inv.revoked_at.is_(None),
                   inv.accepted_at.is_not(None), inv.accepted_at <= inv.expires_at,
                   inv.accepted_at <= func.statement_timestamp(), Assessment.status == AssessmentStatus.ACTIVE))


def cutoff(invitation, assessment):
    end = assessment.deadline
    if assessment.minutes and invitation.timer_start:
        personal = invitation.timer_start + timedelta(minutes=assessment.minutes)
        end = min(personal, end) if end else personal
    return end


def check_window(db, candidate_id, assignment_id, step):
    query = active_invites(candidate_id).join(AssessmentTask, AssessmentTask.assessment_id == Assessment.id)
    row = db.execute(query.where(AssessmentTask.id == assignment_id).with_for_update(of=Assessment, read=True)).first()
    if not row:
        raise HTTPException(404, "Назначение недоступно")
    invitation, assessment = row
    if step > assessment.max_steps or (assessment.minutes and not invitation.timer_start):
        raise HTTPException(409, "Попытка недоступна")
    end = cutoff(invitation, assessment)
    if end and db.scalar(select(func.clock_timestamp())) >= end:
        raise HTTPException(409, "Время сессии истекло")
