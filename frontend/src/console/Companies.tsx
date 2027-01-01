// The companies and one company's page. A company that is not assigned to a consultant is not in the list at all.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { DataTable } from "../components/DataTable";
import { ReasonDialog } from "../components/ReasonDialog";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { Link, useRouter } from "../lib/router";
import { words } from "../lib/requestWords";
import { formatDateTime, useApi } from "../lib/useApi";
import { useStaff } from "./Console";
import { ROLE, type Role } from "./types";
import { AdaptList, RequestTable } from "./Requests";
import type { AdaptRow, CompanyRow, ReqRow } from "./types";
import { useTry } from "../lib/useTry";

const TONE = { active: "good", suspended: "warn", closed: "neutral" } as const;

export function Companies() {
  const list = useApi<CompanyRow[]>("/platform/v1/companies");
  const staff = useStaff();
  const [adding, setAdding] = useState(false);
  const may = staff.role === "super_admin" || staff.role === "operations";
  return <><PageHeader title="Companies" intro="How each company is set up. What a company records stays with the company." actions={may && <Button variant="primary" icon="plus" onClick={() => setAdding(true)}>Set up a company</Button>} />
    <ErrorBanner error={list.error} />
    {!list.data ? <Loading /> : list.data.length === 0 ? <Empty title="No companies">{staff.role === "consultant" ? "An operations administrator assigns you to a company." : "Set up the first one."}</Empty> :
      <DataTable label="Companies" rows={list.data} rowKey={(c) => c.id} columns={[
        { key: "n", label: "Company", sort: (c) => c.name, cell: (c) => <><Link to={`/console/companies/${c.id}`}>{c.name}</Link> {c.is_demo && <Chip tone="info">Demo</Chip>}<div className="hint">{c.code}</div></> },
        { key: "s", label: "Status", sort: (c) => c.status, cell: (c) => <Chip tone={TONE[c.status]}>{words(c.status)}</Chip> }, { key: "i", label: "Sites", sort: (c) => c.sites, cell: (c) => c.sites }, { key: "p", label: "People", sort: (c) => c.people, cell: (c) => c.people },
        { key: "m", label: "Modules on", sort: (c) => c.modules, cell: (c) => c.modules }, { key: "b", label: "Open logbooks", sort: (c) => c.books, cell: (c) => c.books },
        { key: "l", label: "Last sign-in", sort: (c) => c.last_sign_in, cell: (c) => (c.last_sign_in ? formatDateTime(c.last_sign_in) : "Nobody yet") }]} />}
    {adding && <SetUp onClose={() => { setAdding(false); void list.reload(); }} />}</>;
}

function SetUp({ onClose }: { onClose: () => void }) {
  const [f, setF] = useState({ code: "", name: "", hosting: "cloud", industry: "pharma", time_zone: "Africa/Nairobi", is_demo: false, admin_username: "", admin_full_name: "", admin_email: "" });
  const [made, setMade] = useState<{ admin_temporary_password: string } | null>(null);
  const go = useTry();
  const put = (k: string) => (v: string) => setF({ ...f, [k]: v });
  return <Dialog open title="Set up a company" wide onClose={onClose} footer={made ? <Button variant="primary" onClick={onClose}>Done</Button> : <><Button onClick={onClose}>Cancel</Button>
    <Button variant="primary" busy={go.busy} onClick={() => void go.run(async () => setMade(await api.post("/platform/v1/tenants", f)))}>Set up</Button></>}>
    {made ? <><Banner tone="success">{f.name} is set up.</Banner><p>Give this first password to {f.admin_full_name} by another way than e-mail. It is shown only now.</p><p className="secret">{made.admin_temporary_password}</p></> : <><ErrorBanner error={go.error} />
      <div className="form-grid"><TextField label="Name of the company" value={f.name} onChange={put("name")} /><TextField label="Company code" value={f.code} maxLength={20} onChange={(v) => put("code")(v.toUpperCase())} hint="People type it when they sign in. It does not change later." />
        <SelectField label="Hosting" value={f.hosting} options={[{ value: "cloud", label: "Cloud" }, { value: "on_premise", label: "On their own server" }]} onChange={put("hosting")} />
        <SelectField label="Industry" value={f.industry} options={[{ value: "pharma", label: "Pharmaceuticals" }, { value: "food", label: "Food" }]} onChange={put("industry")} /><TextField label="Time zone" value={f.time_zone} onChange={put("time_zone")} /></div>
      <h3>The company's first administrator</h3><div className="form-grid"><TextField label="Full name" value={f.admin_full_name} onChange={put("admin_full_name")} /><TextField label="User name" value={f.admin_username} onChange={put("admin_username")} /><TextField label="E-mail" type="email" value={f.admin_email} onChange={put("admin_email")} /></div>
      <Checkbox label="For demonstration only" checked={f.is_demo} onChange={(v) => setF({ ...f, is_demo: v })} /></>}</Dialog>;
}

