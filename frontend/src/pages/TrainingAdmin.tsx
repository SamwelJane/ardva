// Training as it is run: people and their files, programmes and who follows them, controlled documents and the training
// impact of their new versions, and assigning training to many people at once.
import { useState } from "react";
import type React from "react";
import { ApiError, api } from "../api/client";
import { DataTable } from "../components/DataTable";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { useListAddress } from "../components/RecordFilters";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { HELD, LATE, MayChip, StateChip, mayWork, because } from "../lib/trainingWords";
import { formatDateTime, useApi } from "../lib/useApi";
import { Share } from "./TrainingInsight";
import { History } from "./TrainingWork";
import type { Rec } from "./qualitySpecs";

const API = "/api/v1/training-records", LIST = "/modules/training";
const inDays = (days: number) => new Date(Date.now() + days * 86400000).toISOString().slice(0, 10);
type Sum = { required: number; held: number; late: number; open: number; pct: number | null };
type Option = { id: string; value: string; label: string };
const useChoices = (name: string | null) => useApi<Option[]>(name && `${API}/lookups/${name}`).data ?? [];
const Choose = ({ label, list, by = "id", value, onChange, none = "Choose", hint, error }: { label: string; list: Option[]; by?: "id" | "value"; value: string; onChange: (v: string) => void; none?: string; hint?: string; error?: string }) =>
  <SelectField label={label} find hint={hint} error={error} value={value} onChange={onChange} options={[{ value: "", label: none }, ...list.map((o) => ({ value: String(o[by]), label: o.label }))]} />;

// ---- people ----------------------------------------------------------------------------------------------------------------------
export function TrainingPeople() {
  const list = useApi<Rec[]>(`${API}/people`);
  const address = useListAddress();
  const [text, setText] = useState("");
  const all = list.data ?? [], department = address.get("department");
  const rows = all.filter((r) => (!department || r.department_name === department) && `${r.full_name} ${r.employee_no ?? ""} ${r.job_title ?? ""}`.toLowerCase().includes(text.trim().toLowerCase()));
  return (
    <>
      <PageHeader title="Employees" intro="The training file of each person. The people are the accounts of the platform; only their training is kept here." />
      <ErrorBanner error={list.error} />
      {!list.data ? !list.error && <Loading /> : <>
        <div className="filters"><TextField label="Search" type="search" value={text} onChange={setText} placeholder="Name, employee number or job title" />
          <SelectField label="Department" value={department} onChange={(v) => address.set({ department: v })} options={[{ value: "", label: "All" }, ...[...new Set(all.map((r) => r.department_name).filter(Boolean))].sort().map((d) => ({ value: d as string, label: d as string }))]} /></div>
        {rows.length === 0 ? <Empty title="Nobody matches" /> : <DataTable label="Employees" rows={rows} rowKey={(r) => String(r.id)} columns={[
          { key: "n", label: "Person", className: "col-title", sort: (r) => r.full_name, cell: (r) => <><Link to={`/training/people/${r.id}`}>{r.full_name}</Link>{r.employee_no && <div className="hint">{r.employee_no}</div>}</> }, { key: "j", label: "Job title", sort: (r) => r.job_title, cell: (r) => r.job_title ?? "—" },
          { key: "d", label: "Department", sort: (r) => r.department_name, cell: (r) => r.department_name ?? "—" }, { key: "s", label: "Supervisor", sort: (r) => r.supervisor_name, cell: (r) => r.supervisor_name ?? <span className="hint">not recorded</span> }, { key: "p", label: "Training in place", sort: (r) => r.pct, cell: (r) => <Share r={r as unknown as Sum} /> },
          { key: "l", label: "Late", sort: (r) => r.late, cell: (r) => (r.late ? <Chip tone="bad">{String(r.late)}</Chip> : "0") }, { key: "a", label: "Authorised for", sort: (r) => r.authorised, cell: (r) => <>{r.authorised}{r.stopped > 0 && <Chip tone="bad">{`${r.stopped} stopped`}</Chip>}</> }]} />}</>}
    </>
  );
}

