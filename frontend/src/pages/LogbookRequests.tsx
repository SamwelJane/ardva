// The company asks Ardva for logbooks here, answers questions, and decides on what Ardva prepares. What it takes over
// becomes a draft in its own register: only the company's own approval puts it into use.
import { useState } from "react";
import { api } from "../api/client";
import type { Department, Library, Template } from "../api/types";
import { DataTable } from "../components/DataTable";
import { UploadField } from "../components/Files";
import { FormatDetails, NO_DETAILS, sendDetails } from "../components/FormatDetails";
import { type Change, ChangeList, PaperEditor } from "../components/PaperEditor";
import { ReasonDialog } from "../components/ReasonDialog";
import { Talk } from "../components/Talk";
import { Banner, Button, Checkbox, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import type { AdaptRow, ReqEvent } from "../console/types";
import type { Format, Identity } from "../lib/paper";
import { ADAPT, KEEPING, KIND, PRIORITY, StatusChip } from "../lib/requestWords";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { useTry } from "../lib/useTry";

type Row = { id: string; number: string; kind: string; title: string; status: string; priority: string; site: string; department: string; template_code: string | null; library_id: string | null; needed_by: string | null; due_on: string | null;
  submitted_at: string | null; updated_at: string; requested_by_name: string; row_version: number; ardva_wrote_at: string | null };
type Full = Row & { description: string; reason: string; proposed: string; justification: string; site_id: string | null; department_id: string | null; procedure: string; keeping: string; attachments: string[]; decided_reason?: string | null;
  files: { id: string; name: string }[]; events: ReqEvent[]; adaptations: AdaptRow[]; may_request: boolean; may_design: boolean; template_id: string | null };
type Mine = { requests: Row[]; adaptations: AdaptRow[]; may_request: boolean; may_design: boolean };
const LIST = { label: "Logbook requests", to: "/modules/documents/requests" };
const DONE = ["approved", "rejected", "completed"];

export function LogbookRequests() {
  const list = useApi<Mine>("/api/v1/logbook-requests");
  const { me } = useSession();
  const [all, setAll] = useState(false);
  if (!list.data) return list.error ? <ErrorBanner error={list.error} /> : <Loading />;
  const d = list.data, waiting = d.adaptations.filter((a) => a.status === "submitted"), rows = d.requests.filter((r) => all || !DONE.includes(r.status));
  return <><PageHeader title="Logbook requests" intro="Ask Ardva for a new logbook or a change to one. What Ardva prepares goes into use only after your own quality unit approves it." actions={d.may_request && <Link className="btn btn-primary" to="/logbook-requests/new">New request</Link>} />
    {waiting.length > 0 && <section className="card"><h2>Prepared by Ardva, waiting for your decision</h2><ul className="plain">{waiting.map((a) => <li key={a.id}><Link to={`/logbook-adaptations/${a.id}`}>{a.name}</Link> <span className="hint">round {a.round}{a.request_number && `, ${a.request_number}`}, sent {formatDateTime(a.submitted_at, me.tenant.time_zone)}</span></li>)}</ul></section>}
    <Checkbox label="Also show the finished ones" checked={all} onChange={setAll} />
    {rows.length === 0 ? <Empty title={all ? "No requests yet" : "No open requests"} /> : <DataTable label="Logbook requests" rows={rows} rowKey={(r) => r.id} columns={[
      { key: "n", label: "Number", sort: (r) => r.number, cell: (r) => <Link to={`/logbook-requests/${r.id}`}>{r.number}</Link> }, { key: "t", label: "What is asked", cell: (r) => <>{r.title}<div className="hint">{KIND[r.kind]}{r.template_code && ` · ${r.template_code}`}</div></> },
      { key: "d", label: "For", cell: (r) => [r.department, r.site].filter(Boolean).join(" · ") || "The whole company" }, { key: "s", label: "Status", sort: (r) => r.status, cell: (r) => <StatusChip s={r.status} /> },
      { key: "p", label: "Priority", cell: (r) => PRIORITY[r.priority] }, { key: "b", label: "Asked by", cell: (r) => r.requested_by_name }, { key: "u", label: "Last change", sort: (r) => r.updated_at, cell: (r) => formatDateTime(r.updated_at, me.tenant.time_zone) }]} />}</>;
}

const BLANK = { kind: "new", title: "", description: "", reason: "", proposed: "", justification: "", site_id: "", department_id: "", procedure: "", keeping: "electronic", priority: "normal", needed_by: "", library_id: "", template_code: "" };
type Form = typeof BLANK;
const ABOUT = ["modify", "add_columns", "remove_columns", "layout", "header_fields"];

export function RequestForm({ id }: { id?: string }) {
  const r = useApi<Full>(id ? `/api/v1/logbook-requests/${id}` : null);
  if (id && !r.data) return r.error ? <ErrorBanner error={r.error} /> : <Loading />;
  return <RequestFields key={id ?? "new"} row={r.data} />;
}

function RequestFields({ row }: { row?: Full }) {
  const { navigate, path } = useRouter();
  const asked = new URLSearchParams(path.split("?")[1] ?? "");
  const [f, setF] = useState<Form>(() => (row ? Object.fromEntries(Object.keys(BLANK).map((k) => [k, (row as unknown as Record<string, string | null>)[k] ?? ""])) as Form
    : { ...BLANK, kind: asked.get("template") ? "modify" : "new", template_code: asked.get("template") ?? "", library_id: asked.get("library") ?? "" }));
  const [files, setFiles] = useState<{ id: string; name: string }[]>(row?.files ?? []), [adding, setAdding] = useState("");
  const sites = useApi<{ id: string; name: string }[]>("/api/v1/sites"), departments = useApi<Department[]>("/api/v1/departments"), templates = useApi<Template[]>("/api/v1/logbook-templates?status=effective"), library = useApi<Library>("/api/v1/logbook-library");
  const can = useCan(), go = useTry();
  const set = (k: keyof Form) => (v: string) => setF({ ...f, [k]: v });
  const bad = go.error?.details.fields as Record<string, string> | undefined;
  const ready = f.title.trim().length >= 5 && f.description.trim().length >= 10 && f.reason.trim().length >= 5 && (!ABOUT.includes(f.kind) || f.template_code) && (f.priority !== "urgent" || f.justification.trim().length >= 5);
  const body = () => ({ ...f, site_id: f.site_id || null, department_id: f.department_id || null, needed_by: f.needed_by || null, library_id: f.library_id || null, template_code: f.template_code || null, attachments: files.map((x) => x.id) });
  const save = (send: boolean) => go.run(async () => {
    const key = row ? row.id : (await api.post<{ id: string }>("/api/v1/logbook-requests", body())).id;
    let v = row ? (await api.patch<{ row_version: number }>(`/api/v1/logbook-requests/${key}`, { ...body(), row_version: row.row_version })).row_version : 0;
    if (send) { if (!row) v = (await api.get<Full>(`/api/v1/logbook-requests/${key}`)).row_version; await api.post(`/api/v1/logbook-requests/${key}/action`, { action: "submit", row_version: v }); }
    navigate(`/logbook-requests/${key}`);
  });
  const own = ABOUT.includes(f.kind);
  return <><PageHeader title={row ? `Change ${row.number}` : "New logbook request"} crumbs={[LIST]} intro="Say what the logbook is for and what has to be on the page. You can attach a photograph or a file of the book you use now." />
    <section className="card form-card">
      <SelectField label="What do you need?" value={f.kind} options={Object.entries(KIND).map(([value, label]) => ({ value, label }))} onChange={set("kind")} />
      {(own || f.template_code) && <SelectField find label="The logbook in use" error={bad?.template_code} value={f.template_code} onChange={set("template_code")} options={[{ value: "", label: "Choose one" }, ...(templates.data ?? []).map((t) => ({ value: t.code, label: `${t.code} ${t.name}` }))]} />}
      {!own && <SelectField find label="Close to one in the standard library?" hint="Ardva can start from it." error={bad?.library_id} value={f.library_id} onChange={set("library_id")} options={[{ value: "", label: "No, or not sure" }, ...(library.data?.logbooks ?? []).map((l) => ({ value: l.id, label: `${l.id} ${l.name}` }))]} />}
      <TextField label="Title" value={f.title} maxLength={200} onChange={set("title")} />
      <TextArea label="Description" hint="What is written in it, by whom and how often." rows={4} value={f.description} maxLength={8000} onChange={set("description")} />
      <TextArea label="Reason" value={f.reason} maxLength={4000} onChange={set("reason")} />
      <TextArea label="Columns, fields or changes you have in mind" value={f.proposed} maxLength={8000} onChange={set("proposed")} />
      <div className="two-col"><SelectField label="Site" value={f.site_id} onChange={set("site_id")} options={[{ value: "", label: "All sites" }, ...(sites.data ?? []).map((s) => ({ value: s.id, label: s.name }))]} />
        <SelectField label="Department" value={f.department_id} onChange={set("department_id")} options={[{ value: "", label: "All departments" }, ...(departments.data ?? []).filter((d) => !f.site_id || !d.site_id || d.site_id === f.site_id).map((d) => ({ value: d.id, label: d.name }))]} />
        <TextField label="Procedure it belongs to" value={f.procedure} maxLength={200} onChange={set("procedure")} />
        <SelectField label="How it is kept" value={f.keeping} options={Object.entries(KEEPING).map(([value, label]) => ({ value, label }))} onChange={set("keeping")} />
        <SelectField label="Priority" value={f.priority} options={Object.entries(PRIORITY).map(([value, label]) => ({ value, label }))} onChange={set("priority")} />
        <TextField label="Needed by" type="date" value={f.needed_by} onChange={set("needed_by")} /></div>
      <TextArea label={f.priority === "urgent" ? "Why it is urgent" : "What it means for your work if it waits"} error={bad?.justification} value={f.justification} maxLength={4000} onChange={set("justification")} />
      {files.length > 0 && <ul className="plain">{files.map((x) => <li key={x.id}>{x.name} <Button variant="ghost" onClick={() => setFiles(files.filter((y) => y.id !== x.id))}>Take off</Button></li>)}</ul>}
      {can("files.upload") && files.length < 10 && <UploadField key={files.length} label="Attach a file" hint="Ardva staff who work on this request can open it." value={adding} onChange={(v) => { if (v) { setFiles([...files, { id: v, name: `File ${files.length + 1}` }]); setAdding(""); } }} />}
      <ErrorBanner error={go.error} />
      <div className="action-row"><Button busy={go.busy} disabled={!ready} onClick={() => void save(false)}>Save as a draft</Button><Button variant="primary" busy={go.busy} disabled={!ready} onClick={() => void save(true)}>Send to Ardva</Button></div>
    </section></>;
}

export function RequestDetail({ id }: { id: string }) {
  const r = useApi<Full>(`/api/v1/logbook-requests/${id}`);
  const { me } = useSession(), zone = me.tenant.time_zone;
  const go = useTry(r.reload);
  const [ask, setAsk] = useState<"answer" | "withdraw" | null>(null);
  if (!r.data) return r.error ? <ErrorBanner error={r.error} /> : <Loading />;
  const q = r.data, act = (action: string, message: string | null = null) => api.post(`/api/v1/logbook-requests/${id}/action`, { action, message, row_version: q.row_version });
  const ready = q.adaptations.find((a) => a.status === "submitted");
  return <><PageHeader title={`${q.number} ${q.title}`} status={<StatusChip s={q.status} />} crumbs={[LIST]} intro={[KIND[q.kind], q.department, q.site].filter(Boolean).join(" · ")} actions={q.may_request && <>
      {q.status === "draft" && <><Link className="btn btn-secondary" to={`/logbook-requests/${id}/edit`}>Change it</Link><Button variant="primary" busy={go.busy} onClick={() => void go.run(() => act("submit"))}>Send to Ardva</Button></>}
      {q.status === "info_requested" && <Button variant="primary" onClick={() => setAsk("answer")}>Answer</Button>}
      {["draft", "submitted", "received", "under_review", "info_requested", "accepted"].includes(q.status) && <Button onClick={() => setAsk("withdraw")}>Withdraw</Button>}
      {q.status === "approved" && <Button variant="primary" busy={go.busy} onClick={() => void go.run(() => act("complete"))}>Close the request</Button>}</>} />
    <ErrorBanner error={go.error} />
    {ready && <Banner tone="warning">Ardva has prepared the logbook. <Link to={`/logbook-adaptations/${ready.id}`}>Look at it and decide</Link></Banner>}
    {q.status === "awaiting_change_control" && <Banner tone="info">The logbook is a draft in your register. <Link to="/modules/documents/templates">It waits for the approval of your quality unit</Link></Banner>}
    <div className="home-grid"><div className="stack"><section className="card"><h2>The request</h2><dl className="facts">
        {[["Asked by", q.requested_by_name], ["Sent", formatDateTime(q.submitted_at, zone)], ["Needed by", q.needed_by], ["Ardva plans it for", q.due_on], ["Priority", PRIORITY[q.priority]], ["Logbook in use", q.template_code], ["From the library", q.library_id], ["Procedure", q.procedure], ["Kept", KEEPING[q.keeping]]]
          .filter(([, v]) => v).flatMap(([k, v]) => [<dt key={`${k}t`}>{k}</dt>, <dd key={`${k}d`}>{v}</dd>])}</dl>
        {[["Description", q.description], ["Reason", q.reason], ["Columns, fields or changes", q.proposed], ["Meaning for the work", q.justification]].filter(([, v]) => v).map(([k, v]) => <div key={k}><h3>{k}</h3><p className="pre">{v}</p></div>)}
        {q.files.length > 0 && <><h3>Files</h3><ul>{q.files.map((f) => <li key={f.id}><a href={`/api/v1/files/${f.id}`}>{f.name}</a></li>)}</ul></>}</section>
      {q.adaptations.length > 0 && <section className="card"><h2>What Ardva prepared</h2><DataTable quiet label="Prepared logbooks" rows={q.adaptations} rowKey={(a) => a.id} columns={[{ key: "n", label: "Logbook", cell: (a) => <Link to={`/logbook-adaptations/${a.id}`}>{a.name}, round {a.round}</Link> },
        { key: "s", label: "Status", cell: (a) => <><StatusChip s={a.status} of={ADAPT} />{a.decided_reason && <div className="hint">{a.decided_reason}</div>}</> }, { key: "d", label: "Sent", cell: (a) => formatDateTime(a.submitted_at, zone) }]} /></section>}</div>
      <Talk events={q.events} mine="company" zone={zone} onSay={q.may_request && q.status !== "draft" && !DONE.includes(q.status) ? async (message) => { await api.post(`/api/v1/logbook-requests/${id}/messages`, { message }); await r.reload(); } : undefined} /></div>
    <ReasonDialog open={!!ask} title={ask === "answer" ? "Answer Ardva" : "Withdraw the request"} action={ask === "answer" ? "Send the answer" : "Withdraw"} onClose={() => setAsk(null)} onConfirm={async (m) => { await act(ask!, m); setAsk(null); await r.reload(); }} /></>;
}

type Adaptation = AdaptRow & Format & { original: Format & { from: string }; identity: Identity; changes: Change[]; in_use: { code: string; version_no: number; changes: Change[] } | null; template: { id: string; code: string; version_no: number; status: string } | null;
  may_take_over: boolean; may_refuse: boolean };

export function AdaptationReview({ id }: { id: string }) {
  const a = useApi<Adaptation>(`/api/v1/logbook-adaptations/${id}`);
  const { navigate } = useRouter();
  const [side, setSide] = useState(false), [taking, setTaking] = useState(false), [refusing, setRefusing] = useState(false), [again, setAgain] = useState(true), [code, setCode] = useState(""), [details, setDetails] = useState(NO_DETAILS);
  const go = useTry(a.reload);
  if (!a.data) return a.error ? <ErrorBanner error={a.error} /> : <Loading />;
  const d = a.data, open = d.status === "submitted";
  const take = () => go.run(async () => { const t = await api.post<{ template_id: string }>(`/api/v1/logbook-adaptations/${id}/take-over`, { ...sendDetails(details), code: code.trim() || null, change_reason: details.change_reason.trim(), row_version: d.row_version }); navigate(`/logbook-formats/${t.template_id}`); }, false);
  return <><PageHeader title={d.name} status={<StatusChip s={d.status} of={ADAPT} />} crumbs={[LIST, ...(d.request_id ? [{ label: d.request_number ?? "Request", to: `/logbook-requests/${d.request_id}` }] : [])]} intro={`Prepared by ${d.created_by_name} of Ardva, round ${d.round}. Started from ${d.original.from}.`}
      actions={open && <>{d.may_refuse && <Button onClick={() => setRefusing(true)}>Send it back</Button>}{d.may_take_over && <Button variant="primary" onClick={() => setTaking(true)}>Take it into our register</Button>}</>} />
    {open && <Banner tone="info">This is a proposal. Taking it over makes a draft in your register. It goes into use only when your quality unit approves that draft.</Banner>}
    {d.template && <Banner tone={d.template.status === "effective" ? "success" : "info"}><Link to={`/logbook-formats/${d.template.id}`}>{d.template.code} version {d.template.version_no}</Link> in your register was made from this.</Banner>}
    {d.note && <section className="card"><h2>Note from Ardva</h2><p className="pre">{d.note}</p></section>}
    <div className="action-row"><Button aria-pressed={side} icon="compare" onClick={() => setSide(!side)}>{side ? "Hide the original" : "Show the original beside it"}</Button><a className="btn btn-secondary" href={`/api/v1/logbook-adaptations/${id}/pdf`} target="_blank" rel="noreferrer">Printed page (PDF)</a></div>
    <div className={side ? "before-after" : undefined}>{side && <section><h2>Before: {d.original.from}</h2><PaperEditor readOnly value={d.original} identity={d.identity} /></section>}<section>{side && <h2>Prepared for you</h2>}<PaperEditor readOnly value={d} identity={d.identity} /></section></div>
    <section className="card"><h2>{d.in_use ? `What is different from ${d.in_use.code} version ${d.in_use.version_no}, which you use now` : "What is different from the original"}</h2><ChangeList changes={d.in_use ? d.in_use.changes : d.changes} /></section>
    <Dialog open={taking} wide title="Take it into our register" onClose={() => setTaking(false)} footer={<><Button onClick={() => setTaking(false)}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={details.change_reason.trim().length < 5 || (!d.template_code && !code.trim())} onClick={() => void take()}>Make the draft</Button></>}>
      <ErrorBanner error={go.error} />{d.template_code ? <p>It becomes the next version of {d.template_code}. The version in use stays in use until the new one is approved.</p> : <TextField label="Code in your register" hint="For example QC-ALC" value={code} onChange={(v) => setCode(v.toUpperCase())} maxLength={30} />}
      <FormatDetails value={details} onChange={setDetails} reasonNeeded={!!d.template_code} /></Dialog>
    <ReasonDialog open={refusing} title="Send it back to Ardva" action={again || !d.request_id ? "Send back" : "End the request"} onClose={() => setRefusing(false)} onConfirm={async (reason) => { await api.post(`/api/v1/logbook-adaptations/${id}/refuse`, { reason, again, row_version: d.row_version }); setRefusing(false); await a.reload(); }}>
      <p>Say what has to be different. Ardva reads this.</p>{d.request_id && <Checkbox label="Ardva should work on it again" checked={again} onChange={setAgain} />}</ReasonDialog></>;
}
