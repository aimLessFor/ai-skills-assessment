import { useCallback } from "react";
import { Download, ChartNoAxesColumn } from "lucide-react";
import { api, type HRReport } from "./api";
import { LoadError, useResource, statusLabels } from "./ui";

export function downloadJSON(name: string, data: unknown) {
  const link = document.createElement("a");
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  link.href = url;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function ReportExport({ report: r }: { report: HRReport }) {
  const e = r.evaluation;
  if (!e) return null;
  return (
    <button
      className="secondary"
      title="Содержит текст промпта, ответа и комментарии. Только для HR."
      onClick={() =>
        downloadJSON("skillai-report-" + r.id.slice(0, 8) + ".json", {
          schema: "skillai-report-v1",
          mode: r.mode,
          submitted_at: r.submitted_at,
          task: r.task_title,
          step: r.step,
          brief: r.rubric?.brief,
          prompt: r.prompt,
          answer: r.answer,
          prompt_analysis: r.prompt_analysis,
          evaluation: {
            model: e.model_name,
            version: e.rubric_version,
            criteria: r.rubric?.criteria,
            scores: e.scores,
            total_score: e.total_score,
            reasons: e.evidence.criteria,
            comparison: e.feedback,
            tool: e.evidence.tool_result,
          },
          timings_ms: r.timings_ms,
          status: r.processing_status,
          recommendation: r.review?.decision === "approved" ? r.review.approved_text : null,
        })
      }
    >
      <Download />
      Отчёт JSON
    </button>
  );
}

const labels: Record<string, string> = {
  goal: "Цель",
  facts: "Исходные данные",
  limits: "Ограничения",
  output: "Формат результата",
};
function average(values: number[]) {
  return values.length ? Number((values.reduce((a, b) => a + b, 0) / values.length).toFixed(2)) : null;
}
function percent(values: number[]) {
  return average(values)?.toLocaleString("ru-RU") + "%";
}
export function Skills({
  auth,
  report,
  open,
}: {
  auth: string;
  report: HRReport;
  open: (id: string) => void;
}) {
  const { state, reload } = useResource(
    useCallback((s: AbortSignal) => api.skills(auth, report.id, s), [auth, report.id]),
  );
  if (state.status === "error") return <LoadError message={state.message} retry={reload} />;
  if (state.status === "loading") return <small role="status">Загружаем профиль…</small>;
  const history = state.data.filter((x) => x.mode === report.mode);
  const rows = history.filter((x) => !history.some((y) => y.assignment === x.assignment && y.step > x.step));
  const revisions = history
    .filter((x) => x.assignment === report.assessment_task_id)
    .sort((a, b) => a.step - b.step);
  const growth =
    revisions.length > 1
      ? Number((revisions[revisions.length - 1].answer - revisions[0].answer).toFixed(2))
      : null;
  if (!rows.length) return null;
  const prompts = rows.filter((x) => x.prompt != null && x.axes);
  return (
    <>
      {growth != null && (
        <div className="session-time">
          Ответ · от первой до последней оценённой попытки{" "}
          <b>
            {growth > 0 ? "+" : ""}
            {growth} п. п.
          </b>
        </div>
      )}
      <details className="skills">
        <summary>
          <ChartNoAxesColumn size={18} />
          Использование ИИ · Профиль компетенций <small>Работ · {rows.length}</small>
        </summary>
        <div className="stack">
          <small>
            {report.mode === "mock"
              ? "Только учебные данные. Нули имитатора не отражают навыки."
              : "Только GigaChat."}{" "}
            Включены последние оценённые попытки этого кандидата из ваших сессий, в том числе до решения HR. У
            каждой работы одинаковый вес.
          </small>
          <div className="skill-summary">
            <span>
              Средний балл за ответ <b>{percent(rows.map((x) => x.answer))}</b>
            </span>
            <span>
              За промпт ({prompts.length} из {rows.length}){" "}
              <b>{prompts.length ? percent(prompts.map((x) => x.prompt!)) : "—"}</b>
            </span>
          </div>
          {prompts.length > 0 && (
            <div>
              {Object.entries(labels).map(([key, title]) => {
                const values = prompts.map((x) => 50 * x.axes![key]);
                return (
                  <div key={key} className="competency">
                    <span>{title}</span>
                    <progress max="100" aria-label={title} value={average(values) ?? 0} />
                    <b>{percent(values)}</b>
                  </div>
                );
              })}
            </div>
          )}
          <div className="catalog">
            {history.map((x) => (
              <button key={x.id} disabled={x.id === report.id} onClick={() => open(x.id)}>
                <span>
                  {x.title} · Попытка {x.step}
                  <small>
                    {x.date ? new Date(x.date).toLocaleDateString("ru-RU") + " · " : ""}
                    {statusLabels[x.status]}
                  </small>
                </span>
                <small>
                  Промпт {x.prompt == null ? "—" : x.prompt + "%"} · Ответ {x.answer}%
                </small>
              </button>
            ))}
          </div>
        </div>
      </details>
    </>
  );
}
