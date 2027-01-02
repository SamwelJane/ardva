// The organisation: heads and order of departments, deputies, refused attempts, and what was agreed with Ardva.
import { useState } from "react";
import { api } from "../api/client";
import { DataTable } from "../components/DataTable";
import { Choices } from "../components/Lists";
import { ReasonDialog } from "../components/ReasonDialog";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { formatDate, todayIn } from "../lib/dates";
import { MODULES } from "../lib/modules";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { useTry } from "../lib/useTry";
import type { Rec } from "./qualitySpecs";

type Dept = { id: string; code: string; name: string; site_id: string | null; site_name: string | null; parent_id: string | null; parent_name: string | null; head_id: string | null; head_name: string | null; active: boolean; people: number; row_version: number };
type Area = { id: string; code: string; name: string; kind: string; site_id: string | null; active: boolean };
type Org = { sites: { id: string; code: string; name: string; active: boolean }[]; departments: Dept[]; areas: Area[]; can_manage: boolean };
type Person = { id: string; full_name: string; job_title?: string | null };
const moduleName = (code: string | null) => MODULES.find((m) => m.code === code)?.name ?? "Company";

/** Who heads each department and where it stands. Its code and name are identity: they change under control only. */
export function Structure({ version }: { version?: number }) {
  const o = useApi<Org>(`/api/v1/company/organisation${version ? `?v=${version}` : ""}`), people = useApi<Person[]>("/api/v1/people-directory");
  const [edit, setEdit] = useState<Dept | null>(null), [f, setF] = useState({ parent_id: "", head_id: "", site_id: "", active: true }), [area, setArea] = useState<Area | null>(null), [site, setSite] = useState("");
  if (!o.data) return o.error ? <ErrorBanner error={o.error} /> : <Loading />;
  const d = o.data, roots = d.areas.filter((a) => a.kind === "site"), sites = d.sites.map((s) => ({ value: s.id, label: s.name }));
  return <><DataTable label="Departments" rows={d.departments} rowKey={(x) => x.id} columns={[{ key: "c", label: "Code", sort: (x) => x.code, cell: (x) => x.code }, { key: "n", label: "Name", sort: (x) => x.name, cell: (x) => <>{x.name} {!x.active && <Chip>not in use</Chip>}</> }, { key: "s", label: "Site", sort: (x) => x.site_name, cell: (x) => x.site_name ?? "—" }, { key: "p", label: "Part of", cell: (x) => x.parent_name ?? "—" }, { key: "h", label: "Head", sort: (x) => x.head_name, cell: (x) => x.head_name ?? "—" }, { key: "q", label: "People", cell: (x) => x.people },
      ...(d.can_manage ? [{ key: "a", label: "Actions", className: "actions-cell", cell: (x: Dept) => <Button variant="ghost" onClick={() => { setEdit(x); setF({ parent_id: x.parent_id ?? "", head_id: x.head_id ?? "", site_id: x.site_id ?? "", active: x.active }); }}>Change</Button> }] : [])]} />
    {roots.length > 0 && <><h2>Sites in the register of areas</h2><p className="hint">Equipment and areas belong to a site through this link.</p><DataTable quiet label="Areas that are sites" rows={roots} rowKey={(a) => a.id} columns={[{ key: "c", label: "Area", cell: (a) => `${a.code} ${a.name}` }, { key: "s", label: "Site", cell: (a) => d.sites.find((s) => s.id === a.site_id)?.name ?? "not linked" }, { key: "a", label: "Actions", className: "actions-cell", cell: (a) => d.can_manage && <Button variant="ghost" onClick={() => { setArea(a); setSite(a.site_id ?? ""); }}>Link</Button> }]} /></>}
    {edit && <ReasonDialog open title={`Change ${edit.name}`} onClose={() => setEdit(null)} onConfirm={async (reason) => { await api.patch(`/api/v1/company/departments/${edit.id}`, { parent_id: f.parent_id || null, head_id: f.head_id || null, site_id: f.site_id || null, active: f.active, row_version: edit.row_version, reason }); setEdit(null); await o.reload(); }}>
      <SelectField find label="Head" value={f.head_id} options={[{ value: "", label: "Nobody yet" }, ...(people.data ?? []).map((p) => ({ value: p.id, label: p.full_name }))]} onChange={(x) => setF({ ...f, head_id: x })} /><SelectField label="Site" value={f.site_id} options={[{ value: "", label: "No site" }, ...sites]} onChange={(x) => setF({ ...f, site_id: x })} />
      <SelectField label="Part of" value={f.parent_id} options={[{ value: "", label: "None" }, ...d.departments.filter((x) => x.id !== edit.id).map((x) => ({ value: x.id, label: x.name }))]} onChange={(x) => setF({ ...f, parent_id: x })} /><Checkbox label="In use" checked={f.active} onChange={(x) => setF({ ...f, active: x })} /><p className="hint">The code and name are changed under Company identity, because they stand on controlled documents.</p></ReasonDialog>}
    {area && <ReasonDialog open title={`Link ${area.code}`} onClose={() => setArea(null)} onConfirm={async (reason) => { await api.patch(`/api/v1/company/areas/${area.id}`, { site_id: site || null, reason }); setArea(null); await o.reload(); }}><SelectField label="Site" value={site} options={[{ value: "", label: "Not linked" }, ...sites]} onChange={setSite} /></ReasonDialog>}</>;
}

