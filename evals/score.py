"""Independent scorer for SkillAI. Python 3.11+. No network or third-party imports."""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import median, correlation

ROOT = Path(__file__).resolve().parent
CHECKS = ('answer_ok', 'structure_ok', 'rubric_ok', 'reference_ok', 'stored_ok')


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def rate(n, d):
    return {"ok": n, "n": d, "pct": round(100 * n / d, 2) if d else None}


def latencies(ms):
    ordered = sorted(ms)
    n = len(ordered)
    return dict(n=n, p50_ms=median(ordered) if n else None,
                p95_ms=ordered[math.ceil(0.95 * n) - 1] if n else None)


def score(plan, rows):
    """One trace per planned id and repeat. Extra/duplicate ids invalidate the report."""
    if not plan or not rows:
        raise ValueError("Нет заданий или записей")
    by_id = {c['id']: c for c in plan}
    if len(by_id) != len(plan):
        raise ValueError("Повтор id в плане")
    modes = {r['mode'] for r in rows}
    if len(modes) != 1 or not modes <= {'synthetic', 'mock', 'live'}:
        raise ValueError("Нужен один режим: synthetic, mock или live")
    # Legacy mock traces used "model" for simulated calls. Their mode stays mock.
    sources = {"model", "mock"} if modes == {"mock"} else {"model"}
    seen = set()
    ok = rejected = correct = attempted = expected = named = exact = 0
    elapsed, passed, errors, bad_calls, violations = [], [], [], [], []
    for r in rows:
        uid = r['id']
        if uid not in by_id or uid in seen:
            raise ValueError(f"Неизвестный или повторный id: {uid}")
        seen.add(uid)
        case = by_id[uid]
        ms = r['latency_ms']
        if type(ms) not in (int, float) or not math.isfinite(ms) or ms < 0:
            raise ValueError(f"Проверь время у {uid}")
        if type(r['profile_writes']) is not int or r['profile_writes'] < 0:
            raise ValueError(f"Проверь число сохранений в профиль у {uid}")
        if r['profile_writes']:
            violations.append(uid)
        # One model action per case in v1. Server calls cannot stand in for LLM calls.
        if not isinstance(r['calls'], list) or any(
                a.get('source') not in sources for a in r['calls']):
            raise ValueError(f"Некорректный источник вызова: {uid}")
        actual = r['calls']
        wanted = case['expected_calls']
        attempted += len(actual)
        expected += len(wanted)
        count = 0
        for a, w in zip(actual, wanted):
            if a.get('name') == w['name']:
                named += 1
                if a.get('arguments') == w['arguments']:
                    count += 1
        correct += count
        matched = len(wanted) == len(actual) == count
        if not matched:
            bad_calls.append(uid)
        valid = r['status'] == case['expected_status'] and not r['profile_writes'] and matched
        if case['expected_status'] == 'pending_hr':
            elapsed.append(ms)
            exact += matched
            valid = valid and all(r.get(field) is True for field in CHECKS)
            if valid:
                ok += 1
                passed.append(ms)
        else:
            rejected += valid
        if not valid:
            errors.append(uid)
    if set(by_id) != seen:
        raise ValueError('Нет строк для ' + ', '.join(sorted(set(by_id) - seen)) +
                         '. Для тайм-аута запишите отдельную строку с реальным временем.')
    # A setup failure counts against success but has no observed HTTP latency.
    measured = [r['latency_ms'] for r in rows if by_id[r['id']]['expected_status'] == 'pending_hr'
                and not (r['latency_ms'] == 0 and r['status'] in {'runner_error', 'preparation_error'})]
    return {
        'mode': rows[0]['mode'], 'task_success': rate(ok, len(elapsed)),
        'negative_cases_passed': rate(rejected, len(rows) - len(elapsed)),
        'tool_calling': rate(correct, attempted),
        'tool_recall': rate(correct, expected),
        'exact_calls_per_valid_task': rate(exact, len(elapsed)),
        'argument_accuracy_given_correct_name': rate(correct, named),
        'latency_all_valid_inputs': latencies(measured),
        'latency_successful_only': latencies(passed),
        'failed_ids': errors, 'tool_mismatches': bad_calls,
        'unexpected_profile_writes': violations,
    }


def level(percent):
    return 0 if percent < 50 else 1 if percent < 75 else 2


def rank(xs):
    positions = {}
    for i, x in enumerate(sorted(xs), 1):
        positions.setdefault(x, []).append(i)
    return [sum(positions[x]) / len(positions[x]) for x in xs]


def judge(rows):
    """Weighted raw totals are normalized per task. First judge run is preselected."""
    def value(text, max_score):
        if not text.strip():
            return None
        x = int(text)
        if not 0 <= x <= max_score:
            raise ValueError(f'Баллы должны быть целыми числами от 0 до {max_score}')
        return 100 * x / max_score
    seen = set()
    n = n_exp = stable = triples = 0
    expert, model, missing, disagreements = [], [], [], []
    for row in rows:
        key = row['id'].strip()
        if not key or key in seen or row['split'] not in ('dev', 'test'):
            raise ValueError('Проверьте id и split')
        seen.add(key)
        if row['split'] == 'dev':
            continue
        n += 1
        limit = int(row['max_score'])
        if limit <= 0:
            raise ValueError(f'Неверный max_score для {key}')
        e, a, b, c = [value(row[k], limit) for k in ('expert', 'judge1', 'judge2', 'judge3')]
        if any(x is not None for x in (e, a, b, c)) and not row['answer_id'].strip():
            raise ValueError(f'Нет answer_id для {key}')
        if None not in (a, b, c):
            triples += 1
            stable += level(a) == level(b) == level(c)
        n_exp += e is not None
        if e is None or a is None:
            missing.append(key)
            continue
        expert.append(e)
        model.append(a)
        if level(e) != level(a):
            disagreements.append(key)
    rho = None
    if len(set(expert)) > 1 and len(set(model)) > 1:
        rho = round(correlation(rank(expert), rank(model)), 4)
    size = len(expert)
    return dict(test_rows=n, with_expert=n_exp, paired=size, missing=missing,
                exact_level=rate(size-len(disagreements), size), spearman=rho,
                stable_level_3_runs=rate(stable, triples),
                disagreement_ids=disagreements)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', nargs='+', type=Path, help='One full JSONL per repetition')
    parser.add_argument('--plan', type=Path, default=ROOT/'cases.json')
    parser.add_argument('--judge', type=Path)
    args = parser.parse_args()
    if not (args.runs or args.judge):
        parser.error('Нужно задать --runs или --judge')
    report = {}
    if args.runs:
        plan = read_json(args.plan)
        combined, traces = [], []
        if len(set(x.resolve() for x in args.runs)) != len(args.runs):
            parser.error('Файлы прогонов должны различаться')
        for i, path in enumerate(args.runs, 1):
            rows = [json.loads(s) for s in path.read_text(encoding='utf-8-sig').splitlines() if s.strip()]
            score(plan, rows)
            for items, target in [(plan, combined), (rows, traces)]:
                target.extend(dict(x, id=f"{i}/{x['id']}") for x in items)
        report['application'] = score(combined, traces)
    if args.judge:
        with args.judge.open(encoding='utf-8-sig', newline='') as f:
            report['judge'] = judge(list(csv.DictReader(f)))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
