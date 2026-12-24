import type { Sample } from "./api";
type Pair = { expert: number; model: number; criteria: { expert: number; model: number; weight: number }[] };
function mean(values: number[]) {
  return values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
}
export function agreement(rows: Sample[]) {
  const pairs: Pair[] = [];
  for (const row of rows) {
    if (!row.expert || !row.model || row.model_percent == null || !row.criteria.length) continue;
    const criteria = row.criteria.map((c) => ({
      expert: row.expert!.scores[c.id],
      model: row.model![c.id],
      weight: c.weight,
    }));
    if (criteria.some((c) => ![0, 1, 2].includes(c.expert) || ![0, 1, 2].includes(c.model))) continue;
    pairs.push({ expert: row.expert.percent, model: row.model_percent, criteria });
  }
  const delta = pairs.map((p) => p.model - p.expert);
  const marks = pairs.flatMap((p) => p.criteria);
  const x = mean(pairs.map((p) => p.expert)) ?? 0,
    y = mean(pairs.map((p) => p.model)) ?? 0;
  let xx = 0,
    yy = 0,
    xy = 0;
  for (const p of pairs) {
    xx += (p.expert - x) ** 2;
    yy += (p.model - y) ** 2;
    xy += (p.expert - x) * (p.model - y);
  }
  const varied = (key: "expert" | "model") => pairs.some((p) => p[key] !== pairs[0][key]);
  const pearson =
    pairs.length >= 3 && varied("model") && varied("expert")
      ? Math.min(1, Math.max(-1, xy / Math.sqrt(xx * yy)))
      : null;
  return {
    pairs,
    criteria_count: marks.length,
    exact_percent: mean(marks.map((c) => (c.expert === c.model ? 100 : 0))),
    mae_pp: mean(delta.map(Math.abs)),
    bias_pp: mean(delta),
    pearson,
  };
}
