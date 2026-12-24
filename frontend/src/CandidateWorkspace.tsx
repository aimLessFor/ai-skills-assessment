import { useClock, StartSession, remaining } from "./Timer";
import { Join } from "./People";
import { Send, RefreshCw, MessageSquareText } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, errorMessage, type Submission } from "./api";
import { LoadError, ModeBadge, Notice, ProcessingLabel, TextBlock, useResource } from "./ui";

const isWaiting = (submission?: Submission) =>
  submission?.processing_status === "queued" || submission?.processing_status === "running";
const isComplete = (submission?: Submission) =>
  ["pending_hr", "legacy", "approved", "rejected"].includes(submission?.processing_status || "");

function AIUsage({ auth }: { auth: string }) {
  const load = useCallback((signal: AbortSignal) => api.aiUsage(auth, signal), [auth]);
  const entries = useResource(load);
  return (
    <section className="work-section" aria-labelledby="ai-usage-heading">
      <div className="section-heading">
        <h2 id="ai-usage-heading">Профиль «Использование ИИ»</h2>
        <button
          className="button secondary"
          type="button"
          onClick={entries.reload}
          disabled={entries.state.status === "loading"}
        >
          Обновить профиль
        </button>
      </div>
      <div className="form-panel">
        {entries.state.status === "loading" ? (
          <p role="status">Загрузка профиля…</p>
        ) : entries.state.status === "error" ? (
          <LoadError message={entries.state.message} retry={entries.reload} />
        ) : entries.state.data.length === 0 ? (
          <p className="muted">Подтверждённых рекомендаций пока нет.</p>
        ) : (
          entries.state.data.map((item) => (
            <article className="profile-entry" key={item.id}>
              <h3>{item.task_title}</h3>
              <ModeBadge mode={item.mode} />
              <p className="muted">Подтверждено {new Date(item.approved_at).toLocaleString("ru-RU")}</p>
              <TextBlock>{item.recommendation}</TextBlock>
            </article>
          ))
        )}
      </div>
    </section>
  );
}

