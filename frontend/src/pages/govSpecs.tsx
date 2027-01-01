// Computerised systems and the data integrity programme, the validation master plan, the AI register and
// file imports, on the shared record page.
import { formatDate } from "../lib/dates";
import { formatDateTime } from "../lib/useApi";
import { Download } from "../lib/analytics";
import { ReportCalendar } from "./DataTrust";
import type { FieldSpec, KindSpec, Rec } from "./qualitySpecs";

const G = { api: "/api/v1/governance", page: "/governance", list: "/modules/analytics" };
const w = (s: unknown) => (s === null || s === undefined ? "" : String(s).replace(/_/g, " "));
const today = () => new Date().toISOString().slice(0, 10);
const inDays = (d: number) => new Date(Date.now() + d * 86400000).toISOString().slice(0, 10);
const reason: FieldSpec = { key: "reason", label: "Reason", type: "textarea" };
export const PRINCIPLES = ["attributable", "legible", "contemporaneous", "original", "accurate", "complete", "consistent", "enduring", "available"];
const scoreOpts: [string, string][] = [["met", "Met"], ["partly", "Partly"], ["not_met", "Not met"]];

const systems: KindSpec = {
  base: G, plural: "Computerised systems", intro: "The register of computerised systems with their GAMP category and validation, and the data integrity programme: periodic reviews, audit trail reviews and ALCOA+ assessments, each approved or signed as the plan sets out.",
  createLabel: "Register a system", createPermission: "system.manage", searchHint: "Code or name", openLabel: "In use only",
  create: [
    { key: "code", label: "Code", type: "text" }, { key: "name", label: "Name", type: "text" },
    { key: "gamp_category", label: "GAMP category", type: "select", options: [["1", "1 Infrastructure"], ["3", "3 Standard software"], ["4", "4 Configured"], ["5", "5 Custom"]] },
    { key: "gxp", label: "GxP system (holds or controls GMP data)", type: "bool" },
    { key: "owner_id", label: "System owner", type: "person" }, { key: "validated_on", label: "Validated on", type: "date", optional: true },
    { key: "review_months", label: "Periodic review every (months)", type: "number", initial: () => "12" },
    { key: "at_review_months", label: "Audit trail review every (months)", type: "number", showIf: (v) => v.gxp === "yes", initial: () => "3" },
  ],
  createBody: (b) => ({ ...b, gamp_category: Number(b.gamp_category) }),
  columns: [["System", (r) => <>{r.name}<div className="hint">GAMP {r.gamp_category}{r.gxp ? " · GxP" : ""} · {r.owner_name}</div></>],
            ["Next periodic review", (r) => (r.next_review ? <>{r.next_review}{r.review_overdue && <span className="chip chip-bad">overdue</span>}</> : "not validated")],
            ["ALCOA+ due", (r) => r.alcoa_due ?? "—"]],
  status: { active: ["in use", "good"], retired: ["retired", "neutral"] },
  heading: (r) => r.name, subtitle: (r) => `GAMP category ${r.gamp_category}${r.gxp ? ", GxP" : ""}; owner ${r.owner_name}`,
  banner: (r) => (r.review_overdue ? "The periodic review is overdue." : null),
  sections: (r) => [["System", [["Validated on", r.validated_on], ["Periodic review", `every ${r.review_months} months; next ${r.next_review ?? "after validation"}`],
                                ["Audit trail review", r.at_review_months ? `every ${r.at_review_months} months` : null]]]],
  steps: [
    { action: "add_review", label: "Record a periodic review", noVersion: true, done: "Periodic review recorded; QA approves it.", when: (c) => c.rec.status === "active" && c.can("di.review"),
      fields: [{ key: "reviewed_on", label: "Reviewed on", type: "date", initial: today },
               { key: "outcome", label: "Outcome", type: "select", options: [["remains_validated", "Remains validated"], ["actions_needed", "Actions needed"], ["revalidate", "Revalidate"]] },
               { key: "summary", label: "What was reviewed (changes, incidents, access, backups, audit trail)", type: "textarea" },
               { key: "change_ref", label: "Change control", type: "text", showIf: (v) => !!v.outcome && v.outcome !== "remains_validated" }] },
    { action: "plan_at_review", label: "Plan an audit trail review", noVersion: true, done: "Audit trail review planned.", when: (c) => c.rec.status === "active" && c.rec.gxp && c.can("system.manage"),
      fields: [{ key: "period_from", label: "Entries from", type: "date" }, { key: "period_to", label: "Entries to", type: "date" },
               { key: "due_date", label: "Review due", type: "date", initial: () => inDays(14) }] },
    { action: "add_alcoa", label: "Record an ALCOA+ assessment", noVersion: true, done: "ALCOA+ assessment recorded; QA approves it.", when: (c) => c.rec.status === "active" && c.can("di.review"),
      fields: [{ key: "assessed_on", label: "Assessed on", type: "date", initial: today },
               ...PRINCIPLES.map((p) => ({ key: `score_${p}`, label: p[0].toUpperCase() + p.slice(1), type: "select" as const, options: scoreOpts, initial: () => "met" })),
               { key: "actions", label: "Actions for what is not fully met", type: "textarea", optional: true },
               { key: "next_due", label: "Next assessment due", type: "date", initial: () => inDays(365) }],
      post: (rec, _row, body) => [`/api/v1/governance/systems/${rec.id}/add_alcoa`, {
        assessed_on: body.assessed_on, actions: body.actions, next_due: body.next_due,
        scores: Object.fromEntries(PRINCIPLES.map((p) => [p, body[`score_${p}`]])) }] },
    { action: "retire", label: "Retire", done: "System retired.", fields: [reason], when: (c) => c.rec.status === "active" && c.can("system.manage") },
  ],
  children: [
    { key: "reviews", title: "Periodic reviews", columns: [["Reviewed", (x) => x.reviewed_on], ["Outcome", (x) => <>{w(x.outcome)}{x.change_ref && <div className="hint">{x.change_ref}</div>}</>],
      ["Summary", (x) => x.summary], ["By", (x) => x.reviewed_by_name], ["Approved", (x) => x.approved_by_name ?? <span className="chip chip-warn">waiting</span>]],
      rowSteps: [{ action: "approve_review", label: "Approve", primary: true, noVersion: true, sign: "Approved", done: "Periodic review approved.", when: () => true,
                   summary: (r) => `You approve the periodic review of ${r.number}.`, rowWhen: (c, x) => x.status === "recorded" && c.can("gov.approve") && x.reviewed_by !== c.me }] },
    { key: "at_reviews", title: "Audit trail reviews", columns: [["Entries", (x) => `${formatDate(x.period_from)} to ${formatDate(x.period_to)}`],
      ["Due", (x) => <>{x.due_date}{x.overdue && <span className="chip chip-bad">overdue</span>}</>],
      ["Result", (x) => (x.status === "due" ? "—" : <>{w(x.outcome)}{x.deviation_ref && <div className="hint">{x.deviation_ref}</div>}<div className="hint">{x.findings}</div></>)],
      ["By", (x) => x.reviewed_by_name ?? ""]],
      rowSteps: [{ action: "record_at_review", label: "Record the review", primary: true, noVersion: true, sign: "Reviewed", done: "Audit trail review recorded.", when: () => true,
                   rowWhen: (c, x) => x.status === "due" && c.can("di.review"),
                   summary: (r) => `You reviewed the audit trail of ${r.number} for the period.`,
                   fields: [{ key: "outcome", label: "Outcome", type: "select", options: [["no_issues", "No issues"], ["issues_found", "Issues found"]] },
                            { key: "findings", label: "What was reviewed and found", type: "textarea" },
                            { key: "deviation_ref", label: "Deviation number", type: "text", showIf: (v) => v.outcome === "issues_found" }] }] },
    { key: "alcoa", title: "ALCOA+ assessments", columns: [["Assessed", (x) => x.assessed_on],
      ["Not fully met", (x) => Object.entries(x.scores ?? {}).filter(([, v]) => v !== "met").map(([k, v]) => `${k} (${w(v)})`).join(", ") || "none"],
      ["Next due", (x) => x.next_due], ["Approved", (x) => x.approved_by_name ?? <span className="chip chip-warn">waiting</span>]],
      rowSteps: [{ action: "approve_alcoa", label: "Approve", primary: true, noVersion: true, sign: "Approved", done: "ALCOA+ assessment approved.", when: () => true,
                   summary: (r) => `You approve the ALCOA+ assessment of ${r.number}.`, rowWhen: (c, x) => x.status === "recorded" && c.can("gov.approve") && x.assessed_by !== c.me }] },
  ],
  signatureLabel: (m) => (m === "reviewed" ? "Audit trail reviewed" : "Approved"),
};

