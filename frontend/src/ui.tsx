import { useCallback, useEffect, useState, type ReactNode } from "react";
import { errorMessage, type Mode, type ProcessingStatus } from "./api";

type Resource<T> = { status: "loading" } | { status: "error"; message: string } | { status: "ready"; data: T };

export function useResource<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<Resource<T>>({ status: "loading" });
  const [revision, setRevision] = useState(0);
  const reload = useCallback(() => setRevision(value => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading" });
    load(controller.signal).then(data => {
      if (!controller.signal.aborted) setState({ status: "ready", data });
    }).catch(error => {
      if (!controller.signal.aborted) setState({ status: "error", message: errorMessage(error) });
    });
    return () => controller.abort();
  }, [load, revision]);
  return { state, reload };
}

export function Notice({ children, kind = "info" }: { children: ReactNode; kind?: "info" | "error" | "success" | "warning" }) {
  return <div className={`notice notice-${kind}`} role={kind === "error" ? "alert" : "status"}>{children}</div>;
}

export function LoadError({ message, retry }: { message: string; retry: () => void }) {
  return <Notice kind="error"><p>{message}</p><button className="button secondary" type="button" onClick={retry}>Повторить загрузку</button></Notice>;
}

export function ModeBadge({ mode }: { mode?: Mode | null }) {
  return mode === "mock" ? <span className="demo-label">Демонстрационные данные</span> : mode === "live" ? <span className="live-label">GigaChat · Реальные запросы</span> : null;
}

export const statusLabels: Record<ProcessingStatus, string> = {
  queued: "В очереди на обработку",
  running: "Обрабатывается",
  failed: "Не удалось завершить обработку",
  pending_hr: "Ожидает решения HR",
  not_started: "Не начато",
  legacy: "Ранее сохранённая сдача",
  approved: "Подтверждено HR",
  rejected: "Отклонено HR",
};

export function ProcessingLabel({ status }: { status: ProcessingStatus }) {
  return <span className={`processing-status ${status === "failed" ? "text-error" : ""}`}>{statusLabels[status] || "Неизвестное состояние"}</span>;
}

export function TextBlock({ children }: { children: string }) {
  return <div className="text-block">{children}</div>;
}
