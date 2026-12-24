import { Access } from "./Access";
import { Lifecycle } from "./Analytics";
import { useCallback, useState, type FormEvent } from "react";
import { ArrowRight, Check, Copy, Plus, RefreshCw, UserPlus } from "lucide-react";
import { api, errorMessage } from "./api";
import { accountData, Credentials, roles } from "./Credentials";
import { LoadError, Notice, useResource } from "./ui";

export function Admin({ auth }: { auth: string }) {
  const users = useResource(useCallback((signal: AbortSignal) => api.users(auth, signal), [auth]));
  const [query, search] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState("");
  async function add(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    setError("");
    setCreated("");
    setBusy(true);
    try {
      const person = await api.createHR(auth, accountData(form));
      setCreated(person.full_name);
      form.reset();
      users.reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  const people =
    users.state.status === "ready"
      ? users.state.data.filter((user) =>
          [user.email, user.full_name, roles[user.role]]
            .join(" ")
            .toLowerCase()
            .includes(query.trim().toLowerCase()),
        )
      : [];
  return (
    <div className="split people">
      <section className="panel stack">
        <div className="row">
          <h2>Учётные записи</h2>
          <button className="icon-btn" aria-label="Обновить список" onClick={users.reload}>
            <RefreshCw />
          </button>
        </div>
        <input
          type="search"
          aria-label="Поиск пользователей"
          placeholder="Поиск по имени, почте или роли"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
        {users.state.status === "loading" ? (
          <p>Загрузка…</p>
        ) : users.state.status === "error" ? (
          <LoadError message={users.state.message} retry={users.reload} />
        ) : people.length ? (
          <div>
            {people.map((u) => (
              <div className="person" key={u.id}>
                <div>
                  <strong>{u.full_name}</strong>
                  <small>{u.email}</small>
                  <Access auth={auth} user={u} refresh={users.reload} />
                </div>
                <span className="tag">{roles[u.role]}</span>
              </div>
            ))}
          </div>
        ) : (
          <p>Пользователи не найдены</p>
        )}
      </section>
      <form className="panel stack" onSubmit={add}>
        <h2>Новый аккаунт HR</h2>
        <p className="muted">
          Укажите рабочую почту и согласуйте пароль с HR. Кандидаты регистрируются самостоятельно.
        </p>
        <fieldset className="fields" disabled={busy}>
          <Credentials signup />
          <button className="primary">
            <UserPlus />
            Создать HR
          </button>
        </fieldset>
        {created && <Notice kind="success">Аккаунт HR создан · {created}</Notice>}
        {error && <Notice kind="error">{error}</Notice>}
      </form>
    </div>
  );
}

function Invite({ auth, id }: { auth: string; id: string }) {
  const entries = useResource(useCallback((signal: AbortSignal) => api.roster(auth, id, signal), [auth, id]));
  const [code, setCode] = useState("");
  const [email, setEmail] = useState("");
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function issue(e: FormEvent) {
    e.preventDefault();
    setError("");
    setCode("");
    setCopied(false);
    setBusy(true);
    try {
      const result = await api.invite(auth, id, email.trim());
      setCode(result.code);
      entries.reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
    } catch {
      setError("Выделите код и скопируйте вручную.");
    }
  }
  return (
    <div className="panel stack">
      <h2>Пригласить кандидата</h2>
      <p className="muted">
        Участник получит все задания сессии. Передайте ему код лично. Новый код для той же почты отменит
        предыдущий.
      </p>
      <form onSubmit={issue} className="stack">
        <label className="field">
          Электронная почта кандидата
          <input
            type="email"
            placeholder="name@example.com"
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
              setCode("");
            }}
            disabled={busy}
            required
          />
        </label>
        <button className="primary" disabled={busy}>
          <UserPlus />
          Получить код
        </button>
      </form>
      {error && <Notice kind="error">{error}</Notice>}
      {code && (
        <Notice kind="success">
          Код действует 7 дней. Сохраните его до перехода в другой раздел.
          <div className="copy">
            <input aria-label="Код приглашения" value={code} readOnly onFocus={(e) => e.target.select()} />
            <button className="secondary" onClick={copy} aria-label="Скопировать код">
              {copied ? <Check /> : <Copy />}
            </button>
          </div>
        </Notice>
      )}
      <div className="row">
        <h3>Участники</h3>
        <button className="icon-btn" aria-label="Обновить участников" onClick={entries.reload}>
          <RefreshCw />
        </button>
      </div>
      {entries.state.status === "loading" ? (
        <p>Загрузка…</p>
      ) : entries.state.status === "error" ? (
        <LoadError message={entries.state.message} retry={entries.reload} />
      ) : entries.state.data.length ? (
        <div>
          {entries.state.data.map((item) => (
            <div key={item.id} className="person">
              {item.email}
              <span className="tag">
                {{ joined: "Принято", waiting: "Ожидает", expired: "Истёк срок" }[item.state]}
              </span>
            </div>
          ))}
        </div>
      ) : (
        <p className="muted">Приглашений пока нет.</p>
      )}
    </div>
  );
}