type Right = { allowed: boolean; until: string | null; reason: string; agreement: string | null; agreement_id: string | null; updated_at: string; changed_by_name: string } | null;
type Agreement = { id: string; number: string; title: string; kind: string; starts_on: string; ends_on: string | null; signed_by_company: string; kept_at: string; notes: string; status: string; row_version: number; past_end: boolean };
type Helper = { id: string; staff_id: string; full_name: string; email: string; role: Role; purpose: string; starts_on: string; ends_on: string; in_force: boolean; active: boolean };
type Detail = CompanyRow & { may_manage: boolean; may_adapt: boolean; agreements: Agreement[]; consultants: Helper[]; requests: ReqRow[]; adaptations: AdaptRow[]; setup: {
  identity: Record<string, unknown> | null; settings_version: number | null; support_until: string | null; numbering: { key: string; pattern: string; scope: string }[];
  sites: { id: string; code: string; name: string; address: string | null; active: boolean; departments: number; books: number }[];
  departments: { id: string; code: string; name: string; site: string | null; parent: string | null; head: string | null; active: boolean; people: number; books: number; documents: number }[];
  modules: { code: string; name: string; enabled: boolean; changed_at: string | null; entitlement?: Right }[];
  accounts: { username: string; full_name: string; status: string; mfa: boolean; created_at: string; last_sign_in: string | null; roles: string[] }[];
  logbooks: { code: string; version_no: number; name: string; status: string; format_no: string | null; library_id: string | null; books: number; department: string | null; governed_by: string | null }[] } };

const TABS = ["Overview", "Sites", "Departments", "Modules", "Logbooks", "Accounts", "Agreements", "Consultants", "Activity"] as const;
const YesNo = ({ on }: { on: boolean }) => <Chip tone={on ? "good" : "neutral"}>{on ? "In use" : "Closed"}</Chip>;

