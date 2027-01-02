// Who the company is on paper, and every controlled change to it. Nothing here is edited in place: a change is written,
// its impact is assessed, it is signed by the steps the company set, and it takes effect on its day. Records made before
// keep the identity they were made under.
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { DocumentRow } from "../api/types";
import { DataTable } from "../components/DataTable";
import { DocTemplateEditor } from "../components/DocTemplateEditor";
import { UploadField } from "../components/Files";
import { Rows } from "../components/Lists";
import { ReasonDialog } from "../components/ReasonDialog";
import { SettingsEditor } from "../components/SettingsEditor";
import { SignatureDialog } from "../components/SignatureDialog";
import { Banner, Button, Checkbox, Chip, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { type ChangeRow, type CompanyContent, type Config, type Difference, type DocTemplate, type FormContent, type FullChange, KIND_NAME, type Kind, type Licence, type Settings, type SiteContent, place, said } from "../lib/company";
import { formatDate, todayIn } from "../lib/dates";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import type { Rec } from "./qualitySpecs";
import { formatDateTime, useApi } from "../lib/useApi";
import { useTry } from "../lib/useTry";

type Overview = { company: { version_no: number; content: CompanyContent } | null; tenant: { code: string; name: string }; sites: Rec[]; departments: Rec[]; settings: { version_no: number; effective_at: string } | null; open_changes: ChangeRow[]; can: { propose: boolean; review: boolean; approve: boolean } };
const STATUS: Record<string, [string, "neutral" | "info" | "good" | "bad" | "warn"]> = { draft: ["Draft", "neutral"], in_approval: ["Waiting for signatures", "warn"], approved: ["Approved, waiting for its day", "info"], effective: ["In effect", "good"], rejected: ["Refused", "bad"], withdrawn: ["Withdrawn", "neutral"] };
export const ChangeStatus = ({ s }: { s: string }) => <Chip tone={STATUS[s]?.[1] ?? "neutral"}>{STATUS[s]?.[0] ?? s}</Chip>;
const HOME = { label: "Company identity", to: "/admin/company" };
export const editPath = (kind: Kind, subject: string) => `/admin/company/edit/${kind}/${encodeURIComponent(subject)}`;

export function ChangeTable({ rows }: { rows: ChangeRow[] }) {
  return <DataTable label="Controlled changes" rows={rows} rowKey={(c) => c.id} columns={[{ key: "n", label: "Number", sort: (c) => c.number, cell: (c) => <Link to={`/admin/company/changes/${c.id}`}>{c.number}</Link> }, { key: "t", label: "Change", cell: (c) => <>{c.title}<div className="hint">{KIND_NAME[c.kind]}</div></> },
    { key: "s", label: "Status", sort: (c) => c.status, cell: (c) => <><ChangeStatus s={c.status} />{c.waiting_for && <div className="hint">{c.waiting_for}{c.due_on && `, by ${formatDate(c.due_on)}`}</div>}</> }, { key: "b", label: "Proposed by", cell: (c) => c.created_by_name }, { key: "e", label: "Takes effect", sort: (c) => c.effective_on, cell: (c) => formatDate(c.effective_on) }]} />;
}

/** For an administrator whose role does not have the permissions yet: they came with a later release than the role. */
export function ConfigClosed({ title }: { title: string }) {
  const can = useCan();
  return <><PageHeader title={title} /><Empty title="Your role cannot open this yet">
    <p>It needs the permission to see the company configuration, which is newer than the roles of your company.{" "}
      {can("roles.manage") ? "You can add it: on the Roles page, under “Updates to standard roles”." : "Somebody who manages roles can add it, on the Roles page under “Updates to standard roles”."}</p>
    {can("users.read") && <Link className="btn btn-secondary" to="/admin/roles">Open Roles</Link>}</Empty></>;
}

export function CompanyProfile() {
  const o = useApi<Overview>("/api/v1/company");
  const can = useCan();
  if (!o.data) return o.error ? <ErrorBanner error={o.error} /> : <Loading />;
  const d = o.data, c = d.company?.content, may = d.can.propose || can("settings.manage");
  const facts: [string, string | undefined][] = c ? [["Legal name", c.legal_name], ["Trading name", c.trading_name], ["Name on documents", c.print_name === "trading" ? "Trading name" : "Legal name"], ["Registration number", c.registration_no], ["Tax number", c.tax_no], ["Registered address", c.registered_address], ["Postal address", c.postal_address], ["Telephone", c.phone], ["Email", c.email], ["Website", c.website]] : [];
  return <><PageHeader title="Company identity" intro="What stands at the head of every document and logbook page. A change is proposed, assessed and signed; it never alters what was issued before." actions={<Link className="btn btn-secondary" to="/admin/company/changes">All changes</Link>} />
    {!d.company && <Banner tone="warning">The identity has not been set under control yet. Until the first version is approved, pages carry the name “{d.tenant.name}” only.</Banner>}
    {d.open_changes.length > 0 && <section className="card"><h2>Open changes</h2><ChangeTable rows={d.open_changes} /></section>}
    <section className="card"><div className="card-head"><h2>Company {d.company && <span className="hint">version {d.company.version_no}</span>}</h2>{may && <Link className="btn btn-secondary" to={editPath("company", "company")}>Propose a change</Link>}</div>
      {c?.logo_file_id && <img className="company-logo" src={`/api/v1/files/${c.logo_file_id}`} alt="Company logo" />}
      <dl className="facts">{facts.filter(([, v]) => v).flatMap(([k, v]) => [<dt key={`${k}t`}>{k}</dt>, <dd key={`${k}d`} className="pre">{v}</dd>])}{c?.licences.map((l, i) => [<dt key={`${i}t`}>{l.kind || "Licence"}</dt>, <dd key={`${i}d`}>{l.number}, {l.authority}{l.valid_to && `, valid to ${formatDate(l.valid_to)}`}</dd>])}</dl></section>
    <section className="card"><h2>Sites</h2><DataTable quiet label="Sites" rows={d.sites} rowKey={(s) => String(s.id)} columns={[{ key: "c", label: "Code", cell: (s) => String(s.code) }, { key: "n", label: "Name", cell: (s) => String(s.name) }, { key: "a", label: "Address", cell: (s) => String(s.address ?? "—") }, { key: "d", label: "Departments", cell: (s) => String(s.departments) }, { key: "v", label: "Version", cell: (s) => String(s.version_no ?? "not under control yet") },
      { key: "x", label: "Actions", className: "actions-cell", cell: (s) => <Link to={editPath("site", String(s.id))}>{may ? "Propose a change" : "History"}</Link> }]} /></section>
    <section className="card"><h2>Departments</h2><DataTable quiet label="Departments" rows={d.departments} rowKey={(s) => String(s.id)} columns={[{ key: "c", label: "Code", cell: (s) => String(s.code) }, { key: "n", label: "Name", cell: (s) => <>{String(s.name)}{!s.active && <Chip>not in use</Chip>}</> }, { key: "s", label: "Site", cell: (s) => String(s.site_name ?? "—") }, { key: "h", label: "Head", cell: (s) => String(s.head_name ?? "—") }, { key: "v", label: "Version", cell: (s) => String(s.version_no ?? "not under control yet") },
      { key: "x", label: "Actions", className: "actions-cell", cell: (s) => <Link to={editPath("department", String(s.id))}>{may ? "Propose a change" : "History"}</Link> }]} /></section></>;
}

export function CompanyChanges() {
  const [open, setOpen] = useState(false);
  const list = useApi<ChangeRow[]>(`/api/v1/company/changes?open_only=${open}`);
  return <><PageHeader title="Changes to the configuration" crumbs={[HOME]} intro="Identity, QMS settings, document templates and standard forms: every change with its reason, impact and signatures." /><ErrorBanner error={list.error} /><Checkbox label="Only the open ones" checked={open} onChange={setOpen} />
    {!list.data ? <Loading /> : list.data.length ? <ChangeTable rows={list.data} /> : <Empty title="No changes" />}</>;
}

export function Differences({ rows }: { rows: Difference[] }) {
  if (!rows.length) return <p className="hint">Nothing is different.</p>;
  return <DataTable quiet label="What changes" rows={rows} rowKey={(r) => r.field} columns={[{ key: "f", label: "Where", cell: (r) => place(r.field) }, { key: "b", label: "Before", cell: (r) => <span className="was">{said(r.before)}</span> }, { key: "a", label: "After", cell: (r) => <span className="now">{said(r.after)}</span> }]} />;
}

export function CompanyChange({ id }: { id: string }) {
  type D = { change: FullChange; label: string; steps: { id: string; step_no: number; label: string; meaning: string; role_code: string | null; person_name: string | null; due_on: string | null; status: string; signed_by_name: string | null; signed_at: string | null; note: string | null; mine: boolean }[]; differences: Difference[]; mine: boolean };
  const r = useApi<D>(`/api/v1/company/changes/${id}`);
  const { me } = useSession(), can = useCan();
  const [sign, setSign] = useState<"submit" | "accept" | "refuse" | null>(null), [ask, setAsk] = useState<"withdraw" | "activate" | null>(null);
  if (!r.data) return r.error ? <ErrorBanner error={r.error} /> : <Loading />;
  const c = r.data.change, now = r.data.steps.find((s) => s.status === "waiting"), signedAlready = r.data.steps.some((s) => s.signed_by_name === me.user.full_name), mayDecide = c.status === "in_approval" && now?.mine && !r.data.mine && !signedAlready;
  const today = todayIn(me.tenant.time_zone), a = c.affected ?? {};
  const back = c.kind === "document_template" ? { label: "Document templates", to: "/modules/documents/layouts" } : c.kind === "qms_settings" ? { label: "QMS settings", to: "/admin/qms" } : c.kind === "form" ? { label: "Standard forms", to: "/modules/documents/forms" } : HOME;
  return <><PageHeader title={`${c.number} ${c.title}`} status={<ChangeStatus s={c.status} />} crumbs={[back]} intro={`${r.data.label}, proposed by ${c.created_by_name} on ${formatDateTime(c.created_at, me.tenant.time_zone)}. Takes effect on ${formatDate(c.effective_on)}.`} actions={<>
      {c.status === "draft" && r.data.mine && <><Link className="btn btn-secondary" to={`${editPath(c.kind, c.subject)}?change=${id}`}>Edit</Link><Button variant="primary" onClick={() => setSign("submit")}>Send for approval</Button></>}
      {mayDecide && <><Button onClick={() => setSign("refuse")}>Refuse</Button><Button variant="primary" onClick={() => setSign("accept")}>{now!.meaning === "approved" ? "Approve" : "Sign as reviewed"}</Button></>}
      {c.status === "approved" && c.effective_on <= today && (can("config.approve") || can("config.propose")) && <Button variant="primary" onClick={() => setAsk("activate")}>Put into effect</Button>}
      {["draft", "in_approval", "approved"].includes(c.status) && (r.data.mine || can("config.approve")) && <Button onClick={() => setAsk("withdraw")}>Withdraw</Button>}</>} />
    {c.status === "draft" && !(c.impact ?? "").trim() && <Banner tone="warning">Write the impact assessment before sending it for approval.</Banner>}
    {c.status === "approved" && c.effective_on > today && <Banner tone="info">Approved. It takes effect on {formatDate(c.effective_on)}.</Banner>}
    {c.decided_reason && ["rejected", "withdrawn"].includes(c.status) && <Banner tone="warning">{c.decided_reason}</Banner>}
    <div className="home-grid"><div className="stack"><section className="card"><h2>What changes</h2><Differences rows={r.data.differences} /></section>
        <section className="card"><h2>Reason and impact</h2><h3>Reason</h3><p className="pre">{c.reason}</p><h3>Impact</h3><p className="pre">{c.impact || "Not written yet."}</p>{c.quality_change_number && <p>Change control {c.quality_change_id ? <Link to={`/quality/changes/${c.quality_change_id}`}>{c.quality_change_number}</Link> : c.quality_change_number} ({c.quality_change_status})</p>}</section></div>
      <div className="stack"><section className="card"><h2>Signatures</h2>{r.data.steps.length === 0 ? <p className="hint">The steps appear when the change is sent for approval.</p> : <ol className="sign-steps">{r.data.steps.map((s) => <li key={s.id}><strong>{s.label}</strong> <Chip tone={s.status === "signed" ? "good" : s.status === "refused" ? "bad" : "neutral"}>{s.status}</Chip>
          <div className="hint">{s.signed_by_name ? `${s.signed_by_name}, ${formatDateTime(s.signed_at, me.tenant.time_zone)}` : [s.person_name ?? (s.role_code ? `role ${s.role_code}` : "any reviewer or approver"), s.due_on && `by ${formatDate(s.due_on)}`].filter(Boolean).join(", ")}</div>{s.note && <p>{s.note}</p>}</li>)}</ol>}</section>
        {(a.documents !== undefined || a.numbering) && <section className="card"><h2>What carries it today</h2>{a.numbering ? <p>{a.numbering.length ? `Numbers that change: ${a.numbering.join(", ")}` : "No record number changes."}</p> : <><p>{a.documents} effective documents and {a.logbooks} open logbooks. They keep the identity they were issued with; new versions and new pages carry the new one.</p>
          {(a.document_numbers ?? []).length > 0 && <details><summary>Documents</summary><p>{a.document_numbers!.join(", ")}</p></details>}{(a.logbook_numbers ?? []).length > 0 && <details><summary>Logbooks</summary><p>{a.logbook_numbers!.join(", ")}</p></details>}</>}</section>}</div></div>
    <SignatureDialog open={!!sign} title={sign === "submit" ? `Send ${c.number} for approval` : `${now?.label ?? ""}: ${c.number}`} meaning={sign === "submit" ? "Prepared" : sign === "refuse" ? "Refused" : now?.meaning === "approved" ? "Approved" : "Reviewed"} signerName={me.user.full_name} needsCode={me.signature_needs_code}
      reasonRequired={sign === "refuse"} askReason={sign !== "submit"} reasonLabel={sign === "refuse" ? "Why it is refused" : "Comment"} summary={<Differences rows={r.data.differences.slice(0, 12)} />} onClose={() => setSign(null)}
      onSign={async (i) => { if (sign === "submit") await api.post(`/api/v1/company/changes/${id}/submit`, { row_version: c.row_version, signature: i.signature }); else await api.post(`/api/v1/company/changes/${id}/decide`, { accept: sign === "accept", note: i.reason || null, signature: i.signature }); setSign(null); await r.reload(); }} />
    <ReasonDialog open={!!ask} title={ask === "activate" ? "Put into effect" : "Withdraw the change"} action={ask === "activate" ? "Put into effect" : "Withdraw"} onClose={() => setAsk(null)} onConfirm={async (reason) => { await api.post(`/api/v1/company/changes/${id}/${ask}`, { reason }); setAsk(null); await r.reload(); }}>{ask === "activate" && <p>New records carry it from now on. Earlier records keep what they were made with.</p>}</ReasonDialog></>;
}

const newForm: FormContent = { title: "", document_id: null, form_no: "", format_no: "", version: 1, orientation: "portrait", columns: [], note: "", active: true };
type Any = Record<string, unknown>;

/** Writes a proposal for one subject. The kind decides the form; the rest is the same for every controlled item. */
export function ConfigEdit({ kind, subject }: { kind: Kind; subject: string }) {
  const { path, navigate } = useRouter();
  const changeId = new URLSearchParams(path.split("?")[1] ?? "").get("change");
  const quality = useSession().me.permissions.includes("quality.read"), can = useCan();
  const fresh = subject === "new";
  const cfg = useApi<Config>(fresh ? null : `/api/v1/company/configuration/${kind}/${encodeURIComponent(subject)}`);
  const draft = useApi<{ change: FullChange }>(changeId ? `/api/v1/company/changes/${changeId}` : null);
  const start = useApi<{ content?: Any; layouts?: Record<string, DocTemplate>; header_fields?: Record<string, string>; footer_fields?: Record<string, string> }>(kind === "qms_settings" || kind === "document_template" ? `/api/v1/company/starting-point/${kind}` : null);
  const qcs = useApi<Rec[]>(quality ? "/api/v1/quality/changes?open_only=true" : null);
  const [value, setValue] = useState<Any | null>(null), [code, setCode] = useState(""), [f, setF] = useState({ title: "", reason: "", impact: "", effective_on: "", quality_change_id: "" }), [dirty, setDirty] = useState(false);
  const go = useTry();
  useEffect(() => {
    if (value || (changeId && !draft.data) || (!fresh && !cfg.data) || ((kind === "qms_settings" || kind === "document_template") && !start.data)) return;
    const d = draft.data?.change, live = cfg.data?.live ?? {};
    if (d) setF({ title: d.title, reason: d.reason, impact: d.impact ?? "", effective_on: d.effective_on, quality_change_id: d.quality_change_id ?? "" });
    setValue(d ? d.after : Object.keys(live).length ? live : kind === "qms_settings" ? start.data!.content! : kind === "document_template" ? (Object.values(start.data!.layouts!)[0] as unknown as Any) : { ...newForm });
  }, [cfg.data, draft.data, start.data]);
  useEffect(() => { if (!dirty) return; const w = (e: BeforeUnloadEvent) => e.preventDefault(); window.addEventListener("beforeunload", w); return () => window.removeEventListener("beforeunload", w); }, [dirty]);
  const wrong = cfg.error ?? draft.error ?? start.error;
  if (!value) return wrong ? <ErrorBanner error={wrong} /> : <Loading />;
  const change = (v: unknown) => { setValue(v as Any); setDirty(true); }, set = (k: keyof typeof f) => (v: string) => { setF({ ...f, [k]: v }); setDirty(true); };
  const fields = (go.error?.details.fields as Record<string, string> | undefined) ?? {}, may = can("config.propose") || can("settings.manage");
  const openNow = cfg.data?.changes.find((c) => ["draft", "in_approval", "approved"].includes(c.status) && c.id !== changeId);
  const back = kind === "document_template" ? { label: "Document templates", to: "/modules/documents/layouts" } : kind === "qms_settings" ? { label: "QMS settings", to: "/admin/qms" } : kind === "form" ? { label: "Standard forms", to: "/modules/documents/forms" } : HOME;
  const name = String(value.name ?? value.title ?? value.legal_name ?? "");
  const save = () => go.run(async () => {
    const body = { content: value, title: f.title.trim(), reason: f.reason.trim(), impact: f.impact.trim(), effective_on: f.effective_on || null, quality_change_id: f.quality_change_id || null };
    const key = fresh ? code.trim() : subject;
    const out = changeId ? { id: changeId, ...(await api.patch<object>(`/api/v1/company/changes/${changeId}`, { ...body, row_version: draft.data!.change.row_version })) } : await api.post<{ id: string }>(`/api/v1/company/configuration/${kind}/${encodeURIComponent(key)}/changes`, body);
    setDirty(false); navigate(`/admin/company/changes/${out.id}`);
  });
  return <><PageHeader title={fresh ? `New ${KIND_NAME[kind].toLowerCase()}` : `${KIND_NAME[kind]}${["company", "qms_settings"].includes(kind) ? "" : `: ${name}`}`} crumbs={[back]} intro={changeId ? `Editing the draft ${draft.data?.change.number}.` : cfg.data?.current ? `Version ${cfg.data.current.version_no} is in effect. What you write here is a proposal until it is approved.` : "The first version. It is a proposal until it is approved."} />
    {openNow && <Banner tone="warning"><Link to={`/admin/company/changes/${openNow.id}`}>{openNow.number}</Link> about the same item is still open. If both are approved, the second has to be written again on top of the first.</Banner>}
    {fresh && <section className="card form-card"><TextField label="Short code" value={code} onChange={(v) => { setCode(v.replace(/[^A-Za-z0-9_.-]/g, "")); }} maxLength={60} hint="Letters, digits, - and _. It stays the same for every version." /></section>}
    <fieldset className="bare" disabled={!may}>
      {kind === "company" && <CompanyForm v={value as unknown as CompanyContent} onChange={change} errors={fields} />}
      {kind === "site" && <SiteForm v={value as unknown as SiteContent} onChange={change} errors={fields} />}
      {kind === "department" && <section className="card form-card"><TextField label="Code" value={String(value.code ?? "")} error={fields.code} onChange={(v) => change({ ...value, code: v.toUpperCase() })} hint="Numbers given from the day it takes effect use the new code. Earlier numbers stay as they are." maxLength={20} /><TextField label="Name" value={String(value.name ?? "")} error={fields.name} onChange={(v) => change({ ...value, name: v })} maxLength={160} /></section>}
      {kind === "form" && <FormForm v={value as unknown as FormContent} onChange={change} errors={fields} />}
      {kind === "qms_settings" && <SettingsEditor value={value as unknown as Settings} onChange={change} errors={fields} />}
    </fieldset>
    {kind === "document_template" && <DocTemplateEditor value={value as unknown as DocTemplate} onChange={change} layouts={start.data!.layouts!} headerFields={start.data!.header_fields!} footerFields={start.data!.footer_fields!} errors={fields} readOnly={!may} />}
    {may && <section className="card form-card"><h2>The proposal</h2>
      <TextField label="Title" value={f.title} onChange={set("title")} maxLength={160} placeholder={`${KIND_NAME[kind]}: change`} /><TextArea label="Reason" value={f.reason} error={fields.reason} onChange={set("reason")} maxLength={2000} />
      <TextArea label="Impact" value={f.impact} error={fields.impact} onChange={set("impact")} maxLength={8000} rows={4} hint="What it changes, for whom, and what has to be done. Needed before it is sent for approval." />
      <div className="two-col"><TextField label="Takes effect on" type="date" value={f.effective_on} onChange={set("effective_on")} hint="Empty: as soon as it is approved." />{quality && <SelectField find label="Change control" value={f.quality_change_id} onChange={set("quality_change_id")} options={[{ value: "", label: "None" }, ...(qcs.data ?? []).map((c) => ({ value: String(c.id), label: `${c.number} ${c.title ?? ""}` }))]} />}</div>
      <ErrorBanner error={go.error} /><div className="action-row"><Button variant="primary" busy={go.busy} disabled={f.reason.trim().length < 5 || (fresh && code.length < 2)} onClick={() => void save()}>Save the draft</Button></div></section>}
    {cfg.data && cfg.data.versions.length > 0 && <History cfg={cfg.data} />}</>;
}

function History({ cfg }: { cfg: Config }) {
  const [pick, setPick] = useState<number | null>(null);
  const { me } = useSession();
  const cmp = useApi<{ differences: Difference[] }>(pick && pick > 1 ? `/api/v1/company/configuration/${cfg.kind}/${encodeURIComponent(cfg.subject)}/compare?older=${pick - 1}&newer=${pick}` : null);
  return <section className="card"><h2>Versions</h2><DataTable quiet label="Versions" rows={cfg.versions} rowKey={(v) => v.id} columns={[{ key: "v", label: "Version", cell: (v) => v.version_no }, { key: "s", label: "Status", cell: (v) => <Chip tone={v.status === "effective" ? "good" : "neutral"}>{v.status === "effective" ? "in effect" : v.status}</Chip> },
      { key: "c", label: "Change", cell: (v) => (v.change_id ? <><Link to={`/admin/company/changes/${v.change_id}`}>{v.change_number}</Link><div className="hint">{v.reason}</div></> : "As it stood when control began") }, { key: "f", label: "From", cell: (v) => formatDateTime(v.effective_at, me.tenant.time_zone) }, { key: "t", label: "Until", cell: (v) => formatDateTime(v.ended_at, me.tenant.time_zone) || "—" },
      { key: "d", label: "Actions", className: "actions-cell", cell: (v) => v.version_no > 1 && <Button variant="ghost" aria-expanded={pick === v.version_no} onClick={() => setPick(pick === v.version_no ? null : v.version_no)}>Compare with version {v.version_no - 1}</Button> }]} />
    {pick && <><h3>Version {pick - 1} and version {pick}</h3>{cmp.data ? <Differences rows={cmp.data.differences} /> : <ErrorBanner error={cmp.error} />}</>}</section>;
}

function Licences({ rows, onChange }: { rows: Licence[]; onChange: (r: Licence[]) => void }) {
  return <><h3>Licences and registrations</h3><Rows rows={rows} onChange={onChange} make={() => ({ authority: "", number: "", kind: "", valid_to: null })} add="Add a licence" max={20} name={(r, i) => r.kind || `Licence ${i + 1}`}>{(r, set) => <div className="two-col"><TextField label="What it is" value={r.kind} onChange={(v) => set({ kind: v })} placeholder="Manufacturing licence" maxLength={80} /><TextField label="Number" value={r.number} onChange={(v) => set({ number: v })} maxLength={80} />
    <TextField label="Authority" value={r.authority} onChange={(v) => set({ authority: v })} maxLength={120} /><TextField label="Valid to" type="date" value={r.valid_to ?? ""} onChange={(v) => set({ valid_to: v || null })} /></div>}</Rows></>;
}

function CompanyForm({ v, onChange, errors }: { v: CompanyContent; onChange: (v: CompanyContent) => void; errors: Record<string, string> }) {
  const sites = useApi<{ id: string; name: string }[]>("/api/v1/sites");
  const text = (k: keyof CompanyContent, label: string, more: object = {}) => <TextField label={label} value={String(v[k] ?? "")} error={errors[k]} onChange={(x) => onChange({ ...v, [k]: x })} {...more} />;
  return <section className="card form-card"><div className="two-col">{text("legal_name", "Legal name", { maxLength: 160 })}{text("trading_name", "Trading name", { maxLength: 160 })}
      <SelectField label="Name on documents" value={v.print_name ?? "legal"} options={[{ value: "legal", label: "The legal name" }, { value: "trading", label: "The trading name" }]} onChange={(x) => onChange({ ...v, print_name: x as "legal" })} />
      <SelectField label="Main site" value={v.main_site_id ?? ""} options={[{ value: "", label: "None" }, ...(sites.data ?? []).map((s) => ({ value: s.id, label: s.name }))]} onChange={(x) => onChange({ ...v, main_site_id: x || null })} />{text("registration_no", "Registration number", { maxLength: 60 })}{text("tax_no", "Tax number", { maxLength: 60 })}</div>
    <TextArea label="Registered address" value={v.registered_address ?? ""} maxLength={400} onChange={(x) => onChange({ ...v, registered_address: x })} /><TextArea label="Postal address" value={v.postal_address ?? ""} maxLength={400} onChange={(x) => onChange({ ...v, postal_address: x })} />
    <div className="two-col">{text("phone", "Telephone", { maxLength: 60 })}{text("email", "Email", { type: "email", maxLength: 160 })}{text("website", "Website", { maxLength: 160 })}</div>
    {v.logo_file_id && <div className="inline-form"><img className="company-logo" src={`/api/v1/files/${v.logo_file_id}`} alt="Logo" /><Button onClick={() => onChange({ ...v, logo_file_id: null })}>Take off the logo</Button></div>}
    <UploadField label={v.logo_file_id ? "Another logo" : "Logo"} hint="PNG or JPEG. It stands at the head of every page." value="" onChange={(id) => id && onChange({ ...v, logo_file_id: id })} error={errors.logo_file_id} />
    <Licences rows={v.licences ?? []} onChange={(r) => onChange({ ...v, licences: r })} /></section>;
}

function SiteForm({ v, onChange, errors }: { v: SiteContent; onChange: (v: SiteContent) => void; errors: Record<string, string> }) {
  const text = (k: keyof SiteContent, label: string, max: number) => <TextField label={label} value={String(v[k] ?? "")} error={errors[k]} maxLength={max} onChange={(x) => onChange({ ...v, [k]: k === "code" ? x.toUpperCase() : x || null })} />;
  return <section className="card form-card"><div className="two-col">{text("code", "Code", 20)}{text("name", "Name", 160)}</div>{text("address", "Address", 400)}{text("postal_address", "Postal address", 400)}<div className="two-col">{text("phone", "Telephone", 60)}{text("email", "Email", 160)}</div><Licences rows={v.licences ?? []} onChange={(r) => onChange({ ...v, licences: r })} /></section>;
}

function FormForm({ v, onChange, errors }: { v: FormContent; onChange: (v: FormContent) => void; errors: Record<string, string> }) {
  const docs = useApi<DocumentRow[]>("/api/v1/documents?state=effective&limit=200");
  return <section className="card form-card"><TextField label="Title" value={v.title} error={errors.title} maxLength={160} onChange={(x) => onChange({ ...v, title: x })} />
    <SelectField find label="Procedure it belongs to" error={errors.document_id} value={v.document_id ?? ""} onChange={(x) => onChange({ ...v, document_id: x || null })} options={[{ value: "", label: "None yet" }, ...(docs.data ?? []).map((d) => ({ value: d.id, label: `${d.number} ${d.title}` }))]} />
    <div className="two-col"><TextField label="Form number" hint="Its number within the procedure, for example 1.4" error={errors.form_no} value={v.form_no} maxLength={20} onChange={(x) => onChange({ ...v, form_no: x })} />
      <SelectField label="Direction" value={v.orientation} options={[{ value: "portrait", label: "Portrait" }, { value: "landscape", label: "Landscape" }]} onChange={(x) => onChange({ ...v, orientation: x as "portrait" })} /></div>
    <TextArea label="Note on the form" value={v.note} maxLength={400} onChange={(x) => onChange({ ...v, note: x })} /><Checkbox label="In use" checked={v.active} onChange={(x) => onChange({ ...v, active: x })} />{v.format_no && <p className="hint">Format number {v.format_no}. It is made from the procedure, the form number and the version.</p>}</section>;
}

export function QmsSettingsPage() {
  const c = useApi<Config>("/api/v1/company/configuration/qms_settings/qms");
  const can = useCan(), may = can("config.propose") || can("settings.manage");
  if (!c.data) return c.error ? <ErrorBanner error={c.error} /> : <Loading />;
  const open = c.data.changes.filter((x) => ["draft", "in_approval", "approved"].includes(x.status));
  return <><PageHeader title="QMS settings" intro="Numbering, classes and target times, approval chains, the risk scale, periodic review, copy marks. Each version is proposed and signed." actions={may && <Link className="btn btn-primary" to={editPath("qms_settings", "qms")}>{c.data.current ? "Propose a change" : "Write the first version"}</Link>} />
    {!c.data.current && <Banner tone="warning">No version is in effect yet. The system uses its standard rules until your own are approved.</Banner>}
    {open.length > 0 && <section className="card"><h2>Open changes</h2><ChangeTable rows={open} /></section>}
    {c.data.current && <fieldset className="bare" disabled><SettingsEditor value={c.data.current.content as unknown as Settings} onChange={() => undefined} errors={{}} readOnly /></fieldset>}
    {c.data.versions.length > 0 && <History cfg={c.data} />}</>;
}
