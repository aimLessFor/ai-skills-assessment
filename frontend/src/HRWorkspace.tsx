import { Printable } from "./Printable";
import { Compare } from "./Compare";
import { Library } from "./Library";
import { ReportExport, Skills } from "./Skills";
import { BookOpen, Sparkles, Plus, ArrowRight, RefreshCw, Trash2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  api,
  ApiError,
  errorMessage,
  type HRReport,
  type HRSubmissionSummary,
  type Mode,
  type PromptFeatureKey,
  type PublishedTask,
} from "./api";
import { LoadError, ModeBadge, Notice, ProcessingLabel, TextBlock, statusLabels, useResource } from "./ui";

type Row = { key: number; text: string; weight: string };
let criterionKey = 0;
const makeRow = (text = "", weight = 1): Row => ({ key: ++criterionKey, text, weight: String(weight) });

type Props = {
  auth: string;
  page: string;
  sessionId: string;
  select: (id: string) => void;
  openSessions: () => void;
};
function TaskEditor({
  auth,
  page,
  sessionId: selectedAssessment,
  select: setSelectedAssessment,
  openSessions,
}: Props) {
  const loadAssessments = useCallback((signal: AbortSignal) => api.assessments(auth, signal), [auth]);
  const assessments = useResource(loadAssessments);
  const reload = assessments.reload;
  useEffect(() => {
    if (page === "task") reload();
  }, [page, reload]);
  const [library, setLibrary] = useState(false);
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
  const assessmentId = available.some((item) => item.id === selectedAssessment)
    ? selectedAssessment
    : available[0]?.id || "";
  const weightsValid =
    rows.length > 0 &&
    rows.every((row) => Number.isSafeInteger(Number(row.weight)) && Number(row.weight) > 0);
  const weightSum = weightsValid ? rows.reduce((sum, row) => sum + Number(row.weight), 0) : null;

  function updateRow(key: number, patch: Partial<Pick<Row, "text" | "weight">>) {
    setRows((current) => current.map((row) => (row.key === key ? { ...row, ...patch } : row)));
  }

  async function createDraft() {
    if (lock.current || published) return;
    if (!title.trim() || !brief.trim()) {
      setError("Укажите название и бриф задания.");
      return;
    }
    lock.current = true;
    setBusy("draft");
    setError(undefined);
    try {
      const draft = await api.draft(auth, { title, brief });
      setMode(draft.mode);
      if (draft.clarification) {
        setClarification(draft.clarification);
        return;
      }
      if (!draft.criteria?.length || !draft.reference?.trim()) throw new Error("Некорректный черновик");
      setRows(draft.criteria.map((item) => makeRow(item.text, item.weight)));
      setReference(draft.reference);
      setClarification(undefined);
    } catch (issue) {
      setError(errorMessage(issue));
    } finally {
      lock.current = false;
      setBusy(null);
    }
  }

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (lock.current || published) return;
    if (!assessmentId) {
      setError("Выберите активную сессию.");
      return;
    }
    if (
      !title.trim() ||
      !brief.trim() ||
      !reference.trim() ||
      !weightsValid ||
      rows.some((row) => !row.text.trim())
    ) {
      setError(
        "Заполните бриф, пример ответа и каждый критерий. Вес должен быть положительным целым числом.",
      );
      return;
    }
    if (new Set(rows.map((row) => row.text.trim().toLocaleLowerCase())).size !== rows.length) {
      setError("Уберите повторяющиеся критерии.");
      return;
    }
    lock.current = true;
    setBusy("publish");
    setError(undefined);
    try {
      const response = await api.publish(auth, {
        assessment_id: assessmentId,
        title,
        brief,
        reference,
        // The draft's criterion IDs are provisional. The server assigns the final IDs.
        criteria: rows.map((row) => ({ text: row.text, weight: Number(row.weight) })),
      });
      setPublished(response);
    } catch (issue) {
      setError(
        issue instanceof ApiError && issue.status === 0
          ? `${issue.message} Перед повтором проверьте, появилось ли задание у кандидата.`
          : errorMessage(issue),
      );
    } finally {
      lock.current = false;
      setBusy(null);
    }
  }

  function newTask() {
    setPublished(undefined);
    setTitle("");
    setBrief("");
    setRows([makeRow()]);
    setReference("");
    setClarification(undefined);
    setMode(undefined);
    setError(undefined);
  }

  if (assessments.state.status === "ready" && !available.length)
    return (
      <section className="panel stack">
        <h2>Сначала создайте сессию</h2>
        <p>В сессии вы сможете объединить задания и пригласить кандидатов.</p>
        <button className="primary" onClick={openSessions}>
          Создать сессию
          <ArrowRight />
        </button>
      </section>
    );
  return (
    <section className="work-section" id="new-task" aria-label="Создание задания">
      <div className="library-head">
        <p className="lead">Заполните бриф и проверьте, по каким критериям модель оценит ответ.</p>
        <button
          type="button"
          className="secondary"
          disabled={!!busy || !assessmentId}
          onClick={() => setLibrary(true)}
        >
          <BookOpen />
          Банк заданий
        </button>
      </div>
      {library && page === "task" && (
        <Library
          auth={auth}
          dirty={
            !published && !!(title || brief || reference || rows.some((r) => r.text || r.weight !== "1"))
          }
          close={() => setLibrary(false)}
          copy={(card) => {
            newTask();
            setTitle(card.title);
            setBrief(card.brief);
            setReference(card.reference);
            setRows(card.criteria.map((c) => makeRow(c.text, c.weight)));
            setLibrary(false);
            requestAnimationFrame(() => document.getElementById("task-title")?.focus());
          }}
        />
      )}
      <form className="editor" onSubmit={publish} aria-busy={busy !== null}>
        <fieldset className="split" disabled={busy !== null || Boolean(published)}>
          <legend className="sr-only">Данные задания</legend>
          <div className="panel stack">
            <h2>
              <span className="num">01</span>Условия задания
            </h2>
            <div className="field">
              <label htmlFor="assessment">Активная сессия</label>
              {assessments.state.status === "loading" ? (
                <p role="status">Загрузка сессий…</p>
              ) : assessments.state.status === "error" ? (
                <LoadError message={assessments.state.message} retry={assessments.reload} />
              ) : available.length ? (
                <select
                  id="assessment"
                  value={assessmentId}
                  onChange={(event) => setSelectedAssessment(event.target.value)}
                  required
                >
                  {available.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.title}
                    </option>
                  ))}
                </select>
              ) : (
                <Notice kind="warning">Создайте сессию в разделе «Сессии».</Notice>
              )}
            </div>
            <div className="field">
              <label htmlFor="task-title">Название задания</label>
              <input
                id="task-title"
                placeholder="Например, письмо заказчику"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                maxLength={255}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="task-brief">Бриф для кандидата</label>
              <textarea
                id="task-brief"
                rows={8}
                placeholder="Опишите ситуацию, ожидаемый результат и ограничения…"
                value={brief}
                onChange={(event) => setBrief(event.target.value)}
                required
              />
            </div>
            <div className="action-row draft-action">
              <button
                className="button secondary"
                type="button"
                aria-busy={busy === "draft"}
                onClick={createDraft}
              >
                <Sparkles />
                {busy === "draft" ? "Создаём черновик…" : "Создать черновик"}
              </button>
              <ModeBadge mode={mode} />
            </div>
            {clarification && (
              <Notice kind="warning">
                <strong>Нужно уточнение</strong>
                <p>{clarification}</p>
                <p>Дополните бриф и запросите черновик снова или заполните рубрику вручную.</p>
              </Notice>
            )}
          </div>
          <div className="panel stack">
            <div className="rubric-heading">
              <div>
                <h2>
                  <span className="num">02</span>Критерии оценки
                </h2>
                <span className="muted">
                  {weightSum === null
                    ? "Проверьте веса"
                    : `Сумма весов ${weightSum} · Максимум ${weightSum * 2}`}
                </span>
              </div>
              <button
                className="button secondary"
                type="button"
                onClick={() => setRows((current) => [...current, makeRow()])}
              >
                <Plus />
                Добавить критерий
              </button>
            </div>
            {weightSum && (
              <div className="weight-bars" aria-label="Распределение весов">
                {rows.map((r, i) => (
                  <i
                    key={r.key}
                    title={
                      "Критерий " + (i + 1) + " · " + Math.round((Number(r.weight) * 100) / weightSum) + "%"
                    }
                    style={{
                      flexGrow: Number(r.weight),
                      background: "hsl(" + (215 + ((i * 37) % 140)) + " 85% 64%)",
                    }}
                  />
                ))}
              </div>
            )}
            {rows.map((row, index) => (
              <div className="criterion-row" key={row.key}>
                <div className="field">
                  <label htmlFor={`criterion-${row.key}`}>
                    Критерий {index + 1}{" "}
                    {weightSum && (
                      <span className="fraction">
                        {((100 * Number(row.weight)) / weightSum).toLocaleString("ru-RU", {
                          maximumFractionDigits: 1,
                        })}
                        %
                      </span>
                    )}
                  </label>
                  <textarea
                    id={`criterion-${row.key}`}
                    rows={2}
                    placeholder="Что нужно проверить?"
                    value={row.text}
                    onChange={(event) => updateRow(row.key, { text: event.target.value })}
                    required
                  />
                </div>
                <div className="field weight-field">
                  <label htmlFor={`weight-${row.key}`}>Вес {index + 1}</label>
                  <input
                    id={`weight-${row.key}`}
                    type="number"
                    min="1"
                    step="1"
                    value={row.weight}
                    onChange={(event) => updateRow(row.key, { weight: event.target.value })}
                    required
                  />
                </div>
                <button
                  className="button remove"
                  type="button"
                  aria-label={`Удалить критерий ${index + 1}`}
                  onClick={() => setRows((current) => current.filter((item) => item.key !== row.key))}
                >
                  <Trash2 />
                </button>
              </div>
            ))}
            {rows.length === 0 && <p className="muted">Добавьте хотя бы один критерий.</p>}
            <div className="field">
              <label htmlFor="reference">Эталон / пример ответа</label>
              <textarea
                id="reference"
                rows={4}
                placeholder="Пример решения или ориентир для проверки…"
                value={reference}
                onChange={(event) => setReference(event.target.value)}
                required
              />
              <span className="field-hint">Доступен HR и судье. Кандидату не показывается.</span>
            </div>
            <div className="action-row publish">
              <button
                className="button primary"
                type="submit"
                aria-busy={busy === "publish"}
                disabled={!assessmentId || !rows.length}
              >
                {busy === "publish" ? "Публикуем…" : "Опубликовать задание"}
                <ArrowRight />
              </button>
            </div>
          </div>
        </fieldset>
        {busy && (
          <p className="muted" role="status">
            {busy === "draft"
              ? "Ожидаем черновик. Ваш бриф сохранён в форме."
              : "Ожидаем подтверждение публикации."}
          </p>
        )}
        {error && <Notice kind="error">{error}</Notice>}
        {published && (
          <Notice kind="success">
            <strong>Задание опубликовано</strong>
            <p>
              {published.title} · версия {published.version}
            </p>
            <button className="button secondary" type="button" onClick={newTask}>
              Создать ещё задание
            </button>
          </Notice>
        )}
      </form>
    </section>
  );
}