export function CompanyPage({ id }: { id: string }) {
  const { path, navigate } = useRouter();
  const d = useApi<Detail>(`/platform/v1/companies/${id}`);
  const [changing, setChanging] = useState<string | null>(null);
  const tab = TABS.find((t) => t.toLowerCase() === new URLSearchParams(path.split("?")[1]).get("tab")) ?? "Overview";
  if (!d.data) return d.error ? <ErrorBanner error={d.error} /> : <Loading />;
  const c = d.data, s = c.setup, idn = (s.identity ?? {}) as Record<string, string>;
  const first = s.accounts.find((a) => a.roles.some((r) => /administrator/i.test(r)) && a.status === "active");
  return <><PageHeader title={c.name} status={<Chip tone={TONE[c.status]}>{words(c.status)}</Chip>} crumbs={[{ label: "Companies", to: "/console/companies" }]} intro={`${c.code} · ${c.hosting === "cloud" ? "Cloud" : "On their own server"} · ${c.time_zone}`}
      actions={c.may_manage && (c.status === "active" ? <Button onClick={() => setChanging("suspended")}>Suspend</Button> : c.status === "suspended" ? <><Button variant="primary" onClick={() => setChanging("active")}>Open again</Button><Button variant="danger" onClick={() => setChanging("closed")}>Close</Button></> : null)} />
    <div className="tabs" role="tablist" aria-label="Company">{TABS.map((t) => <button key={t} type="button" role="tab" aria-selected={t === tab} onClick={() => navigate(`/console/companies/${id}?tab=${t.toLowerCase()}`, { replace: true })}>{t}</button>)}</div>
    {tab === "Overview" && <><div className="figures">{[["Sites", s.sites.filter((x) => x.active).length], ["Departments", s.departments.filter((x) => x.active).length], ["Active accounts", s.accounts.filter((x) => x.status === "active").length], ["Modules on", s.modules.filter((x) => x.enabled).length], ["Open logbooks", s.logbooks.reduce((n, x) => n + x.books, 0)]]
        .map(([k, v]) => <div key={k} className="figure"><span className="figure-label">{k}</span><p className="tile-value">{v}</p></div>)}</div>
      <section className="card"><h2>Company details</h2>{!s.identity && <p className="hint">The company has not approved its details yet.</p>}<dl className="facts">{[["Legal name", idn.legal_name ?? c.name], ["Trading name", idn.trading_name], ["Registration no.", idn.registration_no], ["Registered address", idn.registered_address], ["Phone", idn.phone], ["E-mail", idn.email],
        ["Company administrator", first?.full_name], ["QMS settings", s.settings_version ? `Version ${s.settings_version}` : "Not approved yet"], ["Support access", s.support_until ? `Until ${formatDateTime(s.support_until)}` : "Not given"]]
        .filter(([, v]) => v).flatMap(([k, v]) => [<dt key={`${k}t`}>{k}</dt>, <dd key={`${k}d`}>{v}</dd>])}</dl></section>
      <section className="card"><h2>Open logbook requests</h2><RequestTable company={false} rows={c.requests.filter((r) => !["approved", "rejected", "completed"].includes(r.status))} /></section></>}
    {tab === "Sites" && (s.sites.length ? <DataTable label="Sites" rows={s.sites} rowKey={(x) => x.id} columns={[{ key: "c", label: "Code", cell: (x) => x.code }, { key: "n", label: "Site", cell: (x) => <>{x.name}<div className="hint">{x.address}</div></> },
      { key: "d", label: "Departments", cell: (x) => x.departments }, { key: "b", label: "Open logbooks", cell: (x) => x.books }, { key: "s", label: "Status", cell: (x) => <YesNo on={x.active} /> }]} /> : <Empty title="No sites yet">The company adds its sites itself.</Empty>)}
    {tab === "Departments" && (s.departments.length ? <DataTable label="Departments" rows={s.departments} rowKey={(x) => x.id} columns={[{ key: "c", label: "Code", sort: (x) => x.code, cell: (x) => x.code }, { key: "n", label: "Department", sort: (x) => x.name, cell: (x) => <>{x.name}{x.parent && <div className="hint">Part of {x.parent}</div>}</> },
      { key: "s", label: "Site", cell: (x) => x.site ?? "—" }, { key: "h", label: "Head", cell: (x) => x.head ?? "Not named" }, { key: "p", label: "People", cell: (x) => x.people }, { key: "b", label: "Open logbooks", cell: (x) => x.books }, { key: "d", label: "Documents", cell: (x) => x.documents }, { key: "a", label: "Status", cell: (x) => <YesNo on={x.active} /> }]} /> : <Empty title="No departments yet" />)}
    {tab === "Modules" && <Modules c={c} reload={d.reload} />}
    {tab === "Logbooks" && <Books c={c} />}
    {tab === "Accounts" && <DataTable label="Accounts" rows={s.accounts} rowKey={(x) => x.username} columns={[{ key: "n", label: "Name", sort: (x) => x.full_name, cell: (x) => <>{x.full_name}<div className="hint">{x.username}</div></> }, { key: "r", label: "Roles", cell: (x) => x.roles.join(", ") || "None" },
      { key: "s", label: "Status", sort: (x) => x.status, cell: (x) => <Chip tone={x.status === "active" ? "good" : x.status === "locked" ? "bad" : "neutral"}>{words(x.status)}</Chip> }, { key: "m", label: "Authenticator", cell: (x) => (x.mfa ? "Yes" : "No") }, { key: "l", label: "Last sign-in", sort: (x) => x.last_sign_in, cell: (x) => (x.last_sign_in ? formatDateTime(x.last_sign_in) : "Never") }]} />}
    {tab === "Agreements" && <Agreements c={c} reload={d.reload} />}
    {tab === "Consultants" && <Consultants c={c} reload={d.reload} />}
    {tab === "Activity" && <Activity id={id} />}
    <ReasonDialog open={!!changing} title={changing === "active" ? "Open the company again" : changing === "closed" ? "Close the company" : "Suspend the company"} action={changing === "active" ? "Open again" : changing === "closed" ? "Close" : "Suspend"} tone={changing === "active" ? "primary" : "danger"} onClose={() => setChanging(null)}
      onConfirm={async (reason) => { await api.post(`/platform/v1/tenants/${id}/status`, { status: changing, row_version: c.row_version, reason }); setChanging(null); await d.reload(); }}>{changing !== "active" && <p>Nobody in the company can sign in after this. Its records are kept.</p>}</ReasonDialog></>;
}

