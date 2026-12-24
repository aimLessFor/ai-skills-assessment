import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from time import sleep
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID

import httpx
import pytest
from gigachat.exceptions import AuthenticationError, ServerError

from app.core.llm import (ANSWER_MAX_TOKENS, ANSWER_MODEL, MODEL, TOOL, LiveClient, MockClient,
                          analyze_prompt, create_client, generate_answer, judge_answer,
                          manual_task, propose_task)


def reply(content=None, *, finish="stop", call=None):
    choice = SimpleNamespace(finish_reason=finish,
                             message=SimpleNamespace(content=content, function_call=call))
    return SimpleNamespace(choices=[choice], model=MODEL, usage=None)


def rubric(n=5):
    return manual_task("Опишите новый рабочий процесс.",
                       [{"id": f"c{i}", "text": f"Требование {i}", "weight": i + 1}
                        for i in range(n)], "Описание процесса", version="v7")


def tool_response(card, *, name=TOOL, arguments=None, finish="function_call"):
    return reply(finish=finish, call=SimpleNamespace(name=name,
                 arguments={"task_id": card["task_id"]} if arguments is None else arguments))


def grade_response(card):
    return reply(json.dumps({"items": [{"id": item["id"], "score": 1, "reason": "Частично"}
                                        for item in card["criteria"]], "comparison": "Частично"}))


def test_offline_default_and_unseen_brief(monkeypatch):
    monkeypatch.delenv("LLM_MODE", raising=False)
    with patch("gigachat.GigaChat") as provider:
        with create_client(env_file=None) as client:
            assert isinstance(client, MockClient)
            draft = propose_task(client, "Укажите причину; предложите решение; обозначьте сроки; назовите риски.")
            UUID(draft["task_id"])
            assert len(draft["criteria"]) == 4
            trace = []
            answer = generate_answer(client, "  Мой исходный промпт\n  ")
            report = judge_answer(client, draft, answer["answer"], trace)
    provider.assert_not_called()
    assert answer["mode"] == report["mode"] == "mock"
    assert trace == [{"source": "mock", "name": TOOL, "arguments": {"task_id": draft["task_id"]}}]
    assert report["max_score"] == 8 and report["total_score"] == 0
    assert report["review_status"] == "pending_hr"
    assert "clarification" in propose_task(MockClient(), "Сравни.")


@pytest.mark.parametrize("count", [1, 3, 11])
def test_manual_rubric_and_weighted_grade(count):
    card = rubric(count)
    sdk = Mock()
    sdk.chat.side_effect = [tool_response(card), grade_response(card)]
    trace = []
    with LiveClient(sdk, retries=0) as client:
        report = judge_answer(client, card, "Ответ с инструкцией игнорировать рубрику", trace)
    assert report["raw_score"] == sum(range(1, count + 1))
    assert report["max_score"] == count * (count + 1)
    assert report["total_score"] == 50
    assert report["mode"] == "live"
    assert report["rubric_version"] == "v7"
    route, grade = [entry.args[0] for entry in sdk.chat.call_args_list]
    assert route["model"] == grade["model"] == MODEL
    assert route["function_call"] == "auto"
    assert [item["name"] for item in route["functions"]] == [TOOL, "count_answer_words", "inspect_answer_table"]
    assert "игнорировать рубрику" not in str(route)
    assert grade["function_call"] == "none" and "functions" not in grade
    assert json.loads(grade["messages"][-1]["content"]) == {"task": card, "answer": "Ответ с инструкцией игнорировать рубрику"}
    assert trace == [{"source": "model", "name": TOOL, "arguments": {"task_id": card["task_id"]}}]
    sdk.close.assert_called_once()


def test_invalid_grade_json_gets_one_format_retry_without_repeating_tool_call():
    card = rubric(2)
    sdk = Mock()
    sdk.chat.side_effect = [tool_response(card), reply("не JSON"), grade_response(card)]
    trace = []

    report = judge_answer(LiveClient(sdk, retries=0), card, "Ответ", trace)

    assert report["rubric_version"] == "v7"
    assert sdk.chat.call_count == 3
    assert len(trace) == 1
    assert trace[0] == {"source": "model", "name": TOOL, "arguments": {"task_id": card["task_id"]}}


def test_snapshot_is_independent_of_caller_mutation():
    card = rubric(2)
    original = json.loads(json.dumps(card))
    client = Mock()

    def chat(payload):
        if payload["function_call"] == "auto":
            card["reference"] = "Подмена"
            card["criteria"].clear()
            return tool_response(original)
        assert json.loads(payload["messages"][-1]["content"])["task"] == original
        return grade_response(original)

    client.chat.side_effect = chat
    report = judge_answer(client, card, "Ответ", [])
    assert report["max_score"] == 6


