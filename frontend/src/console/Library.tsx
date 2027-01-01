// The library of standard logbooks with its versions, and the workspace where one is adapted for a company.
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { DataTable } from "../components/DataTable";
import { ChangeList, PaperEditor, type Change } from "../components/PaperEditor";
import { ReasonDialog } from "../components/ReasonDialog";
import { Banner, Button, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { Link, useRouter } from "../lib/router";
import { ADAPT, StatusChip } from "../lib/requestWords";
import { cleanFormat, problems, type Format, type Identity } from "../lib/paper";
import { formatDateTime, useApi } from "../lib/useApi";
import { AdaptList } from "./Requests";
import type { AdaptRow, Adaptation, CompanyRow } from "./types";
import { useTry } from "../lib/useTry";

type LibRow = { id: string; category: string; category_name: string; name: string; purpose: string; department: string; governing_sop: string; version_no: number; available: boolean; columns: number; open_version_id: string | null; open_status: string | null; open_version: number | null; companies: number | null };
type Version = Format & { id: string; library_id: string; version_no: number; category: string; department: string; governing_sop: string; change_note: string; status: string; created_by: string | null; created_by_name: string | null; created_at: string; reviewed_by_name: string | null; published_at: string | null; review_note: string | null; row_version: number; changes: Change[] };
type Lib = { categories: { code: string; name: string }[]; logbooks: LibRow[]; may_change: boolean };
const SAMPLE: Identity = { company: { legal_name: "Company name", registered_address: "Registered address" } };
const VSTATE: Record<string, [string, "neutral" | "good" | "warn" | "info"]> = { draft: ["Draft", "neutral"], in_review: ["Waiting for review", "warn"], published: ["Published", "good"], superseded: ["Replaced", "neutral"], withdrawn: ["Withdrawn", "neutral"] };

export function LibraryList() {
  const lib = useApi<Lib>("/platform/v1/library");
  const [cat, setCat] = useState(""), [find, setFind] = useState("");
  const rows = (lib.data?.logbooks ?? []).filter((l) => (!cat || l.category === cat) && (!find || `${l.id} ${l.name} ${l.department}`.toLowerCase().includes(find.toLowerCase())));
  return <><PageHeader title="Logbook library" intro="The standard logbooks companies start from. A change is published by a second person; what a company already uses stays as it is." actions={lib.data?.may_change && <Link className="btn btn-primary" to="/console/library/new">New standard logbook</Link>} />
    <ErrorBanner error={lib.error} />{!lib.data ? <Loading /> : <><div className="inline-form"><TextField label="Find" type="search" value={find} onChange={setFind} /><SelectField label="Category" value={cat} options={[{ value: "", label: "All" }, ...lib.data.categories.map((c) => ({ value: c.code, label: c.name }))]} onChange={setCat} /></div>
      {rows.length === 0 ? <Empty title="No logbooks match" /> : <DataTable label="Standard logbooks" rows={rows} rowKey={(l) => l.id} columns={[{ key: "i", label: "No.", sort: (l) => l.id, cell: (l) => l.id }, { key: "n", label: "Logbook", sort: (l) => l.name, cell: (l) => <><Link to={`/console/library/${l.id}`}>{l.name}</Link><div className="hint">{[l.category_name, l.department].filter(Boolean).join(" · ")}</div></> },
        { key: "c", label: "Columns", sort: (l) => l.columns, cell: (l) => l.columns }, { key: "v", label: "Version", cell: (l) => (l.version_no ? <>v{l.version_no}{!l.available && <div className="hint">withdrawn</div>}</> : "Not published") },
        { key: "o", label: "Being changed", cell: (l) => l.open_status && <Chip tone={VSTATE[l.open_status][1]}>{`v${l.open_version} ${VSTATE[l.open_status][0].toLowerCase()}`}</Chip> }, { key: "u", label: "Companies using it", sort: (l) => l.companies ?? 0, cell: (l) => l.companies ?? 0 }]} />}</>}</>;
}

const details = (v: Partial<Version>) => ({ category: v.category ?? "", department: v.department ?? "", governing_sop: v.governing_sop ?? "", change_note: v.change_note ?? "" });
function LibraryForm({ start, categories, original, onSave, onDirty, fixed }: { start: Format & Partial<Version>; categories: Lib["categories"]; original?: Format; onSave: (body: object) => Promise<unknown>; onDirty?: (d: boolean) => void; fixed?: boolean }) {
  const [f, setF] = useState<Format>({ name: start.name, purpose: start.purpose, header: start.header, columns: start.columns, layout: start.layout, instructions: start.instructions });
  const [d, setD] = useState(details(start));
  const go = useTry();
  const change = (x: Format) => { setF(x); onDirty?.(true); }, put = (k: string) => (v: string) => { setD({ ...d, [k]: v }); onDirty?.(true); };
  return <><ErrorBanner error={go.error} /><div className="form-grid"><SelectField label="Category" value={d.category} options={[{ value: "", label: "Choose" }, ...categories.map((c) => ({ value: c.code, label: c.name }))].filter((o) => !fixed || o.value === d.category)} onChange={put("category")} />
      <TextField label="Usually kept by" value={d.department} onChange={put("department")} /><TextField label="Kind of procedure it belongs to" value={d.governing_sop} onChange={put("governing_sop")} /></div>
    <TextArea label="What changes and why" value={d.change_note} onChange={put("change_note")} />
    <PaperEditor value={f} onChange={change} original={original} identity={SAMPLE} preview={(x) => api.bytes("/platform/v1/preview", cleanFormat(x))} />
    <div className="action-row"><Button variant="primary" busy={go.busy} disabled={problems(f).length > 0 || !d.category || d.change_note.trim().length < 3} onClick={() => void go.run(async () => { await onSave({ ...cleanFormat(f), ...d }); onDirty?.(false); }, false)}>Save the draft</Button></div></>;
}

export function NewLibraryItem() {
  const lib = useApi<Lib>("/platform/v1/library");
  const { navigate } = useRouter();
  if (!lib.data) return lib.error ? <ErrorBanner error={lib.error} /> : <Loading />;
  return <><PageHeader title="New standard logbook" crumbs={[{ label: "Logbook library", to: "/console/library" }]} />
    <LibraryForm categories={lib.data.categories} start={{ name: "", purpose: "", header: [], instructions: "", layout: {}, columns: [{ key: "date", label: "Date", type: "date", required: true, critical: false }], change_note: "First issue" }}
      onSave={async (b) => { const o = await api.post<{ library_id: string }>("/platform/v1/library", b); navigate(`/console/library/${o.library_id}`); }} /></>;
}

export function LibraryItem({ id }: { id: string }) {
  const item = useApi<{ versions: Version[]; may_change: boolean; me: string }>(`/platform/v1/library/${id}`);
  const lib = useApi<Lib>("/platform/v1/library");
  const { navigate } = useRouter();
  const [note, setNote] = useState<{ v: Version; to: string; title: string } | null>(null), [starting, setStarting] = useState(false), [dirty, setDirty] = useState(false), [picking, setPicking] = useState(false);
  const go = useTry(item.reload);
  if (!item.data || !lib.data) return item.error ? <ErrorBanner error={item.error} /> : <Loading />;
  const vs = item.data.versions, open = vs.find((v) => v.status === "draft" || v.status === "in_review"), now = vs.find((v) => v.status === "published"), show = open ?? now ?? vs[0], may = item.data.may_change;
  const move = (v: Version, status: string, text: string | null = null) => api.post(`/platform/v1/library-versions/${v.id}/status`, { status, note: text, row_version: v.row_version });
  const editing = may && (starting || open?.status === "draft");
  return <><PageHeader title={`${id} ${show.name}`} status={<Chip tone={VSTATE[show.status][1]}>{`Version ${show.version_no}: ${VSTATE[show.status][0].toLowerCase()}`}</Chip>} crumbs={[{ label: "Logbook library", to: "/console/library" }]} actions={<>
      {now && <Button onClick={() => setPicking(true)}>Adapt for a company</Button>}
      {may && !open && !starting && <Button variant="primary" onClick={() => setStarting(true)}>Prepare the next version</Button>}
      {may && open?.status === "draft" && <><Button onClick={() => setNote({ v: open, to: "withdrawn", title: "Drop this draft" })}>Drop the draft</Button><Button variant="primary" busy={go.busy} disabled={dirty} title={dirty ? "Save the draft first" : undefined} onClick={() => void go.run(() => move(open, "in_review"))}>Send for review</Button></>}
      {may && open?.status === "in_review" && open.created_by !== item.data.me && <><Button onClick={() => setNote({ v: open, to: "draft", title: "Send the version back" })}>Send back</Button><Button variant="primary" busy={go.busy} onClick={() => void go.run(() => move(open, "published"))}>Publish</Button></>}
      {may && !open && now && <Button variant="danger" onClick={() => setNote({ v: now, to: "withdrawn", title: "Withdraw from the library" })}>Withdraw</Button>}</>} />
    <ErrorBanner error={go.error} />
    {open?.status === "in_review" && open.created_by === item.data.me && <Banner tone="info">A colleague reviews and publishes this version. The person who wrote it does not.</Banner>}
    {open?.review_note && open.status === "draft" && <Banner tone="warning">Sent back: {open.review_note}</Banner>}
    {editing ? <LibraryForm key={open?.row_version ?? "new"} fixed categories={lib.data.categories} start={open ?? { ...show, change_note: "" }} original={now} onDirty={setDirty} onSave={async (b) => {
        if (open) await api.patch(`/platform/v1/library-versions/${open.id}`, { ...b, row_version: open.row_version }); else await api.post(`/platform/v1/library/${id}/versions`, b); setStarting(false); await item.reload(); }} />
      : <><PaperEditor readOnly value={show} identity={SAMPLE} preview={(x) => api.bytes("/platform/v1/preview", cleanFormat(x))} />{show.instructions && <section className="card"><h2>Instructions</h2><p className="pre">{show.instructions}</p></section>}</>}
    <section className="card"><h2>Versions</h2>{vs.map((v) => <details key={v.id} open={v === open}><summary>Version {v.version_no}: {VSTATE[v.status][0].toLowerCase()} · {v.change_note}</summary><p className="hint">{[v.created_by_name && `Written by ${v.created_by_name}`, v.reviewed_by_name && `reviewed by ${v.reviewed_by_name}`, formatDateTime(v.published_at ?? v.created_at)].filter(Boolean).join(", ")}</p>
      <ChangeList changes={v.changes} none={v.version_no === 1 ? "The first version." : "Nothing is different from the version before."} /></details>)}</section>
    <ReasonDialog open={!!note} title={note?.title ?? ""} tone={note?.to === "withdrawn" ? "danger" : "primary"} action={note?.to === "draft" ? "Send back" : "Withdraw"} onClose={() => setNote(null)} onConfirm={async (r) => { await move(note!.v, note!.to, r); setNote(null); await item.reload(); }} />
    {picking && <PickCompany onClose={() => setPicking(false)} onPick={async (tenant_id) => { const o = await api.post<{ id: string }>("/platform/v1/adaptations", { tenant_id, library_id: id }); navigate(`/console/adaptations/${o.id}`); }} />}</>;
}

function PickCompany({ onPick, onClose }: { onPick: (id: string) => Promise<unknown>; onClose: () => void }) {
  const list = useApi<CompanyRow[]>("/platform/v1/companies");
  const [id, setId] = useState("");
  const go = useTry();
  return <Dialog open title="Adapt for a company" onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!id} busy={go.busy} onClick={() => void go.run(() => onPick(id), false)}>Open the page</Button></>}>
    <ErrorBanner error={go.error ?? list.error} /><SelectField find label="Company" value={id} options={[{ value: "", label: "Choose" }, ...(list.data ?? []).filter((c) => c.status === "active").map((c) => ({ value: c.id, label: c.name }))]} onChange={setId} />
    <p className="hint">The company reviews what you prepare and approves it itself.</p></Dialog>;
}

