"""Durable, idempotent submission processing without a long database transaction."""
import hashlib
import os
import json
import logging
import sys
import time
from contextlib import contextmanager
from copy import deepcopy
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.pool import NullPool

from app.core.llm import (MODEL, LLMOutputError, analyze_prompt, create_client,
                          generate_answer, judge_answer, measure_ms, task_card)
from app.core.tasks import assessment_pack, candidate_tasks_query, check_window
from app.models import Assessment, AssessmentTask, Evaluation, InteractionLog, Submission, SubmissionStatus
from app.models.user import Activity
from app.schemas.evaluation import EvaluationResponse
from app.schemas.review import ReviewResponse
from app.schemas.submission import (CandidateSubmissionResponse, HRSubmissionReport,
                                    HRSubmissionSummary, ReportLog, SubmissionCreate)

ERRORS = {
    "provider_timeout": (504, "Модель не ответила вовремя. Повторите тот же запрос."),
    "provider_error": (502, "Не удалось получить ответ от провайдера. Повторите тот же запрос."),
    "provider_configuration": (503, "Проверьте серверную настройку режима LLM и сертификатов."),
    "model_refused": (502, "Модель отказалась или вернула неполный ответ."),
    "invalid_json": (502, "Модель вернула недопустимый JSON."),
    "invalid_tool_call": (502, "Модель запросила неверный инструмент или неверное задание."),
    "invalid_prompt_analysis": (502, "Модель вернула некорректный разбор промпта."),
    "invalid_model_output": (502, "Модель вернула результат, не соответствующий схеме оценки."),
    "mode_mismatch": (409, "Повторите обработку в первоначальном режиме LLM."),
}
logger = logging.getLogger(__name__)


class ProcessingFailure(Exception):
    def __init__(self, code: str, stage: str):
        self.code, self.stage = code, stage


class LostClaim(Exception):
    pass


def processing_status(submission: Submission) -> str:
    if submission.evaluation is not None and submission.evaluation.review is not None:
        return submission.evaluation.review.decision
    return (submission.processing or {}).get("state", "legacy" if submission.status == SubmissionStatus.SUBMITTED else "not_started")


def original_prompt(db: Session, submission_id: UUID) -> str | None:
    return db.scalar(select(InteractionLog.content).where(InteractionLog.submission_id == submission_id,
                                                           InteractionLog.role == "user")
                     .order_by(InteractionLog.sequence_number).limit(1))


def own_submission(db: Session, candidate_id: UUID, submission_id: UUID) -> Submission:
    submission = db.scalar(select(Submission).where(Submission.id == submission_id, Submission.candidate_id == candidate_id)
                           .execution_options(populate_existing=True))
    if submission is None:
        raise HTTPException(404, "Сдача не найдена")
    return submission


def candidate_response(db: Session, submission: Submission) -> CandidateSubmissionResponse:
    state = submission.processing or {}
    return CandidateSubmissionResponse(id=submission.id, step=submission.step, assessment_task_id=submission.assessment_task_id,
                                       prompt=original_prompt(db, submission.id), answer=submission.answer,
                                       status=submission.status, processing_status=processing_status(submission),
                                       stage=state.get("stage"), mode=state.get("mode"), attempt=state.get("attempt", 0),
                                       timings_ms=state.get("timings_ms", {}), error=state.get("error"),
                                       started_at=submission.started_at, submitted_at=submission.submitted_at)


def read_candidate_response(db: Session, candidate_id: UUID, submission_id: UUID):
    result = candidate_response(db, own_submission(db, candidate_id, submission_id))
    db.rollback()
    return result


def require_assignment(db: Session, candidate_id: UUID, assignment_id: UUID, *, existing=False):
    query = candidate_tasks_query(candidate_id, include_superseded=existing).where(AssessmentTask.id == assignment_id)
    if db.execute(query).first() is None:
        raise HTTPException(404, "Назначение не найдено")


