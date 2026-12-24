import { useCallback, useState } from "react";
import { api, errorMessage, type Group, type Participant, type Work } from "./api";
import { LoadError, Notice, useResource } from "./ui";

const date = (v: string | null) => (v ? new Date(v).toLocaleString("ru-RU") : "Без дедлайна");
function rules(g: Group) {
  return (
    <small>
      {g.vacancy || "Вакансия не указана"} · {date(g.deadline)} ·{" "}
      {g.minutes ? g.minutes + " мин" : "Без таймера"} · Попыток на задание {g.max_steps}
    </small>
  );
}
export function Lifecycle({
  auth,
  selected,
  reload,
}: {
  auth: string;
  selected: string;
  reload: () => void;
}) {
  const { state, reload: refresh } = useResource(
    useCallback((s: AbortSignal) => api.analytics(auth, s), [auth]),
  );
  const [confirm, ask] = useState<{ id: string; action: "close" | "remove" } | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function apply() {
    if (!confirm || busy) return;
    setBusy(true);
    setError("");
    try {
      if (confirm.action === "remove") await api.removeSession(auth, confirm.id);
      else await api.close(auth, confirm.id);
      ask(null);
      if (confirm.id === selected) reload();
      else refresh();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  if (state.status === "error") return <LoadError message={state.message} retry={refresh} />;
  if (state.status === "loading") return <small>Загрузка архива…</small>;
  const current = state.data.find((g) => g.id === selected && !g.archived);
  const archive = state.data.filter((g) => g.archived);
  function actions(group: Group) {
    if (confirm?.id !== group.id) {
      return (
        <div className="row">
          {!group.archived && (
            <button className="secondary" disabled={busy} onClick={() => {
              setError("");
              ask({ id: group.id, action: "close" });
            }}>
              Закрыть сессию
            </button>
          )}
          <button className="remove" disabled={busy} onClick={() => {
            setError("");
            ask({ id: group.id, action: "remove" });
          }}>
            Удалить сессию
          </button>
        </div>
      );
    }
    const removing = confirm.action === "remove";
    return (
      <div className="stack">
        <Notice kind="warning">
          {removing
            ? `Удалить сессию «${group.title}»? Она исчезнет из списка, архива и аналитики. Приглашения и приём работ прекратятся. Сданные работы, отчёты и задания в банке сохранятся. Отменить удаление нельзя.`
            : "Приём работ и приглашений завершится для всей сессии. Отчёты сохранятся. Возобновить сессию нельзя."}
        </Notice>
        {error && <Notice kind="error">{error}</Notice>}
        <div className="row">
          <button className="secondary" disabled={busy} onClick={() => ask(null)}>
            Отмена
          </button>
          <button className="remove" disabled={busy} onClick={apply}>
            {busy ? "Подождите…" : removing ? "Подтвердить удаление" : "Закрыть и архивировать"}
          </button>
        </div>
      </div>
    );
  }
  return (
    <>
      {current && (
        <div className="stack">
          {rules(current)}
          {actions(current)}
        </div>
      )}
      <details className="journal">
        <summary>Архив · {archive.length}</summary>
        {!archive.length && <small>Здесь появятся закрытые сессии и сессии с истёкшим дедлайном.</small>}
        {archive.map((g) => (
          <div key={g.id} className="journal-entry">
            <strong>{g.title}</strong>
            {rules(g)}
            <small>
              Участников {g.participants.length} · Заданий {g.assignments.length}
            </small>
            {actions(g)}
          </div>
        ))}
      </details>
    </>
  );
}

function stats(p: Participant, g: Group, mode: string) {
  const latest = new Map<string, Work>();
  for (const w of p.works) if ((latest.get(w.assignment)?.step ?? 0) < w.step) latest.set(w.assignment, w);
  const works = [...latest.values()];
  const ready = works.filter((w) => w.answer != null);
  const complete = g.assignments.length > 0 && ready.length === g.assignments.length;
  const reviewed = complete && ready.every((w) => ["approved", "rejected"].includes(w.status));
  const started = p.started || works.length > 0;
  const measured = ready.filter((w) => w.mode === mode);
  const mean = (key: "prompt" | "answer") => {
    const nums = measured.flatMap((w) => (w[key] == null ? [] : [w[key]!]));
    return nums.length ? Number((nums.reduce((a, b) => a + b, 0) / nums.length).toFixed(2)) : null;
  };
  return {
    id: p.id,
    name: p.name,
    started,
    complete,
    reviewed,
    done: ready.length,
    n: measured.length,
    answer: mean("answer"),
    prompt: mean("prompt"),
    stage: reviewed ? "Проверено" : complete ? "Сдано" : started ? "В работе" : "Не начато",
  };
}
export function Analytics({ auth }: { auth: string }) {
  const { state, reload } = useResource(useCallback((s: AbortSignal) => api.analytics(auth, s), [auth]));
  const [vacancy, setVacancy] = useState(""),
    [session, setSession] = useState(""),
    [mode, setMode] = useState("live");
  const [query, search] = useState(""),
    [stage, filter] = useState(""),
    [picked, pick] = useState<string[]>([]);
  if (state.status === "error") return <LoadError message={state.message} retry={reload} />;
  if (state.status === "loading") return <Notice>Загружаем статистику…</Notice>;
  const groups = state.data.filter((g) => !vacancy || g.vacancy === vacancy);
  const group = groups.find((g) => g.id === session) ?? groups[0];
  if (!group) return <Notice>Создайте сессию в разделе «Сессии».</Notice>;
  const rows = group.participants.map((p) => stats(p, group, mode));
  const funnel: [string, number][] = [
    ["Приглашены", group.invited],
    ["Присоединились", rows.length],
    ["Начали", rows.filter((x) => x.started).length],
    ["Сдали все задания", rows.filter((x) => x.complete).length],
    ["Проверены HR", rows.filter((x) => x.reviewed).length],
  ];
  const shown = rows.filter(
    (p) => p.name.toLowerCase().includes(query.trim().toLowerCase()) && (!stage || p.stage === stage),
  );
  const pair = picked.map((id) => shown.find((r) => r.id === id)).filter((r) => !!r);
  const fmt = (n: number | null) => (n == null ? "—" : n.toLocaleString("ru-RU") + "%");
  function reset() {
    pick([]);
    filter("");
    search("");
  }
  return (
    <div className="stack">
      <div className="panel stack">
        <div className="filters">
          <label className="field">
            Вакансия
            <select
              value={vacancy}
              onChange={(e) => {
                setVacancy(e.target.value);
                setSession("");
                reset();
              }}
            >
              <option value="">Все вакансии</option>
              {[...new Set(state.data.map((g) => g.vacancy))].map((v) => v && <option key={v}>{v}</option>)}
            </select>
          </label>
          <label className="field">
            Сессия
            <select
              value={group.id}
              onChange={(e) => {
                setSession(e.target.value);
                reset();
              }}
            >
              {groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.title}
                  {g.archived ? " · Архив" : ""}
                </option>
              ))}
            </select>
          </label>
          <button className="secondary" onClick={reload}>
            Обновить
          </button>
        </div>
        {rules(group)}
        <details>
          <summary>Статистика по вакансиям</summary>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Вакансия</th>
                  <th>Сессий</th>
                  <th>Приглашены</th>
                  <th>Участвуют</th>
                  <th>Сдали всё</th>
                </tr>
              </thead>
              <tbody>
                {[...new Set(groups.map((g) => g.vacancy))].map((v) => {
                  const list = groups.filter((g) => g.vacancy === v),
                    people = list.flatMap((g) => g.participants.map((p) => stats(p, g, mode)));
                  return (
                    <tr key={v ?? ""}>
                      <td>{v || "Без вакансии"}</td>
                      <td>{list.length}</td>
                      <td>{list.reduce((n, g) => n + g.invited, 0)}</td>
                      <td>{people.length}</td>
                      <td>{people.filter((x) => x.complete).length}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <small>Один кандидат в двух сессиях учитывается дважды.</small>
        </details>
      </div>
      <div className="panel stack">
        <h2>Воронка сессии</h2>
        {funnel.map(([label, count]) => (
          <div className="funnel" key={label}>
            <span>{label}</span>
            <progress aria-label={label} value={count} max={group.invited || 1} />
            <b>{count}</b>
            <small>{group.invited ? Math.round((count * 100) / group.invited) + "%" : "—"}</small>
          </div>
        ))}
        <small>
          Доля от числа неотозванных приглашений, включая просроченные. Учитывается последняя попытка по
          каждому актуальному заданию. Воронка охватывает оба режима.
        </small>
      </div>
      <div className="panel stack">
        <div className="row">
          <h2>Сравнение кандидатов</h2>
          <div className="choice">
            {["live", "mock"].map((m) => (
              <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}>
                {m === "live" ? "GigaChat" : "Имитация"}
              </button>
            ))}
          </div>
        </div>
        <small>
          Выберите две строки. Средние баллы считаются только по оценённым работам выбранного режима. Если
          состав заданий разный, сопоставляйте результаты отдельных работ.
        </small>
        {mode === "mock" && <Notice kind="warning">Нули имитации не характеризуют навыки.</Notice>}
        <div className="split">
          <input
            type="search"
            aria-label="Поиск кандидата"
            placeholder="Поиск по имени"
            value={query}
            onChange={(e) => {
              search(e.target.value);
              pick([]);
            }}
          />
          <select
            aria-label="Этап"
            value={stage}
            onChange={(e) => {
              filter(e.target.value);
              pick([]);
            }}
          >
            <option value="">Все этапы</option>
            {["Не начато", "В работе", "Сдано", "Проверено"].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </div>
        {pair.length === 2 && (
          <div className="split">
            {pair.map((p) => (
              <div className="compare-card stack" key={p.id}>
                <h3>{p.name}</h3>
                <span>
                  Промпт {fmt(p.prompt)} · Ответ {fmt(p.answer)}
                </span>
                {group.participants
                  .find((x) => x.id === p.id)
                  ?.works.filter((w) => w.mode === mode)
                  .map((w) => (
                    <div className="weight-line" key={w.id}>
                      <span>
                        {w.title} · {w.step}
                      </span>
                      <b>
                        {fmt(w.prompt)} / {fmt(w.answer)}
                      </b>
                    </div>
                  ))}
              </div>
            ))}
          </div>
        )}
        {shown.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Кандидат</th>
                  <th>Этап</th>
                  <th>Сдано</th>
                  <th>В расчёте</th>
                  <th>Промпт</th>
                  <th>Ответ</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <label className="pick">
                        <input
                          type="checkbox"
                          checked={picked.includes(p.id)}
                          disabled={picked.length >= 2 && !picked.includes(p.id)}
                          onChange={(e) =>
                            pick(e.target.checked ? [...picked, p.id] : picked.filter((id) => id !== p.id))
                          }
                        />
                        {p.name}
                      </label>
                    </td>
                    <td>{p.stage}</td>
                    <td>
                      {p.done} / {group.assignments.length}
                    </td>
                    <td>{p.n}</td>
                    <td>{fmt(p.prompt)}</td>
                    <td>{fmt(p.answer)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Notice>Нет участников по выбранным условиям.</Notice>
        )}
      </div>
    </div>
  );
}
