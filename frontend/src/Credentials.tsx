import { useState } from "react";
import { Mail, KeyRound, Eye, EyeOff } from "lucide-react";
export const roles = { hr: "HR", admin: "Администратор", candidate: "Кандидат" };
export function Credentials({ signup }: { signup: boolean }) {
  const [show, setShow] = useState(false);
  return (
    <>
      {signup && (
        <label className="field">
          Имя и фамилия
          <input
            name="full_name"
            autoComplete="name"
            placeholder="Иван Петров"
            minLength={2}
            maxLength={255}
            required
          />
        </label>
      )}
      <label className="field" htmlFor="login-email">
        Электронная почта
        <span className="input-icon">
          <Mail />
          <input
            id="login-email"
            name="email"
            type="email"
            placeholder="name@example.com"
            autoComplete="username"
            maxLength={255}
            required
          />
        </span>
      </label>
      <div className="field">
        <label htmlFor="login-password">Пароль</label>
        <span className="input-icon">
          <KeyRound />
          <input
            id="login-password"
            name="password"
            type={show ? "text" : "password"}
            autoComplete={signup ? "new-password" : "current-password"}
            placeholder="Введите пароль"
            required
            minLength={signup ? 8 : 1}
            maxLength={128}
          />
          <button
            type="button"
            className="icon-btn"
            aria-label={show ? "Скрыть пароль" : "Показать пароль"}
            onClick={() => setShow(!show)}
          >
            {show ? <EyeOff /> : <Eye />}
          </button>
        </span>
        {signup && <small>8–128 символов. Используйте английские буквы, цифры и знаки с английской клавиатуры.</small>}
      </div>
    </>
  );
}

export function accountData(form: HTMLFormElement) {
  const values = new FormData(form);
  return {
    email: String(values.get("email")).trim().toLowerCase(),
    password: String(values.get("password")),
    full_name: String(values.get("full_name") || "").trim(),
  };
}
