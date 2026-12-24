import { useState, useCallback, useEffect, useRef } from "react";
import { ArrowRight, BookOpen, Search, X } from "lucide-react";
import { api, type Template } from "./api";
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
  return (
    <dialog className="library" ref={modal} aria-labelledby="library-title" onCancel={close}>
      <div className="section-heading">
        <h2 id="library-title">Банк заданий</h2>
        <button className="icon-btn" type="button" aria-label="Закрыть" onClick={close}>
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
            onClick={() => {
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
          <TextBlock>{current.brief}</TextBlock>
          <div>
            <h4>Критерии оценки</h4>
            {current.criteria.map((c, i) => (
              <div key={c.id} className="weight-line">
                <span>
                  {i + 1}. {c.text}
                </span>
                <b>×{c.weight}</b>
              </div>
            ))}
          </div>
          <details>
            <summary>Эталон для HR</summary>
            <TextBlock>{current.reference}</TextBlock>
          </details>
          {confirm ? (
            <Notice kind="warning">
              В форме уже есть изменения. Если продолжить, копия заменит текущий черновик.
            </Notice>
          ) : (
            <small>
              Откроется копия в текущей сессии. Исходная версия останется без изменений. Кандидаты увидят
              копию только после публикации.
            </small>
          )}
          <div className="row">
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
          </div>
        </div>
      ) : (
        <div className="stack">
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
              <button key={card.assessment_task_id} onClick={() => setSelected(card.assessment_task_id)}>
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
                  : "Опубликуйте первое задание, чтобы использовать его повторно."}
              </Notice>
            )}
          </div>
        </div>
      )}
    </dialog>
  );
}