export default function CandidateWorkspace({ auth, page }: { auth: string; page: string }) {
  const load = useCallback(
    async (signal: AbortSignal) => {
      const [tasks, submissions, schedule] = await Promise.all([
        api.tasks(auth, signal),
        api.submissions(auth, signal),
        api.schedule(auth, signal),
      ]);
      return { tasks, submissions, windows: schedule.windows, offset: Date.parse(schedule.now) - Date.now() };
    },
    [auth],
  );
  const assignments = useResource(load);
  const [chosen, setChosen] = useState("");
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [updates, setUpdates] = useState<Record<string, Submission>>({});
  const [sending, setSending] = useState(false);
  const [submitError, setSubmitError] = useState<string>();
  const [pollError, setPollError] = useState<string>();
  const [pollRevision, setPollRevision] = useState(0);
  const sendLock = useRef(false);

  const data = assignments.state.status === "ready" ? assignments.state.data : undefined;
  const available = data?.tasks || [];
  const assignmentId = available.some((item) => item.assessment_task_id === chosen)
    ? chosen
    : available[0]?.assessment_task_id || "";
  const active = available.find((item) => item.assessment_task_id === assignmentId);
  const records = new Map(data?.submissions.map((s) => [s.id, s]));
  Object.values(updates).forEach((s) => records.set(s.id, s));
  const history = Array.from(records.values()).sort((a, b) => b.step - a.step);
  const saved = (id: string) => history.find((s) => s.assessment_task_id === id);
  const done = available.filter((t) => isComplete(saved(t.assessment_task_id))).length;
  const steps = history.filter((s) => s.assessment_task_id === assignmentId);
  const latest = steps[0];
  const windowInfo = data?.windows.find((w) => w.assignments.includes(assignmentId));
  const limit = windowInfo?.max_steps ?? 1;
  const now = useClock(data?.offset ?? 0, !!data?.windows.some((w) => w.end) && page === "tasks");
  const expired = !!windowInfo?.end && Date.parse(windowInfo.end) <= now;
  const canRefine = latest?.processing_status === "pending_hr" && latest.step < limit && !expired;
  const [refining, setRefining] = useState("");
  const editing = canRefine && refining === latest.id;
  const submission = editing ? undefined : latest;
  const step = editing ? latest.step + 1 : (submission?.step ?? 1);
  const draftKey = assignmentId + "-" + step;
  const prompt = submission?.prompt ?? drafts[draftKey] ?? (editing ? (latest.prompt ?? "") : "");
  const waiting = isWaiting(submission);
  const completed = isComplete(submission);
  const submissionId = submission?.id;

  useEffect(() => {
    if (!submissionId || !waiting || sending) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const result = await api.submission(auth, submissionId, controller.signal);
        if (controller.signal.aborted) return;
        setUpdates((current) => ({ ...current, [result.id]: result }));
        setPollError(undefined);
        if (isWaiting(result)) timer = setTimeout(poll, 1800);
      } catch (issue) {
        if (!controller.signal.aborted) setPollError(errorMessage(issue));
      }
    };
    timer = setTimeout(poll, 1000);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [auth, submissionId, waiting, sending, pollRevision]);

  function choose(id: string) {
    setChosen(id);
    setSubmitError(undefined);
    setPollError(undefined);
  }

  function reload() {
    setUpdates({});
    setSubmitError(undefined);
    setPollError(undefined);
    assignments.reload();
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sendLock.current || waiting || completed || !active) return;
    if (!prompt.trim()) {
      setSubmitError("Введите промпт перед отправкой.");
      return;
    }
    sendLock.current = true;
    setSending(true);
    setSubmitError(undefined);
    setPollError(undefined);
    try {
      const result = await api.submit(auth, { assessment_task_id: assignmentId, prompt, step });
      setUpdates((current) => ({ ...current, [result.id]: result }));
    } catch (issue) {
      if (issue instanceof ApiError && issue.submission) {
        const saved = issue.submission;
        setUpdates((current) => ({ ...current, [saved.id]: saved }));
      } else {
        setSubmitError(
          issue instanceof ApiError && issue.status === 0
            ? `${issue.message} Исходный промпт сохранён. Повторите отправку с тем же текстом.`
            : errorMessage(issue),
        );
      }
    } finally {
      sendLock.current = false;
      setSending(false);
    }
  }

  if (page === "profile") return <AIUsage auth={auth} />;
  if (page !== "tasks") return null;
  return (
    <div className="workspace stack">
      <div className="workspace-heading">
        <Join auth={auth} reload={reload} />
        <button
          className="button secondary"
          type="button"
          onClick={reload}
          disabled={sending || assignments.state.status === "loading"}
        >
          <RefreshCw />
          Обновить задания
        </button>
      </div>
      {data?.windows
        .filter((w) => w.needs_start)
        .map((w) => (
          <StartSession
            key={w.id}
            item={w}
            auth={auth}
            now={now}
            onStart={() => {
              setChosen(w.assignments[0]);
              reload();
            }}
          />
        ))}
      {assignments.state.status === "loading" ? (
        <Notice>
          <p>Загрузка назначенных заданий…</p>
        </Notice>
      ) : assignments.state.status === "error" ? (
        <LoadError message={assignments.state.message} retry={reload} />
      ) : !active && data?.windows.some((w) => w.needs_start) ? null : !active ? (
        <Notice>
          <strong>Нет доступных заданий</strong>
          <p>Обратитесь к HR или обновите список после публикации задания.</p>
        </Notice>
      ) : (
        <div className="candidate-layout">
          <section className="work-section" aria-labelledby="candidate-task-heading">
            <div className="section-heading">
              <h2 id="candidate-task-heading">Задание</h2>
              <div className="progress-pill">
                Сдано {done} из {available.length}
                <progress aria-label="Сдано заданий" value={done} max={available.length} />
              </div>
            </div>
            <div className="form-panel">
              <div className="field">
                <label htmlFor="assignment-select">Выберите задание</label>
                <select
                  id="assignment-select"
                  value={assignmentId}
                  onChange={(event) => choose(event.target.value)}
                  disabled={sending}
                >
                  {available.map((task) => (
                    <option key={task.assessment_task_id} value={task.assessment_task_id}>
                      {task.title}
                      {isComplete(saved(task.assessment_task_id))
                        ? " · Сдано"
                        : isWaiting(saved(task.assessment_task_id))
                          ? " · Обработка"
                          : drafts[task.assessment_task_id + "-1"]
                            ? " · Черновик"
                            : ""}
                    </option>
                  ))}
                </select>
              </div>
              {windowInfo && (
                <div className="session-time">
                  <span>
                    {windowInfo.title} · Попытка {step} из {limit}
                  </span>
                  {windowInfo.end && <b>{expired ? "Срок истёк" : remaining(windowInfo.end, now)}</b>}
                </div>
              )}
              <div className="brief">
                <h3>{active.title}</h3>
                <TextBlock>{active.brief}</TextBlock>
              </div>
              <form onSubmit={send} aria-busy={sending || waiting}>
                <div className="field">
                  <div className="prompt-title">
                    <label htmlFor="candidate-prompt">Ваш промпт</label>
                    <small>Символов · {Array.from(prompt).length}</small>
                  </div>
                  <textarea
                    id="candidate-prompt"
                    className="prompt-input"
                    rows={7}
                    placeholder="Напишите запрос. Модель получит только этот текст, без брифа."
                    value={prompt}
                    onChange={(event) =>
                      setDrafts((current) => ({ ...current, [draftKey]: event.target.value }))
                    }
                    readOnly={sending || submission?.prompt != null || completed || waiting}
                    required
                  />
                  {!submission?.prompt && (
                    <small>
                      {editing
                        ? "Отредактируйте запрос целиком. Модель получит только новый текст."
                        : "После отправки эта версия запроса сохранится без изменений."}
                    </small>
                  )}
                  {submission?.prompt != null && (
                    <span className="field-hint">
                      Промпт этой сдачи зафиксирован.{" "}
                      {canRefine ? "Можно уточнить формулировку." : "Эта версия доступна для чтения."}
                    </span>
                  )}
                </div>
                {submitError && <Notice kind="error">{submitError}</Notice>}
                <div className="action-row">
                  {editing && (
                    <button
                      className="secondary"
                      disabled={sending}
                      type="button"
                      onClick={() => {
                        setRefining("");
                        setSubmitError(undefined);
                      }}
                    >
                      Отмена
                    </button>
                  )}
                  <button
                    className="button primary"
                    type="submit"
                    aria-busy={sending || waiting}
                    disabled={sending || waiting || completed || !prompt.trim() || (expired && !submission)}
                  >
                    <Send />
                    {sending
                      ? "Отправляем…"
                      : waiting
                        ? "Обработка…"
                        : completed
                          ? "Сдача сохранена"
                          : submission?.processing_status === "failed"
                            ? "Повторить обработку"
                            : "Отправить"}
                  </button>
                </div>
              </form>
            </div>
          </section>
          <section className="work-section" aria-labelledby="result-heading">
            <div className="section-heading">
              <h2 id="result-heading">Результат</h2>
            </div>
            <div className="form-panel result-panel" aria-live="polite">
              {editing && (
                <>
                  <h3>Предыдущий ответ</h3>
                  <TextBlock>{latest.answer ?? ""}</TextBlock>
                </>
              )}
              {sending ? (
                <Notice>Ожидаем ответ исполнителя и проверку судьи. Повторная отправка заблокирована.</Notice>
              ) : null}
              {submission ? (
                <>
                  <div className="result-status">
                    {!sending && <ProcessingLabel status={submission.processing_status} />}
                    <ModeBadge mode={submission.mode} />
                  </div>
                  {submission.error && !sending && (
                    <Notice kind="error">
                      <p>{submission.error.message}</p>
                      <p>Повторная обработка использует тот же промпт и сохранённый ответ, если он есть.</p>
                    </Notice>
                  )}
                  {waiting && !sending && !pollError && (
                    <p className="muted">Обработка продолжается. Статус обновляется автоматически.</p>
                  )}
                  {pollError && (
                    <Notice kind="error">
                      <p>{pollError}</p>
                      <button
                        className="button secondary"
                        type="button"
                        onClick={() => {
                          setPollError(undefined);
                          setPollRevision((value) => value + 1);
                        }}
                      >
                        Проверить состояние
                      </button>
                    </Notice>
                  )}
                  {submission.answer !== null ? (
                    <>
                      <h3>Ответ исполнителя</h3>
                      <TextBlock>{submission.answer}</TextBlock>
                    </>
                  ) : (
                    <p className="muted">Ответ пока не сохранён.</p>
                  )}
                  {submission.processing_status === "pending_hr" && (
                    <p className="muted">Ответ сохранён. Подробный отчёт передан ответственному HR.</p>
                  )}
                </>
              ) : (
                !sending &&
                !editing && (
                  <div className="empty">
                    <MessageSquareText />
                    <h3>Здесь появится ответ</h3>
                    <p>Отправьте промпт, чтобы увидеть результат и статус проверки.</p>
                  </div>
                )
              )}
              {canRefine && !editing && (
                <button
                  className="primary"
                  onClick={() => {
                    setRefining(latest.id);
                    requestAnimationFrame(() => document.getElementById("candidate-prompt")?.focus());
                  }}
                >
                  Уточнить промпт
                </button>
              )}
              {steps.length > 1 && (
                <details className="journal">
                  <summary>История попыток · {steps.length}</summary>
                  {steps.map((s) => (
                    <div key={s.id} className="journal-entry">
                      <strong>Попытка {s.step}</strong>
                      <TextBlock>{s.prompt ?? ""}</TextBlock>
                      <small>Ответ</small>
                      <TextBlock>{s.answer ?? "Обрабатывается"}</TextBlock>
                    </div>
                  ))}
                </details>
              )}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
