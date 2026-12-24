import { useState, useCallback, useEffect, useRef } from "react";
import { ArrowRight, BookOpen, Search, Trash2, X } from "lucide-react";
import { api, errorMessage, type Template } from "./api";
import { totalWeight, weightPercent } from "./ReportScore";
import { LoadError, Notice, TextBlock, useResource } from "./ui";

interface LibraryProps {
  auth: string;
  dirty: boolean;
  close: () => void;
  copy: (card: Template) => void;
}
export function Library({ auth, dirty, close, copy }: LibraryProps) {
  const modal = useRef<HTMLDialogElement>(null);
  const { state, reload } = useResource(
    useCallback((signal: AbortSignal) => api.library(auth, signal), [auth]),
  );
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState("");
  const [removed, setRemoved] = useState("");

  function cancelRemoval() {
    setRemoving(false);
    setFailure("");
  }

  async function remove(card: Template) {
    if (busy) return;
    setBusy(true);
    setFailure("");
    try {
      const result = await api.removeTemplate(auth, card.assessment_task_id);
      if (result.removed !== true) {
        setFailure("Сервер не подтвердил удаление. Обновите список заданий.");
        return;
      }
      setRemoved(card.title);
      setSelected("");
      cancelRemoval();
      reload();
    } catch (error) {
      setFailure(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    const el = modal.current!;
    el.showModal();
    return () => el.close();
  }, []);
  const items = state.status === "ready" ? state.data.items : [];
  const filtered = items.filter((card) =>
    [card.title, card.session, card.brief].some((s) => s.toLowerCase().includes(search.trim().toLowerCase())),
  );
  const current = items.find((c) => c.assessment_task_id === selected);
  const sum = totalWeight(current?.criteria ?? []);
  return (
    <dialog className="library" ref={modal} aria-labelledby="library-title" onCancel={(event) => {
      if (removing) {
        event.preventDefault();
        if (!busy) cancelRemoval();
      } else close();
    }}>
      <div className="section-heading">
        <h2 id="library-title">Банк заданий</h2>
        <button className="icon-btn" type="button" aria-label="Закрыть" disabled={busy} onClick={close}>
          <X />
        </button>
      </div>
      {state.status === "loading" ? (
        <p role="status">Загружаем задания…</p>
      ) : state.status === "error" ? (
        <LoadError message={state.message} retry={reload} />
      ) : current ? (
        <div className="stack">
          <button
            className="link"
            disabled={busy}
            onClick={() => {
              cancelRemoval();
              setSelected("");
              setConfirm(false);
            }}
          >
            ← К списку заданий
          </button>
          <div>
            <small>
              {current.session} · {current.version}
            </small>
            <h3>{current.title}</h3>
          </div>
          {removing ? (
            <div className="stack" aria-busy={busy}>
              <Notice kind="warning">
                Удалить «{current.title}» из банка? Задание останется в сессии. Кандидаты сохранят доступ
                к выданному заданию, а их ответы и отчёты сохранятся.
              </Notice>
              {failure && <Notice kind="error">{failure}</Notice>}
              <div className="actions">
                <button type="button" className="secondary" disabled={busy} onClick={cancelRemoval}>
                  Отмена
                </button>
                <button type="button" disabled={busy} onClick={() => remove(current)}>
                  <Trash2 size={16} /> {busy ? "Удаляем…" : "Подтвердить удаление"}
                </button>
              </div>
            </div>
          ) : !confirm && (
            <div className="actions">
              <button type="button" className="secondary" onClick={() => setRemoving(true)}>
                <Trash2 size={16} /> Удалить из банка
              </button>
            </div>
          )}
          <TextBlock>{current.brief}</TextBlock>
          <div>
            <h4>Критерии оценки</h4>
            {current.criteria.map((c, i) => (
              <div key={c.id} className="weight-line">
                <span>
                  {i + 1}. {c.text}
                </span>
                <b>{weightPercent(c.weight, sum)}</b>
              </div>
            ))}
          </div>
          <details>
            <summary>Эталон для HR</summary>
            <TextBlock>{current.reference}</TextBlock>
          </details>
          {!removing && (confirm ? (
            <Notice kind="warning">
              В форме уже есть изменения. Если продолжить, копия заменит текущий черновик.
            </Notice>
          ) : (
            <small>
              Откроется копия в текущей сессии. Исходная версия останется без изменений. Кандидаты увидят
              копию только после публикации.
            </small>
          ))}
          {!removing && <div className="row">
            {confirm && (
              <button className="secondary" onClick={() => setConfirm(false)}>
                Отмена
              </button>
            )}
            <button
              className="primary"
              onClick={() => (dirty && !confirm ? setConfirm(true) : copy(current))}
            >
              {confirm ? "Заменить черновик" : "Использовать как шаблон"}
              <ArrowRight />
            </button>
          </div>}
        </div>
      ) : (
        <div className="stack">
          {removed && <Notice kind="success">Задание «{removed}» удалено из банка.</Notice>}
          <small>
            Здесь собраны последние версии ваших опубликованных заданий. Выберите задание, чтобы посмотреть
            критерии и создать копию.
          </small>
          {!!state.data.skipped && (
            <Notice kind="warning">Пропущено заданий без утверждённой рубрики · {state.data.skipped}</Notice>
          )}
          {!!items.length && (
            <label className="search-box">
              <Search size={18} />
              <input
                type="search"
                aria-label="Поиск по банку"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Название, сессия или текст брифа"
              />
            </label>
          )}
          <div className="catalog">
            {filtered.map((card) => (
              <button key={card.assessment_task_id} onClick={() => {
                setRemoved("");
                setSelected(card.assessment_task_id);
              }}>
                <i className="num">
                  <BookOpen />
                </i>
                <span>
                  {card.title}
                  <small>
                    {card.session} · {card.version} · Критериев {card.criteria.length}
                  </small>
                </span>
                <ArrowRight />
              </button>
            ))}
            {!filtered.length && (
              <Notice>
                {items.length
                  ? "Совпадений нет. Измените запрос."
                  : "Банк пуст. Здесь появятся новые опубликованные задания."}
              </Notice>
            )}
          </div>
        </div>
      )}
    </dialog>
  );
}