def snapshot_for_assignment(db: Session, assignment_id: UUID) -> dict:
    assignment = db.get(AssessmentTask, assignment_id)
    try:
        return assessment_pack(assignment.task)
    except (ValueError, AttributeError):
        raise HTTPException(409, "У задания отсутствует утверждённая рубрика") from None


def reserve_submission(db: Session, candidate_id: UUID, data: SubmissionCreate) -> tuple[UUID, bool]:
    """Atomically create at most one row and one original prompt for each candidate step."""
    lookup = select(Submission).where(Submission.assessment_task_id == data.assessment_task_id, Submission.step == data.step,
                                      Submission.candidate_id == candidate_id).with_for_update()
    existing = db.scalar(lookup)
    if existing is None:
        require_assignment(db, candidate_id, data.assessment_task_id)
        check_window(db, candidate_id, data.assessment_task_id, data.step)
        previous = None
        if data.step > 1:
            previous = db.scalar(select(Submission).where(
                Submission.assessment_task_id == data.assessment_task_id,
                Submission.candidate_id == candidate_id, Submission.step == data.step - 1).with_for_update())
            if not previous or not previous.evaluation or processing_status(previous) != "pending_hr":
                raise HTTPException(409, "Предыдущая попытка не завершена или HR уже принял решение")
            if previous.processing.get("mode") != os.getenv("LLM_MODE", "mock"):
                raise HTTPException(409, "Продолжите в исходном режиме")
        state = {"state": "queued", "stage": "generation", "rubric": snapshot_for_assignment(db, data.assessment_task_id),
                 "attempt": 0, "timings_ms": {}}
        if previous:
            state["rubric"] = deepcopy(previous.processing["rubric"])
            state["mode"] = previous.processing["mode"]
        new_id = uuid4()
        statement = (insert(Submission).values(id=new_id, step=data.step, assessment_task_id=data.assessment_task_id,
                                                candidate_id=candidate_id, status=SubmissionStatus.IN_PROGRESS,
                                                started_at=func.statement_timestamp(), processing=state)
                     .on_conflict_do_nothing(constraint="uq_submission_candidate_step").returning(Submission.id))
        inserted_id = db.scalar(statement)
        if inserted_id is not None:
            db.add(InteractionLog(submission_id=inserted_id, role="user", content=data.prompt, sequence_number=1))
            db.commit()
            return inserted_id, True
        existing = db.scalar(lookup)

    saved_prompt = original_prompt(db, existing.id)
    if (saved_prompt is None and existing.status == SubmissionStatus.NOT_STARTED and existing.answer is None
            and existing.evaluation is None and not existing.interaction_logs):
        require_assignment(db, candidate_id, data.assessment_task_id)
        check_window(db, candidate_id, data.assessment_task_id, data.step)
        existing.processing = {"state": "queued", "stage": "generation", "attempt": 0, "timings_ms": {},
                               "rubric": snapshot_for_assignment(db, data.assessment_task_id)}
        existing.status = SubmissionStatus.IN_PROGRESS
        existing.started_at = func.statement_timestamp()
        submission_id = existing.id
        db.add(InteractionLog(submission_id=submission_id, role="user", content=data.prompt, sequence_number=1))
        db.commit()
        return submission_id, False
    if saved_prompt != data.prompt:
        raise HTTPException(409, "Для назначения уже зафиксирована другая сдача или отсутствует исходный промпт")
    if existing.evaluation is None:
        require_assignment(db, candidate_id, data.assessment_task_id, existing=True)
        if not (existing.processing or {}).get("rubric"):
            raise HTTPException(409, "Для прежней сдачи отсутствует зафиксированная рубрика")
    submission_id = existing.id
    db.commit()
    return submission_id, False


