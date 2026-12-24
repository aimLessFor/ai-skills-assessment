import pytest
from app.core.llm import (MockClient, inspect_answer, judge_answer, manual_task,
                          prompt_quality, PROMPT_AXES, WORD_TOOL, TABLE_TOOL)
from test_stage_b import demo, publish, stage_b_engine
from test_stage_c import post, report


def test_independent_scales():
    items = {k: {"score": i % 3, "reason": "Проверка"} for i, k in enumerate(PROMPT_AXES)}
    assert prompt_quality(items)["percent"] == 37.5
    with pytest.raises(ValueError):
        prompt_quality({})
    items["goal"]["score"] = True
    with pytest.raises(ValueError):
        prompt_quality(items)


@pytest.mark.parametrize("brief,name", [("Письмо до 20 слов", WORD_TOOL), ("Нужна таблица", TABLE_TOOL)])
def test_specialized_tools(brief, name):
    task = manual_task(brief, ["Формат"], "Образец")
    trace = []
    result = judge_answer(MockClient(), task, "один | два", trace)
    assert trace[0]["name"] == name
    facts = result["tool_result"]["facts"]
    assert facts == inspect_answer(name, "один | два")
    assert facts.get("words", 2) == 2 and facts.get("columns_per_row", [2]) == [2]


def test_hidden_until_scored(demo):
    client, hr = demo["client"], demo["hr"]
    task = publish(demo, criteria=[{"text": "один", "weight": 3}, {"text": "два", "weight": 1}])
    sid = post(demo, assignment=task["assessment_task_id"]).json()["id"]
    path = "/api/hr/calibration"
    assert client.get(path, auth=demo["candidate"]).status_code == 403
    item = next(s for s in client.get(path, auth=hr).json() if s["id"] == sid)
    assert "model" not in item and "expert" not in item
    assert report(demo, sid)["prompt_analysis"]["quality"]["maximum"] == 8
    keys = [c["id"] for c in item["criteria"]]
    data = {"scores": dict(zip(keys, [2, 0]))}
    url = path + "/" + sid
    assert client.post(url, json={"scores": {}}, auth=hr).status_code == 422
    assert client.post(url, json=data, auth=demo["candidate"]).status_code == 403
    first = client.post(url, json=data, auth=hr).json()
    assert first["expert"]["percent"] == 75 and first["model_percent"] == 0
    assert client.post(url, json=data, auth=hr).json() == first
    data["scores"][keys[0]] = 0
    assert client.post(url, json=data, auth=hr).status_code == 409
    assert "expert" not in client.get("/api/submissions/" + sid, auth=demo["candidate"]).text
    assert client.get("/api/profile/ai-usage", auth=demo["candidate"]).json() == []
