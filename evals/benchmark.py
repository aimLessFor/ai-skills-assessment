"""Run one isolated benchmark and publish only its technical summary to the local UI."""
import argparse
import json
import os
import secrets
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from plans import read_plan
from score import score

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / "private"


def summarize(plan, rows):
    report = score(plan, rows)
    cases = {case["id"]: case for case in plan}
    failures = set(report.pop("failed_ids"))
    for name in ("tool_mismatches", "unexpected_profile_writes"):
        report[name] = len(report[name])
    report["cases"] = [
        {"id": row["id"], "status": row["status"], "passed": row["id"] not in failures,
         "category": cases[row["id"]].get("category"),
         "negative": cases[row["id"]]["expected_status"] != "pending_hr",
         "tools": [call["name"] for call in row["calls"]],
         "planned_tools": [call["name"] for call in cases[row["id"]]["expected_calls"]],
         "calls": len(row["calls"]), "expected": len(cases[row["id"]]["expected_calls"]),
         "ms": None if row["latency_ms"] == 0 and row["status"] in ("runner_error", "preparation_error")
         else row["latency_ms"]} for row in rows
    ]
    billable = [r for r in rows if r.get("model_attempts")]
    report["tokens"] = {}
    for key in ("input", "output", "cached"):
        values = [r.get("tokens", {}).get(key) for r in billable]
        report["tokens"][key] = sum(values) if values and all(type(v) is int for v in values) else None
    categories = sorted({case.get("category") for case in plan if case.get("category")})
    if categories:
        grouped = {}
        for category in categories:
            items = [case for case in plan if case.get("category") == category
                     and case["expected_status"] == "pending_hr"]
            passed = sum(case["id"] not in failures for case in items)
            grouped[category] = {"ok": passed, "n": len(items),
                                 "pct": round(100 * passed / len(items), 2) if items else None}
        report["task_success_by_category"] = grouped
    return report


def run(mode, suite="standard"):
    if mode == "live":
        from dotenv import load_dotenv
        load_dotenv(ROOT.parent / ".env", override=False, interpolate=False)
    if mode == "live" and not os.getenv("GIGACHAT_CREDENTIALS"):
        raise SystemExit("Для live нужны реквизиты GigaChat в окружении процесса или .env")
    run_id = uuid4().hex
    name = "skillai-check-" + run_id
    db = "skillai_eval_" + run_id
    password = secrets.token_hex(24)
    PRIVATE.mkdir(exist_ok=True)
    path = PRIVATE / f"{mode}-{run_id}.jsonl"
    plan_path = ROOT / ("defense-cases.json" if suite == "defense" else "cases.json")
    tasks_path = ROOT / ("defense-tasks.json" if suite == "defense" else "tasks.json")
    # Publish only on loopback. Docker allocates a free port, even on parallel runs.
    container = subprocess.check_output(
        ["docker", "run", "--rm", "-d", "--name", name, "-p", "127.0.0.1::5432",
         "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB=" + db,
         "--health-cmd", "pg_isready -h 127.0.0.1 -U postgres -d " + db,
         "--health-interval", "1s", "postgres:16-alpine"],
        env={**os.environ, "POSTGRES_PASSWORD": password}, text=True).strip()
    try:
        import time
        for _ in range(60):
            if subprocess.check_output(["docker", "inspect", "-f", "{{.State.Health.Status}}",
                                        container], text=True).strip() == "healthy":
                break
            time.sleep(1)
        else:
            raise RuntimeError("Тестовая PostgreSQL не запустилась")
        port = int(subprocess.check_output(["docker", "port", container, "5432/tcp"],
                                           text=True).strip().split(":")[-1])
        url = f"postgresql+psycopg://postgres:{password}@127.0.0.1:{port}/{db}"
        env = dict(os.environ, TEST_DATABASE_URL=url, DATABASE_URL=url, LLM_MODE=mode,
                   SKILLAI_WORK_DB_NAME=os.getenv("SKILLAI_WORK_DB_NAME", "skillai_sbr"))
        subprocess.run([sys.executable, str(ROOT / "run_app.py"), "--mode", mode, "--out", str(path),
                        "--plan", str(plan_path), "--tasks", str(tasks_path)],
                       check=True, env=env)
    finally:
        subprocess.run(["docker", "stop", container], check=True, stdout=subprocess.DEVNULL)
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    report = summarize(read_plan(plan_path), rows)
    if report["mode"] != mode:
        raise ValueError("Режим отчёта не совпадает с режимом запуска")
    report.update(created_at=datetime.now(timezone.utc).isoformat(), run_id=run_id, suite=suite)
    archive = path.with_suffix(".json")
    archive.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    temp = path.with_suffix(".tmp")
    temp.write_bytes(archive.read_bytes())
    temp.replace(PRIVATE / f"dashboard-{mode}.json")
    print(json.dumps({key: value for key, value in report.items() if key != "cases"}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["mock", "live"], default="mock")
    parser.add_argument("--suite", choices=["standard", "defense"], default="standard")
    args = parser.parse_args()
    run(args.mode, args.suite)