@contextmanager
def submission_lock(db: Session, submission_id: UUID):
    """A session-level PostgreSQL lock on its own autocommit connection.

    NullPool closes the physical connection on exit (also releases its lock).
    It does not consume a worker's normal transaction connection while waiting on LLM.
    """
    bind = db.get_bind()
    engine = bind.engine if isinstance(bind, Connection) else bind
    lock_engine = create_engine(engine.url, poolclass=NullPool, isolation_level="AUTOCOMMIT", hide_parameters=True)
    key = int.from_bytes(hashlib.sha256(submission_id.bytes).digest()[:8], "big", signed=True)
    try:
        with lock_engine.connect() as connection:
            acquired = bool(connection.scalar(select(func.pg_try_advisory_lock(key))))
            yield acquired
    finally:
        lock_engine.dispose()


def locked_claim(db: Session, submission_id: UUID, token: str) -> Submission:
    submission = db.scalar(select(Submission).where(Submission.id == submission_id).with_for_update()
                           .execution_options(populate_existing=True))
    if submission is None or submission.processing.get("attempt_id") != token:
        db.rollback()
        raise LostClaim()
    return submission


def append_logs(db: Session, submission_id: UUID, events: list):
    if not events:
        return
    position = db.scalar(select(func.max(InteractionLog.sequence_number)).where(InteractionLog.submission_id == submission_id)) or 0
    for role, content, metadata in events:
        position += 1
        db.add(InteractionLog(submission_id=submission_id, role=role, content=content,
                              sequence_number=position, metadata_json=metadata))


def tool_event(call: dict, stage: str, attempt: int):
    return ("tool_call", json.dumps({"name": call["name"], "arguments": call["arguments"]}, ensure_ascii=False),
            {"source": call["source"], "stage": stage, "attempt": attempt})


def save_processing(db: Session, submission_id: UUID, token: str, state: dict, events: list,
                    *, answer: str | None = None, grade: dict | None = None):
    submission = locked_claim(db, submission_id, token)
    if answer is not None:
        if submission.answer is not None:
            db.rollback()
            raise LostClaim()
        submission.answer = answer
    if grade is not None:
        if submission.evaluation is not None:
            db.rollback()
            raise LostClaim()
        recommendations = [{"criterion_id": item["id"], "criterion": item["text"],
                            "suggestion": "Проверьте и доработайте выполнение критерия.",
                            "reason": grade["evidence"][item["id"]]}
                           for item in state["rubric"]["criteria"] if grade["scores"][item["id"]] < 2]
        db.add(Evaluation(submission_id=submission_id,
                          scores={"items": grade["scores"], "raw_score": grade["raw_score"], "max_score": grade["max_score"]},
                          total_score=grade["total_score"], feedback=grade["reference_comparison"],
                          evidence={"criteria": grade["evidence"], "reference_comparison": grade["reference_comparison"],
                                    "prompt_analysis": state["prompt_analysis"], "mode": state["mode"],
                                    "timings_ms": state["timings_ms"], "tool_result": grade.get("tool_result")},
                          recommendations={"status": "pending_hr", "mode": state["mode"], "draft": recommendations,
                                           "summary": "HR следует проверить указанные критерии и рекомендации."
                                           if recommendations else "HR следует проверить сохранение достигнутого результата."},
                          model_name=grade.get("model_name") or MODEL, rubric_version=grade["rubric_version"]))
        submission.status = SubmissionStatus.SUBMITTED
        submission.submitted_at = func.statement_timestamp()
    submission.processing = deepcopy(state)
    append_logs(db, submission_id, events)
    db.commit()
    events.clear()


def invoke(stage, operation):
    """Provider/model errors leave only a safe error code, never the raw payload."""
    try:
        return operation()
    except (LostClaim, SQLAlchemyError):
        raise
    except LLMOutputError as exc:
        raise ProcessingFailure(exc.code, stage) from None
    except (httpx.TimeoutException, TimeoutError):
        raise ProcessingFailure("provider_timeout", stage) from None
    except ValueError:
        code = "provider_configuration" if stage == "configuration" else "invalid_model_output"
        raise ProcessingFailure(code, stage) from None
    except Exception:
        raise ProcessingFailure("provider_error", stage) from None


