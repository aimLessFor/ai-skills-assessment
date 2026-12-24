import secrets
from uuid import UUID, uuid4

from sqlalchemy import func, select

from app.core.auth import hash_password
from app.models import HRReview, User, UserRole
from app.models.user import Activity
from test_stage_b import demo, publish, stage_b_engine
from test_stage_c import post, report


def profile(demo):
    response = demo["client"].get("/api/profile/ai-usage", auth=demo["candidate"])
    assert response.status_code == 200
    return response.json()


def test_approval_owner_replay_and_reload(demo):
    task = publish(demo, criteria=["Первый", "Второй", "Третий", "Четвёртый"])
    saved = post(demo, assignment=task["assessment_task_id"])
    assert saved.status_code == 201
    sid = saved.json()["id"]
    assert profile(demo) == []
    url = f"/api/hr/submissions/{sid}/review"
    body = {"decision": "approved", "approved_text": "Проверять исходные данные перед ответом."}
    client = demo["client"]
    assert client.post(url, auth=demo["candidate"], json=body).status_code == 403
    assert client.post(url, auth=demo["hr"], json={**body, "author_id": str(uuid4())}).status_code == 422
    assert client.post(url, auth=demo["hr"], json={"decision": "approved", "approved_text": "  "}).status_code == 422
    first = client.post(url, auth=demo["hr"], json=body)
    assert first.status_code == 200
    second = client.post(url, auth=demo["hr"], json=body)
    assert second.json() == first.json()
    assert client.post(url, auth=demo["hr"], json={"decision": "rejected"}).status_code == 409
    assert client.post(url, auth=demo["hr"], json={**body, "approved_text": "Подмена"}).status_code == 409
    current = report(demo, sid)
    assert current["processing_status"] == "approved" and current["review"] == first.json()
    assert len(current["evaluation"]["scores"]["items"]) == 4
    assert len(profile(demo)) == 1 and profile(demo)[0]["recommendation"] == body["approved_text"]
    assert client.get(f"/api/submissions/{sid}", auth=demo["candidate"]).json()["processing_status"] == "approved"
    with demo["db"]() as db:
        assert db.scalar(select(func.count(HRReview.id))) == 1


def test_foreign_hr_and_rejected_review(demo):
    saved = post(demo)
    sid = saved.json()["id"]
    password = secrets.token_urlsafe(18)
    email = f"{uuid4()}@example.com"
    with demo["db"]() as db:
        db.add(User(email=email, full_name="Другой HR", role=UserRole.HR, hashed_password=hash_password(password)))
        db.commit()
    client = demo["client"]
    url = f"/api/hr/submissions/{sid}/review"
    assert client.delete(f"/api/hr/submissions/{sid}/report", auth=(email, password)).status_code == 404
    assert client.post(url, auth=(email, password), json={"decision": "approved", "approved_text": "Текст"}).status_code == 404
    refused = client.post(url, auth=demo["hr"], json={"decision": "rejected"})
    assert refused.status_code == 200 and refused.json()["approved_text"] is None
    assert client.post(url, auth=demo["hr"], json={"decision": "rejected"}).json() == refused.json()
    assert client.post(url, auth=demo["hr"], json={"decision": "approved", "approved_text": "Текст"}).status_code == 409
    assert report(demo, sid)["processing_status"] == "rejected"
    assert profile(demo) == []


def test_delete_report_preserves_submission_and_profile(demo):
    client, hr, candidate = demo["client"], demo["hr"], demo["candidate"]
    sid = post(demo).json()["id"]
    path = f"/api/hr/submissions/{sid}"
    url = path + "/report"
    assert client.delete(url, auth=candidate).status_code == 403
    assert client.delete(f"/api/hr/submissions/{uuid4()}/report", auth=hr).status_code == 404
    body = {"decision": "approved", "approved_text": "Проверять данные."}
    assert client.post(path + "/review", auth=hr, json=body).status_code == 200
    before = profile(demo)
    assert before
    for _ in range(2):
        assert client.delete(url, auth=hr).json() == {"removed": True}
    assert sid not in {r["id"] for r in client.get("/api/hr/submissions", auth=hr).json()}
    assert client.get(url, auth=hr).status_code == 404
    assert client.get(path + "/skills", auth=hr).status_code == 404
    assert client.post(path + "/review", auth=hr, json=body).status_code == 404
    assert client.get(f"/api/submissions/{sid}", auth=candidate).json()["processing_status"] == "approved"
    assert profile(demo) == before
    with demo["db"]() as db:
        assert db.scalars(select(Activity).where(Activity.target_id == UUID(sid),
                                                 Activity.event == "report_removed")).one()


def test_failed_report_retry(demo, monkeypatch):
    client, hr = demo["client"], demo["hr"]
    def fail():
        raise ValueError("Unavailable configuration")

    with monkeypatch.context() as patch:
        patch.setattr("app.core.submissions.create_client", fail)
        sid = post(demo).json()["id"]
    url = f"/api/hr/submissions/{sid}/report"
    assert client.delete(url, auth=hr).status_code == 200
    assert client.get(url, auth=hr).status_code == 404
    assert post(demo).json()["processing_status"] == "pending_hr"
    assert client.get(url, auth=hr).json()["evaluation"]


def test_review_before_evaluation(demo, monkeypatch):
    def fail():
        raise ValueError("Unavailable configuration")
    monkeypatch.setattr("app.core.submissions.create_client", fail)
    failed = post(demo)
    assert failed.status_code == 503
    url = f"/api/hr/submissions/{failed.json()['id']}/review"
    assert demo["client"].post(url, auth=demo["hr"], json={"decision": "rejected"}).status_code == 409
    assert profile(demo) == []
