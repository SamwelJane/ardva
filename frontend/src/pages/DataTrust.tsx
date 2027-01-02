// Whether the figures can be trusted: checks that list the records weakening a KPI, each source of data with its owner and
// age, how imports and messages are doing, and which periods have their numbered report.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { DataTable } from "../components/DataTable";
import { monthLabel } from "../components/MonthChart";
import { Banner, Button, Chip, Dialog, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { Download, RecordList, type RecordRef } from "../lib/analytics";
import { formatDate } from "../lib/dates";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

type Check = { key: string; title: string; why: string; kpis: string[]; count: number; records: RecordRef[] };
type SourceRow = { source: string; name: string; link: string; kpis: string[]; last_change: string | null; state: "off" | "empty" | "not_agreed" | "fresh" | "stale"; tables: { name: string; last_change: string | null }[];
                   owner: string | null; owner_id: string | null; max_age_days: number | null; note: string | null; version: number | null; agreed_at: string | null; agreed_by: string | null };
type Sources = { sources: SourceRow[]; names: Record<string, string>; people: { id: string; full_name: string; job_title: string | null }[] };
const STATE = { fresh: ["Up to date", "good"], stale: ["Older than agreed", "warn"], not_agreed: ["No limit agreed", "neutral"], empty: ["No records yet", "neutral"], off: ["Module off", "neutral"] } as const;
const Kpis = ({ ids, names }: { ids: string[]; names: Record<string, string> }) => <>{ids.map((k, i) => <span key={k}>{i ? "; " : ""}<Link to={`/analytics/kpis/${k}`}>{names[k]}</Link></span>)}</>;

export function DataQualityPage() {
  const { path, navigate } = useRouter();
  const tab = new URLSearchParams(path.split("?")[1] ?? "").get("tab") === "sources" ? "sources" : "checks";
  return <>
    <PageHeader title="Data quality and sources" intro="What weakens the figures, and where they come from. A check lists records; it never corrects one." />
    <div className="tabs" role="tablist" aria-label="Data quality">{([["checks", "Checks"], ["sources", "Sources"]] as const).map(([k, l]) =>
      <button key={k} role="tab" aria-selected={tab === k} onClick={() => navigate(`/modules/analytics/data-quality${k === "sources" ? "?tab=sources" : ""}`)}>{l}</button>)}</div>
    {tab === "checks" ? <Checks /> : <SourceList />}
  </>;
}

function Checks() {
  const { me } = useSession();
  const r = useApi<{ checks: Check[]; names: Record<string, string>; since: string; calculated_at: string }>("/api/v1/analytics/data/quality");
  if (!r.data) return r.error ? <ErrorBanner error={r.error} /> : <Loading />;
  const found = r.data.checks.filter((c) => c.count > 0), clear = r.data.checks.filter((c) => c.count === 0);
  return <>
    <p className="hint fresh">Checked {formatDateTime(r.data.calculated_at, me.tenant.time_zone)}, for records since {formatDate(r.data.since, me.tenant.time_zone)}.</p>
    <p role="status">{found.length} of {r.data.checks.length} checks found something.</p>
    {found.map((c) => <section key={c.key} className="card check-card"><h2>{c.title} <Chip tone="warn">{c.count}</Chip></h2><p>{c.why}{c.kpis.length > 0 && <> Affects <Kpis ids={c.kpis} names={r.data!.names} />.</>}</p>
      <details><summary>{c.count > c.records.length ? `The first ${c.records.length}` : "The records"}</summary>{c.key === "month_end"
        ? <ul className="plain">{c.records.map((x) => <li key={x.rid}><strong>{monthLabel(x.ref)}</strong> <span className="hint">{x.detail}</span></li>)}</ul> : <RecordList records={c.records} />}</details></section>)}
    {clear.length > 0 && <section className="card"><h2>Nothing found</h2><ul className="plain">{clear.map((c) => <li key={c.key}><Chip tone="good">None</Chip> {c.title}</li>)}</ul></section>}
  </>;
}

function SourceList() {
  const { me } = useSession();
  const can = useCan();
  const r = useApi<Sources>("/api/v1/analytics/data/sources");
  const [on, setOn] = useState<SourceRow | null>(null);
  const [form, setForm] = useState({ owner_id: "", max_age_days: "", note: "", reason: "" });
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  if (!r.data) return r.error ? <ErrorBanner error={r.error} /> : <Loading />;
  const tz = me.tenant.time_zone;
  const save = async () => {
    setBusy(true); setError(null);
    try { await api.post(`/api/v1/analytics/data/sources/${on!.source}`, { ...form, max_age_days: form.max_age_days ? Number(form.max_age_days) : null, note: form.note || null }); setNotice(`${on!.name}: saved.`); setOn(null); void r.reload(); }
    catch (e) { setError(e as ApiError); } finally { setBusy(false); }
  };
  return <>
    {notice && <Banner tone="success">{notice}</Banner>}
    <p className="hint fresh">The figures are worked out from these records each time a page opens. "Last change" is the last entry in the audit trail for the tables a KPI reads.</p>
    <DataTable<SourceRow> label="Sources of data" find={(s) => [s.name, s.owner, s.note, STATE[s.state][0]]} rows={r.data.sources} rowKey={(s) => s.source} columns={[
      { key: "name", label: "Source", className: "col-title", sort: (s) => s.name, cell: (s) => <><Link to={s.link}>{s.name}</Link>{s.note && <div className="hint">{s.note}</div>}
        <details><summary>{s.kpis.length} {s.kpis.length === 1 ? "KPI" : "KPIs"}, {s.tables.length} {s.tables.length === 1 ? "table" : "tables"}</summary><p><Kpis ids={s.kpis} names={r.data!.names} /></p><ul className="plain">{s.tables.map((t) => <li key={t.name}><code>{t.name}</code> <span className="hint">{t.last_change ? formatDateTime(t.last_change, tz) : "no change recorded"}</span></li>)}</ul></details></> },
      { key: "last", label: "Last change", sort: (s) => s.last_change, cell: (s) => (s.last_change ? formatDateTime(s.last_change, tz) : <span className="hint">None</span>) },
      { key: "state", label: "State", sort: (s) => STATE[s.state][0], cell: (s) => <><Chip tone={STATE[s.state][1]}>{STATE[s.state][0]}</Chip>{s.max_age_days && <div className="hint">Agreed: within {s.max_age_days} days</div>}</> },
      { key: "owner", label: "Data owner", sort: (s) => s.owner, cell: (s) => (s.owner ? <>{s.owner}<div className="hint">Agreed {formatDate(s.agreed_at!, tz)} by {s.agreed_by}</div></> : <span className="hint">None agreed</span>) },
      ...(can("system.manage") ? [{ key: "do", label: "", className: "nowrap", cell: (s: SourceRow) => <Button aria-label={`Set the owner of ${s.name}`} onClick={() => { setError(null); setNotice(""); setForm({ owner_id: s.owner_id ?? "", max_age_days: s.max_age_days?.toString() ?? "", note: s.note ?? "", reason: "" }); setOn(s); }}>Set the owner</Button> }] : [])]} />
    <Dialog open={on !== null} title={`Data owner: ${on?.name ?? ""}`} onClose={() => setOn(null)} footer={<><Button onClick={() => setOn(null)}>Cancel</Button><Button variant="primary" busy={busy} disabled={!form.owner_id || form.reason.trim().length < 10} onClick={() => void save()}>Save</Button></>}>
      <ErrorBanner error={error} />
      <SelectField find label="Owner" value={form.owner_id} onChange={(owner_id) => setForm({ ...form, owner_id })} options={[{ value: "", label: "Choose" }, ...r.data.people.map((p) => ({ value: p.id, label: p.job_title ? `${p.full_name}, ${p.job_title}` : p.full_name }))]} />
      <TextField label="A change is expected at least every (days, optional)" type="number" min={1} value={form.max_age_days} onChange={(max_age_days) => setForm({ ...form, max_age_days })} />
      <TextArea label="Note (optional)" value={form.note} onChange={(note) => setForm({ ...form, note })} hint="Where the records are first made, for example on paper or in another system." />
      <TextArea label="Reason" value={form.reason} onChange={(reason) => setForm({ ...form, reason })} /></Dialog>
  </>;
}

type Load = { id: string; number: string; file_name: string; rows_total: number; rows_rejected: number };
type Operations = { can_import: boolean; imports: (Load & { source: string; rows_imported: number; imported_at: string; imported_by_name: string })[]; runs: (Load & { kind: string; source_system: string; status: string; created_at: string; loaded_at: string | null })[];
  messages: { channel: string; name: string; pending: number; dead: number; sent_30_days: number; last_sent_at: string | null; oldest_pending_at: string | null }[] | null;
  dead: { id: string; name: string; event: string; attempts: number; last_error: string | null; created_at: string }[] | null; keys: { name: string; prefix: string; expires_on: string; last_used_at: string | null; usable: boolean; days_left: number }[] | null };
const words = (s: string) => s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

export function DataOperationsPage() {
  const { me } = useSession();
  const tz = me.tenant.time_zone;
  const r = useApi<Operations>("/api/v1/analytics/data/operations");
  const d = r.data;
  return <>
    <PageHeader title="Data operations" intro="How imports, loads of old data, messages to other systems and API keys are doing." actions={d?.can_import && <Link to="/modules/analytics/imports?new=1" className="btn btn-primary">Import a file</Link>} />
    {!d ? r.error ? <ErrorBanner error={r.error} /> : <Loading /> : <>
      <section className="card"><h2>Imported files</h2>
        {d.imports.length === 0 ? <p className="hint">No file has been imported.</p> : <>
          <p className="hint">To correct rejected rows: download them, correct the column named in the reason, and import the file again. Rows already in the system are refused, so nothing is entered twice.</p>
          <DataTable label="Imported files" rows={d.imports} rowKey={(x) => x.id} columns={[
            { key: "number", label: "Number", className: "col-id", cell: (x) => <Link to={`/governance/imports/${x.id}`}>{x.number}</Link> }, { key: "file", label: "File", className: "col-title", cell: (x) => <>{x.file_name}<div className="hint">{words(x.source)}</div></> },
            { key: "rows", label: "Imported", cell: (x) => `${x.rows_imported} of ${x.rows_total}` }, { key: "rejected", label: "Rejected", cell: (x) => (x.rows_rejected ? <><Chip tone="warn">{x.rows_rejected}</Chip> <Download href={`/api/v1/analytics/data/imports/${x.id}/rejected`}>Rejected rows</Download></> : "None") },
            { key: "at", label: "When", cell: (x) => <>{formatDateTime(x.imported_at, tz)}<div className="hint">{x.imported_by_name}</div></> }]} /></>}</section>
      <section className="card"><h2>Loads of old data</h2>
        {d.runs.length === 0 ? <p className="hint">No old data has been loaded.</p> : <DataTable label="Loads of old data" rows={d.runs} rowKey={(x) => x.id} columns={[
          { key: "number", label: "Number", className: "col-id", cell: (x) => <Link to={`/governance/runs/${x.id}`}>{x.number}</Link> }, { key: "what", label: "Load", className: "col-title", cell: (x) => <>{words(x.kind)} from {x.source_system}<div className="hint">{x.file_name}</div></> },
          { key: "status", label: "Status", cell: (x) => <Chip tone={x.status === "loaded" ? "good" : /fail/.test(x.status) ? "bad" : "info"}>{words(x.status)}</Chip> }, { key: "rows", label: "Rows", cell: (x) => <>{x.rows_total}{x.rows_rejected > 0 && <div className="hint">{x.rows_rejected} rejected</div>}</> },
          { key: "at", label: "Prepared", cell: (x) => formatDateTime(x.created_at, tz) }]} />}</section>
      {d.messages && <section className="card"><h2>Messages to other systems</h2>
        {d.messages.length === 0 ? <p className="hint">No message has been sent yet.</p> : <DataTable label="Messages to other systems" rows={d.messages} rowKey={(x) => `${x.channel}-${x.name}`} columns={[
          { key: "name", label: "Receiver", className: "col-title", cell: (x) => <>{words(x.name)}<div className="hint">{words(x.channel)}</div></> }, { key: "sent", label: "Sent in 30 days", cell: (x) => x.sent_30_days },
          { key: "waiting", label: "Waiting", cell: (x) => (x.pending ? <>{x.pending}<div className="hint">since {formatDateTime(x.oldest_pending_at!, tz)}</div></> : "None") }, { key: "dead", label: "Given up", cell: (x) => (x.dead ? <Chip tone="bad">{x.dead}</Chip> : "None") },
          { key: "last", label: "Last sent", cell: (x) => (x.last_sent_at ? formatDateTime(x.last_sent_at, tz) : <span className="hint">Never</span>) }]} />}
        {d.dead!.length > 0 && <details><summary>Messages given up on ({d.dead!.length})</summary><ul className="plain">{d.dead!.map((m) => <li key={m.id}>{words(m.event.replace(/\./g, " "))} to {m.name}, {m.attempts} attempts: {m.last_error ?? "no answer"} <span className="hint">{formatDateTime(m.created_at, tz)}</span></li>)}</ul></details>}</section>}
      {d.keys && <section className="card"><h2>API keys</h2>
        {d.keys.length === 0 ? <p className="hint">No other system has a key.</p> : <DataTable label="API keys" rows={d.keys} rowKey={(x) => x.prefix} columns={[
          { key: "name", label: "Key", className: "col-title", cell: (x) => <>{x.name} <code>{x.prefix}</code></> }, { key: "used", label: "Last used", cell: (x) => (x.last_used_at ? formatDateTime(x.last_used_at, tz) : <span className="hint">Never</span>) },
          { key: "expires", label: "Expires", cell: (x) => <>{formatDate(x.expires_on)} {!x.usable ? <Chip tone="bad">Expired</Chip> : x.days_left <= 30 && <Chip tone="warn">{x.days_left} days left</Chip>}</> }]} />}
        <p className="card-more"><Link to="/modules/analytics/integrations">Set up integrations</Link></p></section>}</>}
  </>;
}

type Period = { period: string; report: { id: string; number: string; status: string; revision: number } | null };
export function ReportCalendar() {
  const r = useApi<{ months: Period[]; years: Period[] }>("/api/v1/analytics/report-calendar");
  if (!r.data) return r.error ? <ErrorBanner error={r.error} /> : null;
  const cell = (p: Period, label: string) => <li key={p.period}><span className="cal-month">{label}</span>{p.report
    ? <Link to={`/governance/reports/${p.report.id}`}>{p.report.number}<Chip tone={p.report.status === "approved" ? "good" : "info"}>{words(p.report.status)}</Chip></Link> : <Chip icon="dash">No report</Chip>}</li>;
  return <section className="card"><h2>Which periods have their report</h2><p className="hint">The monthly report for the last 12 complete months, and the annual report for the last complete year. Nothing is prepared by itself: a person prepares each one.</p>
    <ul className="calendar-strip">{r.data.years.map((y) => cell(y, `Year ${y.period}`))}{r.data.months.map((m) => cell(m, monthLabel(m.period)))}</ul></section>;
}
