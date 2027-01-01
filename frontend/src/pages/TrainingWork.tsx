// Training as the person sees it who takes it, gives it or answers for others: my training, a course with its assessment,
// marking, my team, and whether a certificate is real.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { DataTable } from "../components/DataTable";
import { DocumentBody } from "../components/DocumentView";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Stepper, type Step } from "../components/Stepper";
import { useListAddress } from "../components/RecordFilters";
import { Banner, Button, Chip, Empty, ErrorBanner, Loading, PageHeader, TextArea, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { FORMAT, HELD, MayChip, StateChip, mayWork, minutes, share, why, because } from "../lib/trainingWords";
import { formatDateTime, useApi } from "../lib/useApi";
import { Figure } from "./Home";
import { Share } from "./TrainingInsight";
import type { Rec } from "./qualitySpecs";

const API = "/api/v1/training-records", LIST = "/modules/training";
const n = (v: unknown) => String(Number(v));

// ---- my training ----------------------------------------------------------------------------------------------------------------
type Sum = { required: number; held: number; late: number; open: number; pct: number | null };
type Workspace = { person: Rec; open: Rec[]; total: Sum; sessions: Rec[]; practicals: Rec[]; competence: Rec[]; qualifications: Rec[]; leads: boolean };
const openTraining = (r: Rec) => (r.kind === "course" ? `/training/enrolments/${r.id}` : `/training/${r.id}`);
const STATES: [string, string][] = [["Assigned", "Your work asks for this training."], ["Completed", "You studied it, or were present, and signed."], ["Knowledge passed", "You passed the assessment, if there is one."], ["Competent", "An assessor watched you do the work."], ["Authorised", "Somebody responsible allows you to do it alone."]];

export function MyTraining() {
  const { me } = useSession();
  const address = useListAddress();
  const tab = ["may", "record"].includes(address.get("tab")) ? address.get("tab") : "";
  const data = useApi<Workspace>(`${API}/workspace`);
  const history = useApi<Rec[]>(tab === "record" ? `${API}/history` : null);
  const d = data.data, zone = me.tenant.time_zone;
  const head = <PageHeader title="My training" intro="What you still have to do, what you may do on your own, and what you have completed." actions={<>{d?.leads && <Link to={`${LIST}/team`} className="btn btn-secondary">My team</Link>}<Link to={`${LIST}/calendar`} className="btn btn-secondary">Calendar</Link></>} />;
  if (data.error) return <>{head}<ErrorBanner error={data.error} /></>;
  if (!d) return <>{head}<Loading /></>;
  const late = d.open.filter((r) => r.overdue).length, may = d.competence.filter((c) => mayWork(c.state)).length;
  const what = (r: Rec) => {  // how it is done, in the order in which it is done
    const steps = r.kind === "document" ? ["Read it"] : [r.needs_session && !r.attended ? (r.session_at ? `Session on ${formatDateTime(r.session_at, zone)}` : "Session, not planned for you yet") : r.needs_session ? "You were present" : "Study it"];
    if (Number(r.questions)) steps.push(r.to_mark ? "your answers are being marked" : r.passed ? "assessment passed" : "assessment");
    return `${steps.join(", ")}, sign`;
  };
  return (
    <>
      {head}
      <section className="figures" aria-label="Where I stand">
        <Figure to={LIST} label="To do" value={d.open.length + d.practicals.length} mark={late ? <Chip tone="bad">{`${late} overdue`}</Chip> : undefined} note={d.open.length ? undefined : "nothing is open"} />
        <Figure to={`${LIST}?tab=record`} label="My required training in place" value={d.total.pct === null ? "—" : `${Math.floor(d.total.pct)}%`} note={d.total.required ? `${d.total.held} of ${d.total.required}` : "no programme asks for any"} />
        <Figure to={`${LIST}?tab=may`} label="Work I may do alone" value={may} note={`of ${d.competence.length} ${d.competence.length === 1 ? "activity" : "activities"} that ${d.competence.length === 1 ? "concerns" : "concern"} me`} />
      </section>
      <div className="tabs" role="tablist" aria-label="My training">{([["", "To do", d.open.length + d.practicals.length], ["may", "What I may do", null], ["record", "My record", null]] as const).map(([k, label, count]) =>
        <button key={k} role="tab" aria-selected={tab === k} onClick={() => address.set({ tab: k })}>{label}{count !== null && <span className="tab-count">{count}</span>}</button>)}</div>
      {tab === "" && <>
        {d.open.length === 0 ? <Empty title="Nothing to do">You have no open training.</Empty>
          : <DataTable label="Training to do" rows={d.open} rowKey={(r) => String(r.id)} rowClass={(r) => (r.overdue ? "row-late" : undefined)} columns={[
              { key: "t", label: "Training", className: "col-title", sort: (r) => r.number ?? r.code, cell: (r) => <><Link to={openTraining(r)}>{r.number ?? r.code} {r.title}</Link><div className="hint">version {r.version_no}{r.duration_minutes ? ` · ${minutes(r.duration_minutes)}` : ""}</div></> },
              { key: "w", label: "Why", cell: (r) => why(r) }, { key: "h", label: "What to do", cell: what },
              { key: "d", label: "Due", className: "col-date", sort: (r) => r.due_date, cell: (r) => formatDate(r.due_date) },
              { key: "s", label: "Status", sort: (r) => (r.overdue ? 0 : 1), cell: (r) => <Chip tone={r.overdue ? "bad" : r.to_mark ? "info" : "warn"}>{r.overdue ? "overdue" : r.to_mark ? "being marked" : "to do"}</Chip> }]} />}
        {d.practicals.length > 0 && <section className="card"><h2>Practical training</h2><DataTable quiet label="Practical training" rows={d.practicals} rowKey={(r) => String(r.id)} columns={[
          { key: "n", label: "Number", className: "col-id", cell: (r) => <Link to={`/training/practicals/${r.id}`}>{r.number}</Link> }, { key: "a", label: "Activity", cell: (r) => r.title }, { key: "r", label: "Supervised runs", cell: (r) => `${r.runs} of ${r.min_runs}` },
          { key: "w", label: "What is next", cell: (r) => (r.status === "ready" ? "An assessor watches you" : r.to_authorise ? "You are assessed as competent and wait for the authorisation" : Number(r.runs) >= Number(r.min_runs) ? "Confirm that you were trained" : "Practise with your trainer") }, { key: "d", label: "Finish by", cell: (r) => formatDate(r.due_date) }]} /></section>}
        {d.sessions.length > 0 && <section className="card"><h2>My sessions</h2><DataTable quiet label="My sessions" rows={d.sessions} rowKey={(r) => String(r.id)} columns={[
          { key: "n", label: "Session", cell: (r) => <><Link to={`/training/sessions/${r.id}`}>{r.title}</Link><div className="hint">{r.training ? "you are the trainer" : `with ${r.trainer_name}`}</div></> }, { key: "w", label: "When", cell: (r) => formatDateTime(r.starts_at, zone) }, { key: "p", label: "Place", cell: (r) => r.place },
          { key: "s", label: "", cell: (r) => (r.feedback_open ? <Chip tone="info">say how it was</Chip> : null) }]} /></section>}
      </>}
      {tab === "may" && <>
        {d.competence.length === 0 ? <Empty title="No activity concerns you yet">Activities are the GMP work that needs an authorisation.</Empty>
          : <DataTable label="What I may do" rows={d.competence} rowKey={(r) => String(r.activity_id)} columns={[
              { key: "a", label: "Activity", className: "col-title", sort: (r) => r.title, cell: (r) => <>{r.title}<div className="hint">{r.code}</div></> }, { key: "s", label: "State", sort: (r) => r.state, cell: (r) => (r.authorisation_id ? <Link to={`/training/authorisations/${r.authorisation_id}`}><MayChip code={r.state} /></Link> : <MayChip code={r.state} />) },
              { key: "u", label: "Until", cell: (r) => formatDate(r.valid_until) || "—" }, { key: "w", label: "Why", cell: (r) => because(r.why) || "—" }]} />}
        {d.qualifications.length > 0 && <section className="card"><h2>My qualifications</h2><DataTable quiet label="My qualifications" rows={d.qualifications} rowKey={(r) => String(r.id)} columns={[
          { key: "q", label: "Qualification", cell: (r) => `${r.code} ${r.type_name}` }, { key: "u", label: "Until", cell: (r) => formatDate(r.valid_until) }, { key: "s", label: "State", cell: (r) => <Chip tone={r.expired ? "bad" : r.expiring ? "warn" : "good"}>{r.expired ? "expired" : r.expiring ? "ends soon" : "valid"}</Chip> }]} /></section>}
        <section className="card"><h2>From training to authorisation</h2><p className="hint">Each step is recorded by itself. Completing a training does not yet allow you to do the work alone.</p><ol className="state-steps">{STATES.map(([k, v]) => <li key={k}><strong>{k}</strong> <span>{v}</span></li>)}</ol></section></>}
      {tab === "record" && <>
        <ErrorBanner error={history.error} />{!history.data ? !history.error && <Loading /> : <History rows={history.data} />}</>}
    </>
  );
}

/** Everything somebody was assigned, with the certificate where there is one. */
export function History({ rows }: { rows: Rec[] }) {
  if (!rows.length) return <Empty title="No training yet" />;
  return <DataTable label="Training record" rows={rows} rowKey={(r) => `${r.kind}-${r.id}`} columns={[
    { key: "t", label: "Training", className: "col-title", sort: (r) => r.ref, cell: (r) => <><Link to={openTraining(r)}>{r.ref} {r.title}</Link><div className="hint">version {r.version_no}</div></> }, { key: "a", label: "Assigned", className: "col-date", sort: (r) => r.assigned_at, cell: (r) => formatDate(r.assigned_at) },
    { key: "d", label: "Due", className: "col-date", sort: (r) => r.due_date, cell: (r) => formatDate(r.due_date) }, { key: "c", label: "Completed", className: "col-date", sort: (r) => r.completed_at, cell: (r) => formatDate(r.completed_at) || "—" },
    { key: "p", label: "Score", sort: (r) => r.score, cell: (r) => (r.score === null ? "—" : `${n(r.score)}%`) }, { key: "s", label: "Status", sort: (r) => r.status, cell: (r) => <><Chip tone={r.status === "completed" ? "good" : r.status === "cancelled" ? "neutral" : "warn"}>{r.status === "assigned" ? "to do" : r.status}</Chip>{r.cancelled_reason && <div className="hint">{r.cancelled_reason}</div>}</> },
    { key: "f", label: "Certificate", cell: (r) => (r.status !== "completed" ? "—" : <a href={r.kind === "course" ? `/api/v1/training/enrolments/${r.id}/certificate` : `/api/v1/training/assignments/${r.id}/certificate`}>{r.certificate_no ?? "PDF"}</a>) }]} />;
}

// ---- one course, from studying to signing ------------------------------------------------------------------------------------------
type Question = { id: string; kind: string; text: string; options: string[]; points: number };
type Enrolment = { enrolment: Rec; items: Rec[]; attempts: Rec[]; running: { id: string; questions: Question[] } | null; questions: number; drawn: number; attempts_left: number | null; passed: boolean; missing_first: string[]; sessions: Rec[]; mine: boolean };
const ATTEMPT: Record<string, [string, "neutral" | "good" | "warn" | "bad" | "info"]> = { started: ["started", "info"], to_mark: ["being marked", "info"], void: ["not counted", "neutral"] };

export function CoursePlayer({ id }: { id: string }) {
  const { me } = useSession();
  const can = useCan();
  const data = useApi<Enrolment>(`${API}/enrolments/${id}`);
  const [answers, setAnswers] = useState<Record<string, number | string>>({});
  const [signing, setSigning] = useState(false);
  const [asking, setAsking] = useState<"extra-attempt" | "cancel" | null>(null);
  const [voiding, setVoiding] = useState<Rec | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (data.error && !data.data) return <ErrorBanner error={data.error} />;
  if (!data.data) return <Loading />;
  const { enrolment: e, items, attempts, running, questions, drawn, attempts_left, passed, missing_first, sessions, mine } = data.data;
  const zone = me.tenant.time_zone, open = e.status === "assigned", marking = attempts.some((a) => a.status === "to_mark");
  const attended = !e.needs_session || e.attended, ready = open && mine && attended && !missing_first.length && (!questions || passed);
  const run = async (work: () => Promise<string | null>) => { setError(null); setNotice(null); setBusy(true); try { const said = await work(); await data.reload(); setNotice(said); } catch (x) { setError(x as ApiError); } finally { setBusy(false); } };
  const start = () => run(async () => { setAnswers({}); await api.post(`${API}/enrolments/${id}/start`); return null; });
  const submit = () => run(async () => {
    const out = await api.post<Rec>(`${API}/attempts/${running!.id}/submit`, { answers });
    return out.status === "to_mark" ? "Handed in. A trainer marks your written answers; you find the result here." : out.passed ? `Passed with ${n(out.score)}%. Sign below to complete the course.` : `Not passed: ${n(out.score)}%. Look at the material again.`;
  });
  const sign = async (input: SignatureInput) => {
    const out = await api.post<{ certificate_no: string }>(`${API}/enrolments/${id}/complete`, { row_version: e.row_version, signature: input.signature });
    setSigning(false); await data.reload(); setNotice(`Course completed. Your certificate is ${out.certificate_no}.`);
  };
  const at = (done: boolean, before: boolean): Step["state"] => (done ? "done" : before && open ? "current" : "next");
  const steps: Step[] = [
    ...(e.needs_session ? [{ label: "Be present", state: at(e.attended, !missing_first.length), detail: e.attended ? "signed by the trainer" : "a session is needed" }] : [{ label: "Study", state: at(passed || !open || marking, !missing_first.length), detail: `${items.length} ${items.length === 1 ? "part" : "parts"}` }]),
    ...(questions ? [{ label: "Pass the assessment", state: at(passed, attended && !missing_first.length), detail: marking ? "being marked" : passed ? "passed" : `${n(e.pass_mark)}% needed` }] : []),
    { label: "Sign", state: e.status === "completed" ? "done" as const : ready ? "current" as const : "next" as const, detail: e.completed_at ? formatDate(e.completed_at) : `by ${formatDate(e.due_date)}` },
  ];
  const answered = running ? running.questions.filter((q) => (q.kind === "short" ? String(answers[q.id] ?? "").trim() : answers[q.id] !== undefined)).length : 0;
  const helps = !mine && open && (can("training.deliver") || can("training.manage"));
  return (
    <>
      <PageHeader title={`${e.code} ${e.title}`} intro={`${mine ? "" : `${e.full_name} · `}version ${e.version_no} · ${FORMAT[e.format]}${e.duration_minutes ? ` · about ${minutes(e.duration_minutes)}` : ""} · due ${formatDate(e.due_date)}`}
                  status={<Chip tone={e.status === "completed" ? "good" : open ? "warn" : "neutral"}>{open ? "to do" : e.status}</Chip>}
                  actions={mine ? <Link to={LIST} className="btn btn-secondary">My training</Link> : <Link to={`/training/people/${e.user_id}`} className="btn btn-secondary">{e.full_name}</Link>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={error} />
      {e.status === "cancelled" ? <Banner>This training was cancelled: {e.cancelled_reason}</Banner> : <section className="card"><Stepper label="Steps of this course" steps={steps} /></section>}
      {e.status === "completed" && <Banner tone="success">Completed {formatDateTime(e.completed_at, zone)}{e.score !== null && ` with ${n(e.score)}%`}. <a href={`/api/v1/training/enrolments/${id}/certificate`}>Certificate {e.certificate_no} (PDF)</a></Banner>}
      {missing_first.length > 0 && <Banner tone="warning">Finish {missing_first.join(", ")} first.</Banner>}
      <section className="card"><h2>What you learn</h2><p className="pre">{e.objectives}</p>{mine && <p className="hint">{why(e)}</p>}</section>
      {items.length > 0 && <section className="card"><h2>Material</h2>{items.map((i) => <Material key={i.id} i={i} />)}</section>}
      {e.needs_session && <section className="card"><h2>Sessions</h2>{sessions.length === 0 ? <p>No session is planned yet. The trainer puts you on the list.</p>
        : <DataTable quiet label="Sessions" rows={sessions} rowKey={(s) => String(s.id)} columns={[{ key: "w", label: "When", cell: (s) => formatDateTime(s.starts_at, zone) }, { key: "p", label: "Place", cell: (s) => s.place }, { key: "t", label: "Trainer", cell: (s) => s.trainer_name },
            { key: "s", label: "You", cell: (s) => (s.attendance ? <Link to={`/training/sessions/${s.id}`}>{({ invited: "on the list", attended: "present", withdrawn: "taken off" } as Record<string, string>)[s.attendance] ?? s.attendance}</Link> : "not on the list; ask the trainer") }]} />}</section>}
      {questions > 0 && <section className="card" id="assessment"><h2>Assessment</h2>
        <p className="hint">{drawn} {drawn === 1 ? "question" : "questions"}{drawn < questions ? ", drawn at random" : ""}. {n(e.pass_mark)}% is needed. {attempts_left === null ? "Every attempt is recorded." : `${attempts_left} ${attempts_left === 1 ? "attempt is" : "attempts are"} left; every attempt is recorded.`}</p>
        {attempts.filter((a) => a.status !== "started").length > 0 && <DataTable quiet label="Attempts" rows={attempts.filter((a) => a.status !== "started")} rowKey={(a) => String(a.id)} columns={[
          { key: "n", label: "Attempt", cell: (a) => String(a.attempt_no) }, { key: "w", label: "Handed in", cell: (a) => formatDateTime(a.submitted_at, zone) || "—" }, { key: "s", label: "Score", cell: (a) => (a.score === null ? "—" : `${n(a.score)}%`) },
          { key: "r", label: "Result", cell: (a) => { const [label, tone] = ATTEMPT[a.status] ?? (a.passed ? ["passed", "good" as const] : ["not passed", "bad" as const]); return <><Chip tone={tone}>{label}</Chip>{a.void_reason && <div className="hint">{a.void_reason}</div>}</>; } },
          { key: "f", label: "To look at again", cell: (a) => <>{a.wrong?.length ? <ul className="plain">{a.wrong.map((q: string) => <li key={q}>{q}</li>)}</ul> : "—"}{a.mark_note && <div className="hint">{a.marked_by_name}: {a.mark_note}</div>}</> },
          ...(!mine && open && can("training.approve") ? [{ key: "v", label: "", className: "actions-cell", cell: (a: Rec) => (a.status === "marked" ? <Button onClick={() => setVoiding(a)}>Do not count it</Button> : null) }] : [])]} />}
        {open && mine && !running && !passed && !marking && (attempts_left === 0 ? <Banner tone="warning">Every attempt is used. Talk to your trainer, who can give you another one after going through it with you.</Banner>
          : <div className="action-row"><Button variant="primary" busy={busy} disabled={!attended || missing_first.length > 0} onClick={() => void start()}>{attempts.length ? "Try again" : "Start the assessment"}</Button>{!attended && <span className="hint">after the session</span>}</div>)}
        {open && mine && running && <form onSubmit={(x) => { x.preventDefault(); void submit(); }}>
          {running.questions.map((q, i) => (q.kind === "short" ? <div key={q.id} className="question"><TextArea label={`${i + 1}. ${q.text}`} hint="A trainer reads your answer." value={String(answers[q.id] ?? "")} onChange={(v) => setAnswers({ ...answers, [q.id]: v })} /></div>
            : <fieldset key={q.id} className="question"><legend>{i + 1}. {q.text}</legend>{q.options.map((o, j) => <label key={j} className="radio"><input type="radio" name={`q-${q.id}`} checked={answers[q.id] === j} onChange={() => setAnswers({ ...answers, [q.id]: j })} /> {o}</label>)}</fieldset>))}
          <div className="action-row"><Button variant="primary" type="submit" busy={busy} disabled={answered < running.questions.length}>Hand in</Button><span className="hint" role="status">{answered} of {running.questions.length} answered</span></div></form>}
      </section>}
      {open && mine && <section className="card"><h2>Complete the course</h2><p className="hint">Opening the material does not complete the course. {ready ? "Everything is done; your signature completes it." : "You sign when the steps above are done."} It does not yet authorise you for an activity.</p>
        <div className="action-row"><Button variant="primary" disabled={!ready} onClick={() => { setError(null); setSigning(true); }}>I completed this course</Button></div></section>}
      {helps && <section className="card"><h2>As trainer or coordinator</h2><div className="action-row">{questions > 0 && attempts_left === 0 && !passed && <Button variant="primary" onClick={() => setAsking("extra-attempt")}>Give another attempt</Button>}{can("training.manage") && <Button onClick={() => setAsking("cancel")}>Cancel this training</Button>}</div></section>}
      <SignatureDialog open={signing} title={`Completed: ${e.code} version ${e.version_no}`} meaning="Trained" signerName={me.user.full_name} needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={<p>You confirm that you completed {e.code} {e.title}, version {e.version_no}, and will work to it.</p>} onSign={sign} onClose={() => setSigning(false)} />
      {asking && <ReasonDialog open title={asking === "cancel" ? "Cancel this training" : "Give another attempt"} action={asking === "cancel" ? "Cancel the training" : "Give it"} onClose={() => setAsking(null)} onConfirm={async (reason) => {
        await api.post(`${API}/enrolments/${id}/${asking}`, { row_version: e.row_version, reason }); setAsking(null); void data.reload(); }}><p>{asking === "cancel" ? "If a programme still asks for it, the matrix shows it as not assigned." : "Say what you did together since the last attempt."}</p></ReasonDialog>}
      {voiding && <ReasonDialog open title={`Do not count attempt ${voiding.attempt_no}`} action="Do not count it" onClose={() => setVoiding(null)} onConfirm={async (reason) => {
        await api.post(`${API}/attempts/${voiding.id}/void`, { row_version: voiding.row_version, reason }); setVoiding(null); void data.reload(); }}><p>The answers and marks stay on file, with your name and reason.</p></ReasonDialog>}
    </>
  );
}

function Material({ i }: { i: Rec }) {
  if (i.kind === "file") return <p><strong>{i.title}</strong> <a href={`/api/v1/files/${i.file_id}`}>Open the file {i.file_name}</a></p>;
  if (i.kind === "link") return <p><strong>{i.title}</strong> <a href={i.url} target="_blank" rel="noopener noreferrer">Open in a new window</a> <span className="hint">{new URL(i.url).hostname}</span></p>;
  if (i.kind === "document") return <details><summary><strong>{i.title}</strong> <span className="hint">{i.document_number} {i.version_no ? `version ${i.version_no}, in force` : "has no version in force"}</span></summary>
    {i.version_file_id && <p><a href={`/api/v1/files/${i.version_file_id}`}>Open the attached file {i.version_file_name}</a></p>}{i.version_no && <div className="mini-paper"><DocumentBody body={i.body ?? ""} file={Boolean(i.version_file_id)} /></div>}</details>;
  return <details open><summary><strong>{i.title}</strong></summary><p className="pre">{i.body}</p></details>;
}

// ---- marking ---------------------------------------------------------------------------------------------------------------------------
export function Marking() {
  const list = useApi<Rec[]>(`${API}/marking`);
  const { me } = useSession();
  return (
    <>
      <PageHeader title="Answers to mark" intro="Written answers that a trainer reads. Questions with a right answer are marked by the system. Nobody marks their own." />
      <ErrorBanner error={list.error} />
      {!list.data ? !list.error && <Loading /> : list.data.length === 0 ? <Empty title="Nothing to mark" /> : <DataTable label="Answers to mark" rows={list.data} rowKey={(r) => String(r.id)} columns={[
        { key: "p", label: "Person", sort: (r) => r.full_name, cell: (r) => <Link to={`/training/attempts/${r.id}`}>{r.full_name}</Link> }, { key: "c", label: "Course", sort: (r) => r.code, cell: (r) => `${r.code} ${r.title}` }, { key: "a", label: "Attempt", cell: (r) => String(r.attempt_no) },
        { key: "w", label: "Handed in", sort: (r) => r.submitted_at, cell: (r) => formatDateTime(r.submitted_at, me.tenant.time_zone) }]} />}
    </>
  );
}

export function MarkAttempt({ id }: { id: string }) {
  const data = useApi<{ attempt: Rec; answers: Rec[] }>(`${API}/attempts/${id}`);
  const [marks, setMarks] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const [error, setError] = useState<ApiError | null>(null);
  const [done, setDone] = useState<Rec | null>(null);
  if (data.error && !data.data) return <ErrorBanner error={data.error} />;
  if (!data.data) return <Loading />;
  const { attempt: a, answers } = data.data, open = a.status === "to_mark" && !done;
  const written = answers.filter((q) => q.kind === "short"), ready = written.every((q) => marks[q.id] !== undefined && marks[q.id] !== "" && Number(marks[q.id]) >= 0 && Number(marks[q.id]) <= Number(q.points));
  const save = async () => { setError(null); try { setDone(await api.post<Rec>(`${API}/attempts/${id}/mark`, { row_version: a.row_version, marks: Object.fromEntries(written.map((q) => [q.id, Number(marks[q.id])])), note: note || null })); await data.reload(); } catch (x) { setError(x as ApiError); } };
  return (
    <>
      <PageHeader title={`${a.full_name}: ${a.code}`} intro={`${a.title} · attempt ${a.attempt_no} · ${n(a.pass_mark)}% needed`} actions={<Link to={`${LIST}/marking`} className="btn btn-secondary">Answers to mark</Link>} />
      <ErrorBanner error={error} />
      {done && <Banner tone="success">Marked: {n(done.score)}%, {done.passed ? "passed" : "not passed"}. The person sees the result.</Banner>}
      {answers.map((q, i) => <section key={q.id} className="card"><h2>{i + 1}. {q.text}</h2>
        {q.kind === "short" ? <><h3>Answer</h3><p className="pre">{q.answer}</p><p className="hint">A good answer contains: {q.guidance}</p>
            {open ? <TextField label={`Points, 0 to ${q.points}`} type="number" min={0} max={q.points} step="any" value={marks[q.id] ?? ""} onChange={(v) => setMarks({ ...marks, [q.id]: v })} /> : <p>{n(q.mark)} of {q.points} points</p>}</>
          : <p>{q.options[Number(q.answer)] ?? "no answer"} <Chip tone={Number(q.answer) === q.correct ? "good" : "bad"}>{Number(q.answer) === q.correct ? "right" : "wrong"}</Chip>{Number(q.answer) !== q.correct && <span className="hint"> right: {q.options[q.correct]}</span>}</p>}</section>)}
      {open && <section className="card"><TextArea label="Comment for the person (optional)" value={note} onChange={setNote} /><div className="action-row"><Button variant="primary" disabled={!ready} onClick={() => void save()}>Save the marks</Button></div></section>}
    </>
  );
}

// ---- my team --------------------------------------------------------------------------------------------------------------------------------
type Team = { people: Rec[]; gaps: Rec[]; competence: Rec[]; practicals: Rec[]; total: Sum };
export function MyTeam() {
  const data = useApi<Team>(`${API}/team`);
  const can = useCan();
  const d = data.data;
  const late = d?.gaps.filter((g) => ["overdue", "failed", "due_again"].includes(g.state)).length ?? 0, stopped = d?.competence.filter((c) => ["suspended", "expired", "lapsed"].includes(c.state)).length ?? 0;
  return (
    <>
      <PageHeader title="My team" intro="The people whose supervisor you are: what is missing, who may do what, and who is in practical training."
                  actions={<Link to={`${LIST}/needs?new=1`} className="btn btn-secondary">Raise a training need</Link>} />
      <ErrorBanner error={data.error} />
      {!d ? !data.error && <Loading /> : d.people.length === 0 ? <Empty title="Nobody reports to you here">The training coordinator records the supervisor in each person's training file.</Empty> : <>
        <p>{share(d.total)} of the training they need is in place. {late > 0 ? <Chip tone="bad">{`${late} late`}</Chip> : <Chip tone="good">nothing late</Chip>} {stopped > 0 && <Chip tone="bad">{`${stopped} may not be done alone now`}</Chip>}</p>
        <section className="card"><h2>People</h2><DataTable quiet label="People" rows={d.people} rowKey={(r) => String(r.id)} columns={[{ key: "n", label: "Person", sort: (r) => r.full_name, cell: (r) => <><Link to={`/training/people/${r.id}`}>{r.full_name}</Link><div className="hint">{r.job_title}</div></> },
          { key: "p", label: "Training in place", sort: (r) => r.pct, cell: (r) => <Share r={r as unknown as Sum} /> }, { key: "l", label: "Late", sort: (r) => r.late, cell: (r) => (r.late ? <Chip tone="bad">{String(r.late)}</Chip> : "0") }, { key: "a", label: "Authorised for", sort: (r) => r.authorised, cell: (r) => <>{r.authorised}{r.stopped > 0 && <Chip tone="bad">{`${r.stopped} stopped`}</Chip>}</> }]} /></section>
        {d.gaps.length > 0 && <section className="card"><h2>Training to finish</h2><DataTable quiet label="Training to finish" rows={d.gaps} rowKey={(r) => `${r.user_id}-${r.ref}`} columns={[{ key: "n", label: "Person", sort: (r) => r.full_name, cell: (r) => <Link to={`/training/people/${r.user_id}`}>{r.full_name}</Link> }, { key: "t", label: "Training", sort: (r) => r.ref, cell: (r) => `${r.ref} ${r.title}` },
          { key: "d", label: "Due", sort: (r) => r.due_date, cell: (r) => formatDate(r.due_date) || "—" }, { key: "s", label: "State", sort: (r) => r.state, cell: (r) => <StateChip code={r.state} /> }, { key: "x", label: "", className: "actions-cell", cell: (r) => (HELD.includes(r.state) ? null : <Link to={`${LIST}/waivers?new=1&p_user_id=${r.user_id}`}>Ask for an exception</Link>) }]} /></section>}
        {d.competence.length > 0 && <section className="card"><h2>Work that needs your eye</h2><DataTable quiet label="Work that needs your eye" rows={d.competence} rowKey={(r) => `${r.user_id}-${r.code}`} columns={[{ key: "n", label: "Person", cell: (r) => r.full_name }, { key: "a", label: "Activity", cell: (r) => `${r.code} ${r.title}` },
          { key: "s", label: "State", cell: (r) => (r.authorisation_id ? <Link to={`/training/authorisations/${r.authorisation_id}`}><MayChip code={r.state} /></Link> : <MayChip code={r.state} />) }, { key: "w", label: "Why", cell: (r) => because(r.why) || "—" }]} /></section>}
        {d.practicals.length > 0 && <section className="card"><h2>In practical training</h2><DataTable quiet label="In practical training" rows={d.practicals} rowKey={(r) => String(r.id)} columns={[{ key: "n", label: "Number", cell: (r) => <Link to={`/training/practicals/${r.id}`}>{r.number}</Link> }, { key: "p", label: "Person", cell: (r) => r.person_name }, { key: "a", label: "Activity", cell: (r) => r.activity_title },
          { key: "r", label: "Runs", cell: (r) => `${r.runs} of ${r.min_runs}` }, { key: "d", label: "Finish by", cell: (r) => <>{formatDate(r.due_date)}{r.overdue && <Chip tone="bad">overdue</Chip>}</> }]} /></section>}
        {can("training.manage") && <p><Link to={`${LIST}/assign`}>Assign training</Link></p>}</>}
    </>
  );
}

// ---- certificates -----------------------------------------------------------------------------------------------------------------------------
export function CertificateCheck() {
  const [number, setNumber] = useState("");
  const [out, setOut] = useState<{ number: string; found: Rec | null } | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const { me } = useSession();
  const look = async () => { setError(null); setOut(null); try { setOut(await api.get(`${API}/certificate?number=${encodeURIComponent(number.trim())}`)); } catch (e) { setError(e as ApiError); } };
  const f = out?.found;
  return (
    <>
      <PageHeader title="Check a certificate" intro="Type the number printed on a training certificate to see whether it is real and what it was given for." />
      <section className="card"><form className="inline-form" onSubmit={(e) => { e.preventDefault(); if (number.trim().length > 1) void look(); }}><TextField label="Certificate number" value={number} onChange={setNumber} placeholder="TC-2027-00001" maxLength={40} autoComplete="off" /><Button variant="primary" type="submit" disabled={number.trim().length < 2}>Check</Button></form>
        <ErrorBanner error={error} />
        {out && <div role="status">{!f ? <Banner tone="warning">No certificate has the number {out.number}.</Banner> : <><Banner tone={f.current ? "success" : "warning"}>{f.current ? "The certificate is real, and the training has not lapsed." : "The certificate is real, but the training has lapsed or was replaced."}</Banner>
          <dl className="facts"><dt>Person</dt><dd>{f.full_name}</dd><dt>Course</dt><dd>{f.code} {f.title}, version {f.version_no}</dd><dt>Completed</dt><dd>{formatDateTime(f.completed_at, me.tenant.time_zone)}</dd>{f.score !== null && <><dt>Score</dt><dd>{n(f.score)}%</dd></>}{f.valid_until && <><dt>Repeat by</dt><dd>{formatDate(f.valid_until)}</dd></>}</dl>
          <p className="hint">It shows what was completed. Whether the person may do an activity is in their authorisations.</p></>}</div>}</section>
    </>
  );
}
