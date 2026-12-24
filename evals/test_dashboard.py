import unittest

from benchmark import summarize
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
