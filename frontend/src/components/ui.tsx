// The component library for the foundation screens. The colours come
// from the CSS variables in styles/app.css.
import React, { createContext, useContext, useEffect, useId, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { Icon, type IconName } from "./icons";

// A button does only what it says: it never submits a form by accident (Enter in a field used to press Cancel), and a
// busy one cannot be pressed again.
export function Button({ variant = "secondary", busy, children, disabled, icon, type = "button", ...rest }:
  { variant?: "primary" | "secondary" | "danger" | "ghost"; busy?: boolean; icon?: IconName } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button {...rest} type={type} className={`btn btn-${variant}`} disabled={busy || disabled} aria-busy={busy || undefined}>
      {icon && !busy && <Icon name={icon} size={18} />}{busy ? "Working…" : children}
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

/** find: above a long list (people, suppliers) a box narrows the choices to those with the words typed. */
export function SelectField({ label, value, onChange, options, hint, error, find }:
  { label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; hint?: string; error?: string; find?: boolean }) {
  const [words, setWords] = useState("");
  const narrow = find && options.length > 12;
  const w = words.trim().toLowerCase();
  const shown = narrow && w ? options.filter((o) => o.value === "" || o.value === value || o.label.toLowerCase().includes(w)) : options;
  const matches = shown.filter((o) => o.value !== "" && o.label.toLowerCase().includes(w)).length;
  return (
    <Field label={label} hint={hint} error={error}>
      {(id, describedBy) => (<>
        {narrow && <input type="search" className="narrow" aria-label={`Narrow the list: ${label}`} placeholder="Type a name to narrow the list" value={words} onChange={(e) => setWords(e.target.value)} />}
        <select id={id} aria-describedby={describedBy} aria-invalid={error ? true : undefined} value={value} onChange={(e) => onChange(e.target.value)}>
          {shown.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
        {narrow && w && <span className="hint" role="status">{matches === 0 ? "No match" : `${matches} ${matches === 1 ? "match" : "matches"} in the list`}</span>}
      </>)}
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

export function Dialog({ open, title, onClose, children, footer, wide, side }:
  { open: boolean; title: string; onClose: () => void; children: React.ReactNode; footer?: React.ReactNode; wide?: boolean;
    /** a record beside its list, along the right edge */ side?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();
  // Something was typed here: Escape and the cross ask before it is thrown away. A password is not work to lose.
  const [typed, setTyped] = useState(false);
  const [asking, setAsking] = useState(false);
  useEffect(() => { setTyped(false); setAsking(false); }, [open]);
  useEffect(() => {
    if (!open || !typed) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [open, typed]);
  const leave = () => { if (typed) setAsking(true); else onClose(); };
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      d.showModal();
      // The browser starts on the first button, the cross: work starts in the first field.
      if (document.activeElement?.closest(".dialog-head")) d.querySelector<HTMLElement>(".dialog-body :is(input, select, textarea):not(:disabled)")?.focus();
    }
    if (!open && d.open) d.close();
  }, [open]);
  // The browser's close event also follows our own close() above, when another dialog takes over (the reason, the
  // signature). Only a dialog that should still be open was closed by the user (Escape).
  const closedByUser = () => { if (open && !ref.current?.open) onClose(); };
  return (
    <dialog ref={ref} className={`dialog${wide ? " dialog-wide" : ""}${side ? " dialog-side" : ""}`} onClose={closedByUser} aria-labelledby={heading}
            onCancel={(e) => { if (typed && e.target === e.currentTarget) { e.preventDefault(); setAsking(true); } }}>
      {open && (
        <form method="dialog" onSubmit={(e) => e.preventDefault()}
              onChange={(e) => { if ((e.target as unknown as HTMLInputElement).type !== "password") setTyped(true); }}>
          <header className="dialog-head">
            <h2 id={heading}>{title}</h2>
            <button type="button" className="icon-btn" aria-label="Close" onClick={leave}><Icon name="close" /></button>
          </header>
          {asking && <div className="dialog-ask" role="alert"><span>Close and lose what you typed?</span>
            <Button autoFocus onClick={() => setAsking(false)}>Keep editing</Button>
            <Button variant="danger" onClick={onClose}>Discard</Button></div>}
          <div className="dialog-body">{children}</div>
          {footer && <footer className="dialog-foot">{footer}</footer>}
        </form>
      )}
    </dialog>
  );
}

export function Banner({ tone = "info", children }: { tone?: "info" | "success" | "warning" | "danger"; children: React.ReactNode }) {
  const icon: IconName = tone === "success" ? "check" : tone === "info" ? "info" : "alert";
  return <div className={`banner banner-${tone}`} role={tone === "danger" ? "alert" : "status"}><Icon name={icon} /><div>{children}</div></div>;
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

// The page tells the frame its title, for the breadcrumbs and the browser tab.
export type Crumb = { label: string; to?: string };
export type PageInfo = { title: string; crumbs?: Crumb[] };
export const PageInfoContext = createContext<(info: PageInfo | null) => void>(() => undefined);

/** crumbs: the levels between Home and this page, when they are not simply the menu's. */
export function PageHeader({ title, intro, actions, status, crumbs }:
  { title: string; intro?: React.ReactNode; actions?: React.ReactNode; status?: React.ReactNode; crumbs?: Crumb[] }) {
  const tell = useContext(PageInfoContext);
  const key = JSON.stringify(crumbs ?? null);
  useEffect(() => { tell({ title, crumbs }); return () => tell(null); }, [title, key]);
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {status && <div className="page-status">{status}</div>}
        {intro && <p className="intro">{intro}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return <div className="empty"><Icon name="documents" size={32} /><h2>{title}</h2>{children}</div>;
}

const CHIP_ICON: Record<string, IconName | null> = { good: "check", warn: "clock", bad: "alert", info: "info", neutral: null };
export function Chip({ tone = "neutral", icon, children }: { tone?: "neutral" | "good" | "warn" | "bad" | "info"; icon?: IconName; children: React.ReactNode }) {
  const mark = icon ?? CHIP_ICON[tone];
  return <span className={`chip chip-${tone}`}>{mark && <Icon name={mark} size={14} />}<span>{children}</span></span>;
}

export function Loading() {
  return <div className="loading" role="status"><span className="sr-only">Loading…</span>
    <span className="bone wide" /><span className="bone" /><span className="bone" /><span className="bone short" /></div>;
}
