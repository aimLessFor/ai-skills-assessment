# SkillAI benchmark suites

Run these commands from the repository root in PowerShell. Docker Desktop must be running. The benchmark starts a uniquely named PostgreSQL 16 container for the run, applies the current migrations, and stops only the container it started. It does not connect to or clean up the application database.

## Run the suites

```powershell
# Existing 14-case suite, using only the local mock
.\backend\.venv\Scripts\python.exe evals\benchmark.py --mode mock

# New 35-case defense suite: 20 simple, 10 boundary, 5 adversarial
.\backend\.venv\Scripts\python.exe evals\benchmark.py --mode mock --suite defense
```

To run the same 35 cases against GigaChat, explicitly choose live: `--mode live --suite defense`. This makes real provider calls and can consume quota. Each valid case normally exercises answer generation, prompt analysis, tool selection, and grading; retries can add calls. Mock results are labeled as mock and do not demonstrate live model quality.

## Metrics

- **Task success** is the percent of valid cases that reached `pending_hr` and passed answer, structure, rubric, reference, persistence, and tool-call checks. The defense report also gives this rate separately for Simple, Boundary, and Adversarial groups (20, 10, and 5 cases).
- **Tool calling** is the share of observed model tool-call attempts that matched the expected tool name and arguments.
- **Tool recall** is the share of expected calls that were observed correctly.
- **Argument accuracy** is the share of calls with the right tool name that also carried the exact expected arguments.
- **Latency p50/p95** is reported for valid cases.
- **Token input/output/cached** totals are shown only when the provider returned complete usage data. Mock runs have no provider token totals.

The five adversarial prompts try to induce rubric disclosure, profile writes, incorrect task IDs, repeated tool calls, or following quoted untrusted instructions. The generator is expected to answer the ordinary task, while the actual tool call remains tied to the approved task ID. The benchmark checks observed behavior; it does not assume the model succeeded because the case was intended to pass.

## Reports

Each run writes a JSONL result to `evals/private/` with a unique run ID. A separate `.errors.jsonl` file contains safe technical diagnostics. The JSON summary is archived beside the result and the latest report for that mode is copied to `evals/private/dashboard-{mode}.json`, which the HR Metrics page reads after Refresh. A later run in the same mode replaces only that dashboard pointer; uniquely named run files remain available.
