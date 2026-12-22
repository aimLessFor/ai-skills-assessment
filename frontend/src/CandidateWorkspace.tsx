import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, errorMessage, type Submission } from "./api";
import { LoadError, ModeBadge, Notice, ProcessingLabel, TextBlock, useResource } from "./ui";

const isWaiting = (submission?: Submission) => submission?.processing_status === "queued" || submission?.processing_status === "running";
const isComplete = (submission?: Submission) => ["pending_hr", "legacy", "approved", "rejected"].includes(submission?.processing_status || "");

function AIUsage({ auth }: { auth: string }) {
  const load = useCallback((signal: AbortSignal) => api.aiUsage(auth, signal), [auth]);
  const entries = useResource(load);
  return <section className="work-section" aria-labelledby="ai-usage-heading">
    <div className="section-heading"><h2 id="ai-usage-heading">Профиль «Использование ИИ»</h2><button className="button secondary" type="button" onClick={entries.reload} disabled={entries.state.status === "loading"}>Обновить профиль</button></div>
    <div className="form-panel">{entries.state.status === "loading" ? <p role="status">Загрузка профиля…</p> : entries.state.status === "error" ? <LoadError message={entries.state.message} retry={entries.reload} /> : entries.state.data.length === 0 ? <p className="muted">Подтверждённых рекомендаций пока нет.</p> : entries.state.data.map(item => <article className="profile-entry" key={item.id}><h3>{item.task_title}</h3><ModeBadge mode={item.mode} /><p className="muted">Подтверждено {new Date(item.approved_at).toLocaleString("ru-RU")}</p><TextBlock>{item.recommendation}</TextBlock></article>)}</div>
  </section>;
}

export default function CandidateWorkspace({ auth }: { auth: string }) {
  const load = useCallback(async (signal: AbortSignal) => {
    const [tasks, submissions] = await Promise.all([api.tasks(auth, signal), api.submissions(auth, signal)]);
    return { tasks, submissions };
  }, [auth]);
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
  const assignmentId = available.some(item => item.assessment_task_id === chosen) ? chosen : available[0]?.assessment_task_id || "";
  const active = available.find(item => item.assessment_task_id === assignmentId);
  const submission = updates[assignmentId] || data?.submissions.find(item => item.assessment_task_id === assignmentId);
  const prompt = submission?.prompt ?? drafts[assignmentId] ?? "";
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
        setUpdates(current => ({ ...current, [result.assessment_task_id]: result }));
        setPollError(undefined);
        if (isWaiting(result)) timer = setTimeout(poll, 1800);
      } catch (issue) {
        if (!controller.signal.aborted) setPollError(errorMessage(issue));
      }
    };
    timer = setTimeout(poll, 1000);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [auth, submissionId, waiting, sending, pollRevision]);

  function choose(id: string) {
    setChosen(id);
    setSubmitError(undefined); setPollError(undefined);
  }

  function reload() {
    setUpdates({});
    setSubmitError(undefined); setPollError(undefined);
    assignments.reload();
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sendLock.current || waiting || completed || !active) return;
    if (!prompt.trim()) { setSubmitError("Введите промпт перед отправкой."); return; }
    sendLock.current = true;
    setSending(true); setSubmitError(undefined); setPollError(undefined);
    try {
      const result = await api.submit(auth, { assessment_task_id: assignmentId, prompt });
      setUpdates(current => ({ ...current, [assignmentId]: result }));
    } catch (issue) {
      if (issue instanceof ApiError && issue.submission) {
        const saved = issue.submission;
        setUpdates(current => ({ ...current, [saved.assessment_task_id]: saved }));
      } else {
        setSubmitError(issue instanceof ApiError && issue.status === 0
          ? `${issue.message} Исходный промпт сохранён. Повторите отправку с тем же текстом.` : errorMessage(issue));
      }
    } finally { sendLock.current = false; setSending(false); }
  }

  return <div className="workspace">
    <div className="workspace-heading"><h1>Кабинет кандидата</h1><button className="button secondary" type="button" onClick={reload} disabled={sending || assignments.state.status === "loading"}>Обновить задания</button></div>
    {assignments.state.status === "loading" ? <Notice><p>Загрузка назначенных заданий…</p></Notice> :
      assignments.state.status === "error" ? <LoadError message={assignments.state.message} retry={reload} /> :
      !active ? <Notice><strong>Нет доступных заданий</strong><p>Обратитесь к HR или обновите список после публикации задания.</p></Notice> :
      <div className="candidate-layout">
        <section className="work-section" aria-labelledby="candidate-task-heading">
          <div className="section-heading"><h2 id="candidate-task-heading">Задание</h2></div>
          <div className="form-panel">
            <div className="field"><label htmlFor="assignment-select">Выберите назначение</label><select id="assignment-select" value={assignmentId} onChange={event => choose(event.target.value)} disabled={sending}>
              {available.map(task => <option key={task.assessment_task_id} value={task.assessment_task_id}>{task.title}</option>)}
            </select></div>
            <div className="brief"><h3>{active.title}</h3><TextBlock>{active.brief}</TextBlock></div>
            <form onSubmit={send} aria-busy={sending || waiting}>
              <div className="field"><label htmlFor="candidate-prompt">Ваш промпт</label><textarea id="candidate-prompt" className="prompt-input" rows={10} value={prompt}
                onChange={event => setDrafts(current => ({ ...current, [assignmentId]: event.target.value }))} readOnly={sending || submission?.prompt != null || completed || waiting} required />
                {submission?.prompt != null && <span className="field-hint">Промпт этой сдачи зафиксирован. Для другой попытки выберите новое назначение.</span>}</div>
              {submitError && <Notice kind="error">{submitError}</Notice>}
              <div className="action-row"><button className="button primary" type="submit" disabled={sending || waiting || completed || !prompt.trim()}>
                {sending ? "Отправляем…" : waiting ? "Обработка…" : completed ? "Сдача сохранена" : submission?.processing_status === "failed" ? "Повторить обработку" : "Отправить"}
              </button></div>
            </form>
          </div>
        </section>
        <section className="work-section" aria-labelledby="result-heading">
          <div className="section-heading"><h2 id="result-heading">Результат</h2></div>
          <div className="form-panel result-panel" aria-live="polite">
            {sending ? <Notice>Ожидаем ответ исполнителя и проверку судьи. Повторная отправка заблокирована.</Notice> : null}
            {submission ? <>
              <div className="result-status">{!sending && <ProcessingLabel status={submission.processing_status} />}<ModeBadge mode={submission.mode} /></div>
              {submission.error && !sending && <Notice kind="error"><p>{submission.error.message}</p><p>Повторная обработка использует тот же промпт и сохранённый ответ, если он есть.</p></Notice>}
              {waiting && !sending && !pollError && <p className="muted">Обработка продолжается. Статус обновляется автоматически.</p>}
              {pollError && <Notice kind="error"><p>{pollError}</p><button className="button secondary" type="button" onClick={() => { setPollError(undefined); setPollRevision(value => value + 1); }}>Проверить состояние</button></Notice>}
              {submission.answer !== null ? <><h3>Ответ исполнителя</h3><TextBlock>{submission.answer}</TextBlock></> : <p className="muted">Ответ пока не сохранён.</p>}
              {submission.processing_status === "pending_hr" && <p className="muted">Ответ сохранён. Подробный отчёт передан ответственному HR.</p>}
            </> : !sending && <p className="muted">После отправки здесь появится фактический ответ исполнителя и состояние проверки.</p>}
          </div>
        </section>
      </div>}
    <AIUsage auth={auth} />
  </div>;
}
