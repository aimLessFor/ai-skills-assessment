"""Portable SkillAI rubric and judge. Offline by default. No database or hiring actions."""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

from app.core.llm import (ANSWER_MODEL, MODEL, TOOL, TOOL_SPEC, create_client, generate_answer, manual_task,
                          judge_answer, live_client, maximum, nonempty,
                          propose_task, request_json, task_card, validate_grade)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["demo", "draft", "generate", "judge"])
    parser.add_argument("--brief", type=Path, help="Text file for the draft")
    parser.add_argument("--prompt", type=Path, help="Original candidate prompt")
    parser.add_argument("--task", type=Path, help="Reviewed task JSON")
    parser.add_argument("--answer", type=Path, help="Fixed answer text file")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--approved", action="store_true", help="I reviewed this local rubric")
    args = parser.parse_args()
    def read(path):
        return path.read_text(encoding="utf-8-sig")
    if args.out and args.out.exists():
        parser.error("Выберите новый путь. Существующий файл сохранён.")
    if args.action == "demo":
        example = json.loads(read(HERE / "example-new.json"))
        result = {"mode":"synthetic", "notice":"Оценки из файла. Модель не вызывалась.",
                  **validate_grade(example["task"], example["judge_response"])}
    else:
        if args.action == "draft" and not args.brief:
            parser.error("Нужен файл --brief")
        if args.action == "generate" and not args.prompt:
            parser.error("Нужен файл --prompt")
        if args.action == "judge" and not (args.task and args.answer and args.approved):
            parser.error("Для судьи нужны --task, --answer и подтверждение проверки рубрики --approved")
        # Existing --live commands remain explicit. Offline is the CLI default.
        with (live_client() if args.live else create_client(mode="mock")) as client:
            if args.action == "draft":
                result = propose_task(client, read(args.brief))
                result["mode"] = client.mode
            elif args.action == "generate":
                result = generate_answer(client, read(args.prompt))
            else:
                trace = []
                try:
                    result = judge_answer(client, json.loads(read(args.task)), read(args.answer), trace)
                    result.update(calls=trace)
                except Exception as exc:
                    # Preserve refused calls even when there is no valid grade.
                    result = {"mode": client.mode, "status": "error",
                              "error_type": type(exc).__name__, "calls": trace}
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as file:
            file.write(text + "\n")
        print(args.out)
    else:
        print(text)
    if result.get("status") in ("error", "incomplete_or_filtered"):
        raise SystemExit("Обработка завершилась без успешного результата.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        raise SystemExit(f"Проверка остановлена. {exc}") from None
    except Exception as exc:
        raise SystemExit(f"Ошибка обращения к провайдеру или SDK ({type(exc).__name__}). Балл не выставлен.") from None
