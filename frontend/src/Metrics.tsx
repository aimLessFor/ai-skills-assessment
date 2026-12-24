import { useCallback, useState } from "react";
import { Activity, CircleCheck, Download, RefreshCw, Wrench, Timer } from "lucide-react";
import { api, type Benchmark, type Mode, type Rate, type Role } from "./api";
import { LoadError, Notice, useResource } from "./ui";
import { statusLabels } from "./ui";
import { toolName } from "./toolName";

const tokenNames: Record<string, string> = { input: "Входные", output: "Выходные", cached: "Из кэша" };
const categoryNames: Record<string, string> = {
  Simple: "Простые", Boundary: "Пограничные", Adversarial: "Провокационные",
};
const statuses: Record<string, string> = {
  ...statusLabels,
  invalid_input: "Некорректный ввод",
  unknown_task: "Задание не найдено",
  timeout: "Время ожидания истекло",
  invalid_response: "Некорректный ответ",
  preparation_error: "Ошибка подготовки",
  runner_error: "Ошибка запуска",
  storage_error: "Ошибка сохранения",
  unexpected_submission: "Сдача создана по ошибке",
};

function statusName(status: string) {
  return /^http_\d{3}$/.test(status) ? `Ошибка сервера (${status.slice(5)})` : statuses[status] ?? "Неизвестный статус";
}

function caseName(id: string) {
  if (id === "blank") return "Пустой запрос";
  if (id === "unknown") return "Нет задания";
  const names: Record<string, string> = {
    simple: "Простой", boundary: "Граничный", adversarial: "Провокация",
    speech: "Речь", visit: "Визит", panel: "Панель",
  };
  const match = /^(\w+)-(\d+)$/.exec(id);
  return match && names[match[1]] ? `${names[match[1]]} ${Number(match[2])}` : id;
}

const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const pct = (r: Rate) => (r.pct === null ? "—" : number.format(r.pct) + "%");
const fraction = (r: Rate) => r.ok + " из " + r.n;
const ms = (n: number | null) => (n === null ? "—" : number.format(n) + " мс");