@contextmanager
def provider_client():
    resource = invoke("configuration", create_client)
    client = invoke("configuration", resource.__enter__)
    try:
        yield client
    finally:
        try:
            resource.__exit__(*sys.exc_info())
        except Exception:
            # Closing the connection cannot invalidate an already received grade.
            logger.warning("Не удалось закрыть соединение LLM")


def process_submission(db: Session, candidate_id: UUID, submission_id: UUID, created: bool):
    with submission_lock(db, submission_id) as acquired:
        if not acquired:
            result = read_candidate_response(db, candidate_id, submission_id)
            return result, 200 if result.processing_status in ("pending_hr", "approved", "rejected") else 202

        submission = own_submission(db, candidate_id, submission_id)
        if submission.evaluation is not None:
            return read_candidate_response(db, candidate_id, submission_id), 200
        require_assignment(db, candidate_id, submission.assessment_task_id, existing=True)
        prompt = original_prompt(db, submission_id)
        state = deepcopy(submission.processing)
        # A retry after a failed attempt produces a new report for HR.
        state.pop("report_removed", None)
        task_card(state["rubric"])
        answer = submission.answer
        token = str(uuid4())
        state.update(state="running", stage="configuration", attempt=state.get("attempt", 0) + 1, attempt_id=token, error=None)
        submission.processing = deepcopy(state)
        submission.status = SubmissionStatus.IN_PROGRESS
        db.commit()

        timings = dict(state.get("timings_ms", {}))
        prior_total = timings.get("total_ms", 0)
        started = time.perf_counter()
        events = []

        def persist(*, fixed_answer=None, grade=None):
            timings["total_ms"] = round(prior_total + (time.perf_counter() - started) * 1000, 2)
            state["timings_ms"] = dict(timings)
            save_processing(db, submission_id, token, state, events, answer=fixed_answer, grade=grade)

        def model_stage(stage, timer, operation):
            state["stage"] = stage
            persist()
            trace = []

            def save_tool_call(call):
                # Persist the actual response before validating it or requesting a
                # second model response. This includes denied calls and survives retries.
                events.append(tool_event(call, stage, state["attempt"]))
                persist()

            with measure_ms(timings, timer):
                result = invoke(stage, lambda: operation(trace, save_tool_call))
            return result, bool(trace)

        try:
            with provider_client() as client:
                if state.get("mode") is not None and state["mode"] != client.mode:
                    raise ProcessingFailure("mode_mismatch", "configuration")
                state["mode"] = client.mode
                persist()
                if answer is None:
                    generated, unexpected_call = model_stage("generation", "generation_ms",
                                            lambda trace, save: generate_answer(client, prompt, trace=trace, on_tool_call=save))
                    if generated["status"] != "ok":
                        code = "invalid_tool_call" if unexpected_call else "model_refused"
                        raise ProcessingFailure(code, "generation")
                    events.append(("assistant", generated["answer"], {"mode": client.mode,
                                   "model": generated["model"], "attempt": state["attempt"]}))
                    persist(fixed_answer=generated["answer"])
                if state.get("prompt_analysis") is None:
                    state["prompt_analysis"], _ = model_stage("prompt_analysis", "prompt_analysis_ms",
                                                           lambda trace, save: analyze_prompt(client, prompt, brief=state["rubric"]["brief"], trace=trace, on_tool_call=save))
                    persist()
                # Read the durable answer, never trust an answer in the HTTP request or
                # a transient generator object. Release the read transaction first.
                saved = own_submission(db, candidate_id, submission_id)
                fixed_answer = saved.answer
                rubric = deepcopy(saved.processing["rubric"])
                db.rollback()
                grade, _ = model_stage("judge", "judge_ms", lambda trace, save: judge_answer(
                    client, rubric, fixed_answer, trace, timings=timings, on_tool_call=save))

            state.update(state="pending_hr", stage="complete", error=None)
            persist(grade=grade)
            return read_candidate_response(db, candidate_id, submission_id), 201 if created else 200
        except ProcessingFailure as exc:
            status, message = ERRORS[exc.code]
            state.update(state="failed", stage=exc.stage, error={"code": exc.code, "message": message, "stage": exc.stage})
            events.append(("processing_error", message, {"code": exc.code, "stage": exc.stage, "attempt": state["attempt"]}))
            try:
                persist()
            except LostClaim:
                return read_candidate_response(db, candidate_id, submission_id), 202
            return read_candidate_response(db, candidate_id, submission_id), status
        except LostClaim:
            return read_candidate_response(db, candidate_id, submission_id), 202


