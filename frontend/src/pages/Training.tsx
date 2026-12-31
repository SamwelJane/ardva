// Training and personnel: my training, one training (read, assessment,
// read-and-understood signature), curricula, the training matrix, and the
// assessment questions panel used on a draft document version.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { Curriculum, DocumentRow, MatrixRow, MyAssignment, OpenAssignment, Question, Role } from "../api/types";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

export function MyTraining() {
  const [showDone, setShowDone] = useState(false);
  const list = useApi<MyAssignment[]>(`/api/v1/training/mine${showDone ? "?include_done=true" : ""}`);
  return (
    <>
      <PageHeader title="My training" intro="Documents you must read and confirm. New versions of documents for your roles appear here." />
      <Checkbox label="Show completed training" checked={showDone} onChange={setShowDone} />
      <ErrorBanner error={list.error} />
      {!list.data ? <Loading /> : list.data.length === 0 ? <Empty title="Nothing to do">You have no open training.</Empty> : (
        <table className="table">
          <thead><tr><th>Document</th><th>Version</th><th>Due</th><th>Assessment</th><th>Status</th></tr></thead>
          <tbody>{list.data.map((a) => (
            <tr key={a.id}>
              <td><Link to={`/training/${a.id}`}>{a.number} {a.title}</Link></td>
              <td>{a.version_no}</td>
              <td>{a.due_date}{a.overdue && <Chip tone="bad">overdue</Chip>}</td>
              <td>{a.questions ? `${a.questions} questions` : "—"}</td>
              <td><Chip tone={a.status === "completed" ? "good" : a.overdue ? "bad" : "warn"}>{a.status === "assigned" ? "to do" : a.status}</Chip>
                {a.score !== null && <span className="hint"> {a.score}%</span>}</td>
            </tr>))}
          </tbody>
        </table>
      )}
    </>
  );
}

export function TrainingAssignment({ id }: { id: string }) {
  const { me } = useSession();
  const data = useApi<OpenAssignment>(`/api/v1/training/assignments/${id}`);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [signing, setSigning] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [done, setDone] = useState<string | null>(null);
  if (data.error) return <ErrorBanner error={data.error} />;
  if (!data.data) return <Loading />;
  const { assignment: a, questions, pass_mark } = data.data;
  const open = a.status === "assigned" && a.user_id === me.user.id;
  const allAnswered = questions.every((q) => answers[q.id] !== undefined);

  const sign = async (input: SignatureInput) => {
    try {
      const out = await api.post<{ score: number | null }>(`/api/v1/training/assignments/${id}/complete`,
        { row_version: a.row_version, answers, signature: input.signature });
      setDone(`Training completed${out.score !== null ? ` with ${out.score}%` : ""}. Your signature is recorded.`);
      setSigning(false);
      void data.reload();
    } catch (e) {
      const err = e as ApiError;
      if (err.code === "assessment_failed") { setSigning(false); setError(err); setAnswers({}); void data.reload(); return; }
      throw err;
    }
  };

  return (
    <>
      <PageHeader title={`${a.number} ${a.title}`} intro={`Version ${a.version_no} · due ${a.due_date}`}
                  actions={<Link to="/modules/training" className="btn btn-secondary">My training</Link>} />
      {done && <Banner tone="success">{done}</Banner>}
      {a.status === "completed" && !done && <Banner tone="success">Completed {formatDateTime(a.completed_at, me.tenant.time_zone)}{a.score !== null && ` with ${a.score}%`}.</Banner>}
      {a.status === "completed" && <p><a className="btn btn-secondary" href={`/api/v1/training/assignments/${id}/certificate`}>Download the training record (PDF)</a></p>}
      {a.status === "cancelled" && <Banner tone="info">This training was cancelled.</Banner>}
      <ErrorBanner error={error} />
      <section className="reading">
        <h2>Read the document</h2>
        <p className="hint">What changed in this version: {a.change_summary}</p>
        <pre className="doc-body">{a.body || "(content in the attached file)"}</pre>
      </section>
      {open && questions.length > 0 && (
        <section>
          <h2>Assessment</h2>
          <p className="hint">Answer every question. {pass_mark}% is needed to pass. Every attempt is recorded.</p>
          {questions.map((q, i) => (
            <fieldset key={q.id} className="question">
              <legend>{i + 1}. {q.text}</legend>
              {q.options.map((o, j) => (
                <label key={j} className="radio">
                  <input type="radio" name={`q-${q.id}`} checked={answers[q.id] === j} onChange={() => setAnswers({ ...answers, [q.id]: j })} /> {o}
                </label>
              ))}
            </fieldset>
          ))}
        </section>
      )}
      {open && <div className="action-row">
        <Button variant="primary" disabled={!allAnswered} onClick={() => { setError(null); setSigning(true); }}>
          I have read and understood this document
        </Button>
      </div>}
      <SignatureDialog open={signing} title={`Read and understood: ${a.number} version ${a.version_no}`} meaning="Read and understood"
                       signerName={me.user.full_name} needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={<p>You confirm you have read {a.number} {a.title}, version {a.version_no}, and will work to it.</p>}
                       onSign={sign} onClose={() => setSigning(false)} />
    </>
  );
}

