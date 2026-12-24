"""Launch the built SkillAI UI and Live API on a dedicated local port."""
import argparse
import json
import logging
import os
import sys
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))


def check_provider():
    from app.core.llm import ANSWER_MODEL, MODEL, create_client
    try:
        with create_client(mode="live") as provider:
            available = {model.id_ for model in provider.client.get_models().data}
    except Exception as exc:
        if isinstance(exc, ValueError) and "GIGACHAT_CREDENTIALS" in str(exc):
            raise SystemExit("Нет GIGACHAT_CREDENTIALS. Укажите ключ авторизации в локальном .env.") from None
        raise SystemExit(f"GigaChat недоступен ({type(exc).__name__}). Проверьте доступ, scope и сертификаты TLS.") from None
    missing = {MODEL, ANSWER_MODEL} - available
    if missing:
        raise SystemExit("Нет доступа к моделям: " + ", ".join(sorted(missing)))
    print("GigaChat доступен. Исполнитель и судья найдены.")


def sample(client):
    """Run a single public fixture without creating users or saving a submission."""
    from app.core.llm import analyze_prompt, generate_answer, judge_answer, manual_task, measure_ms

    def fixture(filename):
        return json.loads((ROOT / "evals" / filename).read_text(encoding="utf-8"))

    case = next(row for row in fixture("cases.json") if row["id"] == "speech-3")
    card = next(row for row in fixture("tasks.json") if row["task_id"] == case["task_id"])
    task = manual_task(card["brief"], card["criteria"], card["reference"])
    timings, calls = {}, []
    with measure_ms(timings, "total_ms"):
        with measure_ms(timings, "answer_ms"):
            result = generate_answer(client, case["prompt"], trace=calls)
            if result["status"] != "ok":
                raise SystemExit("Исполнитель не вернул полный ответ.")
        with measure_ms(timings, "analysis_ms"):
            analysis = analyze_prompt(client, case["prompt"], brief=card["brief"], trace=calls)
        grade = judge_answer(client, task, result["answer"], calls, timings=timings)
    return {
        "mode": grade["mode"], "case": case["id"], "model": result["model"],
        "answer": result["answer"], "task_id": task["task_id"], "calls": calls,
        "expected_tool": case["expected_calls"][0]["name"], "tool_result": grade["tool_result"],
        "prompt_percent": analysis["quality"]["percent"], "answer_percent": grade["total_score"],
        "timings_ms": timings,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--sample", action="store_true", help="Run one fictional task using Live models")
    group.add_argument("--check", action="store_true", help="Only check authorization and available models")
    args = parser.parse_args()
    logging.getLogger("gigachat").setLevel(logging.CRITICAL)
    os.environ["LLM_MODE"] = "live"
    check_provider()
    if args.check:
        return
    if args.sample:
        from app.core.llm import create_client
        try:
            with create_client(mode="live") as provider:
                print(json.dumps(sample(provider), ensure_ascii=False, indent=2))
        except Exception as exc:
            code = getattr(exc, "code", None)
            detail = code if isinstance(exc, ValueError) and isinstance(code, str) else type(exc).__name__
            raise SystemExit(f"Пример не завершён ({detail}).") from None
        return
    from app.core.database import engine
    if engine is None:
        raise SystemExit("Не настроена база данных")
    from sqlalchemy import text
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM users LIMIT 1"))
    except Exception:
        raise SystemExit("Запустите PostgreSQL и проверьте миграции.") from None
    dist = ROOT / "frontend" / "dist"
    if not (dist / "index.html").is_file():
        raise SystemExit("Сначала выполните npm run build из frontend.")
    import uvicorn
    from fastapi.staticfiles import StaticFiles
    from app.main import app

    app.mount("/", StaticFiles(directory=dist, html=True))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8010))
    worker = Thread(target=server.run)
    worker.start()
    try:
        while worker.is_alive():
            worker.join(.5)
    except KeyboardInterrupt:
        server.should_exit = True
        worker.join()
    if not server.started:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
