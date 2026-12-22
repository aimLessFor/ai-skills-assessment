import { useCallback, useRef, useState, type FormEvent } from "react";
import { api, ApiError, errorMessage, type HRReport, type Mode, type PromptFeatureKey, type PublishedTask } from "./api";
import { LoadError, ModeBadge, Notice, ProcessingLabel, TextBlock, statusLabels, useResource } from "./ui";

type Row = { key: number; text: string; weight: string };
let criterionKey = 0;
const makeRow = (text = "", weight = 1): Row => ({ key: ++criterionKey, text, weight: String(weight) });

function TaskEditor({ auth }: { auth: string }) {
  const loadAssessments = useCallback((signal: AbortSignal) => api.assessments(auth, signal), [auth]);
  const assessments = useResource(loadAssessments);
  const [selectedAssessment, setSelectedAssessment] = useState("");
  const [title, setTitle] = useState("");
  const [brief, setBrief] = useState("");
  const [rows, setRows] = useState<Row[]>(() => [makeRow()]);
  const [reference, setReference] = useState("");
  const [clarification, setClarification] = useState<string>();
  const [mode, setMode] = useState<Mode>();
  const [busy, setBusy] = useState<"draft" | "publish" | null>(null);
  const [error, setError] = useState<string>();
  const [published, setPublished] = useState<PublishedTask>();
  const lock = useRef(false);

  const available = assessments.state.status === "ready" ? assessments.state.data : [];
  const assessmentId = available.some(item => item.id === selectedAssessment) ? selectedAssessment : available[0]?.id || "";
  const weightsValid = rows.length > 0 && rows.every(row => Number.isSafeInteger(Number(row.weight)) && Number(row.weight) > 0);
  const weightSum = weightsValid ? rows.reduce((sum, row) => sum + Number(row.weight), 0) : null;

  function updateRow(key: number, patch: Partial<Pick<Row, "text" | "weight">>) {
    setRows(current => current.map(row => row.key === key ? { ...row, ...patch } : row));
  }

  async function createDraft() {
    if (lock.current || published) return;
    if (!title.trim() || !brief.trim()) { setError("Укажите название и бриф задания."); return; }
    lock.current = true;
    setBusy("draft"); setError(undefined);
    try {
      const draft = await api.draft(auth, { title, brief });
      setMode(draft.mode);
      if (draft.clarification) {
        setClarification(draft.clarification);
        return;
      }
      if (!draft.criteria?.length || !draft.reference?.trim()) throw new Error("Некорректный черновик");
      setRows(draft.criteria.map(item => makeRow(item.text, item.weight)));
      setReference(draft.reference);
      setClarification(undefined);
    } catch (issue) {
      setError(errorMessage(issue));
    } finally { lock.current = false; setBusy(null); }
  }

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (lock.current || published) return;
    if (!assessmentId) { setError("Выберите активную сессию."); return; }
    if (!title.trim() || !brief.trim() || !reference.trim() || !weightsValid || rows.some(row => !row.text.trim())) {
      setError("Заполните бриф, пример ответа и каждый критерий. Вес должен быть положительным целым числом."); return;
    }
    if (new Set(rows.map(row => row.text.trim().toLocaleLowerCase())).size !== rows.length) {
      setError("Уберите повторяющиеся критерии."); return;
    }
    lock.current = true;
    setBusy("publish"); setError(undefined);
    try {
      const response = await api.publish(auth, {
        assessment_id: assessmentId, title, brief, reference,
        // The draft's criterion IDs are provisional. The server assigns the final IDs.
        criteria: rows.map(row => ({ text: row.text, weight: Number(row.weight) })),
      });
      setPublished(response);
    } catch (issue) {
      setError(issue instanceof ApiError && issue.status === 0
        ? `${issue.message} Перед повтором проверьте, появилось ли задание у кандидата.` : errorMessage(issue));
    }
    finally { lock.current = false; setBusy(null); }
  }

  function newTask() {
    setPublished(undefined); setTitle(""); setBrief(""); setRows([makeRow()]); setReference("");
    setClarification(undefined); setMode(undefined); setError(undefined);
  }

  return <section className="work-section" id="new-task" aria-labelledby="new-task-heading">
    <div className="section-heading"><h2 id="new-task-heading">Создание задания</h2><p>Проверьте бриф, критерии и пример ответа перед публикацией.</p></div>
    <form className="form-panel" onSubmit={publish} aria-busy={busy !== null}>
      <fieldset className="fields" disabled={busy !== null || Boolean(published)}>
        <legend className="sr-only">Данные задания</legend>
        <div className="field">
          <label htmlFor="assessment">Активная сессия</label>
          {assessments.state.status === "loading" ? <p role="status">Загрузка сессий…</p> :
            assessments.state.status === "error" ? <LoadError message={assessments.state.message} retry={assessments.reload} /> :
            available.length ? <select id="assessment" value={assessmentId} onChange={event => setSelectedAssessment(event.target.value)} required>
              {available.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
            </select> : <Notice kind="warning">Активных сессий нет. Подготовьте демоданные на сервере.</Notice>}
        </div>
        <div className="field"><label htmlFor="task-title">Название задания</label><input id="task-title" value={title} onChange={event => setTitle(event.target.value)} maxLength={255} required /></div>
        <div className="field"><label htmlFor="task-brief">Бриф для кандидата</label><textarea id="task-brief" rows={5} value={brief} onChange={event => setBrief(event.target.value)} required /></div>
        <div className="action-row draft-action"><button className="button secondary" type="button" onClick={createDraft}>{busy === "draft" ? "Создаём черновик…" : "Создать черновик"}</button><ModeBadge mode={mode} /></div>
        {clarification && <Notice kind="warning"><strong>Нужно уточнение</strong><p>{clarification}</p><p>Дополните бриф и запросите черновик снова или заполните рубрику вручную.</p></Notice>}
        <div className="rubric-heading"><div><h3>Критерии оценки</h3><span className="muted">{weightSum === null ? "Проверьте веса" : `Сумма весов: ${weightSum}`}</span></div><button className="button secondary" type="button" onClick={() => setRows(current => [...current, makeRow()])}>Добавить критерий</button></div>
        {rows.map((row, index) => <div className="criterion-row" key={row.key}>
          <div className="field"><label htmlFor={`criterion-${row.key}`}>Критерий {index + 1}</label><textarea id={`criterion-${row.key}`} rows={2} value={row.text} onChange={event => updateRow(row.key, { text: event.target.value })} required /></div>
          <div className="field weight-field"><label htmlFor={`weight-${row.key}`}>Вес {index + 1}</label><input id={`weight-${row.key}`} type="number" min="1" step="1" value={row.weight} onChange={event => updateRow(row.key, { weight: event.target.value })} required /></div>
          <button className="button remove" type="button" aria-label={`Удалить критерий ${index + 1}`} onClick={() => setRows(current => current.filter(item => item.key !== row.key))}>Удалить</button>
        </div>)}
        {rows.length === 0 && <p className="muted">Добавьте хотя бы один критерий.</p>}
        <div className="field"><label htmlFor="reference">Эталон / пример ответа</label><textarea id="reference" rows={5} value={reference} onChange={event => setReference(event.target.value)} required /><span className="field-hint">Доступен HR и судье. Кандидату не показывается.</span></div>
        <div className="action-row"><button className="button primary" type="submit" disabled={!assessmentId || !rows.length}>{busy === "publish" ? "Публикуем…" : "Опубликовать задание"}</button></div>
      </fieldset>
      {busy && <p className="muted" role="status">{busy === "draft" ? "Ожидаем черновик. Ваш бриф сохранён в форме." : "Ожидаем подтверждение публикации."}</p>}
      {error && <Notice kind="error">{error}</Notice>}
      {published && <Notice kind="success"><strong>Задание опубликовано</strong><p>{published.title} · версия {published.version}</p><button className="button secondary" type="button" onClick={newTask}>Создать ещё задание</button></Notice>}
    </form>
  </section>;
}

