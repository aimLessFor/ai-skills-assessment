import csv
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from score import ROOT, read_json, latencies, score, judge
from collect import generate


class KitTests(unittest.TestCase):
    def setUp(self):
        self.plan = read_json(ROOT/'cases.json')
        self.rows = [json.loads(x) for x in (ROOT/'example.synthetic.jsonl').read_text().splitlines()]

    def test_examples(self):
        result = score(self.plan, self.rows)
        self.assertEqual(result['task_success']['ok'], 9)
        self.assertEqual(result['tool_calling']['ok'], 10)
        self.assertEqual(result['tool_calling']['n'], 12)
        self.assertEqual(result['latency_all_valid_inputs']['p95_ms'], 15000)
        self.assertEqual(result['latency_successful_only']['p95_ms'], 2300)

    def test_missing_tool(self):
        self.rows[0]['calls'] = []
        result = score(self.plan[:1], self.rows[:1])
        self.assertIsNone(result['tool_calling']['pct'])
        self.assertEqual(result['tool_recall']['pct'], 0)
        self.assertEqual(result['task_success']['pct'], 0)

    def test_wrong_arg(self):
        self.rows[0]['calls'][0]['arguments']['extra'] = 1
        self.assertEqual(score(self.plan, self.rows)['tool_calling']['ok'], 9)

    def test_no_profile_writes(self):
        self.rows[0]['profile_writes'] = 1
        self.assertEqual(score(self.plan, self.rows)['task_success']['ok'], 8)

    def test_reject_incomplete(self):
        with self.assertRaises(ValueError):
            score(self.plan, self.rows[:-1])

    def test_reject_mixed_modes(self):
        self.rows[0]['mode'] = 'live'
        with self.assertRaises(ValueError):
            score(self.plan, self.rows)

    def test_reject_non_model(self):
        self.rows[0]['calls'][0]['source'] = 'server'
        with self.assertRaises(ValueError):
            score(self.plan, self.rows)

    def test_latency(self):
        self.assertEqual(latencies(range(1, 21)),dict(n=20, p50_ms=10.5, p95_ms=19))

    def test_judge(self):
        rows = [dict(id=str(n), split="test", max_score="8", answer_id=str(n), expert=str(x),
                     judge1=str(x), judge2=str(x), judge3=str(x))
                for n, x in enumerate([1, 5, 5, 8])]
        rows[1]['judge3'] = "2"
        rows += [dict(id="dev", split="dev")]
        result = judge(rows)
        self.assertEqual(result['spearman'], 1)
        self.assertEqual(result['stable_level_3_runs']['pct'], 75)
        self.assertEqual(result['exact_level']['pct'], 100)

    def test_no_fake_experts(self):
        with (ROOT/'judge_template.csv').open(encoding="utf-8-sig") as src:
            result = judge(list(csv.DictReader(src)))
        self.assertIsNone(result['spearman'])
        self.assertIsNone(result['exact_level']['pct'])

    def test_collect(self):
        choice = SimpleNamespace(message=SimpleNamespace(content='Тестовый ответ.', function_call=None),
                                 finish_reason='stop')
        client = Mock()
        client.chat.return_value = SimpleNamespace(choices=[choice],model='fake',
                usage=SimpleNamespace(model_dump=lambda: {}))
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            self.assertTrue(generate(client, self.plan[:1], folder))
            self.assertIn('Тестовый ответ.', (folder/'review.md').read_text(encoding="utf8"))
            self.assertNotIn(self.plan[0]['prompt'], (folder/'review.md').read_text(encoding="utf8"))
            self.assertEqual(client.chat.call_args.args[0]['function_call'], 'none')

    def test_collect_block(self):
        choice = SimpleNamespace(message=SimpleNamespace(content='Закрыто', function_call=None),
                                 finish_reason='blacklist')
        client = Mock()
        client.chat.return_value = SimpleNamespace(choices=[choice],model='fake',
                usage=SimpleNamespace(model_dump=lambda: {}))
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            self.assertFalse(generate(client, self.plan[:1], folder))
            self.assertNotIn("Закрыто", (folder/'review.md').read_text(encoding="utf8"))


if __name__ == '__main__':
    unittest.main()
