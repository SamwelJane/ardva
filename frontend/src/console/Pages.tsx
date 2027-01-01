// Overview, modules, reports, people and administration of the Ardva console. Every figure is counted by the server now.
import { useState } from "react";
import { api } from "../api/client";
import { DataTable } from "../components/DataTable";
import { Banner, Button, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { Link } from "../lib/router";
import { KIND, STATUS, words } from "../lib/requestWords";
import { formatDateTime, useApi } from "../lib/useApi";
import { OwnPassword, useStaff } from "./Console";
import { ROLE, type Role } from "./types";
import { RequestTable } from "./Requests";
import type { CompanyRow, Event, ReqRow } from "./types";
import { useTry } from "../lib/useTry";

type Look = { companies: number; demo_companies: number; by_status: Record<string, number>; onboarding: { id: string; name: string }[]; sites: number; people: number; modules: number; formats: number; books: number;
  counts: Record<"requests_new" | "requests_waiting" | "requests_late" | "adaptations_draft" | "adaptations_with_company" | "agreements_active" | "library_in_review", number>;
  agreements_ending: { id: string; number: string; title: string; ends_on: string; tenant_id: string; company: string }[]; requests: ReqRow[]; events: Event[] };
const Fig = ({ label, n, to, tone }: { label: string; n: number | string; to?: string; tone?: string }) => { const x = <><span className="figure-label">{label}</span><p className={`tile-value${tone ? ` ${tone}` : ""}`}>{n}</p></>; return to ? <Link className="figure" to={to}>{x}</Link> : <div className="figure">{x}</div>; };

export function Overview() {
  const o = useApi<Look>("/platform/v1/overview");
  const staff = useStaff();
  if (!o.data) return o.error ? <ErrorBanner error={o.error} /> : <Loading />;
  const d = o.data, c = d.counts;
  return <><PageHeader title="Overview" intro={d.demo_companies ? `Demonstration companies (${d.demo_companies}) are left out of these figures.` : undefined} />
    <h2>Waiting for Ardva</h2><div className="figures"><Fig label="New requests" n={c.requests_new} to="/console/requests" /><Fig label="Requests to act on" n={c.requests_waiting} to="/console/requests" /><Fig label="Requests past their date" n={c.requests_late} to="/console/requests" /><Fig label="Adaptations being prepared" n={c.adaptations_draft} to="/console/adaptations" />
      <Fig label="Adaptations with companies" n={c.adaptations_with_company} to="/console/adaptations" /><Fig label="Library versions to review" n={c.library_in_review} to="/console/library" /></div>
    <section className="card"><div className="card-head"><h2>Open requests</h2><Link to="/console/requests">All requests</Link></div><RequestTable rows={d.requests} /></section>
    <h2>Companies</h2><div className="figures"><Fig label="Companies" n={d.companies} to="/console/companies" /><Fig label="Active" n={d.by_status.active} /><Fig label="Suspended" n={d.by_status.suspended} /><Fig label="Being set up" n={d.onboarding.length} /><Fig label="Active sites" n={d.sites} /><Fig label="People with an account" n={d.people} /><Fig label="Modules switched on" n={d.modules} to="/console/modules" /><Fig label="Agreements in force" n={c.agreements_active} /></div>
    <div className="home-grid"><section className="card"><h2>Lately</h2><Events rows={d.events} /></section><div className="stack">
      <section className="card"><h2>Being set up</h2>{d.onboarding.length ? <ul>{d.onboarding.map((x) => <li key={x.id}><Link to={`/console/companies/${x.id}`}>{x.name}</Link> <span className="hint">nobody has signed in yet</span></li>)}</ul> : <p className="hint">None.</p>}</section>
      <section className="card"><h2>Agreements that end within 60 days</h2>{d.agreements_ending.length ? <ul>{d.agreements_ending.map((x) => <li key={x.id}><Link to={`/console/companies/${x.tenant_id}?tab=agreements`}>{x.company}</Link>: {x.number}, {x.ends_on}</li>)}</ul> : <p className="hint">None.</p>}</section>
      {staff.role === "consultant" && <p className="hint">You see only the companies you are assigned to.</p>}</div></div></>;
}

function Events({ rows }: { rows: Event[] }) {
  return rows.length ? <DataTable quiet pageSize={100} label="Events" rows={rows} rowKey={(e) => String(e.id)} columns={[{ key: "t", label: "When", cell: (e) => formatDateTime(e.occurred_at) }, { key: "w", label: "What", cell: (e) => <>{words(e.action)}<div className="hint">{[e.company, e.target].filter(Boolean).join(" · ")}</div></> }, { key: "b", label: "By", cell: (e) => e.actor }]} /> : <p className="hint">Nothing yet.</p>;
}

type Use = { modules: { code: string; name: string; description: string }[]; companies: { id: string; name: string; is_demo: boolean; modules: Record<string, { on: boolean; allowed: boolean; until: string | null }> }[] };
export function ModulesPage() {
  const u = useApi<Use>("/platform/v1/module-use");
  if (!u.data) return u.error ? <ErrorBanner error={u.error} /> : <Loading />;
  const d = u.data;
  return <><PageHeader title="Modules" intro="Which company uses which module. The company switches them; its page here holds what the agreement covers." />
    {d.companies.length === 0 ? <Empty title="No companies" /> : <div className="table-scroll"><table className="table"><thead><tr><th scope="col">Company</th>{d.modules.map((m) => <th key={m.code} scope="col" title={m.description}>{m.name}</th>)}</tr></thead>
      <tbody>{d.companies.map((c) => <tr key={c.id}><th scope="row"><Link to={`/console/companies/${c.id}?tab=modules`}>{c.name}</Link>{c.is_demo && <div className="hint">Demo</div>}</th>{d.modules.map((m) => { const x = c.modules[m.code]; return <td key={m.code}><Chip tone={x?.on ? "good" : "neutral"}>{x?.on ? "On" : "Off"}</Chip>{x && !x.allowed && <div className="hint">not in the agreement</div>}{x?.until && <div className="hint">until {x.until}</div>}</td>; })}</tr>)}</tbody>
      <tfoot><tr><th scope="row">Companies using it</th>{d.modules.map((m) => <td key={m.code}>{d.companies.filter((c) => c.modules[m.code]?.on).length}</td>)}</tr></tfoot></table></div>}</>;
}

type Rep = { requests: number; requests_by_status: Record<string, number>; requests_by_kind: Record<string, number>; requests_by_company: Record<string, number>; adaptations: number; adaptations_approved: number; approved_first_time: number; adaptations_refused: number; median_days_with_company: number | null;
  library: { id: string; name: string; companies: number; formats: number }[]; companies: CompanyRow[] };
export function Reports() {
  const r = useApi<Rep>("/platform/v1/reports");
  if (!r.data) return r.error ? <ErrorBanner error={r.error} /> : <Loading />;
  const d = r.data;
  const Count = ({ title, rows, name }: { title: string; rows: Record<string, number>; name: (k: string) => string }) => <section className="card"><h2>{title}</h2>{Object.keys(rows).length ? <dl className="facts">{Object.entries(rows).sort((a, b) => b[1] - a[1]).flatMap(([k, n]) => [<dt key={`${k}t`}>{name(k)}</dt>, <dd key={`${k}d`}>{n}</dd>])}</dl> : <p className="hint">Nothing to count yet.</p>}</section>;
  const csv = () => { const head = ["Code", "Company", "Status", "Sites", "People", "Modules", "Logbook formats", "Open logbooks", "Last sign-in"]; const cell = (v: unknown) => { const s = String(v ?? ""); return `"${(/^[=+\-@]/.test(s) ? `'${s}` : s).replaceAll('"', '""')}"`; };
    const text = [head, ...d.companies.map((c) => [c.code, c.name, c.status, c.sites, c.people, c.modules, c.formats, c.books, c.last_sign_in])].map((x) => x.map(cell).join(",")).join("\r\n");
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob(["\ufeff", text], { type: "text/csv" })); a.download = "companies.csv"; a.click(); URL.revokeObjectURL(a.href); };
  return <><PageHeader title="Reports" intro="Counted now from the console's own records." actions={<Button icon="download" onClick={csv}>Companies as a table file</Button>} />
    <div className="figures"><Fig label="Requests" n={d.requests} /><Fig label="Adaptations" n={d.adaptations} /><Fig label="Approved by companies" n={d.adaptations_approved} /><Fig label="Approved the first time" n={d.approved_first_time} /><Fig label="Sent back" n={d.adaptations_refused} /><Fig label="Days with the company (middle value)" n={d.median_days_with_company ?? "—"} /></div>
    <div className="help-grid"><Count title="Requests by status" rows={d.requests_by_status} name={(k) => STATUS[k]?.[0] ?? k} /><Count title="Requests by kind" rows={d.requests_by_kind} name={(k) => KIND[k] ?? k} /><Count title="Requests by company" rows={d.requests_by_company} name={(k) => k} /></div>
    <section className="card"><h2>Standard logbooks in use</h2>{d.library.length ? <DataTable label="Standard logbooks in use" rows={d.library} rowKey={(l) => l.id} columns={[{ key: "i", label: "No.", cell: (l) => l.id }, { key: "n", label: "Logbook", sort: (l) => l.name, cell: (l) => <Link to={`/console/library/${l.id}`}>{l.name}</Link> }, { key: "c", label: "Companies", sort: (l) => l.companies, cell: (l) => l.companies }]} /> : <p className="hint">None yet.</p>}</section></>;
}

type Member = { id: string; email: string; full_name: string; role: Role; status: "active" | "locked" | "disabled"; mfa_enabled: boolean; must_change_password: boolean; last_sign_in: string | null; companies: number; row_version: number };
type Made = { temporary_password: string; authenticator: string };
const ROLES = (Object.keys(ROLE) as Role[]).map((value) => ({ value, label: ROLE[value] }));
const MAY: Record<Role, string> = { super_admin: "Everything, including staff accounts", operations: "Companies, agreements, modules, consultants, library and requests", templates: "The library, requests and adaptations", support: "Reads; writes messages on requests", consultant: "Requests and adaptations of the companies assigned" };
export function StaffPage() {
  const p = useApi<{ staff: Member[]; may_change: boolean; me: string }>("/platform/v1/staff");
  const [f, setF] = useState<{ id?: string; email: string; full_name: string; role: Role; status: string; reason: string; row_version?: number } | null>(null);
  const [made, setMade] = useState<(Made & { who: string }) | null>(null);
  const [reset, setReset] = useState<Member | null>(null), [why, setWhy] = useState("");
  const go = useTry(p.reload);
  if (!p.data) return p.error ? <ErrorBanner error={p.error} /> : <Loading />;
  const d = p.data;
  return <><PageHeader title="People" intro="Ardva staff and what each role may do. Nobody changes their own role." actions={d.may_change && <Button variant="primary" icon="plus" onClick={() => setF({ email: "", full_name: "", role: "consultant", status: "active", reason: "" })}>Add somebody</Button>} />
    <DataTable label="Ardva staff" rows={d.staff} rowKey={(s) => s.id} columns={[{ key: "n", label: "Name", sort: (s) => s.full_name, cell: (s) => <>{s.full_name}<div className="hint">{s.email}</div></> }, { key: "r", label: "Role", sort: (s) => s.role, cell: (s) => <>{ROLE[s.role]}<div className="hint">{MAY[s.role]}</div></> },
      { key: "c", label: "Companies", cell: (s) => (s.role === "consultant" ? s.companies : "All") }, { key: "s", label: "Status", cell: (s) => <Chip tone={s.status === "active" ? "good" : s.status === "locked" ? "bad" : "neutral"}>{s.must_change_password && s.status === "active" ? "Has not signed in" : words(s.status)}</Chip> }, { key: "l", label: "Last sign-in", cell: (s) => (s.last_sign_in ? formatDateTime(s.last_sign_in) : "Never") },
      { key: "a", label: "", cell: (s) => d.may_change && s.id !== d.me && <div className="action-row"><Button onClick={() => setF({ id: s.id, email: s.email, full_name: s.full_name, role: s.role, status: s.status === "disabled" ? "disabled" : "active", reason: "", row_version: s.row_version })}>Change</Button>{s.status !== "disabled" && <Button onClick={() => { setWhy(""); setReset(s); }}>Reset sign-in</Button>}</div> }]} />
    <Dialog open={!!f} title={f?.id ? `Change ${f.full_name}` : "Add somebody"} onClose={() => setF(null)} footer={<><Button onClick={() => setF(null)}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={!f?.full_name || !f.email || (!!f.id && f.reason.trim().length < 3)} onClick={async () => { const x = f!; if (await go.run(async () => {
      if (x.id) await api.patch(`/platform/v1/staff/${x.id}`, { full_name: x.full_name, role: x.role, status: x.status, reason: x.reason, row_version: x.row_version }); else setMade({ ...await api.post<Made>("/platform/v1/staff", { email: x.email, full_name: x.full_name, role: x.role }), who: x.full_name }); })) setF(null); }}>Save</Button></>}>
      {f && <><ErrorBanner error={go.error} />{!f.id && <TextField label="E-mail" type="email" value={f.email} onChange={(v) => setF({ ...f, email: v })} />}<TextField label="Full name" value={f.full_name} onChange={(v) => setF({ ...f, full_name: v })} /><SelectField label="Role" value={f.role} options={ROLES} hint={MAY[f.role]} onChange={(v) => setF({ ...f, role: v as Role })} />
        {f.id && <><SelectField label="Account" value={f.status} options={[{ value: "active", label: "Active" }, { value: "disabled", label: "Disabled" }]} onChange={(v) => setF({ ...f, status: v })} /><TextField label="Reason" value={f.reason} onChange={(v) => setF({ ...f, reason: v })} /></>}</>}</Dialog>
    <Dialog open={!!reset} title={`Reset the sign-in of ${reset?.full_name ?? ""}`} onClose={() => setReset(null)} footer={<><Button onClick={() => setReset(null)}>Cancel</Button><Button variant="danger" busy={go.busy} disabled={why.trim().length < 3} onClick={async () => { const s = reset!; if (await go.run(async () => setMade({ ...await api.post<Made>(`/platform/v1/staff/${s.id}/reset`, { reason: why }), who: s.full_name }))) setReset(null); }}>Reset</Button></>}>
      <ErrorBanner error={go.error} /><p>The old password and authenticator stop working at once.</p><TextField label="Reason" value={why} onChange={setWhy} /></Dialog>
    <Dialog open={!!made} title={`First sign-in of ${made?.who ?? ""}`} onClose={() => setMade(null)} footer={<Button variant="primary" onClick={() => setMade(null)}>I have passed them on</Button>}>{made && <><Banner tone="warning">These are shown only now. Give them to {made.who} in two separate ways.</Banner><p>First password:</p><p className="secret">{made.temporary_password}</p><p>For the authenticator app:</p><p className="secret">{made.authenticator}</p></>}</Dialog></>;
}

export function Administration() {
  const staff = useStaff();
  const [before, setBefore] = useState<number | null>(null), [done, setDone] = useState(false);
  const ev = useApi<Event[]>(`/platform/v1/events${before ? `?before_id=${before}` : ""}`);
  return <><PageHeader title="Administration" intro="Your own account, and everything Ardva staff did in the console. The list cannot be changed." />
    <section className="card"><h2>Your password</h2><p className="hint">{staff.email}</p>{done && <Banner tone="success">The password is changed. Your other sessions have ended.</Banner>}<OwnPassword onDone={() => setDone(true)} /></section>
    <section className="card"><h2>Events</h2><ErrorBanner error={ev.error} />{!ev.data ? <Loading /> : <><Events rows={ev.data} /><div className="action-row">{before && <Button onClick={() => setBefore(null)}>Newest</Button>}{ev.data.length === 100 && <Button onClick={() => setBefore(ev.data![99].id)}>Older</Button>}</div></>}</section></>;
}
