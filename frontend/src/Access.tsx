import { useState, useCallback, type FormEvent } from "react";
import { api, type Person, errorMessage } from "./api";
import { LoadError, Notice, useResource } from "./ui";

export function Access({ auth, user, refresh }: { auth: string; user: Person; refresh: () => void }) {
  const [action, choose] = useState(""),
    [code, setCode] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function apply() {
    setError("");
    setBusy(true);
    try {
      const r = await api.manage(auth, user.id, action);
      choose("");
      if (r.code) setCode(r.code);
      else refresh();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  if (user.role === "admin") return null;
  return (
    <details
      className="account-tools"
      onToggle={(e) => {
        if (!e.currentTarget.open) {
          setCode("");
          choose("");
          setError("");
        }
      }}
    >
      <summary>{user.blocked ? "Заблокирован" : "Управление доступом"}</summary>
      {code ? (
        <Notice kind="warning">
          Код действует 15 минут. Передайте его владельцу лично. После закрытия код исчезнет.
          <input aria-label="Код восстановления" value={code} readOnly onFocus={(e) => e.target.select()} />
        </Notice>
      ) : action ? (
        <div className="stack">
          <p>
            {
              {
                block: "Запретить вход и дальнейшие запросы пользователя?",
                unblock: "Разрешить пользователю вход?",
                reset: "Создать новый одноразовый код? Предыдущий код перестанет действовать.",
              }[action]
            }
          </p>
          <div className="row">
            <button className="secondary" disabled={busy} onClick={() => choose("")}>
              Отмена
            </button>
            <button className="primary" aria-busy={busy} disabled={busy} onClick={apply}>
              Применить
            </button>
          </div>
        </div>
      ) : (
        <div className="row">
          <button className="secondary" onClick={() => choose(user.blocked ? "unblock" : "block")}>
            {user.blocked ? "Разблокировать" : "Заблокировать"}
          </button>
          {!user.blocked && (
            <button className="secondary" onClick={() => choose("reset")}>
              Выдать код
            </button>
          )}
        </div>
      )}
      {error && <Notice kind="error">{error}</Notice>}
    </details>
  );
}
export function Recovery({ back }: { back: () => void }) {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [done, setDone] = useState(false);
  async function reset(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      await api.recover({
        email: String(f.get("email")).trim(),
        code: String(f.get("code")).trim(),
        password: String(f.get("password")),
      });
      setDone(true);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="login-form stack" onSubmit={reset}>
      <h2>Восстановление доступа</h2>
      {done ? (
        <Notice kind="success">Пароль изменён. Войдите с новым паролем.</Notice>
      ) : (
        <>
          <p className="muted">Получите у администратора одноразовый код. Он действует 15 минут.</p>
          <fieldset className="fields" disabled={busy}>
            <label className="field">
              Электронная почта
              <input type="email" name="email" autoComplete="email" required />
            </label>
            <label className="field">
              Код восстановления
              <input name="code" autoComplete="one-time-code" required />
            </label>
            <label className="field">
              Новый пароль
              <input
                type="password"
                autoComplete="new-password"
                name="password"
                minLength={8}
                maxLength={128}
                required
              />
              <small>От 8 до 128 символов английской раскладки</small>
            </label>
            {error && <Notice kind="error">{error}</Notice>}
            <button className="primary" aria-busy={busy}>
              Сменить пароль
            </button>
          </fieldset>
        </>
      )}
      <button type="button" className="link" disabled={busy} onClick={back}>
        Вернуться ко входу
      </button>
    </form>
  );
}

const labels: Record<string, string> = {
  block: "Блокировка",
  unblock: "Разблокировка",
  reset: "Выдача кода восстановления",
  recovered: "Пароль изменён",
  create_hr: "Создание HR",
  create_candidate: "Регистрация кандидата",
  create_admin: "Создание администратора",
  session_created: "Создание сессии",
  joined: "Принято приглашение",
  timer: "Запуск таймера",
  closed: "Закрытие сессии",
  published: "Публикация задания",
  library_removed: "Удаление задания из банка",
  session_removed: "Удаление сессии",
  report_removed: "Удаление отчёта",
  approved: "Рекомендация подтверждена",
  rejected: "Рекомендация отклонена",
};
export function Activity({ auth }: { auth: string }) {
  const { state, reload } = useResource(useCallback((s: AbortSignal) => api.activity(auth, s), [auth]));
  return (
    <div className="panel stack">
      <div className="row">
        <p>Последние 200 действий</p>
        <button className="secondary" onClick={reload}>
          Обновить
        </button>
      </div>
      {state.status === "loading" ? (
        <p>Загрузка…</p>
      ) : state.status === "error" ? (
        <LoadError message={state.message} retry={reload} />
      ) : state.data.length ? (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Время</th>
                <th>Пользователь</th>
                <th>Действие</th>
                <th>Идентификатор объекта</th>
              </tr>
            </thead>
            <tbody>
              {state.data.map((row) => (
                <tr key={row.id}>
                  <td>{new Date(row.date).toLocaleString("ru-RU")}</td>
                  <td>{row.actor}</td>
                  <td>{labels[row.event] || row.event}</td>
                  <td title={row.target}>{row.target.slice(0, 8)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Notice>Действий пока нет.</Notice>
      )}
    </div>
  );
}
