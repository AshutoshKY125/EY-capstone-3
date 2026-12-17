import { createContext, useCallback, useContext, useState } from "react";
import { words } from "./api";

const Toast = createContext(() => {});

export function ToastProvider({ children }) {
  const [toast, setToast] = useState(null);
  const show = useCallback((message, bad = false) => {
    const id = Date.now();
    setToast({ id, message, bad });
    setTimeout(() => setToast((t) => (t?.id === id ? null : t)), 5000);
  }, []);
  return (
    <Toast.Provider value={show}>
      {children}
      <div className="toast-area" role="status">
        {toast && <div className={`toast ${toast.bad ? "bad" : ""}`}>{toast.message}</div>}
      </div>
    </Toast.Provider>
  );
}

/** Runs a change, then shows the outcome. Returns undefined when it fails. */
export function useAction() {
  const toast = useContext(Toast);
  return async (work, done) => {
    try {
      const result = await work();
      if (done) toast(done);
      return result ?? true;
    } catch (error) {
      toast(error.message, true);
      return undefined;
    }
  };
}

export function Button({ onClick, kind = "", children, ...rest }) {
  const [busy, setBusy] = useState(false);
  const click = async (event) => {
    setBusy(true);
    try {
      await onClick?.(event);
    } finally {
      setBusy(false);
    }
  };
  return (
    <button type="button" className={`button ${kind}`} onClick={click} {...rest} disabled={busy || rest.disabled}>
      {children}
    </button>
  );
}

export const Page = ({ title, hint, actions, children }) => (
  <>
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        {hint && <p className="hint">{hint}</p>}
      </div>
      {actions && <div className="row">{actions}</div>}
    </header>
    {children}
  </>
);

export const Card = ({ title, actions, children }) => (
  <section className="card">
    {(title || actions) && (
      <div className="card-head">
        <h2>{title}</h2>
        {actions}
      </div>
    )}
    {children}
  </section>
);

const TONES = {
  good: ["free", "ready", "sent", "approved", "released", "verified", "dispensed", "paid", "accepted", "completed",
    "normal", "acknowledged", "resolved", "ok", "closed", "done", "answered"],
  warn: ["waiting", "pending", "draft", "ordered", "collected", "low", "high", "part_paid", "issued", "offered",
    "degraded", "open", "in_review", "in_progress", "moderate", "accruing"],
  bad: ["critical_low", "critical_high", "late", "failed", "down", "rejected", "no_show", "severe", "denied"],
};
export const Tag = ({ value, children }) => {
  const tone = Object.keys(TONES).find((t) => TONES[t].includes(value)) ?? "";
  return <span className={`tag ${tone}`}>{children ?? words(value)}</span>;
};

/** Table with loading, error and empty states. Columns: [heading, row => cell]. */
export function Table({ source, rows, columns, empty = "Nothing here yet.", onRow, selected }) {
  const items = rows ?? source.items;
  if (source?.error) {
    return (
      <div className="notice bad">
        {source.error} <Button kind="link" onClick={source.reload}>Try again</Button>
      </div>
    );
  }
  if (source?.loading) return <p className="empty">Loading…</p>;
  if (!items.length) return <p className="empty">{empty}</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>{columns.map(([heading]) => <th key={heading}>{heading}</th>)}</tr>
        </thead>
        <tbody>
          {items.map((item, index) => {
            const key = item.id ?? item.prescription_id ?? item.event_id ?? index;
            return (
              <tr key={key} className={`${onRow ? "clickable" : ""} ${selected && selected === item.id ? "selected" : ""}`}
                onClick={onRow && (() => onRow(item))}>
                {columns.map(([heading, cell]) => <td key={heading} data-label={heading}>{cell(item)}</td>)}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** Form built from a field list. A field is {name, label, type, options, value, optional, wide}. */
export function Form({ fields, submit, onSubmit, reset = true }) {
  const initial = () => Object.fromEntries(fields.map((f) => [f.name, f.value ?? (f.type === "checkbox" ? false : "")]));
  const [values, setValues] = useState(initial);
  const [busy, setBusy] = useState(false);
  const change = (name, value) => setValues((v) => ({ ...v, [name]: value }));

  const handle = async (event) => {
    event.preventDefault();
    const clean = {};
    for (const f of fields) {
      const value = values[f.name];
      if (value === "" && f.optional) continue;
      clean[f.name] = f.type === "number" ? Number(value) : value;
    }
    setBusy(true);
    const ok = await onSubmit(clean);
    setBusy(false);
    if (ok && reset) setValues(initial());
  };

  return (
    <form className="form" onSubmit={handle}>
      {fields.map((f) => {
        const common = { id: f.name, required: !f.optional, value: values[f.name], disabled: busy,
          onChange: (e) => change(f.name, e.target.value) };
        if (f.type === "checkbox") {
          return (
            <label key={f.name} className="check wide">
              <input type="checkbox" required={!f.optional} checked={values[f.name]}
                onChange={(e) => change(f.name, e.target.checked)} />
              {f.label}
            </label>
          );
        }
        return (
          <div key={f.name} className={f.wide || f.type === "textarea" ? "field wide" : "field"}>
            <label htmlFor={f.name}>{f.label}{f.optional && <span className="hint"> (optional)</span>}</label>
            {f.options ? (
              <select {...common}>
                <option value="" disabled>Choose…</option>
                {f.options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            ) : f.type === "textarea" ? (
              <textarea rows={f.rows ?? 3} {...common} />
            ) : (
              <input type={f.type ?? "text"} step={f.step} min={f.min} max={f.max} autoComplete={f.autoComplete} {...common} />
            )}
          </div>
        );
      })}
      <div className="wide">
        <button className="button primary" disabled={busy}>{submit}</button>
      </div>
    </form>
  );
}

export const Facts = ({ items }) => (
  <dl className="facts">
    {items.filter(([, v]) => v !== undefined).map(([k, v]) => (
      <div key={k}><dt>{k}</dt><dd>{v || "–"}</dd></div>
    ))}
  </dl>
);
