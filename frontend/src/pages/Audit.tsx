// Audit trail review: filters, old and new values, reasons, linked signatures,
// the integrity check and the export for offline verification.
import React, { useState } from "react";
import { ApiError, api, query } from "../api/client";
import type { AuditEvent } from "../api/types";
import { Banner, Button, Chip, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

const ACTIONS = ["", "INSERT", "UPDATE", "SIGN", "SIGN_IN", "SIGN_IN_FAILED", "SIGN_IN_REFUSED", "ACCOUNT_LOCKED",
  "SIGNATURE_FAILED", "PASSWORD_CHANGED", "PASSWORD_RESET", "MFA_ENROLLED", "MFA_FAILED", "SESSION_ENDED", "AUDIT_EXPORTED"];

export function AuditTrail() {
  const can = useCan();
  const { me } = useSession();
  const [filters, setFilters] = useState({ action: "", table_name: "", record_id: "", date_from: "", date_to: "" });
  const [extra, setExtra] = useState<AuditEvent[]>([]);
  const path = `/api/v1/audit${query({ ...filters, date_from: filters.date_from ? `${filters.date_from}T00:00:00Z` : "",
    date_to: filters.date_to ? `${filters.date_to}T23:59:59Z` : "", limit: 100 })}`;
  const events = useApi<AuditEvent[]>(path);
  const [verify, setVerify] = useState<{ ok: boolean; checked: number; first_bad_id: number | null } | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const all = [...(events.data ?? []), ...extra];
  const set = (k: keyof typeof filters) => (v: string) => { setExtra([]); setFilters({ ...filters, [k]: v }); };

  const more = async () => {
    const last = all[all.length - 1];
    if (!last) return;
    try {
      const next = await api.get<AuditEvent[]>(`${path}&before_id=${last.id}`);
      setExtra([...extra, ...next]);
    } catch (e) { setError(e as ApiError); }
  };
  const runVerify = async () => {
    try { setVerify(await api.post("/api/v1/audit/verify")); } catch (e) { setError(e as ApiError); }
  };

  return (
    <>
      <PageHeader title="Audit trail"
                  intro="Every change, signature and sign-in, with who, when, the old and new values and the reason. Nothing here can be changed or deleted."
                  actions={<>
                    {can("audit.verify") && <Button onClick={() => void runVerify()}>Check integrity</Button>}
                    <a className="btn btn-secondary" href="/api/v1/audit/export?format=json">Export (JSON)</a>
                    <a className="btn btn-secondary" href="/api/v1/audit/export?format=csv">Export (CSV)</a>
                  </>} />
      {verify && (verify.ok
        ? <Banner tone="success">All {verify.checked} events checked: the audit trail is complete and unchanged.</Banner>
        : <Banner tone="danger">The integrity check failed{verify.first_bad_id ? ` at event ${verify.first_bad_id}` : " at the end of the trail"}.
            Raise a deviation and inform quality assurance.</Banner>)}
      <ErrorBanner error={error ?? events.error} />
      <div className="filters">
        <SelectField label="Action" value={filters.action} onChange={set("action")}
                     options={ACTIONS.map((a) => ({ value: a, label: a || "All" }))} />
        <TextField label="Table" value={filters.table_name} onChange={set("table_name")} placeholder="e.g. core.app_user" />
        <TextField label="Record" value={filters.record_id} onChange={set("record_id")} />
        <TextField label="From" type="date" value={filters.date_from} onChange={set("date_from")} />
        <TextField label="To" type="date" value={filters.date_to} onChange={set("date_to")} />
      </div>
      {events.loading && !events.data ? <Loading /> : (
        <table className="table audit">
          <thead><tr><th>When</th><th>Who</th><th>What</th><th>Record</th><th>Changes</th><th>Reason</th></tr></thead>
          <tbody>{all.map((e) => (
            <tr key={e.id}>
              <td>{formatDateTime(e.occurred_at, me.tenant.time_zone)}</td>
              <td>{e.actor}</td>
              <td><Chip tone={e.action.includes("FAIL") || e.action.includes("LOCK") ? "bad" : e.action === "SIGN" ? "info" : "neutral"}>{e.action}</Chip>
                {e.signature_id && <div className="hint">signed</div>}</td>
              <td>{e.table_name}<div className="hint">{e.record_id}</div></td>
              <td><Changes changes={e.changes} /></td>
              <td>{e.reason ?? ""}</td>
            </tr>))}
          </tbody>
        </table>
      )}
      {events.data && events.data.length === 100 && <Button onClick={() => void more()}>Show older events</Button>}
    </>
  );
}

function Changes({ changes }: { changes: Record<string, unknown> | null }) {
  if (!changes) return null;
  return (
    <dl className="changes">
      {Object.entries(changes).map(([field, value]) => {
        const v = value as { old?: unknown; new?: unknown; changed?: boolean } | unknown;
        if (v && typeof v === "object" && ("old" in (v as object) || "new" in (v as object) || "changed" in (v as object))) {
          const c = v as { old?: unknown; new?: unknown; changed?: boolean };
          return (
            <React.Fragment key={field}>
              <dt>{field}</dt>
              <dd>{c.changed ? "changed (not shown)" : <>{"old" in c && <del>{show(c.old)}</del>} {show(c.new)}</>}</dd>
            </React.Fragment>
          );
        }
        return <React.Fragment key={field}><dt>{field}</dt><dd>{show(v)}</dd></React.Fragment>;
      })}
    </dl>
  );
}

function show(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}