function Report({ report: r }: { report: Benchmark }) {
  const [cost, setCost] = useState("");
  const latency = r.latency_all_valid_inputs;
  const peak = Math.max(1, ...r.cases.map((item) => item.ms || 0));
  const live = r.mode === "live";
  const kpis = [
    {
      label: "Успешность заданий",
      value: pct(r.task_success),
      note: fraction(r.task_success) + " задач",
      Icon: CircleCheck,
    },
    {
      label: "Точность вызовов",
      value: pct(r.tool_calling),
      note: fraction(r.tool_calling) + (live ? " вызовов" : " имитаций"),
      Icon: Wrench,
    },
    { label: "Время обработки · p50", value: ms(latency.p50_ms), note: "Медиана", Icon: Timer },
    { label: "Время обработки · p95", value: ms(latency.p95_ms), note: "95-й перцентиль", Icon: Activity },
  ];
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "skillai-" + r.mode + "-" + r.run_id + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <>
      <div className="row">
        <div>
          <b>{live ? "GigaChat · Реальные запросы" : "Демонстрационные данные"}</b> ·{" "}
          {new Date(r.created_at).toLocaleString("ru-RU")}
        </div>
        <button className="secondary" onClick={download}>
          <Download />
          Скачать JSON
        </button>
      </div>
      {r.suite && <p className="muted">{r.suite === "defense" ? "Расширенный набор заданий" : "Базовый набор заданий"}</p>}
      {!live && (
        <Notice kind="warning">
          Ответы модели и вызовы инструментов имитируются. Время измерено на локальном приложении.
        </Notice>
      )}
      <div className="kpis">
        {kpis.map(({ label, value, note, Icon }) => (
          <div className="panel kpi" key={label}>
            <div className="row">
              {label}
              <Icon size={18} />
            </div>
            <b>{value}</b>
            <small>{note}</small>
          </div>
        ))}
      </div>
      <div className="metric-grid">
        <section className="panel stack">
          <h2>Время по сценариям</h2>
          <p className="muted">
            От отправки промпта до результата или ошибки. В p50 и p95 вошли {latency.n} измерений по
            допустимым запросам.
          </p>
          <div className="plot">
            {r.cases.map((c) => (
              <div key={c.id} className={"bar " + (c.negative ? "negative" : "")} title={statusName(c.status)}>
                <span>{caseName(c.id)}</span>
                <div>
                  <i style={{ width: ((c.ms ?? 0) / peak) * 100 + "%" }} />
                </div>
                <span>{ms(c.ms)}</span>
              </div>
            ))}
          </div>
          <small>Цветные полосы — обычные задания. Серый — проверка ошибочного ввода.</small>
        </section>
        <section className="panel stack">
          <h2>Проверка вызовов</h2>
          {(
            [
              ["Точность аргументов", r.argument_accuracy_given_correct_name],
              ["Полнота вызовов", r.tool_recall],
              ["Точный набор вызовов", r.exact_calls_per_valid_task],
              ["Негативные сценарии", r.negative_cases_passed],
            ] as [string, Rate][]
          ).map(([label, rate]) => (
            <div className="measure" key={label}>
              <div className="row">
                <strong>{label}</strong>
                <b>{pct(rate)}</b>
              </div>
              <small>{fraction(rate)}</small>
            </div>
          ))}
          <h3>Токены</h3>
          <div className="tokens">
            {Object.entries(r.tokens).map(([key, v]) => (
              <div key={key}>
                <small>{tokenNames[key] ?? key}</small>
                <b>{v === null ? "—" : number.format(v)}</b>
              </div>
            ))}
          </div>
          <small>
            Прочерк означает, что полных данных от модели нет. Кэш учитывается во входных токенах.
          </small>
          {live && (
            <>
              <label className="field">
                Расход за прогон по данным провайдера, ₽
                <input
                  type="number"
                  step="any"
                  min="0"
                  placeholder="Укажите сумму"
                  value={cost}
                  onChange={(e) => setCost(e.target.value)}
                />
              </label>
              <p>
                За успешную задачу ·{" "}
                {cost && Number(cost) >= 0 && r.task_success.ok
                  ? number.format(Number(cost) / r.task_success.ok) + " ₽"
                  : "—"}
              </p>
            </>
          )}
        </section>
      </div>
      {r.task_success_by_category && (
        <section className="panel stack">
          <h2>Успешность по сложности</h2>
          <div className="metric-grid">
            {Object.entries(r.task_success_by_category).map(([category, rate]) => (
              <div className="measure" key={category}>
                <div className="row">
                  <strong>{categoryNames[category] ?? category}</strong>
                  <b>{pct(rate)}</b>
                </div>
                <small>{fraction(rate)}</small>
              </div>
            ))}
          </div>
        </section>
      )}
      <details className="panel">
        <summary>Результаты всех сценариев · {r.cases.length}</summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Кейс</th>
                <th>Статус</th>
                <th>Инструмент / план</th>
                <th>Проверка</th>
              </tr>
            </thead>
            <tbody>
              {r.cases.map((c) => (
                <tr key={c.id}>
                  <td>{caseName(c.id)}</td>
                  <td>{statusName(c.status)}</td>
                  <td>
                    {c.tools ? (
                      <>
                        {c.tools.map(toolName).join(", ") || "—"}
                        <small>{c.planned_tools?.map(toolName).join(", ") || "Без вызова"}</small>
                      </>
                    ) : (
                      c.calls + " / " + c.expected
                    )}
                  </td>
                  <td>{c.passed ? "Пройдено" : "Ошибка"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}

export function Metrics({ auth }: { auth: string }) {
  const reports = useResource(useCallback((s: AbortSignal) => api.benchmarks(auth, s), [auth]));
  const [selected, setSelected] = useState<Mode>();
  const list = reports.state.status === "ready" ? reports.state.data : [];
  const current = list.find((r) => r.mode === selected) || list[0];
  return (
    <div className="stack">
      <div className="row">
        <p className="muted">Последний тестовый прогон для каждого режима</p>
        <div className="actions">
          {list.length > 1 && (
            <select
              aria-label="Режим отчёта"
              value={current.mode}
              onChange={(e) => setSelected(e.target.value as Mode)}
            >
              {list.map((r) => (
                <option key={r.mode} value={r.mode}>{r.mode === "live" ? "GigaChat" : "Имитация"}</option>
              ))}
            </select>
          )}
          <button className="secondary" onClick={reports.reload}>
            <RefreshCw />
            Обновить
          </button>
        </div>
      </div>
      {reports.state.status === "loading" ? (
        <p>Загрузка…</p>
      ) : reports.state.status === "error" ? (
        <LoadError message={reports.state.message} retry={reports.reload} />
      ) : current ? (
        <Report key={current.run_id} report={current} />
      ) : (
        <Notice>Результатов пока нет. После завершения проверки нажмите «Обновить».</Notice>
      )}
      <details className="panel guide" open={!current}>
        <summary>Как читать показатели</summary>
        <p>
          <b>Успешность заданий.</b> Доля обычных заданий, для которых ответ, анализ, оценки и вызовы прошли
          проверки и отчёт сохранён до решения HR. Это техническая проверка. Даже ответ с нулём баллов может
          пройти её.
        </p>
        <p>
          <b>Точность вызовов.</b> Правильные вызовы с точным именем и аргументами делятся на все попытки вызова
          инструмента. Полнота использует в знаменателе все ожидаемые вызовы. Пропущенный вызов снижает
          полноту.
        </p>
        <p>
          <b>Точность аргументов.</b> Среди обращений с верным именем проверяется точное совпадение аргументов.
          Точный набор дополнительно требует, чтобы в задании не было лишних или пропущенных вызовов.
        </p>
        <p>
          <b>Время обработки.</b> p50 — медиана времени, p95 — элемент на позиции ⌈0,95 × N⌉ в отсортированном ряду.
          При 12 измерениях p95 совпадает с максимумом.
        </p>
      </details>
    </div>
  );
}

export function Guide({ role }: { role: Role }) {
  const candidate = role === "candidate";
  const steps = candidate
    ? [
        [
          "Примите приглашение",
          "Зарегистрируйтесь на почту, указанную HR. В разделе «Мои задания» введите полученный код.",
        ],
        [
          "Напишите промпт",
          "Модель увидит только ваш запрос. Включите в него необходимые данные задания. Если HR разрешил несколько попыток, после ответа нажмите «Уточнить промпт». Каждая версия сохраняется отдельно.",
        ],
        [
          "Посмотрите результат",
          "В деморежиме вы увидите имитацию ответа. В основном режиме отвечает GigaChat. Окончательная рекомендация появится в профиле после подтверждения HR.",
        ],
      ]
    : [
        [
          "HR утверждает задание",
          "В разделе «Сессии» HR создаёт группу заданий и выдаёт кандидатам коды. В сессии можно задать вакансию, дедлайн, длительность и число попыток. Затем HR вводит бриф, проверяет предложенные критерии, веса и пример ответа. Кандидат видит название и бриф. Нажмите «Банк заданий», чтобы скопировать условия, критерии и эталон в текущую сессию.",
        ],
        [
          "Исполнитель отвечает",
          "GigaChat-2 получает исходный промпт без исправлений. Инструменты отключены. Сервер сохраняет первый полный ответ.",
        ],
        [
          "Аналитик разбирает запрос",
          "GigaChat-2-Pro выделяет задачу, роль, контекст, ограничения и формат. Сервер проверяет, что цитаты действительно взяты из промпта. Качество промпта оценивается по цели, данным, ограничениям и результату. Балл ответа остаётся отдельным.",
        ],
        [
          "Судья запрашивает условия",
          "Модель выбирает загрузку рубрики, проверку ограничения по словам или проверку таблицы. Сервер сверяет название инструмента и идентификатор задания, затем передаёт зафиксированные условия и ответ в отдельный запрос оценки. Ошибочный вызов останавливает проверку.",
        ],
        [
          "Сервер считает баллы",
          "Сервер распределяет 100 баллов между критериями пропорционально их весам. Например, критерий с весом 40% даёт 40 баллов за полное выполнение, 20 за частичное и 0 за невыполнение. Качество промпта оценивается отдельно.",
        ],
        [
          "Эксперт проверяет судью",
          "Откройте «Сверка» до отчёта. Поставьте баллы тому же ответу. После сохранения доступны сравнение по критериям, средняя ошибка и график. Данные имитации и GigaChat разделены.",
        ],
        [
          "HR сопоставляет работы",
          "В «Отчётах» раскройте профиль компетенций или выберите «Сравнить две работы». Условия и критерии должны совпадать. Через «Отчёт JSON» можно выгрузить разбор конкретной работы.",
        ],
        [
          "HR проверяет вывод",
          "HR редактирует рекомендацию и подтверждает или отклоняет её. Только подтверждённый текст попадёт в профиль. Решение о найме остаётся за человеком.",
        ],
      ];
  return (
    <div className="stack">
      <Notice>
        {candidate
          ? "Количество попыток и время задаёт HR. Таймер действует на всю сессию, включая время между попытками."
          : "В деморежиме работает имитация. Ответ повторяет запрос, каждый критерий получает 0. Для проверки качества нужны ответы GigaChat и оценки эксперта."}
      </Notice>
      <div className="panel">
        {steps.map(([title, text], i) => (
          <article className="step" key={title}>
            <b>{i + 1}</b>
            <div>
              <h3>{title}</h3>
              <p>{text}</p>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
