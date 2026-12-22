import os
import secrets
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.core.auth import hash_password, verify_password
from app.core.database import get_db
from app.core.llm import maximum
from app.core.tasks import assessment_pack
from app.main import app
from app.models import (Assessment, AssessmentInvitation, AssessmentStatus, AssessmentTask,
                        Submission, SubmissionStatus, Task, User, UserRole)
from app.seed_demo import CANDIDATE_EMAIL, HR_EMAIL, demo_id, prepare_demo


class DemoFixture(dict):
    def __repr__(self):
        return "DemoFixture(учебные реквизиты скрыты)"


@pytest.fixture(scope="session")
def stage_b_engine():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Для тестов этапа B задайте TEST_DATABASE_URL отдельной учебной PostgreSQL 16")
    engine = create_engine(url, hide_parameters=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def demo(stage_b_engine, monkeypatch):
    password = secrets.token_urlsafe(18)
    monkeypatch.setenv("LLM_MODE", "mock")
    with stage_b_engine.connect() as connection:
        transaction = connection.begin()
        factory = sessionmaker(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
        with factory() as db:
            assessment_id, assignment_id = prepare_demo(db, lambda _: password)

        def db_override():
            with factory() as db:
                yield db

        app.dependency_overrides[get_db] = db_override
        try:
            with TestClient(app) as client:
                yield DemoFixture(client=client, db=factory, hr=(HR_EMAIL, password),
                                  candidate=(CANDIDATE_EMAIL, password), assessment=str(assessment_id),
                                  assignment=str(assignment_id))
        finally:
            app.dependency_overrides.pop(get_db, None)
            transaction.rollback()


def publication(demo, **changes):
    return {"assessment_id": demo["assessment"], "title": "План проверки качества",
            "brief": "Предложите план проверки качества нового процесса.",
            "criteria": [{"text": f"Проверяемое требование {n}", "weight": n + 1} for n in range(5)],
            "reference": "Учебный ориентир для проверки качества", **changes}


def publish(demo, **changes):
    response = demo["client"].post("/api/hr/tasks", auth=demo["hr"], json=publication(demo, **changes))
    assert response.status_code == 201
    return response.json()


def test_password_hash_is_salted_and_verified():
    password = secrets.token_urlsafe(18)
    a, b = hash_password(password), hash_password(password)
    assert a != b
    assert verify_password(password, a) and verify_password(password, b)
    assert not verify_password(password + "x", a)
    assert not verify_password(password, None)
    assert not verify_password(password, "invalid-format")


def test_demo_preparation_is_idempotent(demo):
    never_prompt = Mock(side_effect=AssertionError("Existing demo accounts must not prompt again"))
    with demo["db"]() as db:
        same = prepare_demo(db, never_prompt)
        assert tuple(map(str, same)) == (demo["assessment"], demo["assignment"])
        assert db.scalar(select(func.count(User.id)).where(User.email.in_([HR_EMAIL, CANDIDATE_EMAIL]))) == 2
        assert db.scalar(select(func.count(Assessment.id)).where(Assessment.id == demo_id("assessment"))) == 1
        assert db.scalar(select(func.count(AssessmentTask.id)).where(AssessmentTask.assessment_id == demo_id("assessment"))) == 1
        assert db.scalar(select(func.count(AssessmentInvitation.id)).where(AssessmentInvitation.assessment_id == demo_id("assessment"))) == 1
    never_prompt.assert_not_called()
    assert demo["client"].get("/api/auth/me", auth=demo["hr"]).json()["role"] == "hr"
    assert demo["client"].get("/api/auth/me", auth=demo["candidate"]).json()["role"] == "candidate"


def test_authentication_and_server_roles(demo, monkeypatch):
    client = demo["client"]
    assert client.get("/api/tasks").status_code == 401
    assert client.get("/api/auth/me", auth=(HR_EMAIL, secrets.token_urlsafe(18))).status_code == 401
    assert client.get("/api/hr/assessments", auth=demo["candidate"]).status_code == 403
    assert client.get("/api/tasks", auth=demo["hr"]).status_code == 403
    assert client.post("/api/hr/tasks", auth=demo["candidate"], json=publication(demo)).status_code == 403
    never_call = Mock(side_effect=AssertionError("Unauthorized candidate reached LLM"))
    monkeypatch.setattr("app.api.create_client", never_call)
    assert client.post("/api/hr/tasks/draft", auth=demo["candidate"],
                       json={"title": "Тема", "brief": "Новый бриф"}).status_code == 403
    never_call.assert_not_called()
    assert client.post("/api/register", json={"role": "admin"}).status_code == 404


def test_draft_clarification_edit_and_publication(demo):
    client = demo["client"]
    title = "Процедура приёмки оборудования"
    clarification = client.post("/api/hr/tasks/draft", auth=demo["hr"], json={"title": title, "brief": "Сравни."})
    assert clarification.status_code == 200 and clarification.json()["clarification"]
    assert "criteria" not in clarification.json() and "reference" not in clarification.json()
    brief = "Опишите порядок приёмки; укажите документы; назовите риски; назначьте ответственного."
    draft = client.post("/api/hr/tasks/draft", auth=demo["hr"], json={"title": title, "brief": brief})
    assert draft.status_code == 200
    result = draft.json()
    assert result["mode"] == "mock" and len(result["criteria"]) == 4
    with demo["db"]() as db:
        assert db.scalar(select(func.count(AssessmentTask.id)).where(AssessmentTask.assessment_id == demo_id("assessment"))) == 1
    edited = result["criteria"][:3] + [{"text": "Указан срок проверки", "weight": 4}, {"text": "Проверен комплект", "weight": 2}]
    created = publish(demo, title=title, brief=brief, criteria=edited, reference="Собственный утверждённый ориентир HR")
    UUID(created["task_id"])
    assert len(created["criteria"]) == 5 and created["version"] == "v1"
    with demo["db"]() as db:
        task = db.get(Task, UUID(created["task_id"]))
        assert set(task.criteria) == {"version", "items", "reference"}
        pack = assessment_pack(task)
        assert pack["task_id"] == created["task_id"] and pack["brief"] == brief
        assert len(pack["criteria"]) == 5 and maximum(pack) == 18
        assert pack["reference"] == "Собственный утверждённый ориентир HR"
    owned = client.get(f"/api/hr/tasks/{created['assessment_task_id']}", auth=demo["hr"])
    assert owned.json() == created


def test_manual_new_topic_never_discloses_rubric(demo):
    private_marker = "PRIVATE-REFERENCE-FOR-HR"
    created = publish(demo, title="Незнакомая тема", criteria=[f"Требование {i}" for i in range(7)],
                      reference=private_marker)
    client = demo["client"]
    tasks = client.get("/api/tasks", auth=demo["candidate"])
    assert tasks.status_code == 200
    assert len(tasks.json()) == 2
    for row in tasks.json():
        assert set(row) == {"assessment_task_id", "title", "brief"}
    detail = client.get(f"/api/tasks/{created['assessment_task_id']}", auth=demo["candidate"])
    assert detail.status_code == 200 and detail.json()["title"] == "Незнакомая тема"
    assert set(detail.json()) == {"assessment_task_id", "title", "brief"}
    assert private_marker not in tasks.text and private_marker not in detail.text
    assert created["task_id"] not in detail.text
    assert client.get(f"/api/hr/tasks/{created['assessment_task_id']}", auth=demo["candidate"]).status_code == 403


def test_unknown_uuid_and_public_fields_are_rejected(demo):
    client = demo["client"]
    unknown = str(uuid4())
    assert client.get(f"/api/tasks/{unknown}", auth=demo["candidate"]).status_code == 404
    assert client.get(f"/api/hr/tasks/{unknown}", auth=demo["hr"]).status_code == 404
    assert client.post("/api/hr/tasks", auth=demo["hr"], json=publication(demo, assessment_id=unknown)).status_code == 404
    for field in ("role", "candidate_id", "created_by", "task_id", "version"):
        response = client.post("/api/hr/tasks", auth=demo["hr"], json=publication(demo, **{field: unknown}))
        assert response.status_code == 422
    for invalid in ([], ["один", "ОДИН"], [{"text": "x", "weight": True}], [{"text": "x", "weight": 0}]):
        assert client.post("/api/hr/tasks", auth=demo["hr"], json=publication(demo, criteria=invalid)).status_code == 422


def test_version_preserves_past_submission_and_rubric(demo):
    original = publish(demo)
    original_assignment = UUID(original["assessment_task_id"])
    submission_id = uuid4()
    with demo["db"]() as db:
        db.add(Submission(id=submission_id, assessment_task_id=original_assignment,
                          candidate_id=demo_id("candidate"), answer="Зафиксированный учебный ответ",
                          status=SubmissionStatus.SUBMITTED))
        db.commit()
    content = publication(demo, title="Изменённая тема", criteria=["Новый критерий"], reference="Новый ориентир")
    content.pop("assessment_id")
    client = demo["client"]
    endpoint = f"/api/hr/tasks/{original_assignment}/versions"
    response = client.post(endpoint, auth=demo["hr"], json=content)
    assert response.status_code == 201
    revised = response.json()
    assert revised["version"] == "v2"
    assert revised["assessment_task_id"] != original["assessment_task_id"]
    assert revised["task_id"] != original["task_id"]
    assert client.post(endpoint, auth=demo["hr"], json=content).status_code == 409
    assert client.get(f"/api/hr/tasks/{original_assignment}", auth=demo["hr"]).json() == original
    assert client.get(f"/api/tasks/{original_assignment}", auth=demo["candidate"]).status_code == 404
    visible = client.get("/api/tasks", auth=demo["candidate"]).json()
    assert revised["assessment_task_id"] in {row["assessment_task_id"] for row in visible}
    assert original["assessment_task_id"] not in {row["assessment_task_id"] for row in visible}
    with demo["db"]() as db:
        old_submission = db.get(Submission, submission_id)
        assert old_submission.assessment_task_id == original_assignment
        assert old_submission.answer == "Зафиксированный учебный ответ"
        assert assessment_pack(old_submission.assessment_task.task)["version"] == "v1"
        assert assessment_pack(old_submission.assessment_task.task)["reference"] == original["reference"]


def test_foreign_assessment_and_assignment_are_hidden(demo):
    foreign_id, foreign_assignment_id = uuid4(), uuid4()
    with demo["db"]() as db:
        owner = User(email=f"{uuid4()}@example.com", full_name="Другой вымышленный HR",
                     hashed_password=hash_password(secrets.token_urlsafe(18)), role=UserRole.HR)
        assessment = Assessment(id=foreign_id, title="Чужая учебная сессия", creator=owner, status=AssessmentStatus.ACTIVE)
        task = Task(title="Чужая тема", description="Учебный бриф", criteria={"version": "v1", "items": ["Пункт"], "reference": "Ориентир"})
        db.add(AssessmentTask(id=foreign_assignment_id, assessment=assessment, task=task, position=1))
        db.commit()
    client = demo["client"]
    assert client.get(f"/api/tasks/{foreign_assignment_id}", auth=demo["candidate"]).status_code == 404
    assert client.get(f"/api/hr/tasks/{foreign_assignment_id}", auth=demo["hr"]).status_code == 404
    assert client.post("/api/hr/tasks", auth=demo["hr"], json=publication(demo, assessment_id=str(foreign_id))).status_code == 404
    version = publication(demo)
    version.pop("assessment_id")
    assert client.post(f"/api/hr/tasks/{foreign_assignment_id}/versions", auth=demo["hr"], json=version).status_code == 404
    assert str(foreign_id) not in client.get("/api/hr/assessments", auth=demo["hr"]).text


@pytest.mark.parametrize("state", ["revoked", "unaccepted", "expired_before_acceptance", "closed"])
def test_candidate_requires_active_accepted_membership(demo, state):
    with demo["db"]() as db:
        invite = db.get(AssessmentInvitation, demo_id("invitation"))
        if state == "revoked":
            invite.revoked_at = datetime.now(timezone.utc)
        elif state == "unaccepted":
            invite.accepted_at = None
        elif state == "expired_before_acceptance":
            invite.expires_at = invite.accepted_at - timedelta(seconds=1)
        else:
            db.get(Assessment, demo_id("assessment")).status = AssessmentStatus.CLOSED
        db.commit()
    client = demo["client"]
    assert client.get("/api/tasks", auth=demo["candidate"]).json() == []
    assert client.get(f"/api/tasks/{demo['assignment']}", auth=demo["candidate"]).status_code == 404
    if state == "closed":
        assert client.post("/api/hr/tasks", auth=demo["hr"], json=publication(demo)).status_code == 409


def test_provider_failure_does_not_save_or_expose_data(demo, monkeypatch):
    monkeypatch.setattr("app.api.create_client", Mock(side_effect=RuntimeError("PRIVATE-PROVIDER-DATA")))
    response = demo["client"].post("/api/hr/tasks/draft", auth=demo["hr"],
                                   json={"title": "Учебная тема", "brief": "Опишите новую задачу"})
    assert response.status_code == 502 and "PRIVATE-PROVIDER-DATA" not in response.text
    with demo["db"]() as db:
        assert db.scalar(select(func.count(AssessmentTask.id)).where(AssessmentTask.assessment_id == demo_id("assessment"))) == 1