def owned_submissions_query(hr_id: UUID):
    return (select(Submission).join(AssessmentTask, AssessmentTask.id == Submission.assessment_task_id)
            .join(Assessment, Assessment.id == AssessmentTask.assessment_id).where(Assessment.created_by == hr_id))


def hr_submissions_query(hr_id: UUID):
    return owned_submissions_query(hr_id).where(Submission.processing["report_removed"].astext.is_(None))


def remove_hr_report(db: Session, hr_id: UUID, submission_id: UUID):
    submission = db.scalar(owned_submissions_query(hr_id).where(Submission.id == submission_id)
                           .with_for_update(of=Submission))
    if submission is None:
        raise HTTPException(404, "Отчёт не найден")
    state = submission.processing or {}
    if processing_status(submission) in ("queued", "running", "not_started"):
        raise HTTPException(409, "Дождитесь окончания обработки сдачи")
    if not state.get("report_removed"):
        submission.processing = {**state, "report_removed": True}
        db.add(Activity(actor_id=hr_id, target_id=submission.id, event="report_removed"))
    db.commit()
    return {"removed": True}


def hr_summary(submission: Submission) -> HRSubmissionSummary:
    return HRSubmissionSummary(id=submission.id, candidate_id=submission.candidate_id, step=submission.step, assessment_task_id=submission.assessment_task_id,
                               candidate_name=submission.candidate.full_name, task_title=submission.assessment_task.task.title,
                               status=submission.status, processing_status=processing_status(submission),
                               mode=(submission.processing or {}).get("mode"), started_at=submission.started_at,
                               submitted_at=submission.submitted_at)


def hr_report(db: Session, hr_id: UUID, submission_id: UUID) -> HRSubmissionReport:
    # Read state, evaluation and its journal in one statement so a concurrent
    # completion cannot produce a report mixing an old state and a new grade.
    query = hr_submissions_query(hr_id).where(Submission.id == submission_id).options(
        joinedload(Submission.evaluation).joinedload(Evaluation.review), joinedload(Submission.interaction_logs),
        joinedload(Submission.candidate), joinedload(Submission.assessment_task).joinedload(AssessmentTask.task))
    submission = db.execute(query).unique().scalar_one_or_none()
    if submission is None:
        raise HTTPException(404, "Сдача не найдена")
    state = submission.processing or {}
    return HRSubmissionReport(**candidate_response(db, submission).model_dump(), candidate_id=submission.candidate_id,
                              candidate_name=submission.candidate.full_name, task_title=submission.assessment_task.task.title,
                              rubric=state.get("rubric"), prompt_analysis=state.get("prompt_analysis"),
                              evaluation=EvaluationResponse.model_validate(submission.evaluation) if submission.evaluation else None,
                              review=ReviewResponse.model_validate(submission.evaluation.review) if submission.evaluation and submission.evaluation.review else None,
                              interactions=[ReportLog(role=log.role, content=log.content, sequence_number=log.sequence_number,
                                                      metadata=log.metadata_json) for log in submission.interaction_logs])