const STATE: Record<string, [string, string]> = { planned: ["planned", "neutral"], in_progress: ["in progress", "info"], validated: ["validated", "good"],
  due_soon: ["revalidation due", "warn"], overdue: ["overdue", "bad"], withdrawn: ["withdrawn", "neutral"] };
const vmp: KindSpec = {
  base: G, plural: "Validation master plan", intro: "What is validated, by when, with its report, and when revalidation is due.",
  createLabel: "Add an item", createPermission: "system.manage", searchHint: "Code or title", openLabel: "Hide withdrawn",
  create: [
    { key: "code", label: "Code", type: "text" }, { key: "title", label: "Title", type: "text" },
    { key: "kind", label: "Kind", type: "select", options: [["equipment", "Equipment"], ["utility", "Utility"], ["facility", "Facility"], ["computer_system", "Computer system"],
      ["process", "Process"], ["cleaning", "Cleaning"], ["method", "Analytical method"]] },
    { key: "subject_ref", label: "Asset, system or product", type: "text", optional: true }, { key: "planned_by_date", label: "Planned by", type: "date", optional: true },
    { key: "revalidation_months", label: "Revalidate every (months)", type: "number", optional: true },
  ],
  columns: [["Item", (r) => <>{r.title}<div className="hint">{w(r.kind)}{r.subject_ref ? ` · ${r.subject_ref}` : ""}</div></>],
            ["State", (r) => <span className={`chip chip-${STATE[r.state]?.[1] ?? "neutral"}`}>{STATE[r.state]?.[0] ?? w(r.state)}</span>],
            ["Validated", (r) => r.validated_on ?? "—"], ["Revalidation due", (r) => r.revalidation_due ?? "—"]],
  status: { planned: ["planned", "neutral"], in_progress: ["in progress", "info"], validated: ["validated", "good"], withdrawn: ["withdrawn", "neutral"] },
  heading: (r) => r.title, subtitle: (r) => `${w(r.kind)}${r.subject_ref ? `, ${r.subject_ref}` : ""}`,
  sections: (r) => [["Plan", [["Planned by", r.planned_by_date], ["Validated on", r.validated_on], ["Report", r.report_ref], ["Revalidation due", r.revalidation_due]]]],
  steps: [
    { action: "status", label: "Start", fixed: { status: "in_progress" }, done: "Item in progress.", fields: [reason], when: (c) => c.rec.status === "planned" && c.can("system.manage") },
    { action: "status", label: "Record as validated", primary: true, fixed: { status: "validated" }, done: "Item validated.",
      when: (c) => ["planned", "in_progress", "validated"].includes(c.rec.status) && c.can("system.manage"),
      fields: [{ key: "validated_on", label: "Validated on", type: "date", initial: today }, { key: "report_ref", label: "Report", type: "text" }, reason] },
    { action: "status", label: "Withdraw", fixed: { status: "withdrawn" }, done: "Item withdrawn.", fields: [reason], when: (c) => c.rec.status !== "withdrawn" && c.can("system.manage") },
  ],
};