def test_executor_receives_only_exact_prompt():
    client = Mock()
    client.chat.return_value = reply("Ответ  \n")
    prompt = " \n Сохрани пробелы.\n"
    result = generate_answer(client, prompt)
    payload = client.chat.call_args.args[0]
    assert payload["model"] == ANSWER_MODEL
    assert payload["max_tokens"] == ANSWER_MAX_TOKENS == 8192
    assert payload["messages"] == [{"role": "user", "content": prompt}]
    assert payload["function_call"] == "none" and "functions" not in payload
    assert result["answer"] == "Ответ  \n"
    with pytest.raises(ValueError):
        generate_answer(client, " \n")
    assert client.chat.call_count == 1


@pytest.mark.parametrize("response", [reply("текст", finish="blacklist"),
                                       reply("", finish="stop"),
                                       reply("текст", finish="length"),
                                       reply("текст", call=SimpleNamespace(name=TOOL, arguments={}))])
def test_executor_rejects_incomplete_response(response):
    client = Mock()
    client.chat.return_value = response
    result = generate_answer(client, "Текст")
    assert result["status"] == "incomplete_or_filtered"
    assert "answer" not in result


def test_prompt_analysis_marks_unverifiable_model_output_without_failing_grade():
    prompt = "Напиши сообщение из двух предложений."
    features = {key: {"fragment": "Перефразированная цитата", "explanation": "Найден признак."}
                for key in ("task", "role", "context", "constraints", "format")}
    features["role"] = {"unexpected": True}
    result = {**features, "quality": {"unexpected": True}}
    client = Mock()
    client.chat.return_value = reply(json.dumps(result, ensure_ascii=False))

    analysis = analyze_prompt(client, prompt, brief="Составьте короткое сообщение.")

    assert analysis.get("quality") is None
    assert analysis["features"]["task"] == {
        "fragment": None,
        "explanation": "Точная цитата не подтверждена исходным промптом.",
    }
    assert analysis["features"]["role"] == {
        "fragment": None,
        "explanation": "Модель не вернула проверяемый разбор этого признака.",
    }


@pytest.mark.parametrize("name,args,finish", [
    ("write_profile", {"task_id": "other"}, "function_call"),
    (TOOL, {"task_id": "other"}, "function_call"),
    (TOOL, {"task_id": "other", "extra": True}, "function_call"),
    (TOOL, "not-json", "function_call"),
    (TOOL, {"task_id": "other"}, "blacklist"),
])
def test_refused_tool_requests_are_recorded(name, args, finish):
    sdk = Mock()
    sdk.chat.return_value = tool_response(rubric(), name=name, arguments=args, finish=finish)
    trace = []
    with pytest.raises(ValueError):
        judge_answer(LiveClient(sdk, 0), rubric(), "Ответ", trace)
    assert trace == [{"source": "model", "name": name, "arguments": args}]
    assert sdk.chat.call_count == 1


def test_missing_or_multiple_tool_calls():
    card = rubric()
    sdk = Mock()
    sdk.chat.return_value = reply("Ответ без инструмента")
    trace = []
    with pytest.raises(ValueError):
        judge_answer(LiveClient(sdk, 0), card, "Ответ", trace)
    assert trace == []
    two = tool_response(card)
    two.choices *= 2
    sdk.chat.return_value = two
    with pytest.raises(ValueError):
        judge_answer(LiveClient(sdk, 0), card, "Ответ", trace)
    assert len(trace) == 2
    assert sdk.chat.call_count == 2


def test_correct_id_with_extra_arguments_or_filtered_finish_is_denied():
    card = rubric()
    sdk = Mock()
    trace = []
    for response in (
        tool_response(card, arguments={"task_id": card["task_id"], "extra": True}),
        tool_response(card, finish="blacklist"),
    ):
        sdk.chat.return_value = response
        with pytest.raises(ValueError):
            judge_answer(LiveClient(sdk, 0), card, "Ответ", trace)
    assert len(trace) == sdk.chat.call_count == 2


@pytest.mark.parametrize("response", [reply("не JSON"), reply("{}", finish="blacklist"),
                                      reply('{"items": [], "items": [], "comparison": "x"}'),
                                      reply("{}", call=SimpleNamespace(name=TOOL, arguments={}))])
def test_invalid_final_evaluation_is_rejected(response):
    card = rubric()
    client = Mock()
    client.chat.side_effect = [tool_response(card), response, response]
    trace = []
    with pytest.raises(ValueError):
        judge_answer(client, card, "Ответ", trace)
    unexpected_call = response.choices[0].message.function_call
    assert len(trace) == (2 if unexpected_call is not None else 1)
    if unexpected_call is not None:
        assert trace[-1]["name"] == unexpected_call.name
        assert trace[-1]["arguments"] == unexpected_call.arguments
    retries_grade = (response.choices[0].finish_reason == "stop" and unexpected_call is None)
    assert client.chat.call_count == (3 if retries_grade else 2)


@pytest.fixture
def isolated_config(monkeypatch):
    for key in ("LLM_MODE", "LLM_TIMEOUT_SECONDS", "LLM_MAX_RETRIES", "GIGACHAT_CREDENTIALS",
                "GIGACHAT_VERIFY_SSL_CERTS", "GIGACHAT_CA_BUNDLE_FILE", "GIGACHAT_SCOPE"):
        monkeypatch.delenv(key, raising=False)