type SessionProps = { auth: string; selected: string; select: (id: string) => void; openEditor: () => void };
export function Sessions({ auth, selected, select, openEditor }: SessionProps) {
  const sessions = useResource(useCallback((signal: AbortSignal) => api.assessments(auth, signal), [auth]));
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const list = sessions.state.status === "ready" ? sessions.state.data : [];
  const current = list.find((x) => x.id === selected) || list[0];
  async function create(e: FormEvent<HTMLFormElement>) {
    const form = e.currentTarget,
      values = new FormData(form);
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const created = await api.newSession(auth, name.trim(), {
        vacancy: String(values.get("vacancy")).trim() || null,
        deadline: values.get("deadline") ? new Date(String(values.get("deadline"))).toISOString() : null,
        minutes: Number(values.get("minutes")) || null,
        max_steps: Number(values.get("max_steps")),
      });
      form.reset();
      setName("");
      select(created.id);
      sessions.reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="split">
      <section className="panel stack">
        <h2>Новая сессия</h2>
        <p className="muted">Объедините задания и участников по вакансии или этапу отбора.</p>
        <form className="stack" onSubmit={create}>
          <label className="field">
            Название сессии
            <input
              required
              minLength={2}
              maxLength={255}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Например, стажировка в аналитике"
            />
          </label>
          <label className="field">
            Вакансия
            <input name="vacancy" placeholder="Например, аналитик" minLength={2} maxLength={255} />
          </label>
          <div className="split">
            <label className="field">
              Попыток на задание
              <input type="number" required name="max_steps" min={1} max={10} defaultValue={1} />
            </label>
            <label className="field">
              Минут на сессию
              <input type="number" name="minutes" min={1} max={1440} placeholder="Без лимита" />
            </label>
          </div>
          <label className="field">
            Дедлайн по местному времени
            <input name="deadline" type="datetime-local" />
          </label>
          <small>
            Личный таймер запускает кандидат. Приём завершится по первому из двух ограничений. После создания
            настройки фиксируются.
          </small>
          <button className="primary" disabled={busy}>
            <Plus />
            Создать сессию
          </button>
        </form>
        {error && <Notice kind="error">{error}</Notice>}
        {sessions.state.status === "error" ? (
          <LoadError message={sessions.state.message} retry={sessions.reload} />
        ) : sessions.state.status === "loading" ? (
          <p>Загрузка…</p>
        ) : (
          current && (
            <>
              <label className="field">
                Активная сессия
                <select value={current.id} onChange={(e) => select(e.target.value)}>
                  {list.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.title}
                    </option>
                  ))}
                </select>
              </label>
              <button
                className="secondary"
                onClick={() => {
                  select(current.id);
                  openEditor();
                }}
              >
                К созданию задания
                <ArrowRight />
              </button>
            </>
          )
        )}
        {sessions.state.status === "ready" && (
          <Lifecycle
            key={current?.id || "archive"}
            auth={auth}
            selected={current?.id ?? ""}
            reload={() => {
              select("");
              sessions.reload();
            }}
          />
        )}
      </section>
      {current ? (
        <Invite key={current.id} auth={auth} id={current.id} />
      ) : (
        <Notice>Создайте сессию, чтобы выдать код приглашения.</Notice>
      )}
    </div>
  );
}

export function Join({ auth, reload }: { auth: string; reload: () => void }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [title, setTitle] = useState("");
  async function join(e: FormEvent) {
    e.preventDefault();
    setError("");
    setTitle("");
    setBusy(true);
    try {
      const result = await api.join(auth, code.trim());
      setTitle(result.title);
      setCode("");
      reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="join">
      <form className="copy" onSubmit={join}>
        <input
          type="text"
          aria-label="Код от HR"
          placeholder="Код приглашения от HR"
          value={code}
          required
          autoComplete="off"
          onChange={(e) => setCode(e.target.value)}
        />
        <button className="secondary" disabled={busy || !code.trim()}>
          Присоединиться
        </button>
      </form>
      {error && <Notice kind="error">{error}</Notice>}
      {title && <Notice kind="success">Вы присоединились к сессии «{title}».</Notice>}
    </div>
  );
}
