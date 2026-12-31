// Validation testing: protocols from the client pack (PQ, OQ, UAT), their scripts and runs, and test deviations,
// on the shared record page. A run is executed on its own page (ValidationRun.tsx).
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { Button, Chip, Dialog, ErrorBanner, TextField } from "../components/ui";
import { Link, useRouter } from "../lib/router";
import { useCan } from "../lib/session";
import { formatDateTime } from "../lib/useApi";
import type { FieldSpec, KindSpec, Rec } from "./qualitySpecs";

const V = { api: "/api/v1/validation", page: "/validation", list: "/modules/analytics" };
const reason: FieldSpec = { key: "reason", label: "Reason", type: "textarea" };
const TEMPLATES: [string, string][] = [["PQ-ACCESS", "PQ-ACCESS Access, signatures and audit trail"], ["PQ-DOCS", "PQ-DOCS Document control and training"],
  ["PQ-QMS", "PQ-QMS Deviations, CAPA and change control"], ["PQ-PROD", "PQ-PROD Batch record, laboratory and release"],
  ["PQ-WH", "PQ-WH Receipt, quarantine and dispatch"], ["PQ-ENG", "PQ-ENG Equipment, calibration, maintenance, monitoring"],
  ["PQ-DATA", "PQ-DATA Dashboards, KPIs and numbered reports"], ["", "Blank protocol"]];
const RUN_TONE: Record<string, "good" | "bad" | "warn" | "neutral"> = { passed: "good", failed: "bad", in_progress: "warn", invalidated: "neutral" };
const runWord = (s: string) => s.replace("_", " ");

function Scripts({ r, children }: { r: Rec; children: Record<string, Rec[]> }) {
  const can = useCan();
  const { navigate } = useRouter();
  const [starting, setStarting] = useState<Rec | null>(null);
  const [env, setEnv] = useState("Validation environment");
  const [error, setError] = useState<ApiError | null>(null);
  const runs = children.runs ?? [];
  return <>
    {(children.scripts ?? []).map((sc) => <section key={sc.id} className="card val-script" data-script={sc.seq}>
      <div className="card-head"><h2>Script {sc.seq}: {sc.title}</h2>
        {sc.last_status && <Chip tone={RUN_TONE[sc.last_status] ?? "neutral"}>{runWord(sc.last_status)}</Chip>}</div>
      <p className="hint">{sc.objective}. Risk {sc.risk}{sc.requirement_refs?.length ? `; requirements ${sc.requirement_refs.join(", ")}` : ""}.
        {sc.prerequisites ? ` Before starting: ${sc.prerequisites}` : ""}</p>
      <table className="table"><thead><tr><th>Step</th><th>Action</th><th>Expected result</th></tr></thead>
        <tbody>{(sc.steps as Rec[]).map((st) => <tr key={st.seq}><td>{st.seq}</td><td>{st.action}</td><td>{st.expected}</td></tr>)}</tbody></table>
      {runs.filter((x) => x.script_id === sc.id).length > 0 && <ul className="plain runs">{runs.filter((x) => x.script_id === sc.id).map((x) =>
        <li key={x.id}><Link to={`/validation/runs/${x.id}`}>Run {x.run_no}</Link> by {x.tester_name}: <Chip tone={RUN_TONE[x.status] ?? "neutral"}>{runWord(x.status)}</Chip></li>)}</ul>}
      {r.status === "approved" && can("val.execute") && !runs.some((x) => x.script_id === sc.id && x.status === "in_progress") &&
        <Button onClick={() => { setError(null); setStarting(sc); }}>Start a run</Button>}
    </section>)}
    <Dialog open={starting !== null} title={`Start a run of script ${starting?.seq}`} onClose={() => setStarting(null)}
      footer={<><Button onClick={() => setStarting(null)}>Cancel</Button><Button variant="primary" disabled={env.trim().length < 2} onClick={async () => {
        try {
          const out = await api.post<{ id: string }>(`/api/v1/validation/protocols/${r.id}/start_run`, { script_id: starting?.id, environment: env });
          navigate(`/validation/runs/${out.id}`);
        } catch (e) { setError(e as ApiError); }
      }}>Start</Button></>}>
      <ErrorBanner error={error} />
      <TextField label="Environment" value={env} onChange={setEnv} hint="Where the script is executed, e.g. the validation environment and release." />
    </Dialog>
  </>;
}