const featureLabels: Record<PromptFeatureKey, string> = { task: "Задача", role: "Роль", context: "Контекст", constraints: "Ограничения", format: "Формат" };
const timingLabels: Record<string, string> = { generation_ms: "Генерация ответа", prompt_analysis_ms: "Разбор промпта", tool_request_ms: "Запрос инструмента", grading_ms: "Оценивание ответа", judge_ms: "Работа судьи", total_ms: "Всего" };
const roleLabels: Record<string, string> = { user: "Промпт кандидата", assistant: "Ответ исполнителя", tool_call: "Запрос инструмента", processing_error: "Ошибка обработки" };
const numberFormat = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

function ReviewEditor({ auth, report, onSaved }: { auth: string; report: HRReport; onSaved: () => void }) {
  const recommendations = report.evaluation?.recommendations;
  const [text, setText] = useState(() => [recommendations?.summary, ...(recommendations?.draft || []).map(item => `${item.criterion}. ${item.suggestion}`)].filter(Boolean).join("\n"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const lock = useRef(false);
  async function decide(decision: "approved" | "rejected") {
    if (lock.current || (decision === "approved" && !text.trim())) return;
    lock.current = true; setBusy(true); setError(undefined);
    try { await api.review(auth, report.id, decision, decision === "approved" ? text : null); onSaved(); }
    catch (issue) { setError(errorMessage(issue)); }
    finally { lock.current = false; setBusy(false); }
  }
  if (report.review) return <div><h4>Решение HR</h4><ProcessingLabel status={report.review.decision} /><p className="muted">{new Date(report.review.created_at).toLocaleString("ru-RU")}</p>{report.review.approved_text && <TextBlock>{report.review.approved_text}</TextBlock>}</div>;
  if (!report.evaluation || report.processing_status !== "pending_hr") return <p className="muted">Решение доступно после завершения оценки.</p>;
  return <div className="review-editor"><h4>Решение HR</h4><div className="field"><label htmlFor="review-text">Редактируемая рекомендация для профиля</label><textarea id="review-text" rows={6} value={text} onChange={event => setText(event.target.value)} disabled={busy} /></div><p className="muted">Подтверждение сохраняет рекомендацию в профиль. Уберите эталон и внутренние сведения. Решение о найме не принимается.</p>{error && <Notice kind="error">{error}</Notice>}<div className="action-row"><button className="button primary" type="button" disabled={busy || !text.trim()} onClick={() => decide("approved")}>Подтвердить</button><button className="button remove" type="button" disabled={busy} onClick={() => decide("rejected")}>Отклонить</button></div>{busy && <p role="status">Сохраняем решение…</p>}</div>;
}

function ReportDetail({ report, auth, onSaved }: { report: HRReport; auth: string; onSaved: () => void }) {
  const evaluation = report.evaluation;
  const rubric = report.rubric;
  return <article className="report-detail" aria-label="Подробный отчёт">
    <div className="report-heading"><div><h3>{report.task_title}</h3><p className="muted">{report.candidate_name}</p></div><div className="report-status"><ProcessingLabel status={report.processing_status} /><ModeBadge mode={report.mode} /></div></div>
    {report.error && <Notice kind="error">{report.error.message}</Notice>}
    <h4>Исходный бриф</h4>{rubric ? <TextBlock>{rubric.brief}</TextBlock> : <p className="muted">Бриф не сохранён.</p>}
    <h4>Промпт кандидата</h4>{report.prompt !== null ? <TextBlock>{report.prompt}</TextBlock> : <p className="muted">Промпт не сохранён.</p>}
    <h4>Ответ исполнителя</h4>{report.answer !== null ? <TextBlock>{report.answer}</TextBlock> : <p className="muted">Ответ пока не сохранён.</p>}
    <h4>Разбор структуры промпта</h4>
    {report.prompt_analysis ? <div className="analysis-list">{(Object.keys(featureLabels) as PromptFeatureKey[]).map(key => {
      const feature = report.prompt_analysis?.features[key];
      return <div className="analysis-row" key={key}><strong>{featureLabels[key]}</strong><div><p>{feature?.fragment ? `«${feature.fragment}»` : "Признак не найден"}</p>{feature?.explanation && <p className="muted">{feature.explanation}</p>}</div></div>;
    })}</div> : <p className="muted">Разбор пока отсутствует.</p>}
    <h4>Оценка ответа</h4>
    {evaluation ? <>
      <div className="score-line"><strong className="score-value">{numberFormat.format(evaluation.total_score)} / 100</strong><span>{typeof evaluation.scores.raw_score === "number" && typeof evaluation.scores.max_score === "number" ? `${numberFormat.format(evaluation.scores.raw_score)} из ${numberFormat.format(evaluation.scores.max_score)} баллов` : "Сырые баллы не указаны"}</span><span className="muted">Рубрика {evaluation.rubric_version}{evaluation.model_name ? ` · ${evaluation.model_name}` : ""}</span></div>
      {rubric?.criteria.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label="Оценки по критериям"><table><thead><tr><th>Критерий</th><th>Вес</th><th>Балл</th><th>Обоснование</th></tr></thead><tbody>{rubric.criteria.map(item => <tr key={item.id}><td>{item.text}</td><td>{item.weight}</td><td>{evaluation.scores.items?.[item.id] ?? "—"}</td><td>{evaluation.evidence.criteria?.[item.id] ?? "—"}</td></tr>)}</tbody></table></div> : <p className="muted">Карточка рубрики отсутствует.</p>}
      <h4>Сравнение с ориентиром</h4><TextBlock>{evaluation.feedback}</TextBlock>
      <h4>Черновик рекомендаций</h4>{evaluation.recommendations.summary && <p>{evaluation.recommendations.summary}</p>}
      {evaluation.recommendations.draft?.length ? <ul className="recommendations">{evaluation.recommendations.draft.map(item => <li key={item.criterion_id}><strong>{item.criterion}</strong><p>{item.suggestion}</p><p className="muted">{item.reason}</p></li>)}</ul> : <p className="muted">Дополнительных пунктов в черновике нет.</p>}
    </> : <p className="muted">Оценка ещё не сохранена.</p>}
    {rubric && <><h4>Утверждённый ориентир · {rubric.version}</h4><TextBlock>{rubric.reference}</TextBlock></>}
    <ReviewEditor key={report.id} auth={auth} report={report} onSaved={onSaved} />
    {Object.keys(report.timings_ms).length > 0 && <><h4>Время обработки</h4><dl className="timings">{Object.entries(report.timings_ms).map(([key, value]) => <div key={key}><dt>{timingLabels[key] || key}</dt><dd>{numberFormat.format(value)} мс</dd></div>)}</dl></>}
    <details className="journal"><summary>Журнал взаимодействий ({report.interactions.length})</summary>{report.interactions.length ? report.interactions.map(entry => <div className="journal-entry" key={entry.sequence_number}><strong>{entry.sequence_number}. {roleLabels[entry.role] || entry.role}</strong>{entry.role === "tool_call" && <p className="muted">{entry.metadata?.source === "mock" ? "Имитация" : entry.metadata?.source === "model" ? "Вызов модели" : "Источник не указан"}</p>}<TextBlock>{entry.content}</TextBlock></div>) : <p className="muted">Журнал пуст.</p>}</details>
  </article>;
}

function Reports({ auth }: { auth: string }) {
  const loadReports = useCallback((signal: AbortSignal) => api.reports(auth, signal), [auth]);
  const reports = useResource(loadReports);
  const [chosen, setChosen] = useState("");
  const available = reports.state.status === "ready" ? reports.state.data : [];
  const selected = available.some(item => item.id === chosen) ? chosen : available[0]?.id || "";
  const loadDetail = useCallback((signal: AbortSignal) => selected ? api.report(auth, selected, signal) : Promise.resolve(null), [auth, selected]);
  const detail = useResource(loadDetail);

  return <section className="work-section" id="reports" aria-labelledby="reports-heading">
    <div className="section-heading"><h2 id="reports-heading">Отчёты кандидатов</h2><button className="button secondary" type="button" onClick={() => { reports.reload(); detail.reload(); }} disabled={reports.state.status === "loading"}>Обновить список</button></div>
    <div className="form-panel">
      {reports.state.status === "loading" ? <p role="status">Загрузка сдач…</p> : reports.state.status === "error" ? <LoadError message={reports.state.message} retry={reports.reload} /> :
        !available.length ? <p className="muted">Сдач пока нет. Обновите список после отправки задания кандидатом.</p> : <>
          <div className="field"><label htmlFor="report-select">Сдача кандидата</label><select id="report-select" value={selected} onChange={event => setChosen(event.target.value)}>{available.map(item => <option key={item.id} value={item.id}>{item.candidate_name} — {item.task_title} · {statusLabels[item.processing_status]}</option>)}</select></div>
          {detail.state.status === "error" ? <LoadError message={detail.state.message} retry={detail.reload} /> : detail.state.status === "ready" && detail.state.data?.id === selected ? <ReportDetail report={detail.state.data} auth={auth} onSaved={() => { reports.reload(); detail.reload(); }} /> : <p role="status">Загрузка отчёта…</p>}
        </>}
    </div>
  </section>;
}

export default function HRWorkspace({ auth }: { auth: string }) {
  return <div className="workspace">
    <div className="workspace-heading"><h1>Кабинет HR</h1><nav aria-label="Разделы HR"><a href="#new-task">Создать задание</a><a href="#reports">Отчёты</a></nav></div>
    <TaskEditor auth={auth} /><Reports auth={auth} />
  </div>;
}
