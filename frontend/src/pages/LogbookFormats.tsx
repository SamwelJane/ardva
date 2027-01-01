// The company's logbook formats: the register, and one format as the page it prints. A format is drawn by one person and
// approved by another; an approved version is never edited, only followed by the next one.
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Library, Template } from "../api/types";
import { DataTable } from "../components/DataTable";
import { type Details, FormatDetails, NO_DETAILS, sendDetails } from "../components/FormatDetails";
import { type Change, ChangeList, PaperEditor } from "../components/PaperEditor";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { PLAIN, type Format, type Identity, cleanFormat, problems } from "../lib/paper";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { useTry } from "../lib/useTry";

type Row = Template & Format & { format_no: string | null; form_no: string | null; department_id: string | null; governing_document_id: string | null; governing_document_number: string | null; governing_document_title: string | null; governing_number: string | null; governing_version: number | null;
  effective_at: string | null; ended_at: string | null; change_reason: string | null; quality_change_id: string | null; origin: { from?: string; prepared_by?: string; library_id?: string; library_version?: number } };
type Detail = { format: Row; versions: Pick<Row, "id" | "version_no" | "status" | "format_no" | "change_reason" | "created_by_name" | "created_at" | "effective_at" | "ended_at" | "governing_number" | "governing_version">[]; compared_with: number | null; changes: Change[]; before: Format | null; identity: Identity;
  signatures: { meaning: string; signer_name: string; signed_at: string; reason?: string | null }[]; books: { id: string; number: string; title: string; status: string; template_version: number }[]; can: { design: boolean; approve: boolean } };
const WORD: Record<string, ["good" | "info" | "neutral", string]> = { effective: ["good", "approved"], draft: ["info", "draft"], retired: ["neutral", "superseded"] };
const State = ({ s }: { s: string }) => <Chip tone={WORD[s]?.[0]}>{WORD[s]?.[1] ?? s}</Chip>;

export function LogbookTemplates() {
  const can = useCan();
  const { navigate } = useRouter();
  const list = useApi<Row[]>("/api/v1/logbook-templates");
  const [browsing, setBrowsing] = useState(false), [view, setView] = useState("now");
  const rows = (list.data ?? []).filter((t) => (view === "all" ? true : view === "draft" ? t.status === "draft" : t.status !== "retired"));
  return <><PageHeader title="Logbook templates" intro="The approved format of every logbook: its page, its columns and its number. Somebody other than its designer approves it before use." actions={<>
      {can("logbook.request") && <Link className="btn btn-secondary" to="/logbook-requests/new">Ask Ardva</Link>}
      {can("logbook.design") && <><Button onClick={() => setBrowsing(true)}>Standard library</Button><Button variant="primary" onClick={() => navigate("/logbook-formats/new")}>New template</Button></>}</>} />
    <ErrorBanner error={list.error} />
    <div className="two-col narrow"><SelectField label="Show" value={view} onChange={setView} options={[{ value: "now", label: "In use and drafts" }, { value: "draft", label: "Drafts only" }, { value: "all", label: "All versions" }]} /></div>
    {!list.data ? <Loading /> : rows.length === 0 ? <Empty title="No templates yet" /> : <DataTable label="Logbook templates" rows={rows} rowKey={(t) => t.id} columns={[
      { key: "c", label: "Code", sort: (t) => t.code, cell: (t) => <Link to={`/logbook-formats/${t.id}`}>{t.code}</Link> }, { key: "n", label: "Name", sort: (t) => t.name, cell: (t) => <>{t.name}<div className="hint">{t.purpose}</div></> },
      { key: "f", label: "Format number", cell: (t) => t.format_no ?? "—" }, { key: "v", label: "Version", cell: (t) => t.version_no }, { key: "k", label: "Columns", cell: (t) => t.columns.length },
      { key: "p", label: "Procedure", cell: (t) => (t.governing_document_id ? <Link to={`/documents/${t.governing_document_id}`}>{t.governing_document_number}</Link> : "—") },
      { key: "s", label: "Status", sort: (t) => t.status, cell: (t) => <State s={t.status} /> }, { key: "e", label: "In use from", sort: (t) => t.effective_at, cell: (t) => formatDate(t.effective_at) }]} />}
    {browsing && <LibraryDialog onClose={() => setBrowsing(false)} onImported={(id) => navigate(`/logbook-formats/${id}`)} />}</>;
}