type File = { person: Rec; requirements: Rec[]; competence: Rec[]; qualifications: Rec[]; history: Rec[]; can_change: boolean };
export function PersonFile({ id }: { id: string }) {
  const data = useApi<File>(`${API}/people/${id}`);
  const can = useCan();
  const { me } = useSession();
  const [editing, setEditing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  if (data.error && !data.data) return <ErrorBanner error={data.error} />;
  if (!data.data) return <Loading />;
  const { person: p, requirements: needs, competence, qualifications, history, can_change } = data.data;
  const more = can("training.read");  // one's own file is open to everybody, the records it names are not
  const late = needs.filter((r) => LATE.includes(r.state)).length, held = needs.filter((r) => HELD.includes(r.state)).length;
  const facts: [string, React.ReactNode][] = [["Employee number", p.employee_no], ["Job title", p.job_title], ["Department", p.department_name], ["Site", p.site_name], ["Roles in the system", p.roles], ["Supervisor", p.supervisor_id ? (more ? <Link to={`/training/people/${p.supervisor_id}`}>{p.supervisor_name}</Link> : p.supervisor_name) : null], ["In this job since", p.started_on && formatDate(p.started_on)],
    ["Job description", p.job_document_id ? <Link to={`/documents/${p.job_document_id}`}>{p.job_document_number} {p.job_document_title}</Link> : null], ["Responsibilities", p.responsibilities]];
  const gaps = [!p.supervisor_id && "supervisor", !p.job_document_id && "job description", !p.job_title && "job title"].filter(Boolean);
  return (
    <>
      <PageHeader title={p.full_name} intro={[p.job_title, p.department_name].filter(Boolean).join(" · ") || "Training file"} status={<>{p.status !== "active" && <Chip>{`account ${p.status}`}</Chip>}{late > 0 ? <Chip tone="bad">{`${late} late`}</Chip> : needs.length > 0 && <Chip tone="good">nothing late</Chip>}</>}
                  actions={<>{can_change && <Button onClick={() => setEditing(true)}>Change the file</Button>}{can("training.manage") && <Link className="btn btn-secondary" to={`${LIST}/assign?person=${id}`}>Assign training</Link>}
                    {(can("training.deliver") || can("training.manage")) && <Link className="btn btn-secondary" to={`${LIST}/practicals?new=1&p_user_id=${id}`}>Start practical training</Link>}</>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      {can_change && gaps.length > 0 && <Banner>Not recorded yet: {gaps.join(", ")}.{!p.job_title && " The job title and department are changed under Administration, People."}</Banner>}
      <section className="card"><h2>Person</h2><dl className="facts">{facts.filter(([, v]) => v).flatMap(([k, v]) => [<dt key={k}>{k}</dt>, <dd key={`${k}-v`} className="pre">{v}</dd>])}</dl></section>
      <section className="card"><h2>Required training</h2><p className="hint">What the programmes ask for in this person's roles, department and job. {needs.length > 0 && `${held} of ${needs.length} in place.`}</p>
        {needs.length === 0 ? <p>No programme covers this person.</p> : <DataTable quiet label="Required training" rows={needs} rowKey={(r) => r.ref} columns={[{ key: "t", label: "Training", sort: (r) => r.ref, cell: (r) => <>{r.document_id ? <Link to={`/documents/${r.document_id}`}>{r.ref}</Link> : r.ref} {r.title}</> }, { key: "p", label: "Programme", cell: (r) => r.programmes.join(", ") },
          { key: "s", label: "State", sort: (r) => r.state, cell: (r) => <StateChip code={r.state} /> }, { key: "d", label: "Done", sort: (r) => r.done_at, cell: (r) => formatDate(r.done_at) || "—" }, { key: "u", label: "Due or valid until", cell: (r) => (r.due_date && !HELD.includes(r.state) ? `due ${formatDate(r.due_date)}` : r.valid_until ? `until ${formatDate(r.valid_until)}` : "—") }]} />}</section>
      <section className="card"><h2>What this person may do alone</h2>{competence.length === 0 ? <p>No activity concerns this person yet.</p> : <DataTable quiet label="What this person may do alone" rows={competence} rowKey={(r) => r.code} columns={[{ key: "a", label: "Activity", cell: (r) => <>{more || me.user.id !== id ? <Link to={`/training/activities/${r.activity_id}`}>{r.code}</Link> : r.code} {r.title}</> },
        { key: "s", label: "State", cell: (r) => (r.authorisation_id ? <Link to={`/training/authorisations/${r.authorisation_id}`}><MayChip code={r.state} /></Link> : <MayChip code={r.state} />) }, { key: "u", label: "Until", cell: (r) => (mayWork(r.state) ? formatDate(r.valid_until) : "—") }, { key: "w", label: "Why", cell: (r) => because(r.why) || "—" }]} />}</section>
      {qualifications.length > 0 && <section className="card"><h2>Qualifications</h2><DataTable quiet label="Qualifications" rows={qualifications} rowKey={(r) => String(r.id)} columns={[{ key: "q", label: "Qualification", cell: (r) => `${r.code} ${r.type_name}` }, { key: "u", label: "Until", cell: (r) => formatDate(r.valid_until) }, { key: "a", label: "Assessed by", cell: (r) => r.assessor_name }, { key: "e", label: "Evidence", cell: (r) => r.evidence },
        { key: "s", label: "State", cell: (r) => <Chip tone={r.status !== "active" ? "neutral" : r.expired ? "bad" : r.expiring ? "warn" : "good"}>{r.status !== "active" ? (r.status === "superseded" ? "replaced" : r.status) : r.expired ? "expired" : r.expiring ? "ends soon" : "valid"}</Chip> }]} /></section>}
      <section className="card"><h2>Training record</h2><History rows={history} /></section>
      {editing && <Profile p={p} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); setNotice("The file is changed."); void data.reload(); }} />}
    </>
  );
}

