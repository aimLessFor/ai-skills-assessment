"""Candidate timers, session lifecycle, HR analytics and local account recovery."""
import hashlib
import secrets
from datetime import timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import SecretStr, field_validator
from sqlalchemy import select, func
from sqlalchemy.orm import Session, joinedload

from app.accounts import Address, Input, require_admin
from app.core.auth import Principal, hash_password, require_candidate, require_hr
from app.core.database import get_db
from app.core.tasks import active_invites, cutoff, superseded_assignment
from app.core.submissions import processing_status, owned_submissions_query
from app.models import (Assessment, AssessmentInvitation, AssessmentStatus, AssessmentTask,
                        Evaluation, Submission, User, UserRole)
from app.models.user import Activity
from app.schemas.assessment import AssessmentResponse

router = APIRouter(prefix="/api")


def record(db, actor, event, target):
    db.add(Activity(actor_id=actor, event=event, target_id=target))


@router.get("/schedule")
def schedule(user: Principal = Depends(require_candidate), db: Session = Depends(get_db)):
    now = db.scalar(select(func.clock_timestamp()))
    windows = []
    for invitation, session in db.execute(active_invites(user.id)):
        ids = db.scalars(select(AssessmentTask.id).where(AssessmentTask.assessment_id == session.id,
                                                         ~superseded_assignment())).all()
        if ids:
            windows.append(dict(id=session.id, title=session.title, assignments=ids,
                                minutes=session.minutes, max_steps=session.max_steps,
                                needs_start=bool(session.minutes and not invitation.timer_start),
                                end=cutoff(invitation, session)))
    return {"now": now, "windows": windows}


@router.post("/schedule/{session_id}/start")
def start(session_id: UUID, user: Principal = Depends(require_candidate), db: Session = Depends(get_db)):
    row = db.execute(active_invites(user.id).where(Assessment.id == session_id).with_for_update()).first()
    if not row:
        raise HTTPException(404, "Сессия недоступна")
    invitation, session = row
    now = db.scalar(select(func.clock_timestamp()))
    end = cutoff(invitation, session)
    if not session.minutes or (end and now >= end):
        raise HTTPException(409, "Таймер недоступен")
    if not invitation.timer_start:
        invitation.timer_start = now
        record(db, user.id, "timer", session.id)
    result = {"end": cutoff(invitation, session)}
    db.commit()
    return result


SESSION_REMOVED = "session_removed"


def session_removed(session_id):
    return select(Activity.id).where(Activity.target_id == session_id,
                                     Activity.event == SESSION_REMOVED).exists()


def lock_session(db, session_id, owner_id):
    item = db.scalar(select(Assessment).where(Assessment.id == session_id,
                                             Assessment.created_by == owner_id).with_for_update())
    if not item:
        raise HTTPException(404, "Сессия не найдена")
    return item