const EMPTY: Format = { name: "", purpose: "", header: [], columns: [{ key: "date", label: "Date", type: "date", required: true, critical: false }], layout: { ...PLAIN }, instructions: "" };
const detailsOf = (t: Row): Details => ({ department_id: t.department_id ?? "", governing_document_id: t.governing_document_id ?? "", form_no: t.form_no ?? "", verify_all: t.verify_all, change_reason: t.change_reason ?? "", quality_change_id: t.quality_change_id ?? "" });
const CRUMBS = [{ label: "Logbook templates", to: "/modules/documents/templates" }];

export function FormatPage({ id }: { id: string }) {
  const fresh = id === "new";
  const { navigate } = useRouter();
  const { me } = useSession();
  const r = useApi<Detail>(fresh ? null : `/api/v1/logbook-templates/${id}`);
  const [f, setF] = useState<Format>(EMPTY), [d, setD] = useState<Details>(NO_DETAILS), [code, setCode] = useState(""), [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false), [approving, setApproving] = useState(false), [next, setNext] = useState(false), [side, setSide] = useState(false), [notice, setNotice] = useState("");
  const go = useTry(r.reload);
  useEffect(() => { if (r.data) { const { name, purpose, header, columns, layout, instructions } = r.data.format; setF({ name, purpose, header, columns, layout, instructions }); setD(detailsOf(r.data.format)); setDirty(false); } }, [r.data]);
  useEffect(() => { if (!dirty) return; const w = (e: BeforeUnloadEvent) => e.preventDefault(); window.addEventListener("beforeunload", w); return () => window.removeEventListener("beforeunload", w); }, [dirty]);
  if (!fresh && !r.data) return r.error ? <ErrorBanner error={r.error} /> : <Loading />;
  const t = r.data?.format, editing = fresh || (t!.status === "draft" && r.data!.can.design), bad = problems(f);
  const change = (x: Format) => { setF(x); setDirty(true); }, tell = (x: Details) => { setD(x); setDirty(true); };
  const open = r.data?.versions.find((v) => v.status === "draft"), later = t && t.version_no > 1;
  const create = () => go.run(async () => { const o = await api.post<{ id: string }>("/api/v1/logbook-templates", { code, ...cleanFormat(f), ...sendDetails(d) }); setDirty(false); navigate(`/logbook-formats/${o.id}`, { replace: true }); }, false);
  const approve = async (input: SignatureInput) => { await api.post(`/api/v1/logbook-templates/${id}/approve`, { row_version: t!.row_version, comment: input.reason || null, signature: input.signature }); setApproving(false); setNotice("Approved. New logbooks use it from now on."); await r.reload(); };
  const list = (go.error?.details.problems as string[] | undefined) ?? [];
  return <><PageHeader title={fresh ? "New logbook template" : `${t!.code} version ${t!.version_no}`} crumbs={CRUMBS} status={t && <State s={t.status} />} intro={t ? <>{t.name}{t.format_no && ` · format ${t.format_no}`}{t.governing_document_id && <> · <Link to={`/documents/${t.governing_document_id}`}>{t.governing_document_number} {t.governing_document_title}</Link></>}</> : "Draw the page, save it as a draft, and have somebody else approve it."}
      actions={fresh ? <Button variant="primary" busy={go.busy} disabled={bad.length > 0 || code.length < 2} onClick={() => void create()}>Create draft</Button> : <>
        {t!.status === "draft" && r.data!.can.design && <Button variant="primary" disabled={!dirty || bad.length > 0} onClick={() => setSaving(true)}>Save</Button>}
        {t!.status === "draft" && r.data!.can.approve && <Button variant="primary" disabled={dirty} title={dirty ? "Save first" : undefined} onClick={() => setApproving(true)}>Approve</Button>}
        {t!.status === "effective" && r.data!.can.design && !open && <Button onClick={() => setNext(true)}>New version</Button>}
        {t!.status === "effective" && me.permissions.includes("logbook.request") && <Link className="btn btn-secondary" to={`/logbook-requests/new?template=${encodeURIComponent(t!.code)}`}>Ask Ardva to change it</Link>}
        <a className="btn btn-secondary" href={`/api/v1/logbook-templates/${id}/pdf`} target="_blank" rel="noreferrer">PDF</a></>} />
    {notice && <Banner tone="success">{notice}</Banner>}<ErrorBanner error={go.error} />{list.length > 0 && <ul>{list.map((x) => <li key={x}>{x}</li>)}</ul>}
    {t?.status === "effective" && open && <Banner tone="info">A newer version is being worked on. <Link to={`/logbook-formats/${open.id}`}>Show version {open.version_no}</Link></Banner>}
    {t?.status === "draft" && !r.data!.can.design && !r.data!.can.approve && <Banner tone="info">This draft waits for the approval of somebody other than {t.created_by_name}.</Banner>}
    {t?.origin?.prepared_by && <p className="hint">Prepared by {t.origin.prepared_by} of Ardva, started from {t.origin.from}.</p>}
    {fresh && <section className="card form-card"><TextField label="Code" value={code} onChange={(v) => setCode(v.toUpperCase().replace(/[^A-Z0-9-]/g, ""))} hint="For example TEMP-HUM. It stays the same for every version." maxLength={30} /></section>}
    {r.data?.before && <div className="action-row"><Button aria-pressed={side} icon="compare" onClick={() => setSide(!side)}>{side ? "Hide" : "Show"} version {r.data.compared_with} beside it</Button></div>}
    {side && r.data?.before && <section className="card"><h2>Version {r.data.compared_with}</h2><PaperEditor readOnly value={r.data.before} identity={r.data.identity} /></section>}
    <PaperEditor value={f} readOnly={!editing} original={r.data?.before ?? undefined} onChange={change} identity={r.data?.identity ?? { company: { legal_name: me.tenant.name } }} formatNo={t?.format_no ?? undefined}
                 preview={me.permissions.includes("logbook.design") || me.permissions.includes("logbook.approve") ? (x) => api.bytes("/api/v1/logbook-templates/preview", { name: x.name, columns: cleanFormat(x).columns, header: cleanFormat(x).header, layout: cleanFormat(x).layout, instructions: x.instructions, department_id: d.department_id || null, format_no: t?.format_no ?? null, version_no: t?.version_no ?? 1 }) : undefined} />
    <div className="home-grid"><section className="card"><h2>About this format</h2>{editing ? <FormatDetails value={d} onChange={tell} reasonNeeded={!!later} reasonHint={later ? "The approver reads this. A new version is not approved without it." : undefined} />
        : <dl className="facts"><dt>Designed by</dt><dd>{t!.created_by_name}, {formatDateTime(t!.created_at, me.tenant.time_zone)}</dd>{t!.change_reason && <><dt>Reason</dt><dd>{t!.change_reason}</dd></>}<dt>Verification</dt><dd>{t!.verify_all ? "Every entry" : "Critical columns and values outside the limits"}</dd>
          {t!.governing_number && <><dt>Approved under</dt><dd>{t!.governing_number} version {t!.governing_version}</dd></>}{t!.effective_at && <><dt>In use from</dt><dd>{formatDateTime(t!.effective_at, me.tenant.time_zone)}</dd></>}{t!.ended_at && <><dt>Until</dt><dd>{formatDateTime(t!.ended_at, me.tenant.time_zone)}</dd></>}
          {r.data!.signatures.map((s, i) => [<dt key={`${i}m`}>{s.meaning === "approved" ? "Approved by" : s.meaning}</dt>, <dd key={`${i}s`}>{s.signer_name}, {formatDateTime(s.signed_at, me.tenant.time_zone)}{s.reason && <div className="hint">{s.reason}</div>}</dd>])}</dl>}</section>
      {!fresh && <div className="stack">{r.data!.compared_with && <section className="card"><h2>What is different from version {r.data!.compared_with}</h2><ChangeList changes={r.data!.changes} none={dirty ? "Save to see the differences." : undefined} /></section>}
        <section className="card"><h2>Versions</h2><DataTable quiet label="Versions" rows={r.data!.versions} rowKey={(v) => v.id} rowClass={(v) => (v.id === id ? "row-on" : undefined)} columns={[{ key: "v", label: "Version", cell: (v) => <Link to={`/logbook-formats/${v.id}`}>{v.version_no}</Link> }, { key: "n", label: "Number", cell: (v) => v.format_no ?? "—" },
          { key: "s", label: "Status", cell: (v) => <State s={v.status} /> }, { key: "r", label: "Reason", cell: (v) => v.change_reason ?? "—" }, { key: "f", label: "In use from", cell: (v) => formatDate(v.effective_at) }]} /></section>
        <section className="card"><h2>Logbooks that use it</h2>{r.data!.books.length === 0 ? <p className="hint">None yet.</p> : <ul className="plain">{r.data!.books.map((b) => <li key={b.id}><Link to={`/logbooks/${b.id}`}>{b.number} {b.title}</Link> <span className="hint">version {b.template_version}, {b.status}</span></li>)}</ul>}</section></div>}</div>
    {t && <ReasonDialog open={saving} title="Save template" onClose={() => setSaving(false)} onConfirm={async (reason) => { await api.patch(`/api/v1/logbook-templates/${id}`, { ...cleanFormat(f), ...sendDetails(d), row_version: t.row_version, reason }); setSaving(false); setNotice("Saved."); await r.reload(); }}><p>The reason goes into the audit trail.</p></ReasonDialog>}
    {t && <ReasonDialog open={next} title={`New version of ${t.code}`} action="Start the draft" onClose={() => setNext(false)} onConfirm={async (reason) => { const o = await api.post<{ id: string }>(`/api/v1/logbook-templates/${id}/new-version`, { change_reason: reason }); setNext(false); navigate(`/logbook-formats/${o.id}`); }}><p>Version {t.version_no} stays in use until the new one is approved. Open logbooks keep the version they were opened with.</p></ReasonDialog>}
    {t && <SignatureDialog open={approving} title={`Approve ${t.code} version ${t.version_no}`} meaning="Approved" signerName={me.user.full_name} needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
      summary={<>{r.data!.compared_with ? <ChangeList changes={r.data!.changes} /> : <p>{t.name}: {t.columns.map((c) => c.label).join(", ")}</p>}</>} onSign={approve} onClose={() => setApproving(false)} />}</>;
}