function Profile({ p, onClose, onSaved }: { p: Rec; onClose: () => void; onSaved: () => void }) {
  const people = useChoices("people"), documents = useChoices("documents");
  const [v, setV] = useState({ employee_no: p.employee_no ?? "", supervisor_id: p.supervisor_id ?? "", job_document_id: p.job_document_id ?? "", started_on: p.started_on ?? "", responsibilities: p.responsibilities ?? "", reason: "" });
  const [error, setError] = useState<ApiError | null>(null);
  const bad = (error?.details.fields as Record<string, string> | undefined) ?? {};
  const save = async () => { setError(null); try { await api.post(`${API}/people/${p.id}`, { ...Object.fromEntries(Object.entries(v).map(([k, x]) => [k, x || null])), reason: v.reason, row_version: p.row_version }); onSaved(); } catch (e) { setError(e as ApiError); } };
  return <Dialog open wide title={`Training file of ${p.full_name}`} onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={v.reason.trim().length < 3} onClick={() => void save()}>Save</Button></>}>
    <ErrorBanner error={error} /><div className="two-col"><TextField label="Employee number" value={v.employee_no} onChange={(x) => setV({ ...v, employee_no: x })} error={bad.employee_no} />
      <Choose label="Supervisor" none="None" list={people.filter((x) => x.id !== p.id)} value={v.supervisor_id} onChange={(x) => setV({ ...v, supervisor_id: x })} error={bad.supervisor_id} hint="Sees this person's training and may suspend an authorisation at once." />
      <Choose label="Job description" none="None" list={documents} value={v.job_document_id} onChange={(x) => setV({ ...v, job_document_id: x })} hint="A controlled document in force" /><TextField label="In this job since" type="date" value={v.started_on} onChange={(x) => setV({ ...v, started_on: x })} /></div>
    <TextArea label="Responsibilities" value={v.responsibilities} onChange={(x) => setV({ ...v, responsibilities: x })} /><TextArea label="Reason for the change" value={v.reason} onChange={(x) => setV({ ...v, reason: x })} /></Dialog>;
}

// ---- programmes -----------------------------------------------------------------------------------------------------------------------
const KINDS: [string, string][] = [["induction", "Induction"], ["role", "By role"], ["department", "By department"], ["gmp", "GMP"], ["technical", "Technical"], ["other", "Other"]];
const kindOf = (k: string) => KINDS.find(([x]) => x === k)?.[1] ?? k;
const followers = (c: Rec) => [...c.roles.map((r: Rec) => r.role_name), ...(c.audience ?? []).map((a: Rec) => [a.department_name, a.job_title].filter(Boolean).join(": "))];
type Form = { code: string; name: string; description: string; kind: string; objectives: string; due_days: string; refresher_months: string; effectiveness_days: string };
const asNumber = (x: string) => (x ? Number(x) : null);

