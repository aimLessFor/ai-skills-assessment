import { useCallback, useRef, useState, type FormEvent } from "react";
import { api, authorizationFor, errorMessage, type Principal } from "./api";
import CandidateWorkspace from "./CandidateWorkspace";
import HRWorkspace from "./HRWorkspace";
import { Notice, useResource } from "./ui";

type Session = { auth: string; user: Principal };

function Login({ onLogin }: { onLogin: (session: Session) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const lock = useRef(false);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (lock.current) return;
    lock.current = true;
    setBusy(true); setError(undefined);
    try {
      const auth = authorizationFor(email, password);
      const user = await api.me(auth);
      setPassword("");
      onLogin({ auth, user });
    } catch (issue) {
      setError(errorMessage(issue));
    } finally { lock.current = false; setBusy(false); }
  }

  return <section className="login-layout" aria-labelledby="login-title">
    <div className="login-intro"><span className="eyebrow">Платформа оценки компетенций</span><h1 id="login-title">Навыки работы с ИИ — понятно и измеримо</h1><p>Подготовьте задание, отправьте промпт и получите результаты оценки.</p></div>
    <form className="form-panel login-form" onSubmit={login} aria-busy={busy}>
      <h2>Вход в SkillAI</h2>
      <p className="muted">Используйте учётную запись HR или кандидата.</p>
      <fieldset className="fields" disabled={busy}>
        <legend className="sr-only">Учётные данные</legend>
        <div className="field"><label htmlFor="login-email">Email</label><input id="login-email" type="email" autoComplete="username" value={email} onChange={event => setEmail(event.target.value)} required /></div>
        <div className="field"><label htmlFor="login-password">Пароль</label><input id="login-password" type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} required /></div>
        <button className="button primary login-button" type="submit">{busy ? "Входим…" : "Войти"}</button>
      </fieldset>
      {error && <Notice kind="error">{error}</Notice>}
    </form>
  </section>;
}

export default function App() {
  // HTTP Basic credentials are held only in React memory for the active session.
  const [session, setSession] = useState<Session | null>(null);
  const loadHealth = useCallback((signal: AbortSignal) => api.health(signal), []);
  const health = useResource(loadHealth);

  return <main className="wrap">
    <header className="topbar">
      <b className="brand"><i aria-hidden="true">S</i> SkillAI</b>
      {session ? <div className="account"><span className="account-name">{session.user.full_name}<small>{session.user.role === "hr" ? "HR" : session.user.role === "candidate" ? "Кандидат" : "Администратор"}</small></span><button className="button secondary" type="button" onClick={() => setSession(null)}>Выйти</button></div>
        : <div className="service-status" role="status">{health.state.status === "loading" ? "Проверяем API…" : health.state.status === "ready" ? "Backend подключён" : <><span className="text-error">Backend пока не отвечает</span><button className="button secondary" type="button" onClick={health.reload}>Проверить</button></>}</div>}
    </header>
    {!session ? <Login onLogin={setSession} /> : session.user.role === "hr" ? <HRWorkspace key={session.user.id} auth={session.auth} /> : session.user.role === "candidate" ? <CandidateWorkspace key={session.user.id} auth={session.auth} /> : <Notice kind="warning">Для этой роли кабинет не предусмотрен.</Notice>}
    <footer>SkillAI · Разработка MVP</footer>
  </main>;
}
