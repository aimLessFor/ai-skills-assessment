import { Activity, Recovery } from "./Access";
import { Analytics } from "./Analytics";
import { useEffect, useState, type FormEvent } from "react";
import {
  ArrowRight,
  BookOpen,
  ChartColumn,
  Check,
  CircleUserRound,
  ClipboardList,
  FileChartColumn,
  LogOut,
  Scale,
  Moon,
  Plus,
  Sun,
  Users,
  type LucideIcon,
} from "lucide-react";
import { api, authorizationFor, errorMessage, type Principal, type Role } from "./api";
import CandidateWorkspace from "./CandidateWorkspace";
import HRWorkspace from "./HRWorkspace";
import { Notice, useResource } from "./ui";
import { Credentials, accountData, roles } from "./Credentials";
import { Admin, Sessions } from "./People";
import { Calibration } from "./Calibration";
import { Guide, Metrics } from "./Metrics";

type Session = { auth: string; user: Principal };
const themes = { light: "Светлая", dark: "Тёмная" };
type Theme = keyof typeof themes;

function Logo() {
  return (
    <div className="brand">
      <i className="brand-icon" aria-hidden="true" />
      Skill<span>AI</span>
    </div>
  );
}

function ThemeControl() {
  const [theme, setTheme] = useState<Theme>(() => {
    const saved = localStorage.getItem("skillai-theme");
    return saved && Object.hasOwnProperty.call(themes, saved) ? (saved as Theme) : "light";
  });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("skillai-theme", theme);
  }, [theme]);
  return (
    <div className="theme-switch" role="group" aria-label="Тема оформления">
      {(["light", "dark"] as const).map((id) => {
        const Icon = id === "light" ? Sun : Moon;
        return (
          <button
            key={id}
            type="button"
            aria-label={themes[id]}
            aria-pressed={theme === id}
            title={themes[id]}
            onClick={() => setTheme(id)}
          >
            <Icon size={16} />
            <span>{themes[id]}</span>
          </button>
        );
      })}
    </div>
  );
}

function Art() {
  const colors = [
    ["#14e0ff", "#227dff", "#4f19e6"],
    ["#ffaf58", "#ff4fb7", "#7522ff"],
    ["#a76aff", "#6d39ff", "#28e1ff"],
  ];
  return (
    <svg className="art" viewBox="-200 -200 400 400" fill="none" aria-hidden="true">
      <defs>
        {colors.map(([a, b, c], i) => (
          <linearGradient key={i} id={"petal" + i} x1="20%" y1="0%" x2="85%" y2="100%">
            <stop stopColor={a} />
            <stop offset=".48" stopColor={b} />
            <stop offset="1" stopColor={c} />
          </linearGradient>
        ))}
        <linearGradient id="glass" x1="10%" y1="15%" x2="80%" y2="90%">
          <stop stopColor="white" stopOpacity=".93" />
          <stop offset=".48" stopColor="white" stopOpacity=".04" />
          <stop offset=".7" stopColor="white" stopOpacity=".24" />
          <stop offset="1" stopColor="white" stopOpacity=".86" />
        </linearGradient>
      </defs>
      {[0, 1, 2].map((i) => (
        <g key={i} transform={"rotate(" + (i * 120 - 12) + ")"}>
          {Array.from({ length: 64 }, (_, n) => {
            const t = n / 63;
            return (
              <path
                key={n}
                stroke={n === 0 || n === 63 ? "url(#glass)" : "url(#petal" + i + ")"}
                strokeWidth={n === 0 || n === 63 ? 1.6 : 3.3}
                opacity={n === 0 || n === 63 ? 1 : 0.19 + 0.76 * t}
                d={`M${-115 + 53 * t} ${88 - 38 * t} C${-253 + 97 * t} ${-94 + 93 * t} ${-22 - 68 * t} ${-235 + 99 * t} ${92 - 26 * t} ${-122 + 48 * t} C${203 - 4 * t} ${-13 - 3 * t} ${40 + 27 * t} ${44 + 22 * t} ${-115 + 53 * t} ${88 - 38 * t}Z`}
              />
            );
          })}
        </g>
      ))}
    </svg>
  );
}

