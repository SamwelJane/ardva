// Audit trail review: filters, old and new values, reasons, linked signatures,
// the integrity check and the export for offline verification.
import React, { useState } from "react";
import { ApiError, api, query } from "../api/client";
import type { AuditEvent } from "../api/types";
import { Banner, Button, Chip, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { AUDIT_ACTIONS, AUDIT_TABLES, actionName, actionTone, fieldName, recordName } from "../lib/auditWords";
import { dayEdge } from "../lib/dates";
import { useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

const NONE = { action: "", table_name: "", record_id: "", user_id: "", date_from: "", date_to: "" };
const DIRECTORY = ["training.read", "training.qualify", "visitors.manage", "deviation.triage", "capa.manage", "users.read"];  // any one opens the list of names

export function AuditTrail() {
  const can = useCan();
  const { me } = useSession();
  const { path: address } = useRouter();
  const zone = me.tenant.time_zone;
  // A record's page links here with its table and id.
  const [filters, setFilters] = useState(() => { const q = new URLSearchParams(address.split("?")[1] ?? "");
    return { ...NONE, table_name: q.get("table") ?? "", record_id: q.get("record") ?? "" }; });
  const [extra, setExtra] = useState<AuditEvent[]>([]);
  const [end, setEnd] = useState(false);
  const people = useApi<{ id: string; full_name: string }[]>(DIRECTORY.some((p) => can(p)) ? "/api/v1/people-directory" : null);
  const record = filters.record_id.trim();
  const path = `/api/v1/audit${query({ ...filters, record_id: record, date_from: filters.date_from ? dayEdge(filters.date_from, zone) : "",
    date_to: filters.date_to ? dayEdge(filters.date_to, zone, true) : "", limit: 100 })}`;
  const events = useApi<AuditEvent[]>(path);
  const [verify, setVerify] = useState<{ ok: boolean; checked: number; first_bad_id: number | null } | null>(null);
  const [busy, setBusy] = useState<"more" | "verify" | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const all = [...(events.data ?? []), ...extra];
  const change = (next: typeof filters) => { setExtra([]); setEnd(false); setError(null); setFilters(next); };
  const set = (k: keyof typeof filters) => (v: string) => change({ ...filters, [k]: v });
  const filtered = Object.values(filters).some(Boolean);
  const tables = AUDIT_TABLES.some((t) => t.value === filters.table_name) || !filters.table_name ? AUDIT_TABLES : [{ value: filters.table_name, label: recordName(filters.table_name) }, ...AUDIT_TABLES];
  const names = Array.isArray(people.data) ? people.data : [];

  const more = async () => {
    const last = all[all.length - 1];
    if (!last) return;
    setBusy("more");
    try {
      const next = await api.get<AuditEvent[]>(`${path}&before_id=${last.id}`);
      setExtra([...extra, ...next]); setEnd(next.length < 100);
    } catch (e) { setError(e as ApiError); } finally { setBusy(null); }
  };
  const runVerify = async () => {
    setBusy("verify"); setVerify(null); setError(null);
    try { setVerify(await api.post("/api/v1/audit/verify")); } catch (e) { setError(e as ApiError); } finally { setBusy(null); }
  };

  return (
    <>
      <PageHeader title="Audit trail"
                  intro="Every change, signature and sign-in, with who, when, the old and new values and the reason. Nothing here can be changed or deleted."
                  actions={<>
                    {can("audit.verify") && <Button icon="quality" busy={busy === "verify"} onClick={() => void runVerify()}>Check integrity</Button>}
                    <a className="btn btn-secondary" href="/api/v1/audit/export?format=json">Export (JSON)</a>
                    <a className="btn btn-secondary" href="/api/v1/audit/export?format=csv">Export (CSV)</a>
                  </>} />
      {verify && (verify.ok
        ? <Banner tone="success">All {verify.checked} events checked: the audit trail is complete and unchanged.</Banner>
        : <Banner tone="danger">The integrity check failed{verify.first_bad_id ? ` at event ${verify.first_bad_id}` : " at the end of the trail"}.
            Raise a deviation and inform quality assurance.</Banner>)}
      <ErrorBanner error={error ?? events.error} />
      <div className="filter-bar audit-filters">
        <SelectField label="Activity" value={filters.action} onChange={set("action")}
                     options={[{ value: "", label: "Any activity" }, ...Object.entries(AUDIT_ACTIONS).map(([value, label]) => ({ value, label }))]} />
        {names.length > 0 && <SelectField label="Person" value={filters.user_id} onChange={set("user_id")}
                     options={[{ value: "", label: "Anyone" }, ...names.map((p) => ({ value: p.id, label: p.full_name }))]} />}
        <SelectField label="Kind of record" value={filters.table_name} onChange={set("table_name")} options={[{ value: "", label: "Any record" }, ...tables]} />
        <TextField label="Record ID" value={filters.record_id} onChange={set("record_id")} placeholder="The whole ID" />
        <TextField label="From" type="date" value={filters.date_from} max={filters.date_to || undefined} onChange={set("date_from")} />
        <TextField label="To" type="date" value={filters.date_to} min={filters.date_from || undefined} onChange={set("date_to")} />
      </div>
      {filtered && <p className="filter-chips"><button type="button" className="link-btn" onClick={() => change(NONE)}>Clear all filters</button>
        <span className="hint">The exports always hold the whole trail, not only what is filtered here.</span></p>}
      {events.error ? null : !events.data ? <Loading /> : all.length === 0
        ? <Empty title="No event matches these filters">{filtered && <Button onClick={() => change(NONE)}>Clear all filters</Button>}</Empty> : (
        <div className="table-scroll"><table className="table data-table audit" role="table" aria-label="Audit trail">
          <thead role="rowgroup"><tr role="row">{["When", "Who", "Activity", "Record", "Changes", "Reason"].map((h) => <th key={h} scope="col" role="columnheader">{h}</th>)}</tr></thead>
          <tbody role="rowgroup">{all.map((e) => (
            <tr key={e.id} role="row">
              <td role="cell" data-label="When">{formatDateTime(e.occurred_at, zone)}</td>
              <td role="cell" data-label="Who">{e.actor}</td>
              <td role="cell" data-label="Activity"><span title={e.action}><Chip tone={actionTone(e.action)}>{actionName(e.action)}</Chip></span>
                {e.signature_id && e.action !== "SIGN" && <div className="hint">signed</div>}</td>
              <td role="cell" data-label="Record" className="audit-record"><span title={e.table_name ?? undefined}>{recordName(e.table_name)}</span>
                {e.record_id && <button type="button" className="link-btn hint" title="Show only this record"
                  onClick={() => change({ ...NONE, table_name: e.table_name ?? "", record_id: e.record_id ?? "" })}>{e.record_id}</button>}</td>
              <td role="cell" data-label="Changes">{e.changes && Object.keys(e.changes).length > 0 ? <Changes changes={e.changes} /> : "—"}</td>
              <td role="cell" data-label="Reason">{e.reason ?? "—"}</td>
            </tr>))}
          </tbody>
        </table></div>
      )}
      {events.data && events.data.length === 100 && !end && <div className="action-row"><Button busy={busy === "more"} onClick={() => void more()}>Show older events</Button></div>}
    </>
  );
}

function Changes({ changes }: { changes: Record<string, unknown> | null }) {
  const fields = Object.entries(changes ?? {});
  if (fields.length <= FEW + 1) return <Fields fields={fields} />;
  // A new record can have thirty fields: the first stand here, the rest one press away. The exports always have them all.
  return <><Fields fields={fields.slice(0, FEW)} /><details className="some"><summary><span className="some-more">and {fields.length - FEW} more fields</span></summary><Fields fields={fields.slice(FEW)} /></details></>;
}

const FEW = 4;
function Fields({ fields }: { fields: [string, unknown][] }) {
  return (
    <dl className="changes">
      {fields.map(([field, value]) => {
        const v = value as { old?: unknown; new?: unknown; changed?: boolean } | unknown;
        if (v && typeof v === "object" && ("old" in (v as object) || "new" in (v as object) || "changed" in (v as object))) {
          const c = v as { old?: unknown; new?: unknown; changed?: boolean };
          return (
            <React.Fragment key={field}>
              <dt>{fieldName(field)}</dt>
              <dd>{c.changed ? "changed (not shown)" : <>{"old" in c && <><span className="sr-only">was </span><del>{show(c.old)}</del><span className="sr-only"> now </span></>} {show(c.new)}</>}</dd>
            </React.Fragment>
          );
        }
        return <React.Fragment key={field}><dt>{fieldName(field)}</dt><dd>{show(v)}</dd></React.Fragment>;
      })}
    </dl>
  );
}

function show(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}
