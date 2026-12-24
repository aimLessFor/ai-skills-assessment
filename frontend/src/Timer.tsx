import { useEffect, useState } from "react";
import { Clock3 } from "lucide-react";
import { api, errorMessage, type TimeWindow } from "./api";
import { Notice } from "./ui";

export function useClock(offset: number, enabled: boolean) {
  const [, tick] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    const timer = setInterval(() => tick((x) => x + 1), 1000);
    return () => clearInterval(timer);
  }, [enabled]);
  return Date.now() + offset;
}

export function remaining(end: string, now: number) {
  const total = Math.max(0, Math.ceil((Date.parse(end) - now) / 1000));
  return [Math.floor(total / 3600), Math.floor(total / 60) % 60, total % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}

export function StartSession({
  auth,
  item,
  now,
  onStart,
}: {
  auth: string;
  item: TimeWindow;
  now: number;
  onStart: () => void;
}) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const expired = item.end && Date.parse(item.end) <= now;
  async function start() {
    setBusy(true);
    setError("");
    try {
      await api.start(auth, item.id);
      onStart();
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }
  return (
    <div className="panel stack">
      <h2>{item.title}</h2>
      <p>
        Заданий · {item.assignments.length}. На всю сессию даётся {item.minutes} мин. После старта таймер не
        останавливается при выходе. Попыток на задание · {item.max_steps}.
      </p>
      {item.end && (
        <small>
          Приём работ закрывается {new Date(item.end).toLocaleString("ru-RU")}, даже если таймер ещё идёт.
        </small>
      )}
      <button className="primary" disabled={busy || !!expired} aria-busy={busy} onClick={start}>
        <Clock3 />
        {expired ? "Срок истёк" : "Начать сессию"}
      </button>
      {error && <Notice kind="error">{error}</Notice>}
    </div>
  );
}