function Modules({ c, reload }: { c: Detail; reload: () => unknown }) {
  const [open, setOpen] = useState<Detail["setup"]["modules"][number] | null>(null);
  const [f, setF] = useState({ allowed: "yes", until: "", agreement_id: "", reason: "" });
  const go = useTry(reload);
  return <><p className="hint">The company's administrator switches modules on and off, with a signature. Here you set what the agreement covers. A module in use stays on, so nobody is locked out of their records.</p>
    <DataTable quiet label="Modules" rows={c.setup.modules} rowKey={(m) => m.code} columns={[{ key: "n", label: "Module", cell: (m) => m.name }, { key: "s", label: "In the company", cell: (m) => <Chip tone={m.enabled ? "good" : "neutral"}>{m.enabled ? "Switched on" : "Off"}</Chip> },
      { key: "e", label: "Agreement", cell: (m) => { const e = m.entitlement; return !e ? "No limit set" : <>{e.allowed ? "Included" : "Not included"}{e.until && ` until ${e.until}`}<div className="hint">{[e.agreement, e.reason, e.changed_by_name].filter(Boolean).join(" · ")}</div></>; } },
      { key: "c", label: "Last changed", cell: (m) => formatDateTime(m.changed_at) }, { key: "a", label: "", cell: (m) => c.may_manage && <Button onClick={() => { setOpen(m); setF({ allowed: m.entitlement?.allowed === false ? "no" : "yes", until: m.entitlement?.until ?? "", agreement_id: m.entitlement?.agreement_id ?? "", reason: "" }); }}>Set</Button> }]} />
    <Dialog open={!!open} title={`Agreement on ${open?.name ?? ""}`} onClose={() => setOpen(null)} footer={<><Button onClick={() => setOpen(null)}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={f.reason.trim().length < 3} onClick={async () => {
      if (await go.run(() => api.post(`/platform/v1/companies/${c.id}/modules/${open!.code}`, { allowed: f.allowed === "yes", until: f.until || null, agreement_id: f.agreement_id || null, reason: f.reason }))) setOpen(null); }}>Save</Button></>}>
      <ErrorBanner error={go.error} /><SelectField label="The agreement covers it" value={f.allowed} options={[{ value: "yes", label: "Yes" }, { value: "no", label: "No" }]} onChange={(v) => setF({ ...f, allowed: v })} />
      <TextField label="Until" type="date" value={f.until} onChange={(v) => setF({ ...f, until: v })} hint="Empty: no end." /><SelectField label="Agreement" value={f.agreement_id} options={[{ value: "", label: "None" }, ...c.agreements.map((a) => ({ value: a.id, label: `${a.number} ${a.title}` }))]} onChange={(v) => setF({ ...f, agreement_id: v })} />
      <TextArea label="Reason" value={f.reason} onChange={(v) => setF({ ...f, reason: v })} /></Dialog></>;
}