const featureLabels: Record<PromptFeatureKey, string> = {
  task: "Задача",
  role: "Роль",
  context: "Контекст",
  constraints: "Ограничения",
  format: "Формат",
};
const timingLabels: Record<string, string> = {
  generation_ms: "Генерация ответа",
  prompt_analysis_ms: "Разбор промпта",
  tool_request_ms: "Запрос инструмента",
  grading_ms: "Оценивание ответа",
  judge_ms: "Работа судьи",
  total_ms: "Всего",
};
const roleLabels: Record<string, string> = {
  user: "Промпт кандидата",
  assistant: "Ответ исполнителя",
  tool_call: "Запрос инструмента",
  processing_error: "Ошибка обработки",
};
const numberFormat = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

function ReviewEditor({ auth, report, onSaved }: { auth: string; report: HRReport; onSaved: () => void }) {
  const recommendations = report.evaluation?.recommendations;
  const [text, setText] = useState(() =>
    [
      recommendations?.summary,
      ...(recommendations?.draft || []).map((item) => `${item.criterion}. ${item.suggestion}`),
    ]
      .filter(Boolean)
      .join("\n"),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const lock = useRef(false);
  async function decide(decision: "approved" | "rejected") {
    if (lock.current || (decision === "approved" && !text.trim())) return;
    lock.current = true;
    setBusy(true);
    setError(undefined);
    try {
      await api.review(auth, report.id, decision, decision === "approved" ? text : null);
      onSaved();
    } catch (issue) {
      setError(errorMessage(issue));
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  if (report.review)
    return (
      <div>
        <h4>Решение HR</h4>
        <ProcessingLabel status={report.review.decision} />
        <p className="muted">{new Date(report.review.created_at).toLocaleString("ru-RU")}</p>
        {report.review.approved_text && <TextBlock>{report.review.approved_text}</TextBlock>}
      </div>
    );
  if (!report.evaluation || report.processing_status !== "pending_hr")
    return <p className="muted">Решение доступно после завершения оценки.</p>;
  return (
    <div className="review-editor">
      <h4>Решение HR</h4>
      <div className="field">
        <label htmlFor="review-text">Редактируемая рекомендация для профиля</label>
        <textarea
          id="review-text"
          rows={6}
          value={text}
          onChange={(event) => setText(event.target.value)}
          disabled={busy}
        />
      </div>
      <p className="muted">
        Подтверждение сохраняет рекомендацию в профиль. Уберите эталон и внутренние сведения. Решение о найме
        не принимается.
      </p>
      {error && <Notice kind="error">{error}</Notice>}
      <div className="action-row">
        <button
          className="button primary"
          type="button"
          disabled={busy || !text.trim()}
          onClick={() => decide("approved")}
        >
          Подтвердить
        </button>
        <button className="button remove" type="button" disabled={busy} onClick={() => decide("rejected")}>
          Отклонить
        </button>
      </div>
      {busy && <p role="status">Сохраняем решение…</p>}
    </div>
  );
}

function AgentTrace({ report }: { report: HRReport }) {
  const [selected, choose] = useState(2);
  const tool = report.evaluation?.evidence.tool_result;
  const calls = report.interactions.filter((item) => item.role === "tool_call");
  const stages = [
    [
      "Исполнитель",
      "generation_ms",
      "Получает только исходный запрос кандидата. Сохранённый ответ становится входом для судьи.",
    ],
    [
      "Аналитик",
      "prompt_analysis_ms",
      "Оценивает запрос по брифу до проверки ответа. Выделяет пять признаков с цитатами, отдельно проверяет четыре аспекта качества.",
    ],
    [
      "Инструмент",
      "tool_request_ms",
      "Судья выбирает рубрику, подсчёт слов или проверку таблицы. Сервер сверяет идентификатор и выполняет проверку на сохранённом ответе.",
    ],
    [
      "Судья",
      "grading_ms",
      "Сравнивает зафиксированный ответ с критериями и ориентиром. Сервер проверяет список оценок и рассчитывает итог с учётом весов.",
    ],
  ];
  return (
    <section className="trace">
      <div className="row">
        <h3>Как прошла проверка</h3>
        <span className="tag">
          {report.mode === "mock" ? "Имитация" : report.mode === "live" ? "Live" : "Без режима"}
        </span>
      </div>
      <div className="trace-steps">
        {stages.map(([label, key], i) => (
          <button type="button" aria-pressed={i === selected} key={key} onClick={() => choose(i)}>
            {i + 1}. {label}
            <small>
              {typeof report.timings_ms[key] === "number"
                ? numberFormat.format(report.timings_ms[key]) + " мс"
                : "Нет замера"}
            </small>
          </button>
        ))}
      </div>
      <p>{stages[selected][2]}</p>
      {selected === 2 && (
        <div>
          {calls.length === 0 ? (
            <small>Запросов инструмента в журнале нет.</small>
          ) : (
            calls.map((item) => (
              <div key={item.sequence_number}>
                <small>
                  {item.metadata?.source === "mock"
                    ? "Событие имитатора"
                    : item.metadata?.source === "model"
                      ? "Запрос модели"
                      : "Источник не указан"}{" "}
                  · попытка {String(item.metadata?.attempt ?? "—")}
                </small>
                <code>{item.content}</code>
              </div>
            ))
          )}
          {tool && (
            <p className="measure">
              {tool.name === "count_answer_words"
                ? "Слов в ответе · " + tool.facts.words
                : tool.name === "inspect_answer_table"
                  ? "Строк с разделителем | (включая заголовок) · " +
                    tool.facts.pipe_rows_including_header +
                    " · Пустых ячеек · " +
                    tool.facts.empty_cells
                  : "Получена утверждённая рубрика"}
            </p>
          )}
          {report.rubric && <small>Ожидаемый task_id · {report.rubric.task_id}</small>}
        </div>
      )}
    </section>
  );
}

function ReportDetail({
  report,
  auth,
  onSaved,
  options,
  open,
}: {
  options: HRSubmissionSummary[];
  open: (id: string) => void;
  report: HRReport;
  auth: string;
  onSaved: () => void;
}) {
  const evaluation = report.evaluation;
  const rubric = report.rubric;
  const quality = report.prompt_analysis?.quality;
  const axes: Record<string, string> = {
    goal: "Цель",
    facts: "Исходные данные",
    limits: "Ограничения",
    output: "Формат результата",
  };
  return (
    <article className="report-detail" aria-label="Подробный отчёт">
      <div className="report-heading">
        <div>
          <h3>
            {report.task_title} · Попытка {report.step}
          </h3>
          <p className="muted">{report.candidate_name}</p>
        </div>
        <div className="report-status">
          <ProcessingLabel status={report.processing_status} />
          <ModeBadge mode={report.mode} />
          <ReportExport report={report} />
          {evaluation && <Printable report={report} />}
        </div>
      </div>
      {report.error && <Notice kind="error">{report.error.message}</Notice>}
      {evaluation && (
        <>
          {report.mode === "mock" && (
            <Notice kind="warning">
              Имитация. Нулевые баллы здесь заданы для теста и не характеризуют навыки.
            </Notice>
          )}
          <div className="pair">
            <div>
              <small>Промпт</small>
              <b>{quality ? quality.percent + " / 100" : "Нет замера"}</b>
              <small>{quality ? quality.raw + " из 8 · четыре аспекта" : "Без повторного оценивания"}</small>
            </div>
            <div>
              <small>Ответ модели</small>
              <b>{numberFormat.format(evaluation.total_score)} / 100</b>
              <small>По весам критериев HR</small>
            </div>
          </div>
        </>
      )}
      {evaluation && report.mode && <Skills key={report.id} auth={auth} report={report} open={open} />}
      <Compare key={"compare" + report.id} auth={auth} report={report} options={options} />
      <AgentTrace key={report.id} report={report} />
      <h4>Исходный бриф</h4>
      {rubric ? <TextBlock>{rubric.brief}</TextBlock> : <p className="muted">Бриф не сохранён.</p>}
      <h4>Промпт кандидата</h4>
      {report.prompt !== null ? (
        <TextBlock>{report.prompt}</TextBlock>
      ) : (
        <p className="muted">Промпт не сохранён.</p>
      )}
      <h4>Ответ исполнителя</h4>
      {report.answer !== null ? (
        <TextBlock>{report.answer}</TextBlock>
      ) : (
        <p className="muted">Ответ пока не сохранён.</p>
      )}
      {quality && (
        <>
          <h4>Качество промпта</h4>
          <p className="muted">
            0 — существенный пропуск, 1 — частично, 2 — достаточно для задачи. Каждая оценка даёт до 25
            пунктов. Балл ответа считается отдельно.
          </p>
          {Object.entries(quality.items).map(([key, v]) => (
            <div className="analysis-row" key={key}>
              <strong>
                {axes[key]} · {v.score}/2
              </strong>
              <p>{v.reason}</p>
            </div>
          ))}
        </>
      )}
      <h4>Разбор структуры промпта</h4>
      {report.prompt_analysis ? (
        <div className="analysis-list">
          {(Object.keys(featureLabels) as PromptFeatureKey[]).map((key) => {
            const feature = report.prompt_analysis?.features[key];
            return (
              <div className="analysis-row" key={key}>
                <strong>{featureLabels[key]}</strong>
                <div>
                  <p>{feature?.fragment ? `«${feature.fragment}»` : "Признак не найден"}</p>
                  {feature?.explanation && <p className="muted">{feature.explanation}</p>}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <p className="muted">Разбор пока отсутствует.</p>
      )}
      <h4>Оценка ответа</h4>
      {report.mode === "mock" && (
        <Notice kind="warning">Имитация всегда ставит 0. Этот балл не отражает навыки кандидата.</Notice>
      )}
      {evaluation ? (
        <>
          <div className="score-line">
            <strong className="score-value">{numberFormat.format(evaluation.total_score)} / 100</strong>
            <span>
              {typeof evaluation.scores.raw_score === "number" &&
              typeof evaluation.scores.max_score === "number"
                ? `${numberFormat.format(evaluation.scores.raw_score)} из ${numberFormat.format(evaluation.scores.max_score)} баллов`
                : "Сырые баллы не указаны"}
            </span>
            <span className="muted">
              Рубрика {evaluation.rubric_version}
              {report.mode === "live" && evaluation.model_name ? ` · ${evaluation.model_name}` : ""}
            </span>
          </div>
          {rubric?.criteria.length ? (
            <div className="table-scroll" tabIndex={0} role="region" aria-label="Оценки по критериям">
              <table>
                <thead>
                  <tr>
                    <th>Критерий</th>
                    <th>Вес</th>
                    <th>Балл</th>
                    <th>Обоснование</th>
                  </tr>
                </thead>
                <tbody>
                  {rubric.criteria.map((item) => (
                    <tr key={item.id}>
                      <td>{item.text}</td>
                      <td>{item.weight}</td>
                      <td>{evaluation.scores.items?.[item.id] ?? "—"}</td>
                      <td>{evaluation.evidence.criteria?.[item.id] ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="muted">Карточка рубрики отсутствует.</p>
          )}
          <h4>Сравнение с ориентиром</h4>
          <TextBlock>{evaluation.feedback}</TextBlock>
          <h4>Черновик рекомендаций</h4>
          {evaluation.recommendations.summary && <p>{evaluation.recommendations.summary}</p>}
          {evaluation.recommendations.draft?.length ? (
            <ul className="recommendations">
              {evaluation.recommendations.draft.map((item) => (
                <li key={item.criterion_id}>
                  <strong>{item.criterion}</strong>
                  <p>{item.suggestion}</p>
                  <p className="muted">{item.reason}</p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">Дополнительных пунктов в черновике нет.</p>
          )}
        </>
      ) : (
        <p className="muted">Оценка ещё не сохранена.</p>
      )}
      {rubric && (
        <>
          <h4>Утверждённый ориентир · {rubric.version}</h4>
          <TextBlock>{rubric.reference}</TextBlock>
        </>
      )}
      {options.some(
        (x) =>
          x.assessment_task_id === report.assessment_task_id &&
          x.step > report.step &&
          x.candidate_id === report.candidate_id,
      ) ? (
        <Notice>Для решения HR откройте последнюю попытку.</Notice>
      ) : (
        <ReviewEditor key={report.id} auth={auth} report={report} onSaved={onSaved} />
      )}
      {Object.keys(report.timings_ms).length > 0 && (
        <>
          <h4>Время обработки</h4>
          <dl className="timings">
            {Object.entries(report.timings_ms).map(([key, value]) => (
              <div key={key}>
                <dt>{timingLabels[key] || key}</dt>
                <dd>{numberFormat.format(value)} мс</dd>
              </div>
            ))}
          </dl>
        </>
      )}
      <details className="journal">
        <summary>Журнал взаимодействий ({report.interactions.length})</summary>
        {report.interactions.length ? (
          report.interactions.map((entry) => (
            <div className="journal-entry" key={entry.sequence_number}>
              <strong>
                {entry.sequence_number}. {roleLabels[entry.role] || entry.role}
              </strong>
              {entry.role === "tool_call" && (
                <p className="muted">
                  {entry.metadata?.source === "mock"
                    ? "Имитация"
                    : entry.metadata?.source === "model"
                      ? "Вызов модели"
                      : "Источник не указан"}
                </p>
              )}
              <TextBlock>{entry.content}</TextBlock>
            </div>
          ))
        ) : (
          <p className="muted">Журнал пуст.</p>
        )}
      </details>
    </article>
  );
}

function Reports({ auth }: { auth: string }) {
  const loadReports = useCallback((signal: AbortSignal) => api.reports(auth, signal), [auth]);
  const reports = useResource(loadReports);
  const [chosen, setChosen] = useState("");
  const available = reports.state.status === "ready" ? reports.state.data : [];
  const selected = available.some((item) => item.id === chosen) ? chosen : available[0]?.id || "";
  const loadDetail = useCallback(
    (signal: AbortSignal) => (selected ? api.report(auth, selected, signal) : Promise.resolve(null)),
    [auth, selected],
  );
  const detail = useResource(loadDetail);

  return (
    <section className="work-section" id="reports" aria-labelledby="reports-heading">
      <div className="section-heading">
        <p id="reports-heading" className="muted">
          Выберите сдачу и проверьте решение модели.
        </p>
        <button
          className="button secondary"
          type="button"
          onClick={() => {
            reports.reload();
            detail.reload();
          }}
          disabled={reports.state.status === "loading"}
        >
          <RefreshCw />
          Обновить список
        </button>
      </div>
      <div className="form-panel">
        {reports.state.status === "loading" ? (
          <p role="status">Загрузка сдач…</p>
        ) : reports.state.status === "error" ? (
          <LoadError message={reports.state.message} retry={reports.reload} />
        ) : !available.length ? (
          <p className="muted">Сдач пока нет. Обновите список после отправки задания кандидатом.</p>
        ) : (
          <>
            <div className="field">
              <label htmlFor="report-select">Сдача кандидата</label>
              <select id="report-select" value={selected} onChange={(event) => setChosen(event.target.value)}>
                {available.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.candidate_name} — {item.task_title} · Попытка {item.step} ·{" "}
                    {statusLabels[item.processing_status]}{" "}
                    {item.started_at ? " · " + new Date(item.started_at).toLocaleString("ru-RU") : ""}
                  </option>
                ))}
              </select>
            </div>
            {detail.state.status === "error" ? (
              <LoadError message={detail.state.message} retry={detail.reload} />
            ) : detail.state.status === "ready" && detail.state.data?.id === selected ? (
              <ReportDetail
                options={available}
                report={detail.state.data}
                open={(id) => {
                  setChosen(id);
                  document.getElementById("report-select")?.focus();
                }}
                auth={auth}
                onSaved={() => {
                  reports.reload();
                  detail.reload();
                }}
              />
            ) : (
              <p role="status">Загрузка отчёта…</p>
            )}
          </>
        )}
      </div>
    </section>
  );
}

export default function HRWorkspace(props: Props) {
  return (
    <>
      <div hidden={props.page !== "task"}>
        <TaskEditor {...props} />
      </div>
      {props.page === "reports" && <Reports auth={props.auth} />}
    </>
  );
}