type Deputy = { id: string; principal_id: string; principal_name: string; deputy_id: string; deputy_name: string; permissions: string[]; starts_on: string; ends_on: string; reason: string; status: string; revoked_reason: string | null; row_version: number; in_force: boolean };
type Duty = { permission: string; description: string; module_code: string | null };
export function Deputies() {
  const r = useApi<{ rows: Deputy[]; delegable: Duty[]; acting_for: { full_name: string; ends_on: string; permissions: string[] }[]; me: string }>("/api/v1/company/deputies"), can = useCan(), go = useTry(r.reload);
  const [naming, setNaming] = useState(false), [revoke, setRevoke] = useState<Deputy | null>(null);
  if (!r.data) return r.error ? <ErrorBanner error={r.error} /> : <Loading />;
  const d = r.data, today = new Date().toISOString().slice(0, 10), manage = can("users.manage");
  const answer = (x: Deputy, status: string, reason?: string) => api.post(`/api/v1/company/deputies/${x.id}`, { status, row_version: x.row_version, reason: reason ?? null });
  return <><PageHeader title="Deputies" intro="While somebody is away, a deputy may act in the duties handed over, between two dates. Records show who really acted." actions={(d.delegable.length > 0 || manage) && <Button variant="primary" onClick={() => setNaming(true)}>Name a deputy</Button>} /><ErrorBanner error={go.error} />
    {d.acting_for.map((a) => <Banner key={a.full_name + a.ends_on} tone="info">You act for {a.full_name} until {formatDate(a.ends_on)}.</Banner>)}
    {d.rows.length === 0 ? <Empty title="No deputies" /> : <DataTable label="Deputies" rows={d.rows} rowKey={(x) => x.id} columns={[{ key: "p", label: "For", sort: (x) => x.principal_name, cell: (x) => x.principal_name }, { key: "d", label: "Deputy", sort: (x) => x.deputy_name, cell: (x) => x.deputy_name }, { key: "t", label: "From and to", sort: (x) => x.starts_on, cell: (x) => `${formatDate(x.starts_on)} to ${formatDate(x.ends_on)}` }, { key: "w", label: "Duties", cell: (x) => <details><summary>{x.permissions.length} duties</summary>{x.permissions.map((p) => d.delegable.find((q) => q.permission === p)?.description ?? p).join("; ")}</details> }, { key: "r", label: "Why", cell: (x) => <>{x.reason}{x.revoked_reason && <div className="hint">Ended: {x.revoked_reason}</div>}</> },
      { key: "s", label: "Status", cell: (x) => <Chip tone={x.in_force ? "good" : x.status === "proposed" ? "warn" : "neutral"}>{x.in_force ? "in force" : x.status === "proposed" ? "to be accepted" : x.status === "accepted" ? (x.ends_on < today ? "ended" : "accepted") : x.status}</Chip> },
      { key: "a", label: "Actions", className: "actions-cell", cell: (x) => <>{x.status === "proposed" && x.deputy_id === d.me && <><Button onClick={() => void go.run(() => answer(x, "declined"))}>Decline</Button><Button variant="primary" onClick={() => void go.run(() => answer(x, "accepted"))}>Accept</Button></>}{["proposed", "accepted"].includes(x.status) && x.ends_on >= today && (x.principal_id === d.me || manage) && <Button variant="ghost" onClick={() => setRevoke(x)}>End now</Button>}</> }]} />}
    {naming && <NameDeputy own={d.delegable} me={d.me} manage={manage} onClose={() => setNaming(false)} onDone={() => { setNaming(false); void r.reload(); }} />}
    <ReasonDialog open={!!revoke} title="End it now" action="End" onClose={() => setRevoke(null)} onConfirm={async (reason) => { await answer(revoke!, "revoked", reason); setRevoke(null); await r.reload(); }} /></>;
}

