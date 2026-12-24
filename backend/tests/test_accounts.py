import secrets
from uuid import uuid4

import pytest

from app.accounts import Account, create_account
from app.models import UserRole
from test_stage_b import demo, stage_b_engine, publication


def account():
    return dict(full_name="Учебный участник", email=f"{uuid4().hex}@example.com",
                password=secrets.token_urlsafe(16))


def test_accounts_and_permissions(demo):
    client = demo["client"]
    data = account()
    auth = (data["email"], data["password"])
    for role in ("hr", "admin"):
        denied = client.post("/api/auth/register", json=dict(data, role=role))
        assert denied.status_code == 422 and data["password"] not in denied.text
    result = client.post("/api/auth/register", json=data)
    assert result.status_code == 201 and result.json()["role"] == "candidate"
    assert "password" not in result.text
    assert client.post("/api/auth/register", json=dict(data, email=data["email"].upper())).status_code == 409
    assert client.get("/api/tasks", auth=auth).json() == []
    assert client.get("/api/benchmarks", auth=auth).status_code == 403
    for actor in (demo["hr"], auth):
        assert client.get("/api/admin/users", auth=actor).status_code == 403
        assert client.post("/api/admin/hr", auth=actor, json=account()).status_code == 403
    admin = account()
    with demo["db"]() as db:
        create_account(db, Account(**admin), UserRole.ADMIN)
    root = (admin["email"], admin["password"])
    new_hr = account()
    assert client.post("/api/admin/hr", auth=root, json=new_hr).status_code == 201
    result = client.get("/api/admin/users", auth=root)
    assert result.status_code == 200 and "hashed_password" not in result.text
    hr = (new_hr["email"], new_hr["password"])
    session = client.post("/api/hr/assessments", auth=hr, json={"title": "Сессия анализа"}).json()
    path = "/api/hr/assessments/" + session["id"] + "/invitations"
    assert client.get(path, auth=demo["hr"]).status_code == 404
    assert client.post(path, auth=demo["hr"], json={"email": data["email"]}).status_code == 404
    issued = [client.post(path, auth=hr, json={"email": data["email"]}).json()["code"] for _ in range(2)]
    def join(actor, code):
        return client.post("/api/invitations/accept", auth=actor, json={"code": code}).status_code
    assert join(demo["candidate"], issued[1]) == 404
    assert join(auth, issued[0]) == 404
    assert join(auth, issued[1]) == 200
    assert join(auth, issued[1]) == 404
    assert client.get(path, auth=hr).json()[0]["state"] == "joined"
    task = client.post("/api/hr/tasks", auth=hr, json=publication(demo, assessment_id=session["id"])).json()
    available = client.get("/api/tasks", auth=auth).json()
    assert [t["assessment_task_id"] for t in available] == [task["assessment_task_id"]]
    assert "reference" not in available[0] and "criteria" not in available[0]
    assert client.get("/api/tasks/" + task["assessment_task_id"], auth=demo["candidate"]).status_code == 404
