// Training on a controlled document: read, assessment, read-and-understood signature; and the panel of assessment
// questions on a draft document version. Courses are in TrainingWork.tsx, programmes in TrainingAdmin.tsx.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { OpenAssignment, Question } from "../api/types";
import { DocumentBody } from "../components/DocumentView";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { Link } from "../lib/router";
import { useSession } from "../lib/session";
import { why } from "../lib/trainingWords";
import { formatDateTime, useApi } from "../lib/useApi";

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
      <PageHeader title={`${a.number} ${a.title}`} intro={`Version ${a.version_no} · due ${formatDate(a.due_date)}`}
                  actions={<Link to="/modules/training" className="btn btn-secondary">My training</Link>} />
      {done && <Banner tone="success">{done}</Banner>}
      {a.status === "completed" && !done && <Banner tone="success">Completed {formatDateTime(a.completed_at, me.tenant.time_zone)}{a.score !== null && ` with ${a.score}%`}.</Banner>}
      {a.status === "completed" && <p><a className="btn btn-secondary" href={`/api/v1/training/assignments/${id}/certificate`}>Download the training record (PDF)</a></p>}
      {a.status === "cancelled" && <Banner tone="info">This training was cancelled{a.cancelled_reason ? `: ${a.cancelled_reason}` : "."}</Banner>}
      <ErrorBanner error={error} />
      <section className="reading">
        <h2>Read the document</h2>
        <p className="hint">{why(a)}{a.version_status !== "effective" && a.effective_from && ` This version is in force from ${formatDate(a.effective_from)}.`}</p>
        <p className="hint">What changed in this version: {a.change_summary}</p>
        {a.file_id && <p><a className="btn btn-secondary" href={`/api/v1/files/${a.file_id}`}>Open the file {a.file_name}</a></p>}
        <div className="mini-paper"><DocumentBody body={a.body ?? ""} file={Boolean(a.file_id)} /></div>
        {open && <p className="hint">Opening or reading the document does not complete the training. It is completed when you {questions.length > 0 ? "pass the assessment and " : ""}sign below.</p>}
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
          <p className="hint" role="status">{Object.keys(answers).length} of {questions.length} answered.</p>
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

