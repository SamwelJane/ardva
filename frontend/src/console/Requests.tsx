// Logbook requests as Ardva works on them: the queue, and one request with its steps, messages and adaptations.
import { useState } from "react";
import { api } from "../api/client";
import { DataTable } from "../components/DataTable";
import { ReasonDialog } from "../components/ReasonDialog";
import { Talk } from "../components/Talk";
import { Button, Checkbox, Chip, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { Link, useRouter } from "../lib/router";
import { ADAPT, KEEPING, KIND, PRIORITY, StatusChip } from "../lib/requestWords";
import { formatDateTime, useApi } from "../lib/useApi";
import type { AdaptRow, Req, ReqRow } from "./types";
import { useTry } from "../lib/useTry";

const today = () => new Date().toISOString().slice(0, 10);

export function RequestTable({ rows, company = true }: { rows: ReqRow[]; company?: boolean }) {
  if (!rows.length) return <Empty title="No requests" />;
  return <DataTable label="Logbook requests" rows={rows} rowKey={(r) => r.id} rowClass={(r) => (r.due_on && r.due_on < today() && !["approved", "rejected", "completed"].includes(r.status) ? "row-late" : undefined)} columns={[
    { key: "n", label: "Number", sort: (r) => r.number, cell: (r) => <Link to={`/console/requests/${r.id}`}>{r.number}</Link> },
    { key: "t", label: "What is asked", cell: (r) => <>{r.title}<div className="hint">{KIND[r.kind]}{r.template_code && ` · ${r.template_code}`}</div></> },
    ...(company ? [{ key: "c", label: "Company", sort: (r: ReqRow) => r.company, cell: (r: ReqRow) => <>{r.company}<div className="hint">{[r.site, r.department].filter(Boolean).join(" · ")}</div></> }] : []),
    { key: "p", label: "Priority", sort: (r) => ["urgent", "high", "normal", "low"].indexOf(r.priority), cell: (r) => (["urgent", "high"].includes(r.priority) ? <Chip tone="bad">{PRIORITY[r.priority]}</Chip> : PRIORITY[r.priority]) },
    { key: "s", label: "Status", sort: (r) => r.status, cell: (r) => <StatusChip s={r.status} /> },
    { key: "a", label: "Given to", sort: (r) => r.assigned_to_name, cell: (r) => r.assigned_to_name ?? "Nobody" },
    { key: "d", label: "Due", sort: (r) => r.due_on, cell: (r) => r.due_on ?? "—" }, { key: "w", label: "Sent", sort: (r) => r.submitted_at, cell: (r) => formatDateTime(r.submitted_at) }]} />;
}

export function Requests() {
  const [all, setAll] = useState(false);
  const list = useApi<ReqRow[]>(`/platform/v1/requests?open_only=${!all}`);
  return <><PageHeader title="Logbook requests" intro="What companies ask for. The most urgent and the oldest come first." actions={<Link to="/console/adaptations" className="btn btn-secondary">All adaptations</Link>} />
    <ErrorBanner error={list.error} /><Checkbox label="Also show the finished ones" checked={all} onChange={setAll} />{list.data ? <RequestTable rows={list.data} /> : <Loading />}</>;
}

const NEXT: Record<string, { to: string; label: string; primary?: boolean; ask?: boolean }[]> = {
  submitted: [{ to: "received", label: "Confirm receipt", primary: true }], received: [{ to: "under_review", label: "Start the review", primary: true }],
  under_review: [{ to: "accepted", label: "Accept", primary: true }, { to: "info_requested", label: "Ask for more", ask: true }, { to: "rejected", label: "Refuse", ask: true }],
  accepted: [{ to: "in_development", label: "Start the work", primary: true }], in_development: [{ to: "info_requested", label: "Ask for more", ask: true }], approved: [{ to: "completed", label: "Close the request", primary: true }] };

export function RequestPage({ id }: { id: string }) {
  const r = useApi<Req>(`/platform/v1/requests/${id}`);
  const names = useApi<{ id: string; full_name: string }[]>("/platform/v1/staff-names");
  const { navigate } = useRouter();
  const [asking, setAsking] = useState<{ to: string; label: string } | null>(null);
  const go = useTry(r.reload);
  const [plan, setPlan] = useState<{ assigned_to: string; due_on: string } | null>(null);
  if (!r.data) return r.error ? <ErrorBanner error={r.error} /> : <Loading />;
  const q = r.data, p = plan ?? { assigned_to: q.assigned_to ?? "", due_on: q.due_on ?? "" };
  const step = (status: string, message: string | null) => api.post(`/platform/v1/requests/${id}/status`, { status, message, row_version: q.row_version });
  const open = q.adaptations.find((a) => a.status === "draft" || a.status === "submitted");
  const start = () => go.run(async () => { const o = await api.post<{ id: string }>("/platform/v1/adaptations", { tenant_id: q.tenant_id, request_id: id }); navigate(`/console/adaptations/${o.id}`); }, false);
  return <><PageHeader title={`${q.number} ${q.title}`} status={<StatusChip s={q.status} />} crumbs={[{ label: "Logbook requests", to: "/console/requests" }]} intro={<><Link to={`/console/companies/${q.tenant_id}`}>{q.company}</Link>{[q.site, q.department].filter(Boolean).map((x) => ` · ${x}`)}</>}
      actions={q.may_work && <>{(NEXT[q.status] ?? []).map((n) => <Button key={n.to} variant={n.primary ? "primary" : "secondary"} busy={go.busy} onClick={() => (n.ask ? setAsking(n) : void go.run(() => step(n.to, null)))}>{n.label}</Button>)}
        {open ? <Link className="btn btn-primary" to={`/console/adaptations/${open.id}`}>Open the adaptation</Link> : q.status === "in_development" && <Button variant="primary" busy={go.busy} onClick={() => void start()}>Prepare the logbook</Button>}</>} />
    <ErrorBanner error={go.error} />
    <div className="home-grid"><div className="stack">
      <section className="card"><h2>The request</h2><dl className="facts">
        {[["Kind", KIND[q.kind]], ["Asked by", q.requested_by_name], ["Sent", formatDateTime(q.submitted_at)], ["Needed by", q.needed_by], ["Priority", PRIORITY[q.priority]], ["Logbook in use", q.template_code], ["From the library", q.library_id], ["Procedure", q.procedure], ["Kept", KEEPING[q.keeping]]]
          .filter(([, v]) => v).flatMap(([k, v]) => [<dt key={`${k}t`}>{k}</dt>, <dd key={`${k}d`}>{v}</dd>])}</dl>
        {[["Description", q.description], ["Reason", q.reason], ["What should change", q.proposed], ["Why it matters to the company", q.justification]].filter(([, v]) => v).map(([k, v]) => <div key={k}><h3>{k}</h3><p className="pre">{v}</p></div>)}
        {q.files.length > 0 && <><h3>Files</h3><ul>{q.files.map((f) => <li key={f.id}><a href={`/platform/v1/requests/${id}/files/${f.id}`}>{f.name}</a></li>)}</ul></>}</section>
      <Talk events={q.events} mine="ardva" notes onSay={async (message, internal) => { await api.post(`/platform/v1/requests/${id}/messages`, { message, internal }); await r.reload(); }} /></div>
      <div className="stack">{q.may_work && <section className="card"><h2>Plan</h2><SelectField label="Given to" value={p.assigned_to} options={[{ value: "", label: "Nobody" }, ...(names.data ?? []).map((n) => ({ value: n.id, label: n.full_name }))]} onChange={(v) => setPlan({ ...p, assigned_to: v })} />
          <TextField label="Due" type="date" value={p.due_on} onChange={(v) => setPlan({ ...p, due_on: v })} />
          <Button busy={go.busy} disabled={!plan} onClick={() => void go.run(async () => { await api.post(`/platform/v1/requests/${id}/plan`, { assigned_to: p.assigned_to || null, due_on: p.due_on || null, row_version: q.row_version }); setPlan(null); })}>Save the plan</Button></section>}
        <section className="card"><h2>Adaptations</h2>{q.adaptations.length === 0 ? <p className="hint">None yet. The logbook is prepared once the request is in development.</p> : <AdaptList rows={q.adaptations} />}</section></div></div>
    <ReasonDialog open={!!asking} title={asking?.label ?? ""} action={asking?.label} tone={asking?.to === "rejected" ? "danger" : "primary"} onClose={() => setAsking(null)} onConfirm={async (m) => { await step(asking!.to, m); setAsking(null); await r.reload(); }}><p>The company reads what you write here.</p></ReasonDialog></>;
}

export function AdaptList({ rows, company }: { rows: AdaptRow[]; company?: boolean }) {
  return <DataTable quiet label="Adaptations" rows={rows} rowKey={(a) => a.id} columns={[
    { key: "n", label: "Logbook", sort: (a) => a.name, cell: (a) => <><Link to={`/console/adaptations/${a.id}`}>{a.name}</Link><div className="hint">Round {a.round}{a.request_number && ` · ${a.request_number}`}{a.library_id && ` · library ${a.library_id}`}</div></> },
    ...(company ? [{ key: "c", label: "Company", sort: (a: AdaptRow) => a.company, cell: (a: AdaptRow) => a.company }] : []),
    { key: "s", label: "Status", sort: (a) => a.status, cell: (a) => <><StatusChip s={a.status} of={ADAPT} />{a.decided_reason && <div className="hint">{a.decided_reason}</div>}{a.approved_version && <div className="hint">{a.approved_version}</div>}</> },
    { key: "b", label: "Prepared by", cell: (a) => <>{a.created_by_name}<div className="hint">{formatDateTime(a.submitted_at ?? a.created_at)}</div></> }]} />;
}
