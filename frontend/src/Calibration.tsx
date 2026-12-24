import { useState, useCallback } from "react";
import { api, errorMessage, type Sample, type Mode } from "./api";
import { TextBlock, Notice, useResource, LoadError } from "./ui";

import { agreement } from "./agreement";
import { downloadJSON } from "./Skills";
import { Download } from "lucide-react";
function Comparison({ rows }: { rows: Sample[] }) {
  const data = agreement(rows);
  const { pairs, mae_pp, exact_percent, bias_pp, pearson } = data;
  const fmt = (n: number | null, suffix = "") =>
    n === null ? "—" : n.toLocaleString("ru-RU", { maximumFractionDigits: 3 }) + suffix;
  return (
    <>
      <div className="kpis">
        {[
          ["Оценено экспертом", pairs.length + " из " + rows.length],
          ["Средняя ошибка", fmt(mae_pp, " п. п.")],
          ["Совпало по критериям", fmt(exact_percent, "%")],
          ["Корреляция Пирсона", fmt(pearson)],
        ].map(([label, value]) => (
          <div key={label} className="panel kpi">
            {label}
            <b>{value}</b>
          </div>
        ))}
      </div>
      {pairs.length > 0 && (
        <section className="panel agreement">
          <svg
            viewBox="0 0 242 208"
            role="img"
            aria-label="Итоговые оценки эксперта по горизонтали и ИИ по вертикали"
          >
            <text x="8" y="12">
              ИИ, %
            </text>
            <text x="200" y="205" textAnchor="end">
              Эксперт, %
            </text>
            {[0, 25, 50, 75, 100].map((n) => (
              <g key={n}>
                <path
                  d={"M40 " + (171 - 1.48 * n) + "h160 M" + (40 + 1.6 * n) + " 23v148"}
                  stroke="var(--border)"
                />
                <text x="31" y={174 - 1.48 * n} textAnchor="end">
                  {n}
                </text>
                <text x={40 + 1.6 * n} y="187" textAnchor="middle">
                  {n}
                </text>
              </g>
            ))}
            <path d="M40 171L200 23" stroke="var(--muted)" strokeDasharray="4 4" />
            {pairs.map((p, i) => (
              <circle
                key={i}
                cx={40 + p.expert * 1.6}
                cy={171 - p.model * 1.48}
                r="5"
                fill="var(--accent)"
                fillOpacity=".75"
              >
                <title>
                  Эксперт {p.expert}% · ИИ {p.model}%
                </title>
              </circle>
            ))}
          </svg>
          <div className="stack">
            <h3>Среднее смещение ИИ · {fmt(bias_pp, " п. п.")}</h3>
            <p>
              Точка выше линии означает, что ИИ дал больше баллов, ниже — меньше. Одинаковые пары
              накладываются друг на друга. В сравнении учтено оценок по критериям · {data.criteria_count}.
            </p>
            <small>
              {pearson === null
                ? "Для корреляции нужно хотя бы три пары с разбросом оценок у обеих сторон."
                : "Корреляция показывает связь между итогами. Даже при сильной связи ИИ может систематически завышать баллы."}
            </small>
            <button
              className="secondary"
              onClick={() =>
                downloadJSON("skillai-agreement-" + rows[0].mode + ".json", { mode: rows[0].mode, ...data })
              }
            >
              <Download />
              Скачать пары JSON
            </button>
          </div>
        </section>
      )}
    </>
  );
}
function Mark({ auth, item, reload }: { auth: string; item: Sample; reload: () => void }) {
  const [marks, setMarks] = useState<Record<string, number>>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  async function save() {
    setSaving(true);
    setError("");
    try {
      await api.compare(auth, item.id, marks);
      reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  }
  return (
    <div className="stack">
      <article className="panel stack">
        <h2>{item.title}</h2>
        <TextBlock>{item.brief}</TextBlock>
        <h3>Сохранённый ответ</h3>
        <TextBlock>{item.answer}</TextBlock>
        <details>
          <summary>Ориентир HR · {item.version}</summary>
          <TextBlock>{item.reference}</TextBlock>
        </details>
      </article>
      <section className="panel stack">
        <h2>{item.expert ? "Сопоставление оценок" : "Ваша оценка ответа"}</h2>
        {!item.expert && (
          <p className="muted">
            0 — не выполнено, 1 — частично, 2 — полностью. Сначала выставьте баллы самостоятельно, до
            просмотра отчёта. После сохранения менять их нельзя.
          </p>
        )}
        {item.criteria.map((c, i) => (
          <div className="mark" key={c.id}>
            <div>
              <small>
                Критерий {i + 1} · Вес {c.weight}
              </small>
              {c.text}
            </div>
            {item.expert ? (
              <strong>
                Вы · {item.expert.scores[c.id]} &nbsp; ИИ · {item.model?.[c.id]}
              </strong>
            ) : (
              <div className="choice" role="group" aria-label={"Критерий " + (i + 1)}>
                {[0, 1, 2].map((n) => (
                  <button
                    key={n}
                    disabled={saving}
                    aria-pressed={marks[c.id] === n}
                    onClick={() => setMarks({ ...marks, [c.id]: n })}
                  >
                    {n}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
        {item.expert ? (
          <div className="score-line">
            <b>Эксперт · {item.expert.percent}%</b>
            <b>ИИ · {item.model_percent}%</b>
            <span>ИИ − эксперт · {Number((item.model_percent! - item.expert.percent).toFixed(2))} п. п.</span>
          </div>
        ) : (
          <button
            className="primary"
            disabled={saving || item.criteria.some((c) => marks[c.id] === undefined)}
            onClick={save}
          >
            Сохранить и сравнить
          </button>
        )}
        {error && <Notice kind="error">{error}</Notice>}
      </section>
    </div>
  );
}
export function Calibration({ auth }: { auth: string }) {
  const samples = useResource(useCallback((s: AbortSignal) => api.samples(auth, s), [auth]));
  const [mode, setMode] = useState<Mode>("live");
  const [selected, select] = useState("");
  const rows = samples.state.status === "ready" ? samples.state.data.filter((s) => s.mode === mode) : [];
  const current = rows.find((x) => x.id === selected) || rows[0];
  return (
    <div className="stack">
      <div className="row">
        <div className="choice">
          {(["live", "mock"] as const).map((m) => (
            <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}>
              {m === "live" ? "GigaChat" : "Имитация"}
            </button>
          ))}
        </div>
        <button className="secondary" onClick={samples.reload}>
          Обновить
        </button>
      </div>
      {mode === "mock" && (
        <Notice kind="warning">
          Учебные нули имитатора не отражают точность GigaChat. Эти пары не входят в Live.
        </Notice>
      )}
      {samples.state.status === "loading" ? (
        <p>Загрузка…</p>
      ) : samples.state.status === "error" ? (
        <LoadError message={samples.state.message} retry={samples.reload} />
      ) : (
        <>
          <Comparison rows={rows} />
          <small>
            Среднее абсолютное расхождение итогов в процентных пунктах. Совпадение — доля одинаковых баллов по
            всем размеченным критериям. Эти показатели сами по себе не доказывают объективность.
          </small>
          {current ? (
            <>
              <label className="field">
                Ответ для сверки
                <select value={current.id} onChange={(e) => select(e.target.value)}>
                  {rows.map((r, i) => (
                    <option key={r.id} value={r.id}>
                      {i + 1}. {r.title} · {r.expert ? "Сверено" : "Ждёт оценки"}
                    </option>
                  ))}
                </select>
              </label>
              <Mark key={current.id} auth={auth} item={current} reload={samples.reload} />
            </>
          ) : (
            <Notice>
              В этом режиме ещё нет проверенных ответов из ваших сессий. Отправьте задание из кабинета
              кандидата.
            </Notice>
          )}
        </>
      )}
    </div>
  );
}
