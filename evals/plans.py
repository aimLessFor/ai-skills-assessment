"""Load legacy flat plans and grouped benchmark suites."""
import json
from pathlib import Path


def read_plan(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(raw, list):
        return raw
    if not isinstance(raw, dict) or not isinstance(raw.get("groups"), list):
        raise ValueError("Plan must be a case list or an object with groups")

    cases = []
    for group in raw["groups"]:
        name = group.get("name")
        items = group.get("cases")
        if not isinstance(name, str) or not isinstance(items, list):
            raise ValueError("Each plan group needs a string name and a cases list")
        for case in items:
            if not isinstance(case, dict) or not isinstance(case.get("task_id"), str):
                raise ValueError("Each grouped case needs a task_id")
            item = dict(case, category=name, expected_status="pending_hr",
                        expected_calls=[{"name": "get_assessment_pack",
                                         "arguments": {"task_id": case["task_id"]}}])
            cases.append(item)
    return cases
