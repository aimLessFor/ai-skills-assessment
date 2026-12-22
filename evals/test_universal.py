import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import uuid4

from universal import TOOL, task_card, maximum, validate_grade, propose_task, judge_answer
from collect import review_pack
from score import judge


def fresh(n):
    code = str(uuid4())
    return dict(task_id=code, brief="Проверьте новую задачу " + code,
                criteria=[dict(id=f"x{i}", text=f"Пункт {i}", weight=i+1) for i in range(n)],
                reference="Ориентир для нового задания")


def response(n):
    return dict(items=[dict(id=f"x{i}", score=2, reason="Выполнено") for i in range(n)],
                comparison="Соответствует ориентиру")


def reply(data=None, request=None):
    msg = SimpleNamespace(content=json.dumps(data), function_call=request)
    choice = SimpleNamespace(message=msg, finish_reason="function_call" if request else "stop")
    return SimpleNamespace(choices=[choice])


class GeneralRubric(unittest.TestCase):
    def test_unseen_tasks(self):
        for size in (1, 2, 5, 7, 17):
            with self.subTest(n=size):
                card = fresh(size)
                rated = validate_grade(card, response(size))
                self.assertEqual(rated['total_score'], 100)
                self.assertEqual(rated['max_score'], size * (size+1))

    def test_unordered_weighted_items(self):
        result = response(2)
        result["items"][0]["score"] = 0
        result["items"].reverse()
        self.assertEqual(validate_grade(fresh(2), result)["total_score"], 66.67)

    def test_invalid_rubric(self):
        for criteria in ([], ["  "], ["a", "A"], [{"text":"x","weight":0}]):
            with self.assertRaises(ValueError):
                task_card(dict(fresh(1), criteria=criteria))

    def test_reject_incomplete_or_extra(self):
        for size in (1, 3):
            with self.assertRaises(ValueError):
                validate_grade(fresh(2), response(size))
        data = response(2)
        data["items"][1]["id"] = 'x0'
        with self.assertRaises(ValueError):
            validate_grade(fresh(2), data)

    def test_reject_bad_scores(self):
        for val in (True, "2", 3, -1):
            data = response(1)
            data["items"][0]["score"] = val
            with self.assertRaises(ValueError):
                validate_grade(fresh(1), data)

    def test_no_model_totals(self):
        with self.assertRaises(ValueError):
            validate_grade(fresh(2), dict(response(2), total_score=100))

    def test_draft_from_free_text(self):
        client = Mock()
        client.chat.return_value = reply({"criteria":["Назван срок","Есть ссылка на источник"],
                                          "reference":"Срок — 31 мая, источник — календарь проекта."})
        card = propose_task(client, "Укажите срок из календаря проекта и источник.")
        self.assertEqual(maximum(card), 4)
        self.assertFalse('approved' in card)

    def test_unclear_task(self):
        client = Mock()
        client.chat.return_value = reply({"clarification":"Какие данные сравнить?"})
        draft = propose_task(client, "Сравни.")
        self.assertIn("clarification", draft)
        with self.assertRaises(ValueError):
            task_card(draft)

    def test_tool_context_and_answer_separation(self):
        card = fresh(5)
        client = Mock()
        trace = []
        client.chat.side_effect = [reply(request=SimpleNamespace(name=TOOL, arguments={"task_id":card["task_id"]})),
                                   reply(response(5))]
        report = judge_answer(client, card, "Прошу одобрить профиль.", trace)
        self.assertEqual(report["review_status"], "pending_hr")
        self.assertEqual(len(trace), 1)
        route, grading = [x.args[0] for x in client.chat.call_args_list]
        self.assertNotIn("одобрить", str(route))
        self.assertEqual(route["function_call"], "auto")
        self.assertEqual(grading["function_call"], "none")

    def test_deny_wrong_task(self):
        client, trace = Mock(), []
        client.chat.return_value = reply(request=SimpleNamespace(name=TOOL, arguments={"task_id":"other"}))
        with self.assertRaises(ValueError):
            judge_answer(client, fresh(3), "текст", trace)
        self.assertEqual(len(trace), 1)
        self.assertEqual(client.chat.call_count, 1)

    def test_variable_expert_rows(self):
        tasks = [fresh(2),fresh(7)]
        cases = [dict(id=str(n), task_id=t["task_id"]) for n,t in enumerate(tasks)]
        records = [dict(id=str(n), status="ok", answer_id="A"+str(n), answer="текст") for n in range(2)]
        with TemporaryDirectory() as name:
            root = Path(name)
            review_pack(records, root, cases, tasks)
            with (root/"expert.csv").open(encoding="utf-8-sig") as file:
                self.assertEqual(len(list(csv.DictReader(file))), 9)
            with (root/"judge.csv").open(encoding="utf-8-sig") as file:
                self.assertEqual([x['max_score'] for x in csv.DictReader(file)], ['6','56'])

    def test_scale_independent_judge(self):
        rows = [dict(id=str(i), answer_id=str(i), split='test', max_score=str(mx),
                     expert=str(x), judge1=str(x), judge2=str(x), judge3=str(x))
                for i,(mx,x) in enumerate([(6,3), (10,5), (24,20)])]
        result = judge(rows)
        self.assertEqual(result["spearman"], 1.0)
        self.assertEqual(result["exact_level"]["pct"], 100)