const protocols: KindSpec = {
  base: V, plural: "Validation protocols",
  intro: "Performance qualification and other protocols from the client pack. QA approves a protocol before it is executed; each step's actual result is recorded by the tester, failures become test deviations, and QA closes the protocol with its result.",
  createLabel: "Prepare a protocol", createPermission: "val.author", searchHint: "Number or title", openLabel: "Not closed yet",
  create: [
    { key: "template_code", label: "Start from", type: "select", options: TEMPLATES },
    { key: "kind", label: "Kind", type: "select", options: [["PQ", "PQ"], ["OQ", "OQ"], ["UAT", "User acceptance"], ["IQ", "IQ"]], showIf: (v) => !v.template_code },
    { key: "title", label: "Title", type: "text", showIf: (v) => !v.template_code },
    { key: "purpose", label: "Purpose", type: "textarea", showIf: (v) => !v.template_code },
    { key: "scope", label: "Scope", type: "textarea", showIf: (v) => !v.template_code },
    { key: "acceptance", label: "Acceptance criteria", type: "textarea", showIf: (v) => !v.template_code },
  ],
  createBody: (b) => (b.template_code ? { template_code: b.template_code } : { kind: b.kind || "PQ", title: b.title, purpose: b.purpose, scope: b.scope, acceptance: b.acceptance }),
  columns: [["Protocol", (r) => <>{r.title}<div className="hint">{r.scripts} scripts{r.template_code ? ` · from ${r.template_code}` : ""}{r.open_deviations ? ` · ${r.open_deviations} open test deviations` : ""}</div></>],
            ["Author", (r) => r.author_name]],
  status: { draft: ["draft", "neutral"], approved: ["approved for execution", "warn"], closed: ["closed", "good"], cancelled: ["cancelled", "neutral"] },
  flags: (r) => (r.result === "not_accepted" ? ["not accepted"] : r.result === "accepted" ? ["accepted"] : []),
  heading: (r) => r.title, subtitle: (r, tz) => `${r.kind}; prepared by ${r.author_name} ${formatDateTime(r.created_at, tz)}`,
  banner: (r) => (r.status === "closed" ? `Result: ${String(r.result).replace("_", " ")}. ${r.conclusion}` : null),
  sections: (r) => [["Protocol", [["Purpose", r.purpose], ["Scope", r.scope], ["Acceptance", r.acceptance],
                                  ["Template", r.template_code ? `${r.template_code} version ${r.template_version}` : "none"]]]],
  extra: (r, children) => <>
    <section className="card"><h2>Report</h2><a className="btn btn-secondary" href={`/api/v1/validation/protocols/${r.id}/report`}>Download the report (PDF/A)</a>
      <p className="hint">The protocol, every run with each step's expected and actual result, the test deviations and the signatures.</p></section>
    <Scripts r={r} children={children} />
  </>,
  steps: [
    { action: "add_script", label: "Add a script", done: "Script added.", when: (c) => c.rec.status === "draft" && c.can("val.author"),
      fields: [{ key: "title", label: "Title", type: "text" }, { key: "objective", label: "Objective", type: "textarea" },
               { key: "risk", label: "Risk", type: "select", options: [["H", "High"], ["M", "Medium"], ["L", "Low"]] },
               { key: "requirement_refs", label: "Requirements (URS numbers)", type: "list", optional: true },
               { key: "prerequisites", label: "Before starting", type: "textarea", optional: true },
               { key: "steps", label: "Steps", type: "rows", itemLabel: "Step", addLabel: "Add a step",
                 columns: [{ key: "action", label: "Action", type: "text" }, { key: "expected", label: "Expected result", type: "text" }] }] },
    { action: "approve", label: "Approve for execution", primary: true, sign: "Approved", done: "Protocol approved; testers can execute it.",
      summary: (r) => `You approve ${r.number} ${r.title} and its scripts for execution.`, when: (c) => c.rec.status === "draft" && c.rec.author_id !== c.me && c.can("val.approve") },
    { action: "close", label: "Close with the result", primary: true, sign: "Approved", done: "Protocol closed.",
      fields: [{ key: "result", label: "Result", type: "select", options: [["accepted", "Accepted"], ["not_accepted", "Not accepted"]] },
               { key: "conclusion", label: "Conclusion", type: "textarea" }],
      summary: (r, v) => `You close ${r.number} as ${v.result === "accepted" ? "accepted" : "not accepted"}.`,
      when: (c) => c.rec.status === "approved" && c.rec.author_id !== c.me && c.can("val.approve") },
    { action: "cancel", label: "Cancel", done: "Protocol cancelled.", fields: [reason], when: (c) => ["draft", "approved"].includes(c.rec.status) && c.can("val.author") },
  ],
  children: [{ key: "deviations", title: "Test deviations", columns: [["Number", (x) => <Link to={`/validation/test_deviations/${x.id}`}>{x.number}</Link>],
    ["Where", (x) => `Script ${x.script_seq}, run ${x.run_no}, step ${x.step_seq}`], ["Description", (x) => x.description], ["Class", (x) => x.classification],
    ["Status", (x) => x.status]] }],
  signatureLabel: (m) => (m === "approved" ? "Approved" : m),
};