function ProgrammeFields({ v, set, fresh, bad }: { v: Form; set: (v: Form) => void; fresh?: boolean; bad: Record<string, string> }) {
  const put = (k: keyof Form) => (x: string) => set({ ...v, [k]: x });
  return <div className="two-col">{fresh && <TextField label="Code" value={v.code} onChange={(x) => set({ ...v, code: x.toUpperCase() })} hint="e.g. PRD-OPS" error={bad.code} />}<TextField label="Name" value={v.name} onChange={put("name")} error={bad.name} />
    <TextField label="Description" value={v.description} onChange={put("description")} />
    {!fresh && <><SelectField label="Kind" value={v.kind} onChange={put("kind")} options={KINDS.map(([value, label]) => ({ value, label }))} /><TextArea label="Objectives (optional)" value={v.objectives} onChange={put("objectives")} />
      <TextField label="Read documents again after (months)" type="number" value={v.refresher_months} onChange={put("refresher_months")} hint="Optional. A course has its own interval." error={bad.refresher_months} /></>}
    <TextField label="Days to complete" type="number" value={v.due_days} onChange={put("due_days")} error={bad.due_days} /><TextField label="Effectiveness check after (days)" type="number" value={v.effectiveness_days} onChange={put("effectiveness_days")} hint="Optional, 7 to 365. Leave empty for no check." error={bad.effectiveness_days} /></div>;
}

export function Programmes() {
  const can = useCan();
  const { navigate } = useRouter();
  const list = useApi<Rec[]>("/api/v1/training/curricula");
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState<Form>({ code: "", name: "", description: "", kind: "role", objectives: "", due_days: "14", refresher_months: "", effectiveness_days: "" });
  const [error, setError] = useState<ApiError | null>(null);
  const create = async () => {
    setError(null);
    try { const out = await api.post<{ id: string }>("/api/v1/training/curricula", { code: form.code, name: form.name, description: form.description, due_days: Number(form.due_days), effectiveness_days: asNumber(form.effectiveness_days) }); navigate(`/training/programmes/${out.id}`); }
    catch (e) { setError(e as ApiError); }
  };
  return (
    <>
      <PageHeader title="Programmes" intro="A programme (curriculum) says who must hold what: roles, departments and job titles on one side; documents, courses and activities on the other. New people and new versions follow by themselves."
                  actions={can("training.manage") && <Button variant="primary" icon="plus" onClick={() => setCreating(true)}>New programme</Button>} />
      <ErrorBanner error={list.error} />
      {!list.data ? !list.error && <Loading /> : list.data.length === 0 ? <Empty title="No programmes yet" /> : <DataTable label="Programmes" rows={list.data} rowKey={(r) => String(r.id)} columns={[
        { key: "c", label: "Code", className: "col-id", sort: (r) => r.code, cell: (r) => <Link to={`/training/programmes/${r.id}`}>{r.code}</Link> }, { key: "n", label: "Name", sort: (r) => r.name, cell: (r) => <>{r.name}<div className="hint">{kindOf(r.kind)}</div></> }, { key: "w", label: "Who follows it", cell: (r) => followers(r).join(", ") || <span className="chip chip-warn">nobody yet</span> },
        { key: "h", label: "What they must hold", cell: (r) => [[r.documents.length, "document"], [r.courses?.length ?? 0, "course"], [r.activities?.length ?? 0, "activity"]].filter(([x]) => x).map(([x, y]) => `${x} ${x === 1 ? y : y === "activity" ? "activities" : `${y}s`}`).join(", ") || <span className="chip chip-warn">nothing yet</span> },
        { key: "p", label: "People", sort: (r) => Number(r.people), cell: (r) => String(r.people ?? 0) }, { key: "s", label: "Status", cell: (r) => <Chip tone={r.active ? "good" : "neutral"}>{r.active ? "in use" : "not in use"}</Chip> }]} />}
      <Dialog open={creating} wide title="New programme" onClose={() => setCreating(false)} footer={<><Button onClick={() => setCreating(false)}>Cancel</Button><Button variant="primary" disabled={!form.code || form.name.length < 3} onClick={() => void create()}>Create</Button></>}>
        <ErrorBanner error={error} /><ProgrammeFields fresh v={form} set={setForm} bad={(error?.details.fields as Record<string, string>) ?? {}} /><p className="hint">On the next page you say who follows it and what they must hold.</p></Dialog>
    </>
  );
}

type What = "role" | "department" | "job" | "document" | "course" | "activity";
const ADD: Record<What, [label: string, field: string]> = { role: ["Role", "role_id"], department: ["Department", "department_id"], job: ["Job title", "job_title"], document: ["Document", "document_id"], course: ["Course", "course_code"], activity: ["Activity", "activity_code"] };
const aOrAn = (x: What) => (x === "activity" ? "an activity" : `a ${ADD[x][0].toLowerCase()}`);

