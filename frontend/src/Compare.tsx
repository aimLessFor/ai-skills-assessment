import { useCallback, useState } from "react";
import { Columns2 } from "lucide-react";
import { totalWeight, weightedPoints } from "./ReportScore";
import { api, type HRReport, type HRSubmissionSummary } from "./api";
import { LoadError, Notice, TextBlock, useResource } from "./ui";

function signature(r: HRReport) {
  const pack = r.rubric;
  if (!pack || !r.evaluation || r.answer == null || r.prompt == null) return null;
  return JSON.stringify([
    r.mode,
    pack.brief,
    pack.reference,
    pack.criteria.map((c) => [c.text, c.weight]),
    r.evaluation.model_name,
  ]);
}
function diff(left: number, right: number) {
  const n = Number((right - left).toFixed(2));
  return (n > 0 ? "+" : "") + n.toLocaleString("ru-RU") + " п. п.";
}
function Pair({ a, b }: { a: HRReport; b: HRReport }) {
  if (!signature(a) || signature(a) !== signature(b)) {
    return (
      <Notice kind="warning">
        Для сравнения нужны два полных отчёта одного режима с одинаковым брифом, эталоном, критериями, весами
        и моделью судьи.
      </Notice>
    );
  }
  const qa = a.prompt_analysis?.quality,
    qb = b.prompt_analysis?.quality;
  const sameRequest = a.prompt === b.prompt,
    sameAnswer = a.answer === b.answer;
  const sum = totalWeight(a.rubric!.criteria);
  const comparison = a.rubric!.criteria.map((criterion, i) => ({
    label: criterion.text,
    weight: criterion.weight,
    left: a.evaluation!.scores.items?.[criterion.id],
    right: b.evaluation!.scores.items?.[b.rubric!.criteria[i].id],
  }));
  return (
    <div className="stack comparison-result">
      <Notice kind={a.mode === "mock" ? "warning" : "info"}>
        {a.mode === "mock" ? "Имитация. Сравнение демонстрирует интерфейс. " : ""}
        {sameRequest ? "Промпты совпадают. " : "Промпты различаются. "}
        {sameAnswer
          ? "Тексты ответов совпадают."
          : "Ответы различаются. Разница баллов может зависеть от генерации."}
      </Notice>
      <div className="skill-summary">
        <span>
          Изменение балла за ответ <b>{diff(a.evaluation!.total_score, b.evaluation!.total_score)}</b>
        </span>
        <span>
          За промпт <b>{qa && qb ? diff(qa.percent, qb.percent) : "—"}</b>
        </span>
      </div>
      <div className="split">
        {[a, b].map((r, i) => (
          <section className="compare-card stack" key={r.id}>
            <div>
              <small>{i ? "Вторая работа" : "Исходная работа"}</small>
              <h3>{r.task_title}</h3>
              <small>{r.candidate_name}</small>
            </div>
            <div>
              <strong>
                Промпт · {r.prompt_analysis?.quality ? r.prompt_analysis.quality.percent + "%" : "—"}
              </strong>
              <TextBlock>{r.prompt!}</TextBlock>
            </div>
            <div>
              <strong>Итог за задание · {r.evaluation!.total_score.toLocaleString("ru-RU")} из 100</strong>
              <TextBlock>{r.answer!}</TextBlock>
            </div>
          </section>
        ))}
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Критерий</th>
              <th>Исходная</th>
              <th>Вторая</th>
            </tr>
          </thead>
          <tbody>
            {comparison.map((c, i) => (
              <tr key={i}>
                <td>{c.label}</td>
                <td>{weightedPoints(c.left, c.weight, sum)}</td>
                <td>{weightedPoints(c.right, c.weight, sum)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
export function Compare({
  auth,
  report,
  options,
}: {
  auth: string;
  report: HRReport;
  options: HRSubmissionSummary[];
}) {
  const [chosen, setChosen] = useState("");
  const others = options.filter(
    (x) =>
      x.id !== report.id &&
      x.mode === report.mode &&
      ["pending_hr", "approved", "rejected"].includes(x.processing_status),
  );
  const { state, reload } = useResource(
    useCallback(
      (s: AbortSignal) => (chosen ? api.report(auth, chosen, s) : Promise.resolve(null)),
      [auth, chosen],
    ),
  );
  if (!signature(report) || !report.mode) return null;
  return (
    <details className="skills">
      <summary>
        <Columns2 size={18} />
        Сравнить две работы
      </summary>
      <div className="stack">
        <small>
          Выберите вторую сдачу из того же режима. Для повторного прогона опубликуйте копию из банка заданий
          без изменения условий. Указана разница второй и исходной работы.
        </small>
        {others.length ? (
          <label className="field">
            Вторая работа
            <select value={chosen} onChange={(e) => setChosen(e.target.value)}>
              <option value="">Выберите сдачу</option>
              {others.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.task_title} · {x.candidate_name} ·{" "}
                  {x.started_at ? new Date(x.started_at).toLocaleString("ru-RU") : x.id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <Notice>Пока нет второй оценённой работы в этом режиме.</Notice>
        )}
        {chosen &&
          (state.status === "error" ? (
            <LoadError message={state.message} retry={reload} />
          ) : state.status === "ready" && state.data?.id === chosen ? (
            <Pair a={report} b={state.data} />
          ) : (
            <p role="status">Загружаем вторую работу…</p>
          ))}
      </div>
    </details>
  );
}