const models: KindSpec = {
  base: G, plural: "AI and models", intro: "The AI register: what each model is for, whether it is used in a GMP decision, its validation and the threshold it is monitored against. Models in GMP decisions are fixed, reviewed by a person and validated before QA approves their use.",
  createLabel: "Register a model", createPermission: "ai.manage", searchHint: "Code or name", openLabel: "Hide retired",
  create: [
    { key: "code", label: "Code", type: "text" }, { key: "version", label: "Version", type: "text" }, { key: "name", label: "Name", type: "text" },
    { key: "intended_use", label: "Intended use", type: "textarea" },
    { key: "gmp_use", label: "Used in a GMP decision", type: "bool" }, { key: "learning", label: "Learns in use (not fixed)", type: "bool" },
    { key: "human_review", label: "A person reviews every output", type: "bool" }, { key: "generative", label: "Generative", type: "bool", initial: () => "no" },
    { key: "hosting", label: "Where it runs", type: "text", initial: () => "Ardva servers" },
    { key: "metric", label: "Performance measure", type: "text", hint: "e.g. field accuracy" }, { key: "threshold", label: "Acceptance threshold", type: "number" },
    { key: "higher_is_better", label: "Higher is better", type: "bool", initial: () => "yes" },
  ],
  columns: [["Model", (r) => <>{r.name}<div className="hint">{r.gmp_use ? "GMP use" : "non-GMP use"} · {r.metric} threshold {Number(r.threshold)}</div></>],
            ["Last monitored", (r) => r.last_period ?? "never"], ["Drift alerts", (r) => (Number(r.open_alerts) ? <span className="chip chip-bad">{r.open_alerts} open</span> : "—")]],
  status: { draft: ["not in use", "warn"], in_use: ["in use", "good"], retired: ["retired", "neutral"] },
  heading: (r) => r.name, subtitle: (r) => `${r.intended_use}`,
  sections: (r) => [["Model", [["Used in a GMP decision", r.gmp_use ? "Yes" : "No"], ["Learns in use", r.learning ? "Yes" : "No: fixed"], ["Human review", r.human_review ? "Every output" : "No"],
    ["Runs on", r.hosting], ["Measure", `${r.metric}, threshold ${Number(r.threshold)} (${r.higher_is_better ? "higher" : "lower"} is better)`],
    ["Validation", r.validation_ref ? `${r.validation_ref}, ${formatDate(r.validated_on)}` : null], ["Owner", r.owner_name], ["Approved by", r.approved_by_name]]]],
  steps: [
    { action: "validation", label: "Record the validation", done: "Validation recorded.", when: (c) => c.rec.status === "draft" && c.can("ai.manage"),
      fields: [{ key: "validation_ref", label: "Validation report", type: "text" }, { key: "validated_on", label: "Validated on", type: "date", initial: today }] },
    { action: "approve", label: "Approve for use", primary: true, sign: "Approved", done: "Model approved for use.",
      summary: (r) => `You approve ${r.number} for: ${r.intended_use}`, when: (c) => c.rec.status === "draft" && c.can("gov.approve") && c.rec.owner_id !== c.me },
    { action: "record", label: "Record monitoring", primary: true, noVersion: true, done: "Monitoring recorded.", when: (c) => c.rec.status === "in_use" && c.can("ai.manage"),
      fields: [{ key: "period", label: "Month", type: "date", initial: today, hint: "Any day of the month." }, { key: "value", label: "Measured value", type: "number" },
               { key: "sample_size", label: "Outputs checked", type: "number" }] },
    { action: "retire", label: "Retire", done: "Model retired.", fields: [reason], when: (c) => c.rec.status !== "retired" && c.can("ai.manage") },
  ],
  children: [{ key: "monitoring", title: "Monitoring", columns: [["Month", (x) => String(x.period).slice(0, 7)], ["Value", (x) => Number(x.value)], ["Outputs checked", (x) => x.sample_size],
    ["Within threshold", (x) => (x.within ? "yes" : <span className="chip chip-bad">drift alert</span>)], ["Alert", (x) => (x.alert === "none" ? "—" : <>{w(x.alert)}{x.alert_note && <div className="hint">{x.alert_note}</div>}</>)]],
    rowSteps: [{ action: "close_alert", label: "Close the alert", noVersion: true, done: "Drift alert closed.", when: () => true, fields: [{ key: "note", label: "Assessment", type: "textarea" }],
                 rowWhen: (c, x) => x.alert === "open" && c.can("gov.approve") && c.rec.owner_id !== c.me }] }],
  signatureLabel: () => "Approved for use",
};