export function Curricula() {
  const can = useCan();
  const list = useApi<Curriculum[]>("/api/v1/training/curricula");
  const roles = useApi<Role[]>("/api/v1/roles");
  const docs = useApi<DocumentRow[]>("/api/v1/documents?limit=200");
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ code: "", name: "", description: "", due_days: "14", effectiveness_days: "" });
  const [linking, setLinking] = useState<{ c: Curriculum; kind: "role" | "document" } | null>(null);
  const [choice, setChoice] = useState("");
  const [ending, setEnding] = useState<{ link: string; kind: "role" | "document" } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const manage = can("training.manage");
  const create = async () => {
    try { await api.post("/api/v1/training/curricula", { ...form, due_days: Number(form.due_days), effectiveness_days: form.effectiveness_days ? Number(form.effectiveness_days) : null }); setCreating(false); void list.reload(); }
    catch (e) { setError(e as ApiError); }
  };
  const link = async () => {
    if (!linking) return;
    try {
      const out = await api.post<{ assigned: number }>(`/api/v1/training/curricula/${linking.c.id}/links`,
        linking.kind === "role" ? { role_id: choice } : { document_id: choice });
      setNotice(`Linked. ${out.assigned} new training assignments were made.`);
      setLinking(null); setChoice(""); void list.reload();
    } catch (e) { setError(e as ApiError); }
  };
  return (
    <>
      <PageHeader title="Curricula" intro="A curriculum links roles to the documents their holders must be trained on. Each new version is assigned to them automatically."
                  actions={manage && <Button variant="primary" onClick={() => setCreating(true)}>New curriculum</Button>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={error ?? list.error} />
      {!list.data ? <Loading /> : list.data.length === 0 ? <Empty title="No curricula yet" /> : list.data.map((c) => (
        <section key={c.id} className="card">
          <h2>{c.code} {c.name}</h2>
          <p className="hint">{c.description} Training is due {c.due_days} days after it is assigned.
            {c.effectiveness_days && ` A supervisor checks it worked ${c.effectiveness_days} days after completion.`}</p>
          <div className="two-col">
            <div><h3>Roles</h3><ul className="plain">{c.roles.map((r) => <li key={r.link_id}>{r.role_name}
              {manage && <Button variant="ghost" onClick={() => setEnding({ link: r.link_id, kind: "role" })}>Remove</Button>}</li>)}</ul>
              {manage && <Button onClick={() => setLinking({ c, kind: "role" })}>Add a role</Button>}</div>
            <div><h3>Documents</h3><ul className="plain">{c.documents.map((d) => <li key={d.link_id}>{d.number} {d.title}
              {manage && <Button variant="ghost" onClick={() => setEnding({ link: d.link_id, kind: "document" })}>Remove</Button>}</li>)}</ul>
              {manage && <Button onClick={() => setLinking({ c, kind: "document" })}>Add a document</Button>}</div>
          </div>
        </section>
      ))}
      <Dialog open={creating} title="New curriculum" onClose={() => setCreating(false)} footer={
        <><Button onClick={() => setCreating(false)}>Cancel</Button><Button variant="primary" disabled={!form.code || form.name.length < 3} onClick={() => void create()}>Create</Button></>}>
        <TextField label="Code" value={form.code} onChange={(v) => setForm({ ...form, code: v.toUpperCase() })} hint="e.g. PRD-OPS" />
        <TextField label="Name" value={form.name} onChange={(v) => setForm({ ...form, name: v })} />
        <TextField label="Description" value={form.description} onChange={(v) => setForm({ ...form, description: v })} />
        <TextField label="Days to complete" type="number" value={form.due_days} onChange={(v) => setForm({ ...form, due_days: v })} />
        <TextField label="Effectiveness check after (days)" type="number" value={form.effectiveness_days}
                   onChange={(v) => setForm({ ...form, effectiveness_days: v })} hint="Optional, 7 to 365. Leave empty for no check." />
      </Dialog>
      <Dialog open={linking !== null} title={linking?.kind === "role" ? "Add a role" : "Add a document"} onClose={() => setLinking(null)} footer={
        <><Button onClick={() => setLinking(null)}>Cancel</Button><Button variant="primary" disabled={!choice} onClick={() => void link()}>Add</Button></>}>
        {linking?.kind === "role"
          ? <SelectField label="Role" value={choice} onChange={setChoice} options={[{ value: "", label: "Choose a role" },
              ...(roles.data ?? []).filter((r) => r.active).map((r) => ({ value: r.id, label: r.name }))]} />
          : <SelectField label="Document" value={choice} onChange={setChoice} options={[{ value: "", label: "Choose a document" },
              ...(docs.data ?? []).filter((d) => d.status !== "retired").map((d) => ({ value: d.id, label: `${d.number} ${d.title}` }))]} />}
        <p className="hint">Holders of the curriculum's roles are assigned the effective version of each document straight away.</p>
      </Dialog>
      {ending && <ReasonDialog open title="Remove from the curriculum" action="Remove" onClose={() => setEnding(null)} onConfirm={async (reason) => {
        await api.post(`/api/v1/training/curriculum-links/${ending.link}/end`, { kind: ending.kind, reason });
        setEnding(null); void list.reload();
      }}><p>Training already assigned stays open until it is completed or cancelled.</p></ReasonDialog>}
    </>
  );
}