export function Adaptations() {
  const list = useApi<AdaptRow[]>("/platform/v1/adaptations");
  return <><PageHeader title="Adaptations" intro="Logbooks prepared for a company, and where each one stands." crumbs={[{ label: "Logbook requests", to: "/console/requests" }]} /><ErrorBanner error={list.error} />{!list.data ? <Loading /> : list.data.length ? <AdaptList company rows={list.data} /> : <Empty title="None yet" />}</>;
}

export function AdaptationPage({ id }: { id: string }) {
  const a = useApi<Adaptation>(`/platform/v1/adaptations/${id}`);
  const [f, setF] = useState<Format | null>(null), [note, setNote] = useState(""), [dirty, setDirty] = useState(false), [side, setSide] = useState(false), [sending, setSending] = useState(false), [message, setMessage] = useState(""), [back, setBack] = useState(false);
  const go = useTry(a.reload);
  useEffect(() => { if (a.data) { const { name, purpose, header, columns, layout, instructions } = a.data; setF({ name, purpose, header, columns, layout, instructions }); setNote(a.data.note); setDirty(false); } }, [a.data]);
  useEffect(() => { if (!dirty) return; const w = (e: BeforeUnloadEvent) => e.preventDefault(); window.addEventListener("beforeunload", w); return () => window.removeEventListener("beforeunload", w); }, [dirty]);
  if (!a.data || !f) return a.error ? <ErrorBanner error={a.error} /> : <Loading />;
  const d = a.data, editing = d.status === "draft" && d.may_work;
  const save = () => go.run(() => api.patch(`/platform/v1/adaptations/${id}`, { ...cleanFormat(f), note, row_version: d.row_version }));
  return <><PageHeader title={d.name} status={<StatusChip s={d.status} of={ADAPT} />} crumbs={[{ label: "Adaptations", to: "/console/adaptations" }]} intro={<>For <Link to={`/console/companies/${d.tenant_id}`}>{d.company}</Link> · round {d.round} · started from {d.original.from}{d.request_id && <> · <Link to={`/console/requests/${d.request_id}`}>{d.request_number}</Link></>}</>}
      actions={d.may_work && <>{d.status === "submitted" && <Button onClick={() => setBack(true)}>Take it back</Button>}{editing && <><Button onClick={() => setBack(true)}>Drop it</Button><Button busy={go.busy} disabled={!dirty || problems(f).length > 0} onClick={() => void save()}>Save</Button>
        <Button variant="primary" disabled={dirty || problems(f).length > 0} title={dirty ? "Save first" : undefined} onClick={() => setSending(true)}>Send to the company</Button></>}</>} />
    <ErrorBanner error={go.error} />
    {d.status === "submitted" && <Banner tone="info">The company is reviewing this. It goes into use only when the company's own quality unit approves it.</Banner>}
    {d.status === "approved" && <Banner tone="success">Approved by the company as {d.approved_version}.</Banner>}
    {d.status === "rejected" && <Banner tone="warning">Sent back by {d.decided_by_name}: {d.decided_reason}</Banner>}
    <div className="action-row"><Button aria-pressed={side} icon="compare" onClick={() => setSide(!side)}>{side ? "Hide the original" : "Show the original beside it"}</Button></div>
    {side && <section className="card"><h2>{d.original.from}</h2><PaperEditor readOnly value={d.original} identity={d.identity} /></section>}
    <PaperEditor value={f} readOnly={!editing} original={d.original} identity={d.identity} onChange={(x) => { setF(x); setDirty(true); }} preview={(x) => api.bytes("/platform/v1/preview", { ...cleanFormat(x), adaptation_id: id })} />
    <section className="card"><h2>What is different from the original</h2><ChangeList changes={d.changes} none={dirty ? "Save to see the differences." : undefined} />
      {editing ? <TextArea label="A note for the company" value={note} maxLength={4000} onChange={(v) => { setNote(v); setDirty(true); }} /> : d.note && <p className="pre">{d.note}</p>}
      <p className="hint">Prepared by {d.created_by_name}{d.submitted_at && `, sent by ${d.submitted_by_name} on ${formatDateTime(d.submitted_at)}`}</p></section>
    <Dialog open={sending} title="Send to the company" onClose={() => setSending(false)} footer={<><Button onClick={() => setSending(false)}>Cancel</Button><Button variant="primary" busy={go.busy} onClick={async () => { if (await go.run(() => api.post(`/platform/v1/adaptations/${id}/send`, { row_version: d.row_version, message: message.trim() || null }))) setSending(false); }}>Send</Button></>}>
      <p>{d.company} reviews it, takes it into its own register under its own change control, and approves it there. You cannot change it while the company has it.</p><ErrorBanner error={go.error} /><TextArea label="Message" value={message} onChange={setMessage} /></Dialog>
    <ReasonDialog open={back} title={d.status === "draft" ? "Drop this draft" : "Take it back from the company"} action={d.status === "draft" ? "Drop" : "Take back"} onClose={() => setBack(false)} onConfirm={async (reason) => { await api.post(`/platform/v1/adaptations/${id}/take-back`, { row_version: d.row_version, reason }); setBack(false); await a.reload(); }} /></>;
}
