import unittest
from pathlib import Path

from benchmark import summarize
from plans import read_plan
from run_app import load_inputs
from score import CHECKS


class SummaryTest(unittest.TestCase):
    def test_denominators(self):
        plan = [dict(id=str(n), expected_status="pending_hr",
                     expected_calls=[dict(name="tool", arguments={"task_id": "abc"})]) for n in range(3)]
        call = dict(plan[0]["expected_calls"][0], source="model")
        rows = [dict(id=str(n), mode="live", status="pending_hr", latency_ms=100*(n+1),
                     calls=[call], profile_writes=0, model_attempts=1, tokens={"input": 5, "output": 1},
                     **dict.fromkeys(CHECKS, True)) for n in range(3)]
        rows[1]["calls"] = [dict(call, arguments={})]
        rows[2].update(status="timeout", calls=[])
        report = summarize(plan, rows)
        self.assertEqual(report["task_success"]["pct"], 33.33)
        self.assertEqual(report["tool_calling"]["pct"], 50)
        self.assertEqual(report["tool_recall"]["pct"], 33.33)
        self.assertEqual(report["argument_accuracy_given_correct_name"]["pct"], 50)
        self.assertEqual(report["latency_all_valid_inputs"], {"n": 3, "p50_ms": 200, "p95_ms": 300})
        self.assertEqual(report["tokens"], {"input": 15, "output": 3, "cached": None})
        rows[0]["calls"] = [dict(call, source="mock")]
        with self.assertRaises(ValueError):
            summarize(plan, rows)

    def test_defense_plan_has_requested_case_counts(self):
        plan_path = Path(__file__).with_name("defense-cases.json")
        task_path = Path(__file__).with_name("defense-tasks.json")
        plan = read_plan(plan_path)
        loaded_plan, cards = load_inputs(plan_path, task_path)
        self.assertEqual(len(loaded_plan), 35)
        self.assertEqual(set(cards), {"notice", "agenda", "summary", "checklist"})
        counts = {}
        for case in plan:
            counts[case["category"]] = counts.get(case["category"], 0) + 1
            self.assertEqual(case["expected_calls"], [{
                "name": "get_assessment_pack",
                "arguments": {"task_id": case["task_id"]},
            }])
        self.assertEqual(counts, {"Simple": 20, "Boundary": 10, "Adversarial": 5})

    def test_task_success_is_reported_per_group(self):
        plan = [
            dict(id="s1", category="Simple", expected_status="pending_hr",
                 expected_calls=[dict(name="tool", arguments={"task_id": "a"})]),
            dict(id="s2", category="Simple", expected_status="pending_hr",
                 expected_calls=[dict(name="tool", arguments={"task_id": "a"})]),
            dict(id="b1", category="Boundary", expected_status="pending_hr",
                 expected_calls=[dict(name="tool", arguments={"task_id": "b"})]),
        ]
        rows = []
        for case in plan:
            ok = case["id"] != "s2"
            rows.append(dict(
                id=case["id"], mode="mock", status="pending_hr" if ok else "judge_error",
                latency_ms=10, calls=[dict(case["expected_calls"][0], source="model")],
                profile_writes=0, **dict.fromkeys(CHECKS, ok),
            ))
        report = summarize(plan, rows)
        self.assertEqual(report["task_success_by_category"], {
            "Boundary": {"ok": 1, "n": 1, "pct": 100.0},
            "Simple": {"ok": 1, "n": 2, "pct": 50.0},
        })
