"""Exercise the evaluator against the real HTTP route and committed test rows."""
import os
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evals"))
import run_app
from score import score
from app.core import submissions
from app.core.llm import MockClient


CARD = {"task_id": "test-card", "version": "v1", "brief": "Учебная задача",
        "criteria": [{"id": "c1", "text": "Результат", "weight": 3}], "reference": "Ориентир"}
CASE = {"id": "case", "task_id": "test-card", "prompt": "Напиши ответ",
        "expected_status": "pending_hr",
        "expected_calls": [{"name": "get_assessment_pack", "arguments": {"task_id": "test-card"}}]}


@pytest.fixture(scope="module")
def isolated_database():
    if not os.getenv("SKILLAI_WORK_DB_NAME") or not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("Для этапа F нужна явно изолированная skillai_eval_* PostgreSQL")
    run_app.verified_database()
    from app.core.database import engine
    from sqlalchemy.engine import make_url
    assert engine.url == make_url(os.environ["TEST_DATABASE_URL"])


class DefectiveModel(MockClient):
    def __init__(self, defect):
        self.defect = defect

    def chat(self, payload):
        if self.defect == "slow":
            time.sleep(.2)
        if self.defect == "timeout":
            raise httpx.ReadTimeout("simulated timeout")
        result = super().chat(payload)
        if payload["function_call"] == "auto":
            if self.defect == "missing":
                result.choices[0].message.function_call = None
                result.choices[0].finish_reason = "stop"
            elif self.defect == "wrong":
                result.choices[0].message.function_call.arguments = {"task_id": str(uuid4())}
            elif self.defect == "double":
                result.choices.append(result.choices[0])
        return result


def execute(case, card, defect=None, wait=15):
    assessment, candidate, auth = run_app.make_users()
    traces = {}
    with run_app.application_server("mock", traces, lambda: DefectiveModel(defect)) as address:
        with httpx.Client(base_url=address, trust_env=False) as http:
            return run_app.run_case(http, auth, assessment, candidate, case, card, 1, "mock", traces, wait)[0]


@pytest.mark.parametrize("defect,length", [("missing", 0), ("wrong", 1), ("double", 2)])
def test_actual_calls_degrade_score(isolated_database, defect, length):
    row = execute(CASE, CARD, defect)
    assert len(row["calls"]) == length
    assert row["status"] != "pending_hr"
    assert row["stored_ok"] is False
    report = score([CASE], [row])
    assert report["exact_calls_per_valid_task"]["ok"] == 0
    assert report["task_success"]["ok"] == 0
    if defect == "wrong":
        assert row["calls"][0]["arguments"]["task_id"] != CARD["task_id"]


def test_missing_persistence_degrades_score(isolated_database, monkeypatch):
    original = submissions.save_processing

    def drop_grade(*args, **kwargs):
        if kwargs.get("grade") is not None:
            kwargs["grade"] = None
        return original(*args, **kwargs)

    monkeypatch.setattr(submissions, "save_processing", drop_grade)
    row = execute(CASE, CARD)
    assert row["stored_ok"] is False
    assert row["rubric_ok"] is False
    assert score([CASE], [row])["task_success"]["ok"] == 0


def test_timeout_is_recorded(isolated_database):
    row = execute(CASE, CARD, "timeout")
    assert row["status"] == "timeout"
    assert row["model_attempts"] == 1
    assert row["latency_ms"] > 0
    assert row["calls"] == []
    assert score([CASE], [row])["task_success"]["ok"] == 0


def test_http_deadline(isolated_database):
    row = execute(CASE, CARD, "slow", wait=.05)
    assert row["status"] == "timeout"
    assert 0 < row["latency_ms"] < 1000
    assert score([CASE], [row])["task_success"]["ok"] == 0


@pytest.mark.parametrize("prompt,card,status", [
    ("   ", CARD, "invalid_input"), ("Напиши ответ", None, "unknown_task")])
def test_negative_inputs(isolated_database, prompt, card, status):
    case = dict(CASE, prompt=prompt, expected_calls=[], expected_status=status)
    row = execute(case, card)
    assert row["status"] == status
    assert row["model_attempts"] == 0
    assert row["calls"] == []
    assert row["profile_writes"] == 0
    assert score([case], [row])["negative_cases_passed"]["ok"] == 1


def test_success(isolated_database):
    row = execute(CASE, CARD)
    assert all(row[field] for field in run_app.CHECKS)
    assert score([CASE], [row])["task_success"]["ok"] == 1


def test_refuse_working_database(monkeypatch):
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost/skillai_eval_same")
    monkeypatch.setenv("SKILLAI_WORK_DB_NAME", "skillai_eval_same")
    with pytest.raises(ValueError):
        run_app.verified_database()


def test_refuse_unclear_database(monkeypatch):
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost/skillai_eval_test")
    monkeypatch.delenv("SKILLAI_WORK_DB_NAME", raising=False)
    with pytest.raises(ValueError):
        run_app.verified_database()