function NameDeputy({ own, me, manage, onClose, onDone }: { own: Duty[]; me: string; manage: boolean; onClose: () => void; onDone: () => void }) {
  const { me: session } = useSession(), today = todayIn(session.tenant.time_zone), people = useApi<Person[]>("/api/v1/people-directory"), go = useTry(onDone);
  const [f, setF] = useState({ principal: own.length ? me : "", deputy: "", starts_on: today, ends_on: "", reason: "" }), [duties, setDuties] = useState<string[]>([]);
  const other = useApi<Duty[]>(f.principal && f.principal !== me ? `/api/v1/company/deputies/permissions/${f.principal}` : null), list = f.principal === me ? own : other.data ?? [];
  const names = (people.data ?? []).map((p) => ({ value: p.id, label: p.full_name }));
  return <Dialog open wide title="Name a deputy" onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={!f.principal || !f.deputy || !f.ends_on || !duties.length || f.reason.trim().length < 5} onClick={() => void go.run(() => api.post("/api/v1/company/deputies", { principal_id: f.principal === me ? null : f.principal, deputy_id: f.deputy, permissions: duties, starts_on: f.starts_on, ends_on: f.ends_on, reason: f.reason.trim() }))}>Name the deputy</Button></>}><ErrorBanner error={go.error ?? other.error} />
    <div className="two-col">{manage && <SelectField find label="For" value={f.principal} options={[{ value: "", label: "Choose" }, ...names]} onChange={(x) => { setF({ ...f, principal: x }); setDuties([]); }} />}<SelectField find label="Deputy" value={f.deputy} options={[{ value: "", label: "Choose" }, ...names.filter((n) => n.value !== f.principal)]} onChange={(x) => setF({ ...f, deputy: x })} /><TextField label="From" type="date" value={f.starts_on} onChange={(x) => setF({ ...f, starts_on: x })} /><TextField label="To" type="date" value={f.ends_on} onChange={(x) => setF({ ...f, ends_on: x })} /></div>
    <TextArea label="Why" value={f.reason} maxLength={500} onChange={(x) => setF({ ...f, reason: x })} />{list.length ? <Choices label="Duties to hand over" value={duties} options={list.map((x) => ({ value: x.permission, label: `${moduleName(x.module_code)}: ${x.description}` }))} onChange={setDuties} /> : f.principal && <p className="hint">This person has no duties that can be handed over.</p>}
    <p className="hint">The deputy must accept first. Nobody may approve their own work, also not as a deputy.</p></Dialog>;
}

const refused = (details: Record<string, unknown> | null) => Object.entries(details ?? {}).map(([k, v]) => `${k.replaceAll("_", " ")}: ${String(v)}`).join("; ");
export function AccessDenials() {
  const r = useApi<{ at: string; user_id: string | null; full_name: string | null; details: Record<string, unknown> | null }[]>("/api/v1/company/access-denials"), { me } = useSession();
  return <><PageHeader title="Refused attempts" intro="When somebody asked for something their roles do not allow. The latest 500." /><ErrorBanner error={r.error} />
    {!r.data ? !r.error && <Loading /> : r.data.length === 0 ? <Empty title="Nothing was refused" /> : <DataTable label="Refused attempts" find={(x) => [x.full_name, refused(x.details)]} rows={r.data.map((x, i) => ({ ...x, i }))} rowKey={(x) => String(x.i)} columns={[{ key: "t", label: "When", sort: (x) => x.at, cell: (x) => formatDateTime(x.at, me.tenant.time_zone) }, { key: "w", label: "Who", sort: (x) => x.full_name, cell: (x) => x.full_name ?? "—" }, { key: "d", label: "What", cell: (x) => refused(x.details) || "—" }]} />}</>;
}

export function Arrangements() {
  const r = useApi<{ agreements: Rec[]; modules: Rec[]; activity: Rec[] }>("/api/v1/ardva-arrangements"), { me } = useSession();
  if (!r.data) return r.error ? <ErrorBanner error={r.error} /> : <Loading />;
  const d = r.data, zone = me.tenant.time_zone;
  return <><PageHeader title="Arrangements with Ardva" intro="What your company agreed with Ardva, and what Ardva staff did to your set-up. Ardva staff cannot approve, sign or change your quality records." />
    <section className="card"><h2>Agreements</h2>{d.agreements.length ? <DataTable quiet label="Agreements" rows={d.agreements} rowKey={(x) => x.number} columns={[{ key: "n", label: "Number", cell: (x) => x.number }, { key: "t", label: "Title", cell: (x) => x.title }, { key: "f", label: "From", cell: (x) => formatDate(x.starts_on) }, { key: "e", label: "To", cell: (x) => formatDate(x.ends_on) }, { key: "s", label: "Status", cell: (x) => <Chip>{String(x.status).replaceAll("_", " ")}</Chip> }]} /> : <p className="hint">None is recorded.</p>}</section>
    <section className="card"><h2>Modules</h2>{d.modules.length ? <DataTable quiet label="Modules agreed" rows={d.modules} rowKey={(x) => x.module_code} columns={[{ key: "m", label: "Module", cell: (x) => moduleName(x.module_code) }, { key: "a", label: "Agreed", cell: (x) => (x.allowed ? "yes" : "no") }, { key: "u", label: "Until", cell: (x) => formatDate(x.until) }]} /> : <p className="hint">All modules are open to you; no limits are recorded.</p>}</section>
    <section className="card"><h2>What Ardva staff did</h2>{d.activity.length ? <DataTable quiet label="Activity of Ardva staff" rows={d.activity.map((x, i) => ({ ...x, i }) as Rec)} rowKey={(x) => String(x.i)} columns={[{ key: "t", label: "When", cell: (x) => formatDateTime(x.occurred_at, zone) }, { key: "w", label: "Who", cell: (x) => x.actor }, { key: "a", label: "What", cell: (x) => String(x.action).replaceAll(/[_.]/g, " ").toLowerCase() }, { key: "o", label: "About", cell: (x) => x.target ?? "—" }]} /> : <p className="hint">Nothing yet.</p>}</section></>;
}
