import type { HRReport } from "./api";

const format = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

export function totalWeight(criteria: { weight: number }[]) {
  return criteria.reduce((sum, item) => sum + item.weight, 0);
}

export function weightPercent(weight: number, sum: number) {
  return sum > 0 ? format.format((100 * weight) / sum) + "%" : "—";
}

export function weightedPoints(score: number | undefined, weight: number, sum: number) {
  if (score == null || !sum) return "—";
  const maximum = (100 * weight) / sum;
  return `${format.format((maximum * score) / 2)} из ${format.format(maximum)}`;
}

export function Completion({ score }: { score?: number }) {
  const labels = ["Не выполнено", "Частично", "Полностью"];
  return score == null ? <>Нет оценки</> : (
    <span className={`completion completion-${score}`}>{labels[score]}</span>
  );
}

export function ReportScore({ report }: { report: HRReport }) {
  const evaluation = report.evaluation;
  if (!evaluation) return null;
  const quality = report.prompt_analysis?.quality;
  return (
    <>
      <div>
        <strong>Итог за задание</strong>
        <b>{format.format(evaluation.total_score)} из 100</b>
        <span className="score-track" aria-hidden="true">
          <span style={{ width: evaluation.total_score + "%" }} />
        </span>
        <small>Баллы за ответ по критериям HR</small>
      </div>
      <div>
        <strong>Качество промпта</strong>
        <b>{quality ? format.format(quality.percent) + "%" : "Нет замера"}</b>
        <small>Оценивается отдельно и не влияет на итог за задание</small>
      </div>
    </>
  );
}