const test_deviations: KindSpec = {
  base: V, plural: "Test deviations", intro: "Failed steps of validation runs. QA closes each with its impact, cause and resolution, and decides whether a retest is needed.",
  createLabel: "", createPermission: "nobody", searchHint: "Number", openLabel: "Open only", create: [],
  columns: [["Deviation", (r) => <>{r.description}<div className="hint">{r.protocol_number} · {r.classification}</div></>]],
  status: { open: ["open", "warn"], closed: ["closed", "good"] },
  heading: (r) => r.description, subtitle: (r) => `${r.protocol_number} ${r.protocol_title}: script ${r.script_seq} ${r.script_title}, run ${r.run_no}, step ${r.step_seq}`,
  sections: (r) => [["The failed step", [["Action", r.step?.action], ["Expected", r.step?.expected], ["Actual", r.actual], ["Classification", r.classification],
                                         ["Raised by", r.raised_by_name]]],
                    ["Closure", [["Impact", r.impact], ["Cause", r.root_cause], ["Resolution", r.resolution],
                                 ["Retest needed", r.retest_required === null ? "" : r.retest_required ? "Yes" : "No"], ["Quality deviation", r.quality_deviation]]]],
  steps: [{ action: "close", label: "Close", primary: true, sign: "Approved", done: "Test deviation closed.",
    fields: [{ key: "impact", label: "Impact", type: "textarea" }, { key: "root_cause", label: "Cause", type: "textarea" },
             { key: "resolution", label: "Resolution", type: "textarea" }, { key: "retest_required", label: "Retest needed", type: "bool" },
             { key: "quality_deviation", label: "Quality deviation number (if raised)", type: "text", optional: true }],
    summary: (r) => `You close ${r.number}.`, when: (c) => c.rec.status === "open" && c.rec.raised_by !== c.me && c.can("val.approve") }],
  signatureLabel: (m) => (m === "approved" ? "Closed by QA" : m),
};

export const VAL: Record<string, KindSpec> = { protocols, test_deviations };
export const VAL_LINKS: [string, string][] = [["protocols", "Validation protocols"], ["test_deviations", "Test deviations"]];