function Books({ c }: { c: Detail }) {
  const { navigate } = useRouter();
  const go = useTry();
  const adapt = (body: object) => go.run(async () => { const o = await api.post<{ id: string }>("/platform/v1/adaptations", { tenant_id: c.id, ...body }); navigate(`/console/adaptations/${o.id}`); }, false);
  const numbers = c.setup.numbering.filter((n) => n.key.startsWith("logbook"));
  return <><ErrorBanner error={go.error} />{numbers.length > 0 && <p className="hint">Logbooks are numbered {numbers.map((n) => `${n.pattern}, counted per ${n.scope.replace("_", " and ")}`).join("; ")}.</p>}
    {c.setup.logbooks.length === 0 ? <Empty title="No logbook formats yet" /> : <DataTable label="Logbook formats" rows={c.setup.logbooks} rowKey={(t) => `${t.code}${t.version_no}`} columns={[{ key: "c", label: "Code", sort: (t) => t.code, cell: (t) => <>{t.code} v{t.version_no}<div className="hint">{t.format_no}</div></> },
      { key: "n", label: "Format", sort: (t) => t.name, cell: (t) => <>{t.name}<div className="hint">{[t.department, t.governed_by, t.library_id && `library ${t.library_id}`].filter(Boolean).join(" · ")}</div></> }, { key: "s", label: "Status", sort: (t) => t.status, cell: (t) => <Chip tone={t.status === "effective" ? "good" : t.status === "draft" ? "info" : "neutral"}>{t.status === "effective" ? "Approved" : words(t.status)}</Chip> },
      { key: "b", label: "Open logbooks", sort: (t) => t.books, cell: (t) => t.books }, { key: "a", label: "", cell: (t) => c.may_adapt && t.status === "effective" && <Button busy={go.busy} onClick={() => void adapt({ template_code: t.code })}>Adapt</Button> }]} />}
    <section className="card"><div className="card-head"><h2>Adaptations</h2>{c.may_adapt && <Link className="btn btn-secondary" to="/console/library">Start from the library</Link>}</div>{c.adaptations.length ? <AdaptList rows={c.adaptations} /> : <p className="hint">None yet.</p>}</section>
    <section className="card"><h2>Requests</h2><RequestTable company={false} rows={c.requests} /></section></>;
}

const KINDS: Record<string, string> = { subscription: "Subscription", service: "Service", quality: "Quality agreement", data_processing: "Data processing", confidentiality: "Confidentiality", other: "Other" };
const BLANK = { number: "", title: "", kind: "subscription", starts_on: "", ends_on: "", signed_by_company: "", kept_at: "", notes: "", status: "active" };
function Agreements({ c, reload }: { c: Detail; reload: () => unknown }) {
  const [f, setF] = useState<(typeof BLANK & { id?: string; row_version?: number }) | null>(null);
  const go = useTry(reload);
  const put = (k: string) => (v: string) => setF({ ...f!, [k]: v });
  return <><div className="action-row">{c.may_manage && <Button variant="primary" icon="plus" onClick={() => setF({ ...BLANK })}>Add an agreement</Button>}</div>
    {c.agreements.length === 0 ? <Empty title="No agreements recorded" /> : <DataTable quiet label="Agreements" rows={c.agreements} rowKey={(a) => a.id} columns={[{ key: "n", label: "Number", cell: (a) => a.number }, { key: "t", label: "Agreement", cell: (a) => <>{a.title}<div className="hint">{[KINDS[a.kind], a.signed_by_company && `signed by ${a.signed_by_company}`, a.kept_at && `kept at ${a.kept_at}`].filter(Boolean).join(" · ")}</div></> },
      { key: "d", label: "Runs", cell: (a) => `${a.starts_on} to ${a.ends_on ?? "no end"}` }, { key: "s", label: "Status", cell: (a) => <Chip tone={a.past_end ? "bad" : a.status === "active" ? "good" : "neutral"}>{a.past_end ? "Past its end" : words(a.status)}</Chip> },
      { key: "e", label: "", cell: (a) => c.may_manage && <Button onClick={() => setF({ ...a, ends_on: a.ends_on ?? "" })}>Change</Button> }]} />}
    <Dialog open={!!f} wide title={f?.id ? `Agreement ${f.number}` : "Add an agreement"} onClose={() => setF(null)} footer={<><Button onClick={() => setF(null)}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={!f?.number || !f.title || !f.starts_on} onClick={async () => {
      const body = Object.fromEntries([...Object.keys(BLANK), "row_version"].map((k) => [k, (f as Record<string, unknown>)[k] ?? null])); body.ends_on = f!.ends_on || null;
      if (await go.run(() => (f!.id ? api.patch(`/platform/v1/companies/${c.id}/agreements/${f!.id}`, body) : api.post(`/platform/v1/companies/${c.id}/agreements`, body)))) setF(null); }}>Save</Button></>}>
      {f && <><ErrorBanner error={go.error} /><div className="form-grid"><TextField label="Number" value={f.number} onChange={put("number")} /><TextField label="Title" value={f.title} onChange={put("title")} /><SelectField label="Kind" value={f.kind} options={Object.entries(KINDS).map(([value, label]) => ({ value, label }))} onChange={put("kind")} />
        <TextField label="Starts" type="date" value={f.starts_on} onChange={put("starts_on")} /><TextField label="Ends" type="date" value={f.ends_on} onChange={put("ends_on")} /><SelectField label="Status" value={f.status} options={["draft", "active", "ended"].map((v) => ({ value: v, label: words(v) }))} onChange={put("status")} />
        <TextField label="Signed for the company by" value={f.signed_by_company} onChange={put("signed_by_company")} /><TextField label="Where the signed agreement is kept" value={f.kept_at} onChange={put("kept_at")} /></div><TextArea label="Notes" value={f.notes} onChange={put("notes")} /></>}</Dialog></>;
}