const imports: KindSpec = {
  base: G, plural: "Imports", intro: "Files from building management, SCADA and ERP. Each file's SHA-256 is kept and the same file is never imported twice; rows that fail are listed with the reason.",
  createLabel: "Import a file", createPermission: "integration.import", searchHint: "Number or file", openLabel: "",
  create: [
    { key: "source", label: "From", type: "select", options: [["bms_alarms", "Building management alarms (timestamp, point, value)"], ["scada_alarms", "SCADA alarms (timestamp, point, value)"],
      ["erp_orders", "ERP orders (customer, order_ref, product_code, quantity)"]] },
    { key: "file_name", label: "File name", type: "text" }, { key: "content", label: "File contents (CSV)", type: "textarea", file: "file_name", hint: "Or paste the file, header line first." },
  ],
  columns: [["File", (r) => <>{r.file_name}<div className="hint">{w(r.source)} · {r.imported_by_name}</div></>], ["Imported", (r) => `${r.rows_imported} of ${r.rows_total}`],
            ["Rejected", (r) => (r.rows_rejected ? <span className="chip chip-warn">{r.rows_rejected}</span> : "0")]],
  status: { done: ["imported", "good"] },
  heading: (r) => r.file_name, subtitle: (r, tz) => `${w(r.source)}, imported by ${r.imported_by_name} ${formatDateTime(r.imported_at, tz)}`,
  sections: (r) => [["Import", [["SHA-256", <code className="secret">{r.sha256}</code>], ["Rows", `${r.rows_imported} imported, ${r.rows_rejected} rejected, of ${r.rows_total}`]]]],
  steps: [],
  extra: (r) => (r.rows_rejected ? <section className="card"><h2>Correct and import again</h2><p>Download the rejected rows, correct them, and import that file. Rows already in the system are refused, so nothing is entered twice.</p>
    <Download href={`/api/v1/analytics/data/imports/${r.id}/rejected`}>Rejected rows (CSV)</Download></section> : null),
  children: [{ key: "rejected", title: "Rejected rows", columns: [["Line", (x) => x.line], ["Reason", (x) => x.reason], ["Row", (x) => Object.values(x.row ?? {}).join(", ")]] }],
};

