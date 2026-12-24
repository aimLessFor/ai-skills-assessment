import { createPortal } from "react-dom";
import { Printer } from "lucide-react";
import type { HRReport } from "./api";
import { statusLabels } from "./ui";

export function Printable({ report: r }: { report: HRReport }) {
  const e = r.evaluation;
  if (!e) return null;
  const q = r.prompt_analysis?.quality;
  const labels: Record<string, string> = {
    goal: "Цель",
    facts: "Исходные данные",
    limits: "Ограничения",
    output: "Формат",
  };
  async function print() {
    await document.fonts.ready;
    const old = document.title;
    document.title = "SkillAI-" + r.id.slice(0, 8);
    try {
      window.print();
    } finally {
      document.title = old;
    }
  }
  return (
    <>
      <button className="secondary" onClick={print} title="В окне печати выберите «Сохранить как PDF»">
        <Printer />
        Печать / PDF
      </button>
      {createPortal(
        <article className="printable">
          <header>
            <b>SkillAI</b>
            <span>Оценка навыков работы с ИИ · Для HR</span>
          </header>
          <h1>{r.task_title}</h1>
          <p>
            {r.candidate_name} · Попытка {r.step} ·{" "}
            {r.submitted_at ? new Date(r.submitted_at).toLocaleString("ru-RU") : ""} ·{" "}
            {statusLabels[r.processing_status]}
          </p>
          <p className="stamp">
            {r.mode === "live"
              ? "GigaChat · " + (e.model_name || "Live")
              : r.mode === "mock"
                ? "Имитация ИИ · Учебные баллы не характеризуют навыки"
                : "Режим не установлен"}{" "}
            · Рубрика {e.rubric_version}
          </p>
          <section className="print-scores">
            <div>
              Промпт <b>{q ? q.percent + "%" : "Нет замера"}</b>
              {q && q.raw + " из " + q.maximum}
            </div>
            <div>
              Ответ <b>{e.total_score}%</b>
              {e.scores.raw_score ?? "—"} из {e.scores.max_score ?? "—"}
            </div>
          </section>
          <h2>Задание</h2>
          <p>{r.rubric?.brief}</p>
          <h2>Промпт кандидата</h2>
          <p>{r.prompt}</p>
          <h2>Полученный ответ</h2>
          <p>{r.answer}</p>
          {q && (
            <>
              <h2>Качество запроса</h2>
              {Object.entries(q.items).map(([k, v]) => (
                <div key={k} className="print-line">
                  <b>
                    {labels[k] || k} · {v.score}/2
                  </b>{" "}
                  {v.reason}
                </div>
              ))}
            </>
          )}
          <h2>Оценка результата</h2>
          {r.rubric?.criteria.map((c, i) => (
            <div className="print-line" key={c.id}>
              <b>
                {i + 1}. {c.text}
              </b>
              <p>
                Балл {e.scores.items?.[c.id] ?? "—"}/2 · Вес {c.weight}
              </p>
              <p>{e.evidence.criteria?.[c.id]}</p>
            </div>
          ))}
          <h2>Сравнение с ориентиром</h2>
          <p>{e.feedback}</p>
          {r.review?.decision === "approved" && (
            <>
              <h2>Рекомендация, подтверждённая HR</h2>
              <p>{r.review.approved_text}</p>
            </>
          )}
          <footer>SkillAI · {r.id.slice(0, 8)} · Решение о найме принимает человек.</footer>
        </article>,
        document.body,
      )}
    </>
  );
}