export function ProgrammePage({ id }: { id: string }) {
  const can = useCan();
  const data = useApi<Rec>(`${API}/programmes/${id}`);
  const manage = can("training.manage");
  const [adding, setAdding] = useState<What | null>(null);
  const [choice, setChoice] = useState("");
  const [job, setJob] = useState("");
  const [ending, setEnding] = useState<{ link: string; kind: string; label: string } | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [active, setActive] = useState(true);
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const lists = { role: useChoices(adding === "role" ? "roles" : null), department: useChoices(adding === "department" ? "departments" : null), job: useChoices(adding === "job" || adding === "department" ? "job_titles" : null), document: useChoices(adding === "document" ? "documents" : null), course: useChoices(adding === "course" ? "courses" : null), activity: useChoices(adding === "activity" ? "activities" : null) };
  if (data.error && !data.data) return <ErrorBanner error={data.error} />;
  const c = data.data;
  if (!c) return <Loading />;
  const open = (x: What) => { setAdding(x); setChoice(""); setJob(""); setError(null); };
  const link = async () => {
    setError(null);
    try {
      const old = adding === "role" || adding === "document";  // these two keep the address they always had
      const out = await api.post<{ assigned: number }>(old ? `/api/v1/training/curricula/${id}/links` : `${API}/programmes/${id}/links`, { [ADD[adding!][1]]: choice, ...(adding === "department" && job ? { job_title: job } : {}) });
      setNotice(`Added. ${out.assigned} new ${out.assigned === 1 ? "training was" : "trainings were"} assigned.`); setAdding(null); void data.reload();
    } catch (e) { setError(e as ApiError); }
  };
  const save = async () => {
    setError(null);
    try { const { code: _code, ...f } = form!; await api.post(`${API}/programmes/${id}`, { ...f, objectives: f.objectives || null, due_days: Number(f.due_days), refresher_months: asNumber(f.refresher_months), effectiveness_days: asNumber(f.effectiveness_days), active, reason, row_version: c.row_version }); setForm(null); setNotice("The programme is changed."); void data.reload(); }
    catch (e) { setError(e as ApiError); }
  };
  const part = (title: string, kind: string, rows: Rec[], show: (r: Rec) => React.ReactNode, add: What[], none: string) => <div><h3>{title}</h3>{rows.length === 0 ? <p className="hint">{none}</p> : <ul className="plain">{rows.map((r) => <li key={r.link_id}>{show(r)}{manage && <Button variant="ghost" aria-label={`Remove ${title.toLowerCase()} entry`} onClick={() => setEnding({ link: r.link_id, kind, label: title })}>Remove</Button>}</li>)}</ul>}
    {manage && c.active && <div className="action-row">{add.map((x) => <Button key={x} onClick={() => open(x)}>Add {aOrAn(x)}</Button>)}</div>}</div>;
  const options: Option[] = adding ? lists[adding] : [];
  return (
    <>
      <PageHeader title={`${c.code} ${c.name}`} intro={c.description || kindOf(c.kind)} status={<Chip tone={c.active ? "good" : "neutral"}>{c.active ? "in use" : "not in use"}</Chip>}
                  actions={<>{manage && <Button onClick={() => { setError(null); setReason(""); setActive(c.active); setForm({ code: c.code, name: c.name, description: c.description ?? "", kind: c.kind, objectives: c.objectives ?? "", due_days: String(c.due_days), refresher_months: String(c.refresher_months ?? ""), effectiveness_days: String(c.effectiveness_days ?? "") }); }}>Change</Button>}<Link to={`${LIST}/curricula`} className="btn btn-secondary">All programmes</Link></>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      <section className="card"><h2>Rules</h2><dl className="facts"><dt>Kind</dt><dd>{kindOf(c.kind)}</dd>{c.objectives && <><dt>Objectives</dt><dd className="pre">{c.objectives}</dd></>}<dt>Due</dt><dd>{c.due_days} days after it is assigned</dd><dt>Read documents again</dt><dd>{c.refresher_months ? `every ${c.refresher_months} months` : "only when a new version comes"}</dd><dt>Effect checked</dt><dd>{c.effectiveness_days ? `${c.effectiveness_days} days after completion` : "no"}</dd></dl></section>
      <section className="card"><h2>Who follows it</h2><div className="two-col">{part("Roles", "role", c.roles, (r) => r.role_name, ["role"], "No role.")}{part("Departments and job titles", "audience", c.audience, (r) => [r.department_name, r.job_title].filter(Boolean).join(": "), ["department", "job"], "No department or job title.")}</div></section>
      <section className="card"><h2>What they must hold</h2><div className="two-col">{part("Documents", "document", c.documents, (r) => <Link to={`/documents/${r.document_id}`}>{r.number} {r.title}</Link>, ["document"], "No document.")}
        {part("Courses", "course", c.courses, (r) => (r.course_id ? <Link to={`/training/courses/${r.course_id}`}>{r.code} {r.title}</Link> : <>{r.code} <Chip tone="bad">no approved version</Chip></>), ["course"], "No course.")}
        {part("Activities to be authorised for", "activity", c.activities, (r) => (r.activity_id ? <Link to={`/training/activities/${r.activity_id}`}>{r.code} {r.title}</Link> : <>{r.code} <Chip tone="bad">no approved version</Chip></>), ["activity"], "No activity.")}</div></section>
      <section className="card"><h2>Where people stand</h2>{c.progress.length === 0 ? <p>Nobody follows it yet, or it asks for nothing.</p> : <DataTable quiet label="Where people stand" rows={c.progress as Rec[]} rowKey={(r) => String(r.user_id)} columns={[{ key: "n", label: "Person", sort: (r) => r.full_name, cell: (r) => <Link to={`/training/people/${r.user_id}`}>{r.full_name}</Link> },
        { key: "d", label: "Department", sort: (r) => r.department_name, cell: (r) => r.department_name ?? "—" }, { key: "p", label: "In place", sort: (r) => r.held / r.required, cell: (r) => <Share r={{ required: r.required, held: r.held, late: r.late, open: 0, pct: (100 * r.held) / r.required }} /> }, { key: "l", label: "Late", sort: (r) => r.late, cell: (r) => (r.late ? <Chip tone="bad">{String(r.late)}</Chip> : "0") }]} />}</section>
      <Dialog open={adding !== null} title={adding ? `Add ${aOrAn(adding)}` : ""} onClose={() => setAdding(null)} footer={<><Button onClick={() => setAdding(null)}>Cancel</Button><Button variant="primary" disabled={!choice} onClick={() => void link()}>Add</Button></>}>
        <ErrorBanner error={error} />{adding && <Choose label={ADD[adding][0]} list={options} by={["job", "course", "activity"].includes(adding) ? "value" : "id"} value={choice} onChange={setChoice} />}
        {adding === "department" && <Choose label="Only this job title (optional)" list={lists.job} by="value" none="Everybody in the department" value={job} onChange={setJob} />}
        <p className="hint">{adding === "activity" ? "It is shown as needed in the competency matrix. Nobody is authorised by this." : "What is missing is assigned straight away to everybody who follows the programme."}</p></Dialog>
      <Dialog open={form !== null} wide title={`Change ${c.code}`} onClose={() => setForm(null)} footer={<><Button onClick={() => setForm(null)}>Cancel</Button><Button variant="primary" disabled={reason.trim().length < 3} onClick={() => void save()}>Save</Button></>}>
        <ErrorBanner error={error} />{form && <ProgrammeFields v={form} set={setForm} bad={(error?.details.fields as Record<string, string>) ?? {}} />}<Checkbox label="In use" checked={active} onChange={setActive} hint="Out of use: it asks nothing of anybody. Training already assigned stays open." /><TextArea label="Reason for the change" value={reason} onChange={setReason} /></Dialog>
      {ending && <ReasonDialog open title="Remove from the programme" action="Remove" onClose={() => setEnding(null)} onConfirm={async (why) => {
        await api.post(["role", "document"].includes(ending.kind) ? `/api/v1/training/curriculum-links/${ending.link}/end` : `${API}/programme-links/${ending.link}/end`, { kind: ending.kind, reason: why }); setEnding(null); void data.reload();
      }}><p>Training already assigned stays open until it is completed or cancelled.</p></ReasonDialog>}
    </>
  );
}


// ---- assign to many -----------------------------------------------------------------------------------------------------------------------
export function AssignTraining() {
  const address = useListAddress();
  const courses = useChoices("courses"), documents = useChoices("documents"), people = useChoices("people"), departments = useChoices("departments"), roles = useChoices("roles");
  const [about, setAbout] = useState<"course" | "document">(address.get("document") ? "document" : "course");
  const [what, setWhat] = useState(address.get("course") || address.get("document"));
  const [who, setWho] = useState<string[]>(address.get("person") ? [address.get("person")] : []);
  const [department, setDepartment] = useState(""), [role, setRole] = useState(""), [due, setDue] = useState(inDays(14));
  const [error, setError] = useState<ApiError | null>(null);
  const [out, setOut] = useState<{ assigned: number; already: number; not_yours: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const bad = (error?.details.fields as Record<string, string> | undefined) ?? {};
  const save = async () => {
    setError(null); setOut(null); setBusy(true);
    try { setOut(await api.post(`${API}/assign`, { [about === "course" ? "course_code" : "document_id"]: what, user_ids: who, department_id: department || null, role_id: role || null, due_date: due })); setWho([]); setDepartment(""); setRole(""); }
    catch (e) { setError(e as ApiError); } finally { setBusy(false); }
  };
  const name = (x: string) => people.find((p) => p.id === x)?.label ?? "…";
  return (
    <>
      <PageHeader title="Assign training" intro="Once, to one person or many. For what a role or department always needs, use a programme: it also covers new people and new versions." actions={<Link className="btn btn-secondary" to={`${LIST}/curricula`}>Programmes</Link>} />
      {out && <Banner tone="success">{out.assigned} {out.assigned === 1 ? "person was" : "people were"} assigned.{out.already > 0 && ` ${out.already} had it open already.`}{out.not_yours > 0 && ` ${out.not_yours} left out, because your permission does not cover them.`}</Banner>}
      <ErrorBanner error={error} />
      <section className="card"><h2>What</h2><div className="two-col"><SelectField label="Kind" value={about} onChange={(v) => { setAbout(v as typeof about); setWhat(""); }} options={[{ value: "course", label: "A course" }, { value: "document", label: "A controlled document" }]} />
        {about === "course" ? <Choose label="Course" by="value" list={courses} value={what} onChange={setWhat} error={bad.course_code} /> : <Choose label="Document" list={documents} value={what} onChange={setWhat} error={bad.document_id} hint="The version now in force" />}<TextField label="Due" type="date" value={due} onChange={setDue} error={bad.due_date} /></div></section>
      <section className="card"><h2>To whom</h2><div className="two-col"><Choose label="Add a person" list={people.filter((p) => !who.includes(p.id))} value="" onChange={(v) => v && setWho([...who, v])} error={bad.user_ids} /><Choose label="Everybody in the department" none="None" list={departments} value={department} onChange={setDepartment} /><Choose label="Everybody with the role" none="None" list={roles} value={role} onChange={setRole} /></div>
        {who.length > 0 && <ul className="plain">{who.map((x) => <li key={x}>{name(x)} <Button variant="ghost" aria-label={`Take off ${name(x)}`} onClick={() => setWho(who.filter((y) => y !== x))}>Take off</Button></li>)}</ul>}
        <div className="action-row"><Button variant="primary" busy={busy} disabled={!what || !due || !(who.length || department || role)} onClick={() => void save()}>Assign</Button></div></section>
    </>
  );
}

// ---- controlled documents and their training ------------------------------------------------------------------------------------------------
const NEXT: Record<string, string> = { draft: "being written", in_review: "in review", in_approval: "in approval", approved: "approved", released: "released" };
export function DocumentTraining() {
  const can = useCan();
  const { me } = useSession();
  const list = useApi<Rec[]>(`${API}/documents`);
  const address = useListAddress();
  const view = address.get("view");
  const [deciding, setDeciding] = useState<Rec | null>(null);
  const [v, setV] = useState({ decision: "", reason: "" });
  const [signing, setSigning] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const all = list.data ?? [], undecided = (r: Rec) => Boolean(r.next_version_id) && !r.decision;
  const views: [string, string, (r: Rec) => boolean][] = [["", "All", () => true], ["next", "New version coming", (r) => Boolean(r.next_version_id)], ["undecided", "Impact not decided", undecided], ["late", "With late training", (r) => Number(r.overdue) > 0]];
  const rows = all.filter(views.find(([k]) => k === view)?.[2] ?? (() => true));
  const sign = async (input: SignatureInput) => {
    try { await api.post(`${API}/documents/${deciding!.next_version_id}/impact`, { ...v, signature: input.signature }); setSigning(false); setDeciding(null); setNotice("The training impact is decided and signed."); void list.reload(); }
    catch (e) { const x = e as ApiError; if (x.code === "signature_failed") throw x; setSigning(false); setError(x); }
  };
  return (
    <>
      <PageHeader title="SOP training" intro="Controlled documents that people are trained on, and what each new version means for them. The documents stay in document management; here they are never copied." />
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={list.error} />
      <p className="hint">Before a new version takes effect, QA decides whether people read it again. Without a decision, everybody who needs the document trains on the new version.</p>
      {!list.data ? !list.error && <Loading /> : all.length === 0 ? <Empty title="No document has training yet">Add documents to a <Link to={`${LIST}/curricula`}>programme</Link>.</Empty> : <>
        <div className="tabs" role="tablist" aria-label="Show">{views.map(([k, label, test]) => <button key={k} role="tab" aria-selected={view === k} onClick={() => address.set({ view: k })}>{label}<span className="tab-count">{all.filter(test).length}</span></button>)}</div>
        {rows.length === 0 ? <Empty title="No document matches" /> : <DataTable label="SOP training" rows={rows} rowKey={(r) => String(r.document_id)} columns={[
          { key: "d", label: "Document", className: "col-title", sort: (r) => r.number, cell: (r) => <Link to={`/documents/${r.document_id}`}>{r.number} {r.title}</Link> }, { key: "v", label: "In force", cell: (r) => (r.version_no ? `version ${r.version_no}` : <Chip tone="warn">none yet</Chip>) },
          { key: "t", label: "Trained", sort: (r) => Number(r.trained) / Math.max(1, Number(r.required)), cell: (r) => <Share r={{ required: Number(r.required), held: Number(r.trained), late: 0, open: 0, pct: Number(r.required) ? (100 * Number(r.trained)) / Number(r.required) : null }} /> }, { key: "o", label: "Overdue", sort: (r) => Number(r.overdue), cell: (r) => (Number(r.overdue) ? <Chip tone="bad">{String(r.overdue)}</Chip> : "0") },
          { key: "q", label: "Questions", cell: (r) => (Number(r.questions) ? String(r.questions) : "none") },
          { key: "n", label: "New version", cell: (r) => (r.next_version_id ? <>version {r.next_version_no}, {NEXT[r.next_status]}<div className="hint">{r.next_change}</div>{r.next_effective_from && <div className="hint">in force from {formatDate(r.next_effective_from)}</div>}</> : "—") },
          { key: "i", label: "Training impact", cell: (r) => (!r.next_version_id && !r.decision ? "—" : <>{r.decision ? <Chip tone="good">{r.decision === "retrain" ? "read again" : "no retraining"}</Chip> : <Chip tone="warn">not decided</Chip>}{r.impact_reason && <div className="hint">{r.impact_reason} · {r.decided_by_name}, {formatDateTime(r.decided_at, me.tenant.time_zone)}</div>}
            {r.can_decide && <Button onClick={() => { setDeciding(r); setV({ decision: r.decision ?? "", reason: "" }); setError(null); }}>{r.decision ? "Decide again" : "Decide"}</Button>}</>) },
          ...(can("training.manage") ? [{ key: "a", label: "", className: "actions-cell", cell: (r: Rec) => (r.version_id ? <Link to={`${LIST}/assign?document=${r.document_id}`}>Assign</Link> : null) }] : [])]} />}</>}
      <Dialog open={deciding !== null && !signing} title={`Training impact of ${deciding?.number} version ${deciding?.next_version_no}`} onClose={() => { if (!signing) setDeciding(null); }} footer={<><Button onClick={() => setDeciding(null)}>Cancel</Button><Button variant="primary" disabled={!v.decision || v.reason.trim().length < 10} onClick={() => { setError(null); setSigning(true); }}>Sign</Button></>}>
        <ErrorBanner error={error} /><p>What changes: {deciding?.next_change}</p>
        <fieldset className="question"><legend>Must people who were trained on an earlier version read the new one?</legend>{([["retrain", "Yes, everybody reads and signs the new version"], ["no_retrain", "No, their training carries over; new people read the new version"]] as const).map(([k, label]) => <label key={k} className="radio"><input type="radio" name="impact" checked={v.decision === k} onChange={() => setV({ ...v, decision: k })} /> {label}</label>)}</fieldset>
        <TextArea label="Reason" value={v.reason} onChange={(x) => setV({ ...v, reason: x })} hint="At least 10 characters. An inspector reads this." /></Dialog>
      <SignatureDialog open={signing} title={`Training impact of ${deciding?.number} version ${deciding?.next_version_no}`} meaning="Approved" signerName={me.user.full_name} needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={<p>{v.decision === "retrain" ? "Everybody reads and signs the new version." : "Training on the earlier version carries over."} {v.reason}</p>} onSign={sign} onClose={() => setSigning(false)} />
    </>
  );
}
