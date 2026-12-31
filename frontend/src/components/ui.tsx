// The component library for the foundation screens. Light and dark themes come
// from the CSS variables in styles/app.css.
import React, { useEffect, useId, useRef } from "react";
import { ApiError } from "../api/client";

export function Button({ variant = "secondary", busy, children, ...rest }:
  { variant?: "primary" | "secondary" | "danger" | "ghost"; busy?: boolean } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button className={`btn btn-${variant}`} disabled={busy || rest.disabled} aria-busy={busy || undefined} {...rest}>
      {busy ? "Working…" : children}
    </button>
  );
}

export function Field({ label, hint, error, children }:
  { label: string; hint?: string; error?: string; children: (id: string, describedBy?: string) => React.ReactNode }) {
  const id = useId();
  const describedBy = [hint ? `${id}-hint` : "", error ? `${id}-error` : ""].filter(Boolean).join(" ") || undefined;
  return (
    <div className={`field${error ? " field-error" : ""}`}>
      <label htmlFor={id}>{label}</label>
      {children(id, describedBy)}
      {hint && <p className="hint" id={`${id}-hint`}>{hint}</p>}
      {error && <p className="error-text" id={`${id}-error`} role="alert">{error}</p>}
    </div>
  );
}

export function TextField({ label, hint, error, value, onChange, ...rest }:
  { label: string; hint?: string; error?: string; value: string; onChange: (v: string) => void }
  & Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(id, describedBy) => (
        <input id={id} aria-describedby={describedBy} aria-invalid={error ? true : undefined} value={value}
               onChange={(e) => onChange(e.target.value)} {...rest} />
      )}
    </Field>
  );
}

export function TextArea({ label, hint, error, value, onChange, ...rest }:
  { label: string; hint?: string; error?: string; value: string; onChange: (v: string) => void }
  & Omit<React.TextareaHTMLAttributes<HTMLTextAreaElement>, "value" | "onChange">) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(id, describedBy) => (
        <textarea id={id} aria-describedby={describedBy} aria-invalid={error ? true : undefined} value={value}
                  onChange={(e) => onChange(e.target.value)} rows={3} {...rest} />
      )}
    </Field>
  );
}

export function SelectField({ label, value, onChange, options, hint }:
  { label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; hint?: string }) {
  return (
    <Field label={label} hint={hint}>
      {(id, describedBy) => (
        <select id={id} aria-describedby={describedBy} value={value} onChange={(e) => onChange(e.target.value)}>
          {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      )}
    </Field>
  );
}

export function Checkbox({ label, checked, onChange, hint }:
  { label: string; checked: boolean; onChange: (v: boolean) => void; hint?: string }) {
  const id = useId();
  return (
    <div className="checkbox">
      <input id={id} type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <label htmlFor={id}>{label}{hint && <span className="hint"> {hint}</span>}</label>
    </div>
  );
}

export function Dialog({ open, title, onClose, children, footer, wide }:
  { open: boolean; title: string; onClose: () => void; children: React.ReactNode; footer?: React.ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  // The browser's close event also follows our own close() above, when another dialog takes over (the reason, the
  // signature). Only a dialog that should still be open was closed by the user (Escape).
  const closedByUser = () => { if (open && !ref.current?.open) onClose(); };
  return (
    <dialog ref={ref} className={`dialog${wide ? " dialog-wide" : ""}`} onClose={closedByUser} aria-labelledby="dialog-title">
      {open && (
        <form method="dialog" onSubmit={(e) => e.preventDefault()}>
          <header className="dialog-head">
            <h2 id="dialog-title">{title}</h2>
            <button type="button" className="icon-btn" aria-label="Close" onClick={onClose}>×</button>
          </header>
          <div className="dialog-body">{children}</div>
          {footer && <footer className="dialog-foot">{footer}</footer>}
        </form>
      )}
    </dialog>
  );
}

export function Banner({ tone = "info", children }: { tone?: "info" | "success" | "warning" | "danger"; children: React.ReactNode }) {
  return <div className={`banner banner-${tone}`} role={tone === "danger" ? "alert" : "status"}>{children}</div>;
}

export function ErrorBanner({ error }: { error?: ApiError | Error | null }) {
  if (!error) return null;
  // Field problems come as a list (request validation) or as a map of field to message (domain checks).
  const raw = error instanceof ApiError ? error.details.fields : undefined;
  const fields = Array.isArray(raw) ? (raw as { field: string; message: string }[])
    : raw && typeof raw === "object" ? Object.entries(raw as Record<string, string>).map(([field, message]) => ({ field, message }))
    : undefined;
  const problems = error instanceof ApiError ? (error.details.problems as { message: string }[] | undefined) : undefined;
  return (
    <Banner tone="danger">
      <strong>{error.message}</strong>
      {(fields || problems) && (
        <ul>
          {fields?.map((f) => <li key={f.field}>{f.field}: {f.message}</li>)}
          {problems?.map((p) => <li key={p.message}>{p.message}</li>)}
        </ul>
      )}
    </Banner>
  );
}

export function PageHeader({ title, intro, actions }: { title: string; intro?: string; actions?: React.ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {intro && <p className="intro">{intro}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return <div className="empty"><h2>{title}</h2>{children}</div>;
}

export function Chip({ tone = "neutral", children }: { tone?: "neutral" | "good" | "warn" | "bad" | "info"; children: React.ReactNode }) {
  return <span className={`chip chip-${tone}`}>{children}</span>;
}

export function Loading() {
  return <p className="loading" role="status">Loading…</p>;
}