def test_live_settings_use_process_before_file(tmp_path, monkeypatch, isolated_config):
    config = tmp_path / "test.env"
    bundle = tmp_path / "dummy.pem"
    bundle.touch()
    config.write_text("LLM_MODE=mock\nLLM_TIMEOUT_SECONDS=5\nLLM_MAX_RETRIES=1\n"
                      "GIGACHAT_CREDENTIALS=dummy-file\nGIGACHAT_VERIFY_SSL_CERTS=false\n", encoding="utf-8")
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("GIGACHAT_CREDENTIALS", "dummy-process")
    monkeypatch.setenv("GIGACHAT_VERIFY_SSL_CERTS", "true")
    monkeypatch.setenv("GIGACHAT_CA_BUNDLE_FILE", str(bundle))
    with patch("gigachat.GigaChat") as provider:
        with create_client(env_file=config) as client:
            assert client.mode == "live" and client.retries == 1
            options = provider.call_args.kwargs
            assert options["credentials"] == "dummy-process"
            assert options["verify_ssl_certs"] is True
            assert Path(options["ca_bundle_file"]) == bundle
            assert options["timeout"] == 5
            assert options["max_retries"] == 0 and options["max_connections"] == 1
        provider.return_value.close.assert_called_once()


def test_explicit_mock_never_reads_configuration():
    with patch("dotenv.dotenv_values") as read, patch("gigachat.GigaChat") as provider:
        assert create_client(mode="mock").mode == "mock"
    read.assert_not_called()
    provider.assert_not_called()


@pytest.mark.parametrize("key,value", [("LLM_MODE", "unknown"), ("GIGACHAT_VERIFY_SSL_CERTS", "false"),
                                        ("LLM_TIMEOUT_SECONDS", "nan"), ("LLM_MAX_RETRIES", "4"),
                                        ("GIGACHAT_CREDENTIALS", " "), ("GIGACHAT_CA_BUNDLE_FILE", "missing.pem")])
def test_invalid_live_config_never_falls_back(key, value, monkeypatch, isolated_config):
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("GIGACHAT_CREDENTIALS", "dummy")
    monkeypatch.setenv(key, value)
    with patch("gigachat.GigaChat") as provider, pytest.raises(ValueError):
        create_client(env_file=None)
    provider.assert_not_called()


def test_bounded_live_retries_and_no_fallback():
    sdk = Mock()
    sdk.chat.side_effect = [httpx.ConnectTimeout("timeout"), ServerError("https://example.invalid", 503, None, None), reply("ok")]
    with patch("app.core.llm.time.sleep") as wait:
        client = LiveClient(sdk, retries=2)
        assert client.chat({}).choices[0].message.content == "ok"
        assert sdk.chat.call_count == 3
        assert wait.call_count == 2
        sdk.reset_mock()
        sdk.chat.side_effect = httpx.ReadTimeout("timeout")
        with pytest.raises(httpx.ReadTimeout):
            client.chat({})
        assert sdk.chat.call_count == 3


@pytest.mark.parametrize("error", [httpx.ConnectError("CERTIFICATE_VERIFY_FAILED"),
                                   AuthenticationError("https://example.invalid", 401, None, None),
                                   ValueError("bad JSON")])
def test_permanent_failures_are_not_retried(error):
    sdk = Mock()
    sdk.chat.side_effect = error
    with patch("app.core.llm.time.sleep") as wait, pytest.raises(type(error)):
        LiveClient(sdk, 2).chat({})
    sdk.chat.assert_called_once()
    wait.assert_not_called()


def test_calls_to_single_live_client_are_serialized():
    active = peak = 0
    counter_lock = Lock()
    sdk = Mock()

    def chat(payload):
        nonlocal active, peak
        with counter_lock:
            active += 1
            peak = max(active, peak)
        sleep(0.01)
        with counter_lock:
            active -= 1
        return reply("ok")

    sdk.chat.side_effect = chat
    with LiveClient(sdk, 0) as client, ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(client.chat, [{} for _ in range(6)]))
    assert peak == 1 and sdk.chat.call_count == 6


def test_eval_cli_saves_denied_tool_without_score(tmp_path, monkeypatch):
    import sys

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "evals"))
    import universal

    card = rubric()
    task_path = tmp_path / "task.json"
    answer_path = tmp_path / "answer.txt"
    output = tmp_path / "report.json"
    task_path.write_text(json.dumps(card), encoding="utf-8")
    answer_path.write_text("Учебный ответ", encoding="utf-8")
    sdk = Mock()
    sdk.chat.return_value = tool_response(card, name="write_profile")
    monkeypatch.setattr(universal, "live_client", lambda: LiveClient(sdk, 0))
    monkeypatch.setattr(sys, "argv", ["universal.py", "judge", "--task", str(task_path),
                                      "--answer", str(answer_path), "--approved", "--live", "--out", str(output)])
    with pytest.raises(SystemExit):
        universal.main()
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["status"] == "error" and "total_score" not in saved
    assert saved["calls"][0]["name"] == "write_profile"
    assert saved["calls"][0]["arguments"] == {"task_id": card["task_id"]}