function LibraryDialog({ onClose, onImported }: { onClose: () => void; onImported: (id: string) => void }) {
  const [category, setCategory] = useState("1"), [shown, setShown] = useState<string | null>(null);
  const lib = useApi<Library>(`/api/v1/logbook-library?category=${category}`);
  const { me } = useSession(), go = useTry();
  const one = lib.data?.logbooks.find((l) => l.id === shown);
  const take = (id: string) => go.run(async () => onImported((await api.post<{ id: string }>(`/api/v1/logbook-library/${id}/import`)).id));
  return <Dialog open title="Standard logbook library" onClose={onClose} wide><p className="hint">Adding one makes a draft template in your company that you can change before approval.</p><ErrorBanner error={lib.error ?? go.error} />
    <SelectField label="Category" value={category} onChange={(v) => { setCategory(v); setShown(null); }} options={(lib.data?.categories ?? []).map((c) => ({ value: c.code, label: `${c.name} (${c.logbooks})` }))} />
    {one && <section className="card"><h2>{one.name}</h2><PaperEditor readOnly value={{ purpose: "", layout: {}, instructions: "", ...one }} identity={{ company: { legal_name: me.tenant.name } }} /></section>}
    {!lib.data ? <Loading /> : <DataTable quiet label="Standard logbooks" rows={lib.data.logbooks} rowKey={(l) => l.id} columns={[{ key: "i", label: "No.", cell: (l) => l.id }, { key: "n", label: "Logbook", cell: (l) => <button type="button" className="link-btn" aria-expanded={shown === l.id} onClick={() => setShown(shown === l.id ? null : l.id)}>{l.name}</button> },
      { key: "c", label: "Columns", cell: (l) => l.columns.length }, { key: "a", label: "Actions", className: "actions-cell", cell: (l) => (l.imported_as ? <Chip tone="info">in use as {l.imported_as}</Chip> : <Button busy={go.busy} onClick={() => void take(l.id)}>Add</Button>) }]} />}</Dialog>;
}
