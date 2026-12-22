"""Prepare two fictional users and their demo assessment without duplicates."""
import hashlib
import secrets
from datetime import timedelta
from getpass import getpass
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import hash_password
from app.core.database import SessionLocal
from app.core.llm import manual_task
from app.models import Assessment, AssessmentInvitation, AssessmentStatus, AssessmentTask, Task, User, UserRole

HR_EMAIL = "skillai.hr.demo@example.com"
CANDIDATE_EMAIL = "skillai.candidate.demo@example.com"
DEMO_TITLE = "Учебная сессия SkillAI"


def demo_id(name):
    return uuid5(NAMESPACE_URL, f"https://example.com/skillai/local-demo/{name}")


def ensure_user(db: Session, email: str, role: UserRole, full_name: str, password_provider):
    identifier = demo_id(role.value)
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        if user.id != identifier or user.role != role:
            raise ValueError("Демонстрационная учётная запись конфликтует с существующей записью")
        return user
    if db.get(User, identifier) is not None:
        raise ValueError("Идентификатор демонстрационной учётной записи уже занят")
    user = User(id=identifier, email=email, role=role, full_name=full_name,
                hashed_password=hash_password(password_provider(email)))
    db.add(user)
    db.flush()
    return user


def prepare_demo(db: Session, password_provider):
    with db.begin():
        # PostgreSQL transaction lock protects the fixed demo identifiers from two
        # simultaneous preparation commands. It is released on commit or rollback.
        db.execute(select(func.pg_advisory_xact_lock(781349165)))
        hr = ensure_user(db, HR_EMAIL, UserRole.HR, "Учебный HR", password_provider)
        candidate = ensure_user(db, CANDIDATE_EMAIL, UserRole.CANDIDATE, "Учебный кандидат", password_provider)

        assessment_id = demo_id("assessment")
        assessment = db.scalar(select(Assessment).where(Assessment.id == assessment_id).with_for_update())
        if assessment is None:
            assessment = Assessment(id=assessment_id, title=DEMO_TITLE, description="Вымышленная локальная сессия",
                                    created_by=hr.id, status=AssessmentStatus.ACTIVE)
            db.add(assessment)
            db.flush()
        elif assessment.created_by != hr.id or assessment.status != AssessmentStatus.ACTIVE:
            raise ValueError("Демонстрационная сессия принадлежит другому владельцу или закрыта")

        task_id = demo_id("task")
        task = db.get(Task, task_id)
        if task is None:
            card = manual_task("Напишите краткое уведомление о переносе встречи на 15:00 и попросите подтвердить получение.",
                               ["Указано новое время 15:00", "Есть просьба подтвердить получение"],
                               "Встреча переносится на 15:00. Пожалуйста, подтвердите получение уведомления.",
                               task_id=task_id)
            task = Task(id=task_id, title="Уведомление о встрече", description=card["brief"],
                        criteria={"version": card["version"], "items": card["criteria"], "reference": card["reference"]})
            db.add(task)
            db.flush()

        assignment_id = demo_id("assignment")
        assignment = db.get(AssessmentTask, assignment_id)
        if assignment is None:
            position = db.scalar(select(func.max(AssessmentTask.position)).where(AssessmentTask.assessment_id == assessment_id))
            db.add(AssessmentTask(id=assignment_id, assessment_id=assessment_id, task_id=task.id,
                                  position=(position or 0) + 1))
        elif assignment.assessment_id != assessment_id or assignment.task_id != task_id:
            raise ValueError("Демонстрационное назначение конфликтует с существующей записью")

        invitation_id = demo_id("invitation")
        invitation = db.get(AssessmentInvitation, invitation_id)
        if invitation is None:
            now = db.scalar(select(func.statement_timestamp()))
            db.add(AssessmentInvitation(id=invitation_id, assessment_id=assessment_id, candidate_id=candidate.id,
                                        invited_email=candidate.email, token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
                                        accepted_at=now, expires_at=now + timedelta(days=30)))
        elif (invitation.assessment_id != assessment_id or invitation.candidate_id != candidate.id
              or invitation.revoked_at is not None or invitation.accepted_at is None
              or invitation.accepted_at > invitation.expires_at):
            raise ValueError("Демонстрационное приглашение недействительно; существующая запись сохранена")

    return assessment_id, assignment_id


def read_password(email):
    password = getpass(f"Пароль для {email} (ввод скрыт): ")
    if password != getpass("Повторите пароль: "):
        raise ValueError("Пароли не совпадают")
    return password


def main():
    try:
        with SessionLocal() as db:
            assessment_id, assignment_id = prepare_demo(db, read_password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    except Exception:
        raise SystemExit("Не удалось подготовить демоданные. Проверьте конфигурацию БД и применение миграций.") from None
    print("Учебные учётные записи готовы")
    print(f"HR: {HR_EMAIL}")
    print(f"Кандидат: {CANDIDATE_EMAIL}")
    print(f"Сессия: {assessment_id}")
    print(f"Начальное назначение: {assignment_id}")


if __name__ == "__main__":
    main()