function Login({ onLogin }: { onLogin: (session: Session) => void }) {
  const [recovery, setRecovery] = useState(false);
  const [signup, setSignup] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    try {
      const data = accountData(event.currentTarget);
      const auth = authorizationFor(data.email, data.password);
      const user = signup ? await api.register(data) : await api.me(auth, controller.signal);
      onLogin({ auth, user });
    } catch (e) {
      setError(!signup && controller.signal.aborted
        ? "Сервер не ответил за 15 секунд. Повторите вход."
        : errorMessage(e));
    } finally {
      window.clearTimeout(timeout);
      setBusy(false);
    }
  }
  return (
    <main className="welcome">
      <header className="welcome-top">
        <Logo />
        <ThemeControl />
      </header>
      <div className="gateway">
        <section className="poster">
          <Art />
          <h1>
            Навыки работы <br />
            <em>с ИИ.</em>
          </h1>
          <p>
            Один промпт. Ответ модели. <br />
            Обратная связь от HR.
          </p>
        </section>
        <section className="entrance">
          {recovery ? (
            <Recovery back={() => setRecovery(false)} />
          ) : (
            <form className="login-form" onSubmit={submit} key={String(signup)}>
              <h2>{signup ? "Регистрация" : "Вход в SkillAI"}</h2>
              <p className="muted">
                {signup
                  ? "Создайте аккаунт кандидата. Код приглашения от HR можно ввести после входа."
                  : "Войдите в свой рабочий кабинет."}
              </p>
              <fieldset className="fields" disabled={busy}>
                <Credentials signup={signup} />
                {error && <Notice kind="error">{error}</Notice>}
                <button type="submit" className="primary login-button" aria-busy={busy}>
                  {busy ? "Подождите…" : signup ? "Создать аккаунт" : "Войти"}
                  <ArrowRight size={18} />
                </button>
              </fieldset>
              <div className="switch">
                {signup ? "Есть аккаунт?" : "Впервые здесь?"}{" "}
                <button
                  type="button"
                  className="link"
                  disabled={busy}
                  onClick={() => {
                    setSignup(!signup);
                    setError("");
                  }}
                >
                  {signup ? "Войти" : "Регистрация кандидата"}
                </button>
              </div>
              {!signup && (
                <p className="footnote">
                  <button
                    type="button"
                    className="link"
                    disabled={busy}
                    onClick={() => {
                      setError("");
                      setRecovery(true);
                    }}
                  >
                    Забыли пароль?
                  </button>
                </p>
              )}
              <p className="footnote">Доступ для HR выдаёт администратор.</p>
            </form>
          )}
        </section>
      </div>
    </main>
  );
}

const menu: Record<Role, [string, string, LucideIcon][]> = {
  hr: [
    ["task", "Новое задание", Plus],
    ["reports", "Отчёты", FileChartColumn],
    ["sessions", "Сессии", Users],
    ["calibration", "Сверка", Scale],
    ["analytics", "Аналитика", ChartColumn],
  ],
  candidate: [
    ["tasks", "Мои задания", ClipboardList],
    ["profile", "Мой профиль", CircleUserRound],
  ],
  admin: [
    ["users", "Пользователи", Users],
    ["activity", "Журнал", ClipboardList],
  ],
};
function Workspace({ session, logout }: { session: Session; logout: () => void }) {
  const { auth, user } = session;
  const entries = [...menu[user.role]];
  if (user.role !== "candidate") entries.push(["metrics", "Метрики ИИ", ChartColumn]);
  entries.push(["guide", "Как это работает", BookOpen]);
  const [page, setPage] = useState(entries[0][0]);
  const mode = useResource(api.mode);
  const [assessment, setAssessment] = useState("");
  const content = entries.find((x) => x[0] === page)!;
  return (
    <div className="shell">
      <aside>
        <Logo />
        <nav aria-label="Разделы">
          {entries.map(([key, title, Icon]) => (
            <button
              key={key}
              aria-current={key === page ? "page" : undefined}
              onClick={() => {
                setPage(key);
                window.scrollTo(0, 0);
              }}
            >
              <Icon size={19} />
              {title}
            </button>
          ))}
        </nav>
        <div className="identity">
          <ThemeControl />
          <b>{user.full_name.slice(0, 1).toUpperCase()}</b>
          <div>
            {user.full_name}
            <small>{roles[user.role]}</small>
          </div>
          <button title="Выйти" aria-label="Выйти" className="icon-btn" onClick={logout}>
            <LogOut size={18} />
          </button>
        </div>
      </aside>
      <main className="desk">
        <div className="page">
          <header key={page} className="page-header">
            <h1>{content[1]}</h1>
            <div className="mode">
              {mode.state.status === "ready" ? (
                <>
                  <Check size={15} />
                  {mode.state.data.mode === "live" ? "GigaChat · Реальные запросы" : "Демо · имитация ИИ"}
                </>
              ) : mode.state.status === "error" ? (
                <button onClick={mode.reload}>Проверить связь</button>
              ) : (
                "Подключение…"
              )}
            </div>
          </header>
          {user.role === "hr" && (
            <HRWorkspace
              auth={auth}
              page={page}
              sessionId={assessment}
              select={setAssessment}
              openSessions={() => setPage("sessions")}
            />
          )}
          {page === "sessions" && (
            <Sessions
              auth={auth}
              selected={assessment}
              select={setAssessment}
              openEditor={() => setPage("task")}
            />
          )}
          {user.role === "candidate" && <CandidateWorkspace auth={auth} page={page} />}
          {page === "analytics" && user.role === "hr" && <Analytics auth={auth} />}
          {page === "activity" && user.role === "admin" && <Activity auth={auth} />}
          {page === "users" && <Admin auth={auth} />}
          {page === "calibration" && <Calibration auth={auth} />}
          {page === "metrics" && <Metrics auth={auth} />}
          {page === "guide" && <Guide role={user.role} />}
        </div>
      </main>
    </div>
  );
}

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  return session ? (
    <Workspace session={session} logout={() => setSession(null)} />
  ) : (
    <Login onLogin={setSession} />
  );
}
