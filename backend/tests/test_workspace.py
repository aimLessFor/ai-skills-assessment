import secrets
from uuid import UUID, uuid4

from app.core.auth import hash_password
from app.models import Submission, User, UserRole
from test_stage_b import demo, publication, publish, stage_b_engine
from test_stage_c import post


def test_library_only_current_version(demo):
    client, hr = demo["client"], demo["hr"]
    original = publish(demo)
    content = publication(demo, title="Новый вариант", criteria=["Один", "Два", "Три"])
    content.pop("assessment_id")
    original_id = original["assessment_task_id"]
    revised = client.post(f"/api/hr/tasks/{original_id}/versions", auth=hr, json=content).json()
    cards = client.get("/api/hr/library", auth=hr).json()["items"]
    assert original_id not in {x["assessment_task_id"] for x in cards}
    card = next(x for x in cards if x["task_id"] == revised["task_id"])
    assert card["version"] == "v2" and len(card["criteria"]) == 3
    assert card["reference"] == revised["reference"]
    assert client.get("/api/hr/library", auth=demo["candidate"]).status_code == 403
    assert client.get("/api/hr/library").status_code == 401


def test_skills_scope_and_legacy(demo):
    client, hr = demo["client"], demo["hr"]
    sid = post(demo).json()["id"]
    other = post(demo, assignment=publish(demo)["assessment_task_id"]).json()["id"]
    url = f"/api/hr/submissions/{sid}/skills"
    assert client.get(url, auth=demo["candidate"]).status_code == 403
    email, password = f"{uuid4()}@example.com", secrets.token_urlsafe(24)
    with demo["db"]() as db:
        db.add(User(email=email, full_name="Другой HR", role=UserRole.HR, hashed_password=hash_password(password)))
        old = db.get(Submission, UUID(other))
        old.processing = {**old.processing, "prompt_analysis": {}}
        db.commit()
    assert client.get(url, auth=(email, password)).status_code == 404
    assert client.get("/api/hr/library", auth=(email, password)).json()["items"] == []
    data = {x["id"]: x for x in client.get(url, auth=hr).json()}
    assert data[sid]["prompt"] == 0 and data[sid]["answer"] == 0 and len(data[sid]["axes"]) == 4
    assert data[other]["prompt"] is None and data[other]["axes"] is None
    assert "expert" not in data[sid] and "reference" not in data[sid]
    with demo["db"]() as db:
        old = db.get(Submission, UUID(other))
        old.processing = {**old.processing, "mode": "live"}
        db.commit()
    assert [x["id"] for x in client.get(url, auth=hr).json()] == [sid]
