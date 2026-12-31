// Parts the record pages share: jumping between the sections of a long page, what a form still needs, the steps of a
// long form, and the history of one record from the audit trail.
import { useState } from "react";
import type { AuditEvent } from "../api/types";
import { query } from "../api/client";
import { actionName, actionTone, fieldName } from "../lib/auditWords";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { Button, Chip, ErrorBanner, Loading } from "./ui";

export type Section = { id: string; label: string; count?: number };

/** The sections of a record's page. Short pages need no list. */
export function SectionNav({ sections }: { sections: Section[] }) {
  if (sections.length < 4) return null;
  const go = (id: string) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
    el.focus({ preventScroll: true });
  };
  return <nav className="section-nav" aria-label="On this page">{sections.map((s) => (
    <button key={s.id} type="button" onClick={() => go(s.id)}>{s.label}{s.count !== undefined && <span className="tab-count">{s.count}</span>}</button>))}</nav>;
}

/** What keeps the button of a form grey, in words. */
export function StillNeeded({ labels }: { labels: string[] }) {
  if (!labels.length) return null;
  return <p className="still-needed hint">Still needed: {labels.slice(0, 4).join(", ")}{labels.length > 4 && ` and ${labels.length - 4} more`}.</p>;
}

export function FormSteps({ names, at }: { names: string[]; at: number }) {
  return <ol className="form-steps" aria-label="Steps of this form">{names.map((n, i) => (
    <li key={n} className={i < at ? "done" : undefined} aria-current={i === at ? "step" : undefined}><span aria-hidden="true">{i < at ? "✓" : i + 1}</span>{n}
      {i < at && <span className="sr-only"> (filled in)</span>}</li>))}</ol>;
}

/** Who did what to this record, newest first, for people who may read the audit trail. Loaded when it is asked for. */
export function RecordHistory({ table, id }: { table: string; id: string }) {
  const can = useCan();
  const { me } = useSession();
  const [open, setOpen] = useState(false);
  const events = useApi<AuditEvent[]>(open ? `/api/v1/audit${query({ table_name: table, record_id: id, limit: 25 })}` : null);
  if (!can("audit.read")) return null;
  const rows = Array.isArray(events.data) ? events.data : [];
  return (
    <section className="card" id="history" tabIndex={-1}>
      <div className="card-head"><h2>Activity history</h2>
        <Button aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide the history" : "Show the history"}</Button></div>
      {!open ? <p className="hint">Every change and signature on this record, from the audit trail.</p>
        : events.error ? <ErrorBanner error={events.error} /> : !events.data ? <Loading />
        : rows.length === 0 ? <p className="hint">The audit trail holds no entry for this record.</p>
        : <><ol className="plain history">{rows.map((e) => (
            <li key={e.id}><span className="history-when">{formatDateTime(e.occurred_at, me.tenant.time_zone)}</span>
              <div><Chip tone={actionTone(e.action)}>{actionName(e.action)}</Chip> {e.actor}
                {e.action === "UPDATE" && e.changes && Object.keys(e.changes).length > 0 && <div className="hint">{Object.keys(e.changes).map(fieldName).join(", ")}</div>}
                {e.reason && <div>Reason: {e.reason}</div>}</div></li>))}</ol>
          <p className="card-more"><Link to={`/audit${query({ table, record: id })}`}>{rows.length === 25 ? "See older entries and the values" : "See the old and new values"} in the audit trail</Link></p></>}
    </section>
  );
}
