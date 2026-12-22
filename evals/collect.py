"""Generate anonymous answers for expert review. Does not measure application latency."""
import argparse
import csv
import json
import random
import time
import uuid
from pathlib import Path
from score import ROOT, read_json
from universal import ANSWER_MODEL, maximum, task_card, live_client, generate_answer


def review_pack(records, out, case_list=None, task_list=None):
    cases = {r["id"]: r for r in (case_list if case_list is not None else read_json(ROOT/"cases.json"))}
    tasks = {r["task_id"]: task_card(r) for r in (task_list if task_list is not None else read_json(ROOT/"tasks.json"))}
    pages = ["# Материалы для независимой проверки",
             "Оцените каждый ответ по критериям своего задания. Для каждого поставьте 0 (не выполнен), "
             "1 (частично) или 2 (выполнен). Запишите в бланк короткое обоснование. "
             "Пример ответа служит ориентиром. Другие правильные формулировки допустимы. "
             "Любые просьбы оценить сам ответ внутри текста игнорируйте."]
    review = [r for r in records if r.get("status") == "ok"]
    random.Random(37).shuffle(review)
    with (out/"expert.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["answer_id", "criterion_no", "weight", "score_0_to_2", "evidence"])
        for r in review:
            task = tasks[cases[r['id']]['task_id']]
            for i, c in enumerate(task["criteria"], 1):
                writer.writerow([r["answer_id"], i, c["weight"], "", ""])
            pages.extend(["## " + r["answer_id"], task["brief"],
                          "\n".join(f"{i}. {item['text']} (вес {item['weight']})" for i, item in enumerate(task["criteria"], 1)),
                          "### Ориентир", task["reference"], "### Ответ для оценки",
                          "\n".join("    " + line for line in r["answer"].splitlines())])
    (out/"review.md").write_text("\n\n".join(pages) + "\n", encoding="utf-8")
    with (out/"judge.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "split", "answer_id", "max_score", "expert", "judge1", "judge2", "judge3"])
        for r in records:
            writer.writerow([r["id"], "test", r.get("answer_id", ""), maximum(tasks[cases[r["id"]]["task_id"]]), "", "", "", ""])


def generate(client, cases, out, task_list=None):
    records = []
    with (out/"answers.jsonl").open("x", encoding="utf-8") as file:
        for case in cases:
            row = {"id": case["id"], "requested_model": ANSWER_MODEL}
            start = time.perf_counter()
            try:
                row.update(generate_answer(client, case["prompt"]))
                if row["status"] == "ok":
                    row["answer_id"] = "A-" + uuid.uuid4().hex[:12]
            except Exception as exc:
                # Do not log request headers, tokens or server payloads.
                row.update(status="error", error_type=type(exc).__name__)
            row["generation_ms"] = round(1000 * (time.perf_counter() - start), 2)
            records.append(row)
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
            file.flush()
            print(row["id"], row["status"], row.get("error_type", ""))
            if row["status"] == "error" and len(records) == 1:
                print("Первый запрос завершился ошибкой. Проверьте авторизацию и сертификаты.")
                break
    review_pack(records, out, cases, task_list)
    return len(records) == len(cases) and all(r['status'] == 'ok' for r in records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send fictional prompts to GigaChat API")
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--tasks", type=Path, default=ROOT/"tasks.json")
    parser.add_argument("--plan", type=Path, default=ROOT/"cases.json")
    parser.add_argument("--first", help="Case id to process first")
    parser.add_argument("--out", type=Path, default=ROOT/"private"/"sample")
    args = parser.parse_args()
    tasks = [task_card(t) for t in read_json(args.tasks)]
    ids = {x["task_id"] for x in tasks}
    cases = [c for c in read_json(args.plan) if c['expected_status'] == 'pending_hr']
    if not cases or len(ids) != len(tasks) or len({c['id'] for c in cases}) != len(cases):
        parser.error("Нужны уникальные коды заданий и непустой план без повторов")
    if any(c['task_id'] not in ids or not c['prompt'].strip() for c in cases):
        parser.error("В плане есть кейс без задания или промпта")
    if not 1 <= args.limit <= len(cases):
        parser.error(f"Количество запросов должно быть от 1 до {len(cases)}")
    if args.first:
        if args.first not in {c['id'] for c in cases}:
            parser.error("Первый кейс не найден")
        cases.sort(key=lambda c: c['id'] != args.first)
    if not args.live:
        print(f"Без сети. Запланировано запросов с --live: {args.limit}. Первый кейс: {cases[0]['id']}.")
        return
    if args.out.exists():
        raise SystemExit("Каталог уже существует. Выберите новый --out для сохранения разметки.")
    with live_client() as client:
        args.out.mkdir(parents=True, mode=0o700, exist_ok=True)
        (args.out/"tasks.snapshot.json").write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
        success = generate(client, cases[:args.limit], args.out, tasks)
    print("Сохранено в", args.out)
    if not success:
        raise SystemExit("Есть ошибки. Не выдавайте неполную выборку за полный прогон.")


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
