"""End-to-end SkillAI evaluation against an isolated PostgreSQL 16 database."""
import argparse
import contextvars
import hashlib
import json
import os
import secrets
import socket
import sys
import threading
import time
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT.parent / "backend"
sys.path.insert(0, str(BACKEND))
CHECKS = ("answer_ok", "structure_ok", "rubric_ok", "reference_ok", "stored_ok")
CURRENT_TRACE = contextvars.ContextVar("evaluation_trace")


def verified_database():
    """Validate the destination before importing application settings or writing."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    raw = os.getenv("TEST_DATABASE_URL")
    working = os.getenv("SKILLAI_WORK_DB_NAME")
    if not raw or not working or working != working.strip():
        raise ValueError("Задайте TEST_DATABASE_URL и SKILLAI_WORK_DB_NAME")
    url = make_url(raw)
    if (url.get_backend_name() != "postgresql" or not url.host or not url.database
            or not url.database.startswith("skillai_eval_") or url.database == working):
        raise ValueError("Требуется отдельная PostgreSQL с именем skillai_eval_*")
    configured = os.getenv("DATABASE_URL")
    if configured and make_url(configured).database not in (working, url.database):
        raise ValueError("Неясная конфигурация DATABASE_URL")
    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as conn:
            name, version = conn.execute(text(
                "SELECT current_database(), current_setting('server_version_num')")).one()
        if name != url.database or name == working or int(version) // 10000 != 16:
            raise ValueError("Имя или версия тестовой PostgreSQL не совпадает")
    finally:
        engine.dispose()
    os.environ["DATABASE_URL"] = raw
    return name


def prepare_database():
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(cfg, "head")


def load_inputs(plan_path, tasks_path):
    from app.core.llm import task_card

    plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    tasks = json.loads(tasks_path.read_text(encoding="utf-8-sig"))
    cards = {}
    for data in tasks:
        card = task_card(data)
        if card["task_id"] in cards:
            raise ValueError("Повтор карточки")
        cards[card["task_id"]] = card
    if not plan or len({c["id"] for c in plan}) != len(plan):
        raise ValueError("Пустой план или повтор id")
    for case in plan:
        if not all(isinstance(case[key], str) for key in ("id", "task_id", "prompt")):
            raise ValueError("Неверный формат кейса")
        if not case["prompt"].strip() and case["task_id"] not in cards:
            raise ValueError("Кейс с пустым промптом требует существующую карточку")
    return plan, cards


def make_users():
    from app.core.auth import hash_password
    from app.core.database import SessionLocal
    from app.models import Assessment, AssessmentInvitation, AssessmentStatus, User, UserRole

    password = secrets.token_urlsafe(24)
    with SessionLocal.begin() as db:
        users = []
        for role in (UserRole.HR, UserRole.CANDIDATE):
            user = User(email=f"eval-{uuid4().hex}@example.com", role=role,
                        full_name="Учебный пользователь", hashed_password=hash_password(password))
            db.add(user)
            users.append(user)
        db.flush()
        hr, candidate = users
        assessment = Assessment(title="Учебный прогон", created_by=hr.id, status=AssessmentStatus.ACTIVE)
        db.add(assessment)
        db.flush()
        now = datetime.now(timezone.utc)
        db.add(AssessmentInvitation(assessment_id=assessment.id, candidate_id=candidate.id,
                                    invited_email=candidate.email, accepted_at=now,
                                    expires_at=now + timedelta(days=1),
                                    token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest()))
        return assessment.id, candidate.id, (candidate.email, password)


def assignment_for(assessment_id, card, position):
    from sqlalchemy import select
    from app.core.database import SessionLocal
    from app.core.tasks import assessment_pack
    from app.models import AssessmentTask, Task

    with SessionLocal.begin() as db:
        if card is None:
            while True:
                missing = uuid4()
                if db.get(AssessmentTask, missing) is None:
                    return missing, None, {}
        task = Task(title=card["task_id"], description=card["brief"],
                    criteria={"version": card["version"], "items": card["criteria"],
                              "reference": card["reference"]})
        assignment = AssessmentTask(assessment_id=assessment_id, task=task, position=position)
        db.add(assignment)
        db.flush()
        actual = db.scalar(select(AssessmentTask).where(AssessmentTask.id == assignment.id))
        pack = assessment_pack(actual.task)
        if pack != dict(card, task_id=str(actual.task_id)):
            raise ValueError("Сохранённая карточка отличается от утверждённой")
        return actual.id, pack, {str(actual.task_id): actual.task.title}


def model_calls(response):
    for choice in response.choices:
        call = choice.message.function_call
        if call is not None:
            yield {"name": getattr(call, "name", None), "arguments": deepcopy(getattr(call, "arguments", None))}


class Trace:
    def __init__(self):
        self.calls = []
        self.attempts = []
        self.grade_inputs = []
        self.lock = threading.Lock()

    def record(self, operation, payload, *, capture):
        from app.core.llm import ANSWER_MODEL

        if payload["model"] == ANSWER_MODEL:
            stage = "generation"
        elif payload.get("function_call") == "auto":
            stage = "tool_request"
        else:
            data = json.loads(payload["messages"][-1]["content"])
            stage = "prompt_analysis" if "prompt" in data else "grading"
        started = time.monotonic()
        with self.lock:
            event = {"stage": stage, "status": "started"}
            self.attempts.append(event)
            if stage == "grading":
                self.grade_inputs.append(deepcopy(data))
        try:
            response = operation(payload)
        except Exception as exc:
            with self.lock:
                event["status"] = type(exc).__name__
                event["latency_ms"] = round((time.monotonic() - started) * 1000, 2)
            raise
        with self.lock:
            event["status"] = "received"
            usage = getattr(response, "usage", None)
            if usage is not None:
                for key, field in (("input", "prompt_tokens"), ("output", "completion_tokens"),
                                   ("cached", "precached_prompt_tokens")):
                    value = getattr(usage, field, None)
                    if type(value) is int and value >= 0:
                        event[key] = value
            event["latency_ms"] = round((time.monotonic() - started) * 1000, 2)
            if capture:
                self.calls.extend(model_calls(response))
        return response

    def snapshot(self):
        with self.lock:
            return deepcopy(self.calls), [dict(event) for event in self.attempts], deepcopy(self.grade_inputs)


class SDKTrace:
    """Observe individual SDK chat attempts, including LiveClient retries."""
    def __init__(self, sdk, trace):
        self.sdk, self.trace = sdk, trace

    def chat(self, payload):
        return self.trace.record(self.sdk.chat, payload, capture=True)

    def close(self):
        self.sdk.close()


class MockTrace:
    mode = "mock"

    def __init__(self, client, trace):
        self.client, self.trace = client, trace

    def __enter__(self):
        self.client.__enter__()
        return self

    def __exit__(self, *exc):
        return self.client.__exit__(*exc)

    def chat(self, payload):
        return self.trace.record(self.client.chat, payload, capture=True)


@contextmanager
def application_server(mode, traces, mock_factory=None):
    import uvicorn
    from app.core import submissions
    from app.core.llm import MockClient, create_client
    from app.main import app

    original = submissions.create_client

    def factory():
        trace = CURRENT_TRACE.get()
        if mode == "mock":
            return MockTrace((mock_factory or MockClient)(), trace)
        client = create_client(mode="live", env_file=None)
        client.client = SDKTrace(client.client, trace)
        return client

    class ScopedTrace:
        async def __call__(self, scope, receive, send):
            token = None
            if scope["type"] == "http":
                key = dict(scope["headers"]).get(b"x-eval-trace", b"").decode("ascii")
                if key in traces:
                    token = CURRENT_TRACE.set(traces[key])
            try:
                await app(scope, receive, send)
            finally:
                if token is not None:
                    CURRENT_TRACE.reset(token)

    submissions.create_client = factory
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    server = uvicorn.Server(uvicorn.Config(ScopedTrace(), log_level="critical", access_log=False,
                                          lifespan="off", timeout_graceful_shutdown=2))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    try:
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started:
            if not thread.is_alive() or time.monotonic() >= deadline:
                raise RuntimeError("Не удалось запустить локальный HTTP-сервер")
            time.sleep(.02)
        yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        listener.close()
        submissions.create_client = original


def normalized_calls(calls, uuid_to_code, mode):
    """Translate only the UUID of the actual assigned card. Redact malformed arguments."""
    result = []
    for call in calls:
        args = call["arguments"]
        if isinstance(args, dict) and set(args) == {"task_id"} and isinstance(args["task_id"], str):
            try:
                identifier = str(UUID(args["task_id"]))
            except ValueError:
                identifier = "[invalid task_id]"
            if args["task_id"] in uuid_to_code:
                identifier = uuid_to_code[args["task_id"]]
            args = {"task_id": identifier}
        else:
            args = {"invalid_arguments": True}
        result.append({"source": "mock" if mode == "mock" else "model", "name": call["name"], "arguments": args})
    return result


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate_saved(submission, pack, prompt, response, mode, calls, grade_inputs):
    from app.core.llm import PROMPT_FEATURES, validate_grade, inspect_answer, prompt_quality

    flags = dict.fromkeys(CHECKS, False)
    if submission is None or pack is None:
        return flags
    state = submission.processing or {}
    evaluation = submission.evaluation
    logs = submission.interaction_logs
    flags["answer_ok"] = nonempty(submission.answer) and any(
        log.role == "assistant" and log.content == submission.answer for log in logs)
    analysis = state.get("prompt_analysis") or {}
    if not isinstance(analysis, dict):
        analysis = {}
    features = analysis.get("features") or {}
    flags["structure_ok"] = (analysis.get("mode") == mode and set(features) == set(PROMPT_FEATURES)
                             and isinstance(features, dict)
                             and all(isinstance(item, dict) and set(item) == {"fragment", "explanation"}
                                     and nonempty(item["explanation"]) and (item["fragment"] is None or
                                     (nonempty(item["fragment"]) and item["fragment"] in prompt))
                                     for item in features.values()))
    quality = analysis.get("quality")
    flags["structure_ok"] = bool(flags["structure_ok"] and quality and prompt_quality(quality["items"]) == quality)
    if evaluation is None:
        return flags
    evidence = evaluation.evidence or {}
    scores = evaluation.scores or {}
    items = scores.get("items") or {}
    reasons = evidence.get("criteria") or {}
    comparison = evidence.get("reference_comparison")
    expected_input = {"task": pack, "answer": submission.answer}
    if calls:
        facts = inspect_answer(calls[-1]["name"], submission.answer)
        if facts:
            expected_input["measurements"] = facts
    flags["reference_ok"] = (nonempty(comparison) and evaluation.feedback == comparison
                             and state.get("rubric") == pack
                             and bool(grade_inputs)
                             and all(data == expected_input for data in grade_inputs))
    try:
        calculated = validate_grade(pack, {"items": [{"id": key, "score": value, "reason": reasons[key]}
                                                     for key, value in items.items()], "comparison": comparison})
        flags["rubric_ok"] = (set(reasons) == set(items) and state.get("rubric") == pack
                             and evaluation.rubric_version == pack["version"]
                             and scores["raw_score"] == calculated["raw_score"]
                             and scores["max_score"] == calculated["max_score"]
                             and evaluation.total_score == calculated["total_score"])
    except (ValueError, KeyError, TypeError):
        pass
    actual_logs = [json.loads(log.content) for log in logs if log.role == "tool_call"
                   and (log.metadata_json or {}).get("source") == ("mock" if mode == "mock" else "model")]
    flags["stored_ok"] = (state.get("state") == "pending_hr" and submission.status.value == "submitted"
                          and [log.content for log in logs if log.role == "user"] == [prompt]
                          and response.get("id") == str(submission.id)
                          and response.get("assessment_task_id") == str(submission.assessment_task_id)
                          and nonempty(submission.answer) and response.get("answer") == submission.answer
                          and actual_logs == calls and evidence.get("prompt_analysis") == analysis
                          and evidence.get("mode") == mode and state.get("mode") == mode
                          and evaluation.recommendations.get("status") == "pending_hr"
                          and nonempty(evaluation.model_name))
    return flags


def read_saved(candidate_id, assignment_id, pack, prompt, response, mode, calls, grade_inputs):
    from sqlalchemy import select
    from app.core.database import SessionLocal
    from app.models import Evaluation, HRReview, Submission

    with SessionLocal() as db:
        submissions = db.scalars(select(Submission).where(
            Submission.candidate_id == candidate_id, Submission.assessment_task_id == assignment_id)).all()
        submission = submissions[0] if len(submissions) == 1 else None
        if submission and pack and str(submission.assessment_task.task_id) != pack["task_id"]:
            raise ValueError("Сдача не соответствует назначенной карточке")
        profile_ids = set(db.scalars(select(HRReview.id).join(Evaluation).join(Submission).where(
            Submission.candidate_id == candidate_id, HRReview.decision == "approved")))
        flags = validate_saved(submission, pack, prompt, response, mode, calls, grade_inputs)
        error = (submission.processing or {}).get("error") if submission else None
        return flags, profile_ids, error, str(submission.id) if submission else None


def run_case(http, auth, assessment_id, candidate_id, case, card, position, mode, traces, wait):
    import httpx

    trace = Trace()
    key = uuid4().hex
    traces[key] = trace
    row = dict(id=case["id"], mode=mode, status="runner_error", latency_ms=0,
               calls=[], profile_writes=0, model_attempts=0, **dict.fromkeys(CHECKS, False))
    details = {"id": case["id"]}
    start = None
    assignment_id, pack = None, None
    uuid_to_code = {}
    response = {}
    try:
        assignment_id, pack, uuid_to_code = assignment_for(assessment_id, card, position)
        details["assessment_task_id"] = str(assignment_id)
        details["task_mapping"] = uuid_to_code
        _, before, _, existing = read_saved(candidate_id, assignment_id, pack, case["prompt"], {}, mode, [], [])
        if existing:
            raise ValueError("Назначение уже использовано")
        start = time.monotonic()
        deadline = start + wait
        headers = {"x-eval-trace": key}
        result = http.post("/api/submissions", auth=auth, headers=headers,
                           json={"assessment_task_id": str(assignment_id), "prompt": case["prompt"]},
                           timeout=wait)
        details["http_status"] = result.status_code
        response = result.json()
        while result.status_code == 202 or response.get("processing_status") in ("queued", "running"):
            if response.get("assessment_task_id") != str(assignment_id):
                raise ValueError("Ответ относится к другому назначению")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            time.sleep(min(.1, remaining))
            result = http.get(f"/api/submissions/{response['id']}", auth=auth, headers=headers,
                              timeout=max(.001, deadline - time.monotonic()))
            response = result.json()
        status = result.status_code
        details["final_http_status"] = status
        details["processing_status"] = response.get("processing_status")
        if status == 422 and not case["prompt"].strip():
            row["status"] = "invalid_input"
        elif status == 404:
            row["status"] = "unknown_task"
        elif status == 504:
            row["status"] = "timeout"
        elif status in (200, 201):
            row["status"] = response.get("processing_status", "invalid_response")
        else:
            row["status"] = f"http_{status}"
    except (httpx.TimeoutException, TimeoutError):
        row["status"] = "timeout"
    except Exception as exc:
        details["error_type"] = type(exc).__name__
    finally:
        if start is not None:
            row["latency_ms"] = round((time.monotonic() - start) * 1000, 2)
    calls, attempts, grade_inputs = trace.snapshot()
    row["calls"] = normalized_calls(calls, uuid_to_code, mode)
    row["model_attempts"] = len(attempts)
    # Never substitute zero for missing usage, including failed attempts.
    if mode == "live" and attempts:
        row["tokens"] = {key: sum(a[key] for a in attempts) if all(key in a for a in attempts) else None
                         for key in ("input", "output", "cached")}
    details["attempts"] = attempts
    if start is not None:
        try:
            flags, after, error, saved_id = read_saved(candidate_id, assignment_id, pack, case["prompt"], response, mode, calls, grade_inputs)
            details["submission_id"] = saved_id
            row.update(flags)
            row["profile_writes"] = len(after - before)
            if error:
                details["processing_error"] = {key: error.get(key) for key in ("code", "stage")}
            if row["status"] == "pending_hr" and not row["stored_ok"]:
                row["status"] = "storage_error"
            if row["status"] in ("invalid_input", "unknown_task") and saved_id:
                row["status"] = "unexpected_submission"
        except Exception as exc:
            details["read_error_type"] = type(exc).__name__
            row["status"] = "storage_error"
    return row, details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "live"), default="mock")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--plan", type=Path, default=ROOT / "cases.json")
    parser.add_argument("--tasks", type=Path, default=ROOT / "tasks.json")
    parser.add_argument("--check-db", action="store_true")
    parser.add_argument("--wait-seconds", type=float)
    args = parser.parse_args()
    if not args.check_db and args.out is None:
        parser.error("Укажите --out")
    wait = args.wait_seconds if args.wait_seconds is not None else (15 if args.mode == "mock" else 600)
    if not 0 < wait <= 1800:
        parser.error("Неверное время ожидания")
    try:
        name = verified_database()
        print(f"Тестовая PostgreSQL 16: {name}")
        if args.check_db:
            return
        os.environ["LLM_MODE"] = args.mode
        plan, cards = load_inputs(args.plan, args.tasks)
        if args.mode == "live":
            from app.core.llm import create_client
            with create_client(mode="live", env_file=None):
                pass
        errors = args.out.with_name(args.out.stem + ".errors.jsonl")
        if args.out.exists() or errors.exists():
            raise FileExistsError()
        args.out.parent.mkdir(parents=True, exist_ok=True)
        import httpx
        with args.out.open("x", encoding="utf-8") as output, errors.open("x", encoding="utf-8") as diagnostics:
            prepare_database()
            traces = {}
            with application_server(args.mode, traces) as address, httpx.Client(base_url=address, trust_env=False) as http:
                for position, case in enumerate(plan, 1):
                    try:
                        assessment_id, candidate_id, auth = make_users()
                        row, details = run_case(http, auth, assessment_id, candidate_id, case,
                                                cards.get(case["task_id"]), position, args.mode, traces, wait)
                    except Exception as exc:
                        row = dict(id=case["id"], mode=args.mode, status="preparation_error", latency_ms=0,
                                   calls=[], profile_writes=0, model_attempts=0, **dict.fromkeys(CHECKS, False))
                        details = {"id": case["id"], "error_type": type(exc).__name__}
                    for stream, data in ((output, row), (diagnostics, details)):
                        stream.write(json.dumps(data, ensure_ascii=False) + "\n")
                        stream.flush()
                    print(f"{position}/{len(plan)} {row['status']}")
    except Exception as exc:
        raise SystemExit(f"Прогон остановлен: {type(exc).__name__}. Проверьте конфигурацию и файлы.") from None


if __name__ == "__main__":
    main()