export function TrainingMatrix() {
  const rows = useApi<MatrixRow[]>("/api/v1/training/matrix");
  if (rows.error) return <ErrorBanner error={rows.error} />;
  if (!rows.data) return <Loading />;
  const people = [...new Map(rows.data.map((r) => [r.user_id, r.full_name])).entries()];
  const docs = [...new Map(rows.data.map((r) => [r.document_id, `${r.number} v${r.version_no}`])).entries()];
  const cell = (u: string, d: string) => rows.data!.find((r) => r.user_id === u && r.document_id === d);
  const done = rows.data.filter((r) => r.status === "completed").length;
  return (
    <>
      <PageHeader title="Training matrix" intro={`Training on effective versions: ${done} of ${rows.data.length} completed.`} />
      {rows.data.length === 0 ? <Empty title="No training assigned yet" /> : (
        <div className="matrix-wrap">
          <table className="table matrix">
            <thead><tr><th>Person</th>{docs.map(([id, label]) => <th key={id}>{label}</th>)}</tr></thead>
            <tbody>{people.map(([uid, name]) => (
              <tr key={uid}><th scope="row">{name}</th>{docs.map(([did]) => {
                const c = cell(uid, did);
                return <td key={did}>{!c ? "—" : c.status === "completed" ? <Chip tone="good">done</Chip>
                  : c.overdue ? <Chip tone="bad">overdue</Chip> : <Chip tone="warn">due {c.due_date}</Chip>}</td>;
              })}</tr>))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export function QuestionsPanel({ versionId, editable }: { versionId: string; editable: boolean }) {
  const list = useApi<Question[]>(`/api/v1/document-versions/${versionId}/questions`);
  const [text, setText] = useState("");
  const [options, setOptions] = useState(["", "", ""]);
  const [correct, setCorrect] = useState(0);
  const [error, setError] = useState<ApiError | null>(null);
  const [retiring, setRetiring] = useState<string | null>(null);
  const add = async () => {
    try {
      await api.post(`/api/v1/document-versions/${versionId}/questions`, { text, options: options.filter((o) => o.trim()), correct });
      setText(""); setOptions(["", "", ""]); setCorrect(0); setError(null); void list.reload();
    } catch (e) { setError(e as ApiError); }
  };
  return (
    <section className="card">
      <h2>Assessment questions</h2>
      <p className="hint">Trainees answer these before signing that they have read the version. They can be changed only while the version is a draft.</p>
      <ErrorBanner error={error ?? list.error} />
      <ol>{list.data?.map((q) => (
        <li key={q.id}>{q.text} <span className="hint">(answer: {q.options[q.correct]})</span>
          {editable && <Button variant="ghost" onClick={() => setRetiring(q.id)}>Remove</Button>}</li>))}</ol>
      {editable && <div className="inline-form">
        <TextField label="Question" value={text} onChange={setText} />
        {options.map((o, i) => (
          <TextField key={i} label={`Answer ${i + 1}${i === correct ? " (right)" : ""}`} value={o}
                     onChange={(v) => setOptions(options.map((x, j) => (j === i ? v : x)))} />
        ))}
        <SelectField label="Right answer" value={String(correct)} onChange={(v) => setCorrect(Number(v))}
                     options={options.map((_, i) => ({ value: String(i), label: `Answer ${i + 1}` }))} />
        <Button onClick={() => void add()} disabled={text.length < 6}>Add question</Button>
      </div>}
      {retiring && <ReasonDialog open title="Remove question" action="Remove" onClose={() => setRetiring(null)} onConfirm={async (reason) => {
        await api.post(`/api/v1/training/questions/${retiring}/retire`, { reason }); setRetiring(null); void list.reload();
      }} />}
    </section>
  );
}