// ---- numbered reports ---------------------------------------------------------------------------
const lastMonth = () => { const d = new Date(); const x = new Date(d.getFullYear(), d.getMonth() - 1, 1); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}`; };
const REPORT_NAMES: [string, string][] = [["RPT-512", "RPT-512 Monthly QMS performance report"], ["RPT-513", "RPT-513 Annual quality report"],
  ["RPT-514", "RPT-514 Inspection readiness package"], ["RPT-515", "RPT-515 Management review KPI pack"]];
const STATE_WORD: Record<string, string> = { met: "Met", not_met: "Not met", nothing_due: "Nothing due", not_measured: "Not measured", no_baseline: "No baseline" };
const fig = (v: unknown, unit: string) => (v === null || v === undefined ? "–" : unit === "%" ? `${Number(v)}%` : `${Number(v)} ${unit}`);
const reports: KindSpec = {
  base: { api: "/api/v1/reports", page: "/governance", list: "/modules/analytics" },
  plural: "Numbered reports", intro: "The monthly QMS performance report, the annual quality report, the inspection readiness package and the management review KPI pack. Each holds the figures the dashboards show for its months, unchanged, and is signed prepared, reviewed and approved by three different people.",
  createLabel: "Prepare a report", createPermission: "report.prepare", searchHint: "Number or title", openLabel: "Waiting for signatures only",
  create: [
    { key: "code", label: "Report", type: "select", options: REPORT_NAMES },
    { key: "to_month", label: "Month (YYYY-MM)", type: "text", initial: lastMonth,
      hint: "The last complete month. The annual report takes the calendar year of this month; the inspection package the twelve months up to it." },
    { key: "from_month", label: "From month (YYYY-MM)", type: "text", showIf: (v) => v.code === "RPT-515", initial: lastMonth },
  ],
  below: () => <ReportCalendar />,
  createBody: (b) => ({ code: b.code, to_month: b.to_month, from_month: b.code === "RPT-515" ? b.from_month : null }),
  columns: [["Report", (r) => <>{r.title}<div className="hint">{r.period_start} to {r.period_end} · revision {r.revision}</div></>],
            ["Prepared by", (r) => r.created_by_name]],
  status: { draft: ["draft", "neutral"], prepared: ["waiting for review", "warn"], reviewed: ["waiting for approval", "warn"], approved: ["approved", "good"],
            withdrawn: ["withdrawn", "neutral"], superseded: ["superseded", "neutral"] },
  heading: (r) => r.title, subtitle: (r) => `${formatDate(r.period_start)} to ${formatDate(r.period_end)}; revision ${r.revision}`,
  banner: (r) => (r.status === "superseded" ? "A later revision of this report was approved." : null),
  sections: (r, tz) => [["Report", [["Prepared", `${r.created_by_name}, ${formatDateTime(r.created_at, tz)}`], ["Content SHA-256", <code key="h">{r.content_sha256}</code>],
                                    ["Review note", r.review_note], ["Withdrawn because", r.withdrawn_reason]]]],
  extra: (r) => {
    const c = r.content ?? { kpis: [], months: [] };
    const last = c.months[c.months.length - 1];
    return <>
      <section className="card"><h2>Print</h2><a className="btn btn-secondary" href={`/api/v1/reports/reports/${r.id}/pdf`}>Download PDF/A</a>
        <p className="hint">Drawn from the saved figures, with the signatures so far.</p></section>
      {c.scorecard?.length > 0 && <section className="card"><h2>Scorecard by area</h2><table className="table"><thead><tr><th>Area</th><th>Met</th><th>Not met</th><th>Nothing due</th></tr></thead>
        <tbody>{c.scorecard.map((s: Rec) => <tr key={s.area}><td>{s.area}</td><td>{s.met}</td><td>{s.not_met}</td><td>{s.nothing_due}</td></tr>)}</tbody></table></section>}
      <section className="card"><h2>KPIs for {last}</h2><table className="table report-kpis"><thead><tr><th>KPI</th><th>Value</th><th>State</th></tr></thead>
        <tbody>{c.kpis.map((k: Rec) => { const p = k.points[k.points.length - 1]; return <tr key={k.id}><td>{k.name}</td>
          <td>{fig(p.value, k.unit)}{k.unit === "%" && p.denominator !== null && p.numerator !== null && <div className="hint">{p.numerator} of {p.denominator}</div>}</td>
          <td>{k.not_measured ? "Not measured" : STATE_WORD[p.state] ?? p.state}</td></tr>; })}</tbody></table></section>
    </>;
  },
  steps: [
    { action: "prepare", label: "Sign as prepared", primary: true, sign: "Prepared", done: "Signed as prepared; a reviewer checks it next.",
      summary: (r) => `You prepared ${r.number} and its figures are as shown.`, when: (c) => c.rec.status === "draft" && c.rec.created_by === c.me && c.can("report.prepare") },
    { action: "review", label: "Review", primary: true, sign: "Reviewed", done: "Reviewed; a third person approves it.",
      fields: [{ key: "note", label: "Review note", type: "textarea", optional: true }],
      summary: (r) => `You reviewed ${r.number}.`, when: (c) => c.rec.status === "prepared" && c.rec.prepared_by !== c.me && c.can("report.review") },
    { action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Report approved.",
      summary: (r) => `You approve ${r.number}.`, when: (c) => c.rec.status === "reviewed" && c.rec.prepared_by !== c.me && c.rec.reviewed_by !== c.me && c.can("report.approve") },
    { action: "withdraw", label: "Withdraw", done: "Report withdrawn.", fields: [reason], when: (c) => ["draft", "prepared", "reviewed"].includes(c.rec.status) && c.can("report.prepare") },
  ],
  signatureLabel: (m) => ({ authored: "Prepared", reviewed: "Reviewed", approved: "Approved" } as Record<string, string>)[m] ?? m,
};

// ---- migration loads ----------------------------------------------------------------------------
const MIG_KINDS: [string, string][] = [["deviations", "Deviations"], ["capas", "CAPA"], ["changes", "Change requests"], ["suppliers", "Suppliers"],
  ["assets", "Equipment and assets"], ["work_orders", "Work orders"], ["calibrations", "Calibrations"], ["mbrs", "Master batch records"], ["batches", "Batches"]];
const Report = ({ r }: { r: Rec | null }) => (!r ? <p className="hint">Not run yet.</p> : <dl className="facts">
  <dt>Reconciled</dt><dd>{r.reconciled ? <span className="chip chip-good">yes</span> : <span className="chip chip-bad">no</span>}</dd>
  <dt>Rows</dt><dd>{r.rows} in the load, {r.rejected} rejected while reading the file</dd>
  <dt>Records in {r.table}</dt><dd>{r.before} before, {r.after} after ({r.loaded} {r.live ? "loaded" : "loaded, then undone"})</dd>
  <dt>Checksums</dt><dd>source <code>{String(r.source_sha256).slice(0, 16)}…</code>, loaded <code>{String(r.loaded_sha256).slice(0, 16)}…</code>
    {r.source_sha256 === r.loaded_sha256 ? " (same)" : " (different)"}</dd>
  <dt>Fields that differ</dt><dd>{r.mismatches?.length ? r.mismatches.map((m: Rec) => `row ${m.row} ${m.field}`).join("; ") : "none"}</dd>
  <dt>Broken references</dt><dd>{r.foreign_keys?.length ? r.foreign_keys.map((f: Rec) => `${f.field}: ${f.rows} rows`).join("; ") : "none"}</dd></dl>);
const runs: KindSpec = {
  base: { api: "/api/v1/migration", page: "/governance", list: "/modules/analytics" },
  plural: "Migration loads", intro: "Records from an earlier system, loaded with their original dates. Each load is rehearsed and undone until it reconciles by count, checksum and every field; QA approves it with a signature; the live load writes an audit event per record. The same file is never loaded twice.",
  createLabel: "Prepare a load", createPermission: "migration.run", searchHint: "Number or file", openLabel: "Not loaded yet",
  create: [
    { key: "kind", label: "Record type", type: "select", options: MIG_KINDS },
    { key: "source_system", label: "Earlier system", type: "text" },
    { key: "file_name", label: "File name", type: "text" },
    { key: "content", label: "File contents (CSV)", type: "textarea", file: "file_name", hint: "Header line first: the field names; people by user name, departments by code, assets by number." },
  ],
  columns: [["Load", (r) => <>{r.kind_title} from {r.source_system}<div className="hint">{r.file_name} · {r.rows_count} rows{r.rejected_count ? `, ${r.rejected_count} rejected` : ""}{r.demo ? " · demo history" : ""}</div></>],
            ["Prepared by", (r) => r.created_by_name]],
  status: { prepared: ["prepared", "neutral"], rehearsed: ["rehearsal reconciled", "info"], rehearsal_failed: ["rehearsal did not reconcile", "bad"],
            approved: ["approved for loading", "warn"], loaded: ["loaded", "good"], cancelled: ["cancelled", "neutral"] },
  heading: (r) => `${r.kind_title} from ${r.source_system}`, subtitle: (r, tz) => `${r.file_name}; prepared by ${r.created_by_name} ${formatDateTime(r.created_at, tz)}`,
  banner: (r) => (r.status === "rehearsal_failed" ? "The rehearsal did not reconcile: correct the file and prepare a new load." : null),
  sections: (r) => [["Load", [["File SHA-256", <code key="f" className="secret">{r.file_sha256}</code>], ["Rows SHA-256", <code key="r" className="secret">{r.rows_sha256}</code>],
                               ["Into", r.table_name], ["Approved by", r.approved_by_name]]]],
  extra: (r) => <>
    <section className="card"><h2>Rehearsal</h2><Report r={r.rehearsal} /></section>
    {r.load_report && <section className="card"><h2>Live load</h2><Report r={r.load_report} /></section>}
  </>,
  steps: [
    { action: "rehearse", label: "Rehearse", primary: true, done: "Rehearsed: the load was undone and the report kept.",
      when: (c) => ["prepared", "rehearsed", "rehearsal_failed"].includes(c.rec.status) && c.can("migration.run") },
    { action: "approve", label: "Approve for loading", primary: true, sign: "Approved", done: "Approved for loading.",
      summary: (r) => `You approve ${r.number}: ${r.rows_count} records into ${r.table_name}, as rehearsed.`,
      when: (c) => c.rec.status === "rehearsed" && c.rec.created_by !== c.me && c.can("migration.approve") },
    { action: "load", label: "Load", primary: true, done: "Loaded and reconciled.", when: (c) => c.rec.status === "approved" && c.can("migration.run") },
    { action: "cancel", label: "Cancel", done: "Load cancelled.", fields: [reason], when: (c) => ["prepared", "rehearsed", "rehearsal_failed", "approved"].includes(c.rec.status) && c.can("migration.run") },
  ],
  children: [{ key: "rejected", title: "Rows rejected while reading the file", columns: [["Line", (x) => x.line], ["Reason", (x) => x.reason]] }],
};

export const GOV: Record<string, KindSpec> = { systems, vmp, models, imports, reports, runs };
export const GOV_LINKS: [string, string][] = [["systems", "Computerised systems"], ["vmp", "Validation master plan"], ["models", "AI register"], ["imports", "Imports"],
  ["reports", "Numbered reports"], ["runs", "Migration loads"]];
export type { Rec };
