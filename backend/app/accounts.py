"""Accounts and single-use assessment invitations for the local SkillAI app."""
import hashlib
import json
import secrets
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, EmailStr, AwareDatetime, Field, SecretStr, StringConstraints, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import Principal, get_current_user, hash_password, require_candidate, require_hr
from app.core.database import PROJECT_ROOT, get_db
from app.core.tasks import owned_active_assessment
from app.models import Assessment, AssessmentInvitation, AssessmentStatus, User, UserRole
from app.schemas.assessment import AssessmentResponse
from app.schemas.user import UserResponse
from app.models.user import Activity

router = APIRouter(prefix="/api")
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=255)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Address(Input):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def basic_address(cls, value):
        if not value.isascii() or len(value) > 255 or ":" in value:
            raise ValueError("Для локального входа нужен email в ASCII")
        return value.lower()


class Account(Address):
    full_name: Name
    password: SecretStr

    @field_validator("password")
    @classmethod
    def valid_password(cls, secret):
        value = secret.get_secret_value()
        if not (8 <= len(value) <= 128 and value.isascii() and value.isprintable() and value.strip()):
            raise ValueError("Пароль должен содержать 8–128 печатных символов ASCII")
        return secret


class NewSession(Input):
    title: Name
    vacancy: Name | None = None
    deadline: AwareDatetime | None = None
    minutes: int | None = Field(default=None, ge=1, le=1440, strict=True)
    max_steps: int = Field(default=1, ge=1, le=10, strict=True)


class Code(Input):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=16, max_length=100)]


def require_admin(user: Principal = Depends(get_current_user)):
    if user.role != UserRole.ADMIN:
        raise HTTPException(403, "Требуются права администратора")
    return user


def create_account(db: Session, account: Account, role: UserRole, actor=None) -> UserResponse:
    user = User(email=account.email, role=role, full_name=account.full_name,
                hashed_password=hash_password(account.password.get_secret_value()))
    db.add(user)
    try:
        db.flush()
        db.add(Activity(actor_id=actor or user.id, target_id=user.id, event="create_" + role.value))
        result = UserResponse.model_validate(user)
        db.commit()
        return result
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Аккаунт с таким email уже существует") from None


@router.post("/auth/register", status_code=201, tags=["Авторизация"])
def register(account: Account, db: Session = Depends(get_db)) -> UserResponse:
    return create_account(db, account, UserRole.CANDIDATE)


@router.post("/admin/hr", status_code=201, tags=["Администратор"], dependencies=[Depends(require_admin)])
def create_hr(account: Account, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)) -> UserResponse:
    return create_account(db, account, UserRole.HR, admin.id)


@router.get("/admin/users", tags=["Администратор"], dependencies=[Depends(require_admin)])
def users(db: Session = Depends(get_db)) -> list[UserResponse]:
    return list(db.scalars(select(User).order_by(User.created_at.desc())))


@router.post("/hr/assessments", status_code=201, tags=["HR"])
def start_assessment(data: NewSession, hr: Principal = Depends(require_hr),
                     db: Session = Depends(get_db)) -> AssessmentResponse:
    if data.deadline and data.deadline <= db.scalar(select(func.clock_timestamp())):
        raise HTTPException(422, "Дедлайн должен быть в будущем")
    session = Assessment(**data.model_dump(), status=AssessmentStatus.ACTIVE, created_by=hr.id)
    db.add(session)
    db.flush()
    db.add(Activity(actor_id=hr.id, target_id=session.id, event="session_created"))
    result = AssessmentResponse.model_validate(session)
    db.commit()
    return result


@router.post("/hr/assessments/{assessment_id}/invitations", tags=["HR"], status_code=201)
def invite(assessment_id: UUID, data: Address, hr: Principal = Depends(require_hr),
           db: Session = Depends(get_db)):
    owned_active_assessment(db, assessment_id, hr.id)
    now = db.scalar(select(func.statement_timestamp()))
    existing = db.scalars(select(AssessmentInvitation).where(
        AssessmentInvitation.assessment_id == assessment_id,
        AssessmentInvitation.invited_email == data.email,
        AssessmentInvitation.revoked_at.is_(None)).with_for_update()).all()
    for previous in existing:
        if previous.accepted_at:
            raise HTTPException(409, "Кандидат уже присоединился к сессии")
        previous.revoked_at = now
    code = secrets.token_urlsafe(24)
    db.add(AssessmentInvitation(assessment_id=assessment_id, invited_email=data.email,
                                 token_hash=hashlib.sha256(code.encode()).hexdigest(),
                                 expires_at=now + timedelta(days=7)))
    db.commit()
    return {"code": code, "expires_at": now + timedelta(days=7)}


@router.get("/hr/assessments/{assessment_id}/invitations", tags=["HR"])
def roster(assessment_id: UUID, hr: Principal = Depends(require_hr), db: Session = Depends(get_db)):
    owned_active_assessment(db, assessment_id, hr.id)
    now = db.scalar(select(func.statement_timestamp()))
    rows = db.scalars(select(AssessmentInvitation).where(
        AssessmentInvitation.assessment_id == assessment_id, AssessmentInvitation.revoked_at.is_(None)
    ).order_by(AssessmentInvitation.created_at.desc()))
    return [{"id": row.id, "email": row.invited_email,
             "state": "joined" if row.accepted_at else "expired" if row.expires_at <= now else "waiting"}
            for row in rows]


@router.post("/invitations/accept", tags=["Кандидат"])
def join(data: Code, user: Principal = Depends(require_candidate), db: Session = Depends(get_db)):
    token_hash = hashlib.sha256(data.code.encode()).hexdigest()
    row = db.scalar(select(AssessmentInvitation).join(Assessment).where(
        AssessmentInvitation.token_hash == token_hash,
        AssessmentInvitation.invited_email == db.get(User, user.id).email,
        AssessmentInvitation.accepted_at.is_(None), AssessmentInvitation.revoked_at.is_(None),
        AssessmentInvitation.candidate_id.is_(None), Assessment.status == AssessmentStatus.ACTIVE,
    ).with_for_update(of=AssessmentInvitation))
    now = db.scalar(select(func.clock_timestamp()))
    if row is None or row.expires_at <= now or (row.assessment.deadline and row.assessment.deadline <= now):
        raise HTTPException(404, "Проверьте код, срок приглашения и email аккаунта")
    row.candidate_id, row.accepted_at = user.id, now
    db.add(Activity(actor_id=user.id, target_id=row.assessment_id, event="joined"))
    title = row.assessment.title
    db.commit()
    return {"title": title}


@router.get("/benchmarks", tags=["Метрики"])
def benchmarks(user: Principal = Depends(get_current_user)):
    if user.role not in (UserRole.ADMIN, UserRole.HR):
        raise HTTPException(403, "Только для HR и администратора")
    reports = []
    for mode in ("live", "mock"):
        file = PROJECT_ROOT / "evals" / "private" / f"dashboard-{mode}.json"
        if file.is_file():
            report = json.loads(file.read_text(encoding="utf-8"))
            if report["mode"] == mode:
                reports.append(report)
    return reports
