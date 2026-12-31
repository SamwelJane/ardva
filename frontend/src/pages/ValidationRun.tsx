// One run of a validation script: the tester records each step's actual result in order, raises a test deviation
// for each failed step, and signs the run as executed. QA or the tester can invalidate a run with a reason.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog } from "../components/SignatureDialog";
import { Banner, Button, Chip, Dialog, ErrorBanner, Loading, PageHeader, SelectField, TextArea } from "../components/ui";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

type Step = { seq: number; action: string; expected: string; actual?: string; result?: string; recorded_at?: string };
type Dev = { id: string; number: string; step_seq: number; description: string; classification: string; status: string };
type Run = { record: Record<string, any>; children: { steps: Step[]; deviations: Dev[] }; signatures: Record<string, any>[] };
const RESULT: Record<string, string> = { pass: "Pass", fail: "Fail", na: "Not applicable" };
const TONE: Record<string, "good" | "bad" | "neutral"> = { pass: "good", fail: "bad", na: "neutral" };

export function ValidationRun({ id }: { id: string }) {
  const { me } = useSession();
  const can = useCan();
  const run = useApi<Run>(`/api/v1/validation/runs/${id}`);
  const [actual, setActual] = useState("");
  const [result, setResult] = useState("pass");
  const [raising, setRaising] = useState<number | null>(null);
  const [desc, setDesc] = useState("");
  const [cls, setCls] = useState("minor");
  const [signing, setSigning] = useState(false);
  const [invalidating, setInvalidating] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  if (!run.data) return run.error ? <ErrorBanner error={run.error} /> : <Loading />;
  const r = run.data.record;
  const steps = run.data.children.steps;
  const devs = run.data.children.deviations;
  const mine = r.tester_id === me.user.id && r.status === "in_progress" && can("val.execute");
  const next = steps.find((s) => !s.result);
  const failedWithout = steps.filter((s) => s.result === "fail" && !devs.some((d) => d.step_seq === s.seq));
  const post = async (action: string, body: Record<string, unknown>, done: string, saved?: () => void) => {
    setError(null);
    try { await api.post(`/api/v1/validation/runs/${id}/${action}`, body); saved?.(); await run.reload(); setNotice(done); return true; }
    catch (e) { setError(e as ApiError); return false; }
  };
  return (
    <>
      <PageHeader title={`${r.protocol_number} script ${r.script_seq}, run ${r.run_no}`} intro={`${r.script_title}. ${r.objective}.`} />
      <p className="hint"><Link to={`/validation/protocols/${r.protocol_id}`}>Back to {r.protocol_number} {r.protocol_title}</Link></p>
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={error} />
      <section className="card"><dl className="facts">
        <dt>Tester</dt><dd>{r.tester_name}</dd><dt>Environment</dt><dd>{r.environment}</dd>
        <dt>Started</dt><dd>{formatDateTime(r.started_at, me.tenant.time_zone)}</dd>
        <dt>State</dt><dd><Chip tone={r.status === "passed" ? "good" : r.status === "failed" ? "bad" : r.status === "in_progress" ? "warn" : "neutral"}>{r.status.replace("_", " ")}</Chip>
          {r.invalidate_reason && <span className="hint"> {r.invalidate_reason}</span>}</dd>
        {r.prerequisites && <><dt>Before starting</dt><dd>{r.prerequisites}</dd></>}</dl></section>
      <section className="card"><h2>Steps</h2>
        <table className="table run-steps"><thead><tr><th>Step</th><th>Action</th><th>Expected result</th><th>Actual result</th><th>Result</th></tr></thead>
          <tbody>{steps.map((s) => <tr key={s.seq} className={next?.seq === s.seq ? "current" : ""}><td>{s.seq}</td><td>{s.action}</td><td>{s.expected}</td>
            <td>{s.actual ?? ""}{s.recorded_at && <div className="hint">{formatDateTime(s.recorded_at, me.tenant.time_zone)}</div>}</td>
            <td>{s.result && <Chip tone={TONE[s.result]}>{RESULT[s.result]}</Chip>}
              {s.result === "fail" && (devs.find((d) => d.step_seq === s.seq)
                ? <div><Link to={`/validation/test_deviations/${devs.find((d) => d.step_seq === s.seq)?.id}`}>{devs.find((d) => d.step_seq === s.seq)?.number}</Link></div>
                : mine && <div><Button onClick={() => { setDesc(""); setRaising(s.seq); }}>Raise test deviation</Button></div>)}</td></tr>)}</tbody></table>
        {mine && next && <div className="record-step">
          <h3>Step {next.seq}: {next.action}</h3><p className="hint">Expected: {next.expected}</p>
          <TextArea label="Actual result" value={actual} onChange={setActual} />
          <SelectField label="Result" value={result} onChange={setResult} options={[{ value: "pass", label: "Pass" }, { value: "fail", label: "Fail" }, { value: "na", label: "Not applicable (say why)" }]} />
          <Button variant="primary" disabled={actual.trim().length < 2} onClick={async () => {
            // cleared as soon as it is saved, so what the tester types next for the following step is never wiped
            await post("record_step", { step_seq: next.seq, actual, result }, `Step ${next.seq} recorded.`, () => { setActual(""); setResult("pass"); });
          }}>Record step {next.seq}</Button>
          <p className="hint">Recorded steps cannot be changed. If a step was recorded wrongly, invalidate the run with the reason and start a new one.</p></div>}
        {mine && !next && (failedWithout.length > 0
          ? <p className="hint">Raise a test deviation for step {failedWithout.map((s) => s.seq).join(", ")} before signing.</p>
          : <Button variant="primary" onClick={() => setSigning(true)}>Sign the run as executed</Button>)}
        {r.status === "in_progress" && (r.tester_id === me.user.id || can("val.approve")) && <Button variant="danger" onClick={() => setInvalidating(true)}>Invalidate the run</Button>}
      </section>
      <Dialog open={raising !== null} title={`Test deviation for step ${raising}`} onClose={() => setRaising(null)}
        footer={<><Button onClick={() => setRaising(null)}>Cancel</Button><Button variant="primary" disabled={desc.trim().length < 5} onClick={async () => {
          if (await post("raise_deviation", { step_seq: raising, description: desc, classification: cls }, "Test deviation raised.")) setRaising(null);
        }}>Raise</Button></>}>
        <TextArea label="What happened" value={desc} onChange={setDesc} />
        <SelectField label="Classification" value={cls} onChange={setCls} options={[{ value: "minor", label: "Minor" }, { value: "major", label: "Major" }, { value: "critical", label: "Critical" }]} />
      </Dialog>
      <SignatureDialog open={signing} title={`Sign run ${r.run_no} of script ${r.script_seq}`} meaning="Executed" signerName={me.user.full_name}
        needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
        summary={`You executed every step of ${r.protocol_number} script ${r.script_seq} and recorded what you saw: ${steps.some((s) => s.result === "fail") ? "failed" : "passed"}.`}
        onClose={() => setSigning(false)}
        onSign={async (input) => {
          await api.post(`/api/v1/validation/runs/${id}/complete`, { row_version: r.row_version, signature: input.signature });
          setSigning(false); setNotice("Run signed as executed."); await run.reload();
        }} />
      {invalidating && <ReasonDialog open title="Invalidate the run" action="Invalidate" tone="danger" onClose={() => setInvalidating(false)} onConfirm={async (reason) => {
        await api.post(`/api/v1/validation/runs/${id}/invalidate`, { row_version: r.row_version, reason }); setInvalidating(false); setNotice("Run invalidated."); await run.reload();
      }}>The run stays in the record as invalid; start a new run.</ReasonDialog>}
    </>
  );
}
