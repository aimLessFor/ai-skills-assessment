from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from app.accounts import Account, create_account
from app.models import Assessment, AssessmentInvitation, User, UserRole
from app.models.user import Activity
from sqlalchemy import select
from test_accounts import account
from test_stage_b import demo, publish, stage_b_engine


def setup_session(demo, **rules):
    client, hr, candidate = demo["client"], demo["hr"], demo["candidate"]
    group = client.post("/api/hr/assessments", auth=hr,
                        json=dict(title="Вторая группа", vacancy="Редактор", **rules)).json()
    path = "/api/hr/assessments/" + group["id"]
    code = client.post(path + "/invitations", auth=hr, json={"email": candidate[0]}).json()["code"]
    assert client.post("/api/invitations/accept", auth=candidate, json={"code": code}).status_code == 200
    task = publish(demo, assessment_id=group["id"], criteria=["Сроки", "Точность", "Тон"])
    return group["id"], task["assessment_task_id"]


def test_timed_revisions_and_review(demo):
    c, hr, actor = demo["client"], demo["hr"], demo["candidate"]
    sid, task = setup_session(demo, minutes=10, max_steps=2)
    def send(step, text):
        return c.post("/api/submissions", auth=actor, json=dict(assessment_task_id=task, prompt=text, step=step))
    assert c.get("/api/tasks/" + task, auth=actor).status_code == 404
    assert send(1, "Начало").status_code == 404
    start = "/api/schedule/" + sid + "/start"
    end = c.post(start, auth=actor).json()["end"]
    assert c.post(start, auth=actor).json()["end"] == end
    assert send(2, "Пропуск").status_code == 409
    first = send(1, "Начало").json()
    second = send(2, "Уточнение").json()
    assert second["step"] == 2 and second["id"] != first["id"]
    assert second["prompt"] == "Уточнение" and "evaluation" not in second
    assert send(2, "Уточнение").json()["id"] == second["id"]
    assert send(2, "Подмена").status_code == 409 and send(3, "Лишняя").status_code == 409
    assert send(1, "Начало").json()["answer"] == first["answer"]
    for row, expected in [(first, 409), (second, 200), (second, 200)]:
        result = c.post("/api/hr/submissions/"+row["id"]+"/review", auth=hr,
                        json={"decision":"approved", "approved_text":"Проверено"})
        assert result.status_code == expected
    assert len(c.get("/api/profile/ai-usage", auth=actor).json()) == 1
    assert c.get("/api/hr/analytics", auth=actor).status_code == 403
    group = next(g for g in c.get("/api/hr/analytics", auth=hr).json() if g["id"]==sid)
    assert group["invited"] == 1 and len(group["participants"][0]["works"]) == 2
    path = "/api/hr/assessments/"+sid+"/close"
    assert c.post(path,auth=actor).status_code == 403
    assert c.post(path,auth=hr).status_code == 200
    assert c.get("/api/tasks/"+task,auth=actor).status_code == 404
    assert next(g for g in c.get("/api/hr/analytics",auth=hr).json() if g["id"]==sid)["archived"]


def test_remove_session(demo):
    c, hr, candidate = demo["client"], demo["hr"], demo["candidate"]
    sid, task = setup_session(demo)
    path = "/api/hr/assessments/" + sid
    other = account()
    with demo["db"]() as db:
        create_account(db, Account(**other), UserRole.HR)
    assert c.delete(path, auth=candidate).status_code == 403
    assert c.delete(path, auth=(other["email"], other["password"])).status_code == 404
    submission = c.post("/api/submissions", auth=candidate,
                        json=dict(assessment_task_id=task, prompt="Подготовь письмо")).json()
    for _ in range(2):
        assert c.delete(path, auth=hr).json() == {"removed": True}
    for url in ("/api/hr/assessments", "/api/hr/analytics"):
        assert sid not in {g["id"] for g in c.get(url, auth=hr).json()}
    assert c.get("/api/tasks/" + task, auth=candidate).status_code == 404
    assert c.post(path + "/close", auth=hr).status_code == 404
    assert c.get("/api/hr/submissions/" + submission["id"] + "/report", auth=hr).json()["evaluation"]
    with demo["db"]() as db:
        assert db.scalars(select(Activity).where(Activity.target_id == UUID(sid),
                                                 Activity.event == "session_removed")).one()


def test_remove_archived_session(demo):
    c, hr = demo["client"], demo["hr"]
    sid, _ = setup_session(demo)
    path = "/api/hr/assessments/" + sid
    assert c.post(path + "/close", auth=hr).status_code == 200
    assert c.delete(path, auth=hr).status_code == 200
    assert sid not in {g["id"] for g in c.get("/api/hr/analytics", auth=hr).json()}


def test_expiration(demo):
    c, actor = demo["client"], demo["candidate"]
    sid, task = setup_session(demo, minutes=1)
    c.post("/api/schedule/"+sid+"/start",auth=actor)
    past = datetime.now(timezone.utc)-timedelta(days=1)
    for reason in ("timer","deadline"):
        with demo["db"]() as db:
            inv = db.scalar(select(AssessmentInvitation).where(AssessmentInvitation.assessment_id==UUID(sid)))
            inv.timer_start = past if reason=="timer" else datetime.now(timezone.utc)
            if reason=="deadline":
                db.get(Assessment,UUID(sid)).deadline=past
            db.commit()
        assert c.post("/api/submissions",auth=actor,json=dict(assessment_task_id=task,prompt="Поздно")).status_code == 409


def test_admin_actions_and_recovery(demo):
    c=demo["client"]
    admin, data, replacement=account(),account(),account()
    with demo["db"]() as db:
        root=create_account(db,Account(**admin),UserRole.ADMIN)
        target=create_account(db,Account(**data),UserRole.HR)
    auth=(admin["email"],admin["password"])
    old=(data["email"],data["password"])
    url=f"/api/admin/users/{target.id}/action"
    def action(name):
        return c.post(url,auth=auth,json={"action":name})
    assert c.post(url,auth=old,json={"action":"reset"}).status_code==403
    assert c.post(f"/api/admin/users/{root.id}/action",auth=auth,json={"action":"block"}).status_code==403
    assert action("block").status_code==200
    assert c.get("/api/auth/me",auth=old).status_code==401
    assert action("reset").status_code==409
    assert action("unblock").status_code==200
    def recover(code):
        return c.post("/api/auth/recover",json=dict(code=code,email=data["email"],password=replacement["password"]))
    expired=action("reset").json()["code"]
    with demo["db"]() as db:
        db.get(User,target.id).reset_until=datetime.now(timezone.utc)-timedelta(seconds=1)
        db.commit()
    assert recover(expired).status_code==400
    code=action("reset").json()["code"]
    assert recover(code).status_code==200 and recover(code).status_code==400
    assert c.get("/api/auth/me",auth=old).status_code==401
    assert c.get("/api/auth/me",auth=(data["email"],replacement["password"])).status_code==200
    log=c.get("/api/admin/activity",auth=auth)
    assert code not in log.text and "recovered" in log.text
    assert c.get("/api/admin/activity",auth=demo["candidate"]).status_code==403