@router.delete("/hr/assessments/{session_id}", tags=["HR"])
def remove_session(session_id: UUID, user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    """Скрыть сессию из списков и прекратить приём работ, сохранив историю сдач."""
    item = lock_session(db, session_id, user.id)
    if not db.scalar(select(session_removed(session_id))):
        item.status = AssessmentStatus.CLOSED
        record(db, user.id, SESSION_REMOVED, session_id)
    db.commit()
    return {"removed": True}


@router.post("/hr/assessments/{session_id}/close")
def close(session_id: UUID, user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    item = lock_session(db, session_id, user.id)
    if db.scalar(select(session_removed(session_id))):
        raise HTTPException(404, "Сессия не найдена")
    if item.status == AssessmentStatus.ACTIVE:
        item.status = AssessmentStatus.CLOSED
        record(db, user.id, "closed", session_id)
    db.commit()
    return {"closed": True}


@router.get("/hr/analytics")
def analytics(user: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    now = db.scalar(select(func.statement_timestamp()))
    sessions = db.scalars(select(Assessment).where(Assessment.created_by == user.id,
                          ~session_removed(Assessment.id),
                          Assessment.status.in_([AssessmentStatus.ACTIVE, AssessmentStatus.CLOSED]))
                          .order_by(Assessment.created_at.desc())).all()
    result = {}
    for item in sessions:
        archived = item.status == AssessmentStatus.CLOSED or bool(item.deadline and item.deadline <= now)
        result[item.id] = dict(**AssessmentResponse.model_validate(item).model_dump(),
                               archived=archived, invited=0, participants=[], assignments=[])
    if not result:
        return []
    for task in db.scalars(select(AssessmentTask).where(AssessmentTask.assessment_id.in_(result),
                                                       ~superseded_assignment())):
        result[task.assessment_id]["assignments"].append(task.id)
    people = {}
    for inv in db.scalars(select(AssessmentInvitation).where(AssessmentInvitation.assessment_id.in_(result),
                           AssessmentInvitation.revoked_at.is_(None)).options(joinedload(AssessmentInvitation.candidate))):
        group = result[inv.assessment_id]
        group["invited"] += 1
        if not inv.accepted_at or not inv.candidate:
            continue
        row = dict(id=inv.candidate_id, name=inv.candidate.full_name, started=bool(inv.timer_start), works=[])
        people[inv.assessment_id, inv.candidate_id] = row
        group["participants"].append(row)
    query = owned_submissions_query(user.id).options(
        joinedload(Submission.assessment_task).joinedload(AssessmentTask.task),
        joinedload(Submission.evaluation).joinedload(Evaluation.review)).order_by(Submission.step)
    for sub in db.scalars(query):
        assignment = sub.assessment_task
        person = people.get((assignment.assessment_id, sub.candidate_id))
        if not person or sub.assessment_task_id not in result[assignment.assessment_id]["assignments"]:
            continue
        state = sub.processing or {}
        quality = (state.get("prompt_analysis") or {}).get("quality") or {}
        person["works"].append(dict(id=sub.id, assignment=sub.assessment_task_id, title=assignment.task.title,
                                     step=sub.step, status=processing_status(sub), mode=state.get("mode"),
                                     prompt=quality.get("percent"),
                                     answer=sub.evaluation.total_score if sub.evaluation else None))
    return list(result.values())


class Action(Input):
    action: Literal["block", "unblock", "reset"]


@router.post("/admin/users/{user_id}/action")
def manage(user_id: UUID, data: Action, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)):
    target = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if not target or target.role == UserRole.ADMIN:
        raise HTTPException(403, "Управление этой записью недоступно")
    result = {"ok": True}
    target.reset_digest = target.reset_until = None
    if data.action == "reset":
        if target.blocked:
            raise HTTPException(409, "Сначала разблокируйте пользователя")
        code = secrets.token_urlsafe(32)
        target.reset_digest = hashlib.sha256(code.encode()).hexdigest()
        target.reset_until = db.scalar(select(func.clock_timestamp())) + timedelta(minutes=15)
        result.update(code=code, expires_at=target.reset_until)
    else:
        target.blocked = data.action == "block"
    record(db, admin.id, data.action, target.id)
    db.commit()
    return result


class Recovery(Address):
    code: SecretStr
    password: SecretStr

    @field_validator("password")
    @classmethod
    def validate_password(cls, secret):
        value = secret.get_secret_value()
        if not (8 <= len(value) <= 128 and value.isascii() and value.isprintable() and value.strip()):
            raise ValueError("Используйте 8–128 печатных символов ASCII")
        return secret


@router.post("/auth/recover")
def recover(data: Recovery, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    digest = hashlib.sha256(data.code.get_secret_value().strip().encode()).hexdigest()
    target = db.scalar(select(User).where(User.email == data.email, User.reset_digest == digest,
                       User.blocked.is_(False), User.role != UserRole.ADMIN).with_for_update())
    if not target or not target.reset_until or target.reset_until <= db.scalar(select(func.clock_timestamp())):
        raise HTTPException(400, "Проверьте почту и срок действия одноразового кода")
    target.hashed_password = hash_password(data.password.get_secret_value())
    target.reset_digest = target.reset_until = None
    record(db, target.id, "recovered", target.id)
    db.commit()
    return {"ok": True}


@router.get("/admin/activity")
def activity(admin: Principal = Depends(require_admin), db: Session = Depends(get_db)):
    query = (select(Activity, User.full_name).join(User, User.id == Activity.actor_id)
             .order_by(Activity.created_at.desc(), Activity.id).limit(200))
    return [dict(id=a.id, actor=name, event=a.event, target=a.target_id, date=a.created_at)
            for a, name in db.execute(query)]