function Consultants({ c, reload }: { c: Detail; reload: () => unknown }) {
  const [f, setF] = useState<{ staff_id: string; purpose: string; starts_on: string; ends_on: string } | null>(null);
  const names = useApi<{ id: string; full_name: string; role: Role }[]>(f ? "/platform/v1/staff-names" : null);
  const go = useTry(reload);
  return <><p className="hint">A consultant sees only the companies named here, between the two dates. Other Ardva staff see every company.</p><ErrorBanner error={f ? null : go.error} />
    <div className="action-row">{c.may_manage && <Button variant="primary" icon="plus" onClick={() => setF({ staff_id: "", purpose: "", starts_on: new Date().toISOString().slice(0, 10), ends_on: "" })}>Assign somebody</Button>}</div>
    {c.consultants.length === 0 ? <Empty title="Nobody is assigned" /> : <DataTable quiet label="Consultants" rows={c.consultants} rowKey={(x) => x.id} columns={[{ key: "n", label: "Name", cell: (x) => <>{x.full_name}<div className="hint">{ROLE[x.role]}</div></> }, { key: "p", label: "For", cell: (x) => x.purpose }, { key: "d", label: "Dates", cell: (x) => `${x.starts_on} to ${x.ends_on}` },
      { key: "s", label: "Status", cell: (x) => <Chip tone={x.in_force ? "good" : "neutral"}>{x.in_force ? "Has access" : x.active ? "Outside the dates" : "Ended"}</Chip> }, { key: "a", label: "", cell: (x) => c.may_manage && x.active && <Button busy={go.busy} onClick={() => void go.run(() => api.post(`/platform/v1/assignments/${x.id}/end`))}>End the access</Button> }]} />}
    <Dialog open={!!f} title="Assign somebody" onClose={() => setF(null)} footer={<><Button onClick={() => setF(null)}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={!f?.staff_id || f.purpose.trim().length < 5 || !f.ends_on} onClick={async () => { if (await go.run(() => api.post(`/platform/v1/companies/${c.id}/consultants`, f))) setF(null); }}>Assign</Button></>}>
      {f && <><ErrorBanner error={go.error} /><SelectField label="Who" value={f.staff_id} options={[{ value: "", label: "Choose" }, ...(names.data ?? []).map((n) => ({ value: n.id, label: `${n.full_name} (${ROLE[n.role]})` }))]} onChange={(v) => setF({ ...f, staff_id: v })} />
        <TextField label="What for" value={f.purpose} onChange={(v) => setF({ ...f, purpose: v })} /><div className="two-col"><TextField label="From" type="date" value={f.starts_on} onChange={(v) => setF({ ...f, starts_on: v })} /><TextField label="Until" type="date" value={f.ends_on} onChange={(v) => setF({ ...f, ends_on: v })} /></div></>}</Dialog></>;
}

function Activity({ id }: { id: string }) {
  const a = useApi<{ at: string; what: string; subject: string; by_name: string }[]>(`/platform/v1/companies/${id}/activity`);
  const W: Record<string, string> = { configuration: "Set-up changed by the company", logbook_format: "Logbook format approved", support_access: "Support access given", ardva: "Done by Ardva" };
  if (!a.data) return a.error ? <ErrorBanner error={a.error as ApiError} /> : <Loading />;
  return <><p className="hint">Changes to the set-up, and what Ardva did. The company sees Ardva's lines too.</p><DataTable label="Activity" rows={a.data} rowKey={(x) => `${x.at}${x.subject}`} columns={[{ key: "t", label: "When", sort: (x) => x.at, cell: (x) => formatDateTime(x.at) }, { key: "w", label: "What", sort: (x) => x.what, cell: (x) => W[x.what] ?? x.what },
    { key: "s", label: "About", cell: (x) => (x.what === "ardva" ? words(x.subject) : x.subject) }, { key: "b", label: "By", cell: (x) => x.by_name }]} /></>;
}
