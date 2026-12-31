// Facility and engineering records for the shared record page.
import { TrendChart } from "../components/TrendChart";
import { Link } from "../lib/router";
import { formatDate } from "../lib/dates";
import { formatDateTime } from "../lib/useApi";
import type { FieldSpec, KindSpec, Rec } from "./qualitySpecs";

const E = { api: "/api/v1/engineering", page: "/engineering", list: "/modules/engineering" };
const w = (s: unknown) => (s === null || s === undefined ? "" : String(s).replace(/_/g, " "));
const n = (v: unknown) => (v === null || v === undefined ? "" : String(Number(v)));
const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const today = () => new Date().toISOString().slice(0, 10);
const reason: FieldSpec = { key: "reason", label: "Reason", type: "textarea" };
const QUAL: Record<string, [string, "good" | "warn" | "bad" | "neutral"]> = {
  qualified: ["qualified", "good"], due_soon: ["requalification due", "warn"], expired: ["qualification expired", "bad"],
  not_qualified: ["not qualified", "bad"], not_required: ["no qualification needed", "neutral"],
};
const STAGE: Record<string, string> = { dq: "DQ", iq: "IQ", oq: "OQ", pq: "PQ", requalification: "Requalification" };
const fit = (r: Rec) => (r.fit_for_use ? <span className="chip chip-good">fit for use</span> : <span className="chip chip-bad">not fit for use</span>);
const calDue = (r: Rec) => (r.calibration_due === undefined ? "" : r.calibration_due === null ? (r.calibration_days ? "never calibrated" : "—")
  : <>{r.calibration_due}{r.calibration_due < today() && <span className="chip chip-bad">overdue</span>}</>);

const assets: KindSpec = {
  base: E, plural: "Assets", intro: "The equipment, instrument, utility, room and computer system register. Whether an asset is fit for use follows from its records: in service, calibration current, qualification valid, no open breakdown.",
  createLabel: "Register an asset", createPermission: "asset.manage", searchHint: "Number, name or location", openLabel: "Hide retired",
  create: [
    { key: "number", step: "What it is", label: "Asset number", type: "text", hint: "As on its label, e.g. TP-01" }, { key: "name", label: "Name", type: "text" },
    { key: "kind", label: "Kind", type: "select", options: [["equipment", "Equipment"], ["instrument", "Instrument"], ["utility", "Utility"], ["room", "Room or area"], ["computer_system", "Computer system"]] },
    { key: "location", label: "Location", type: "text" }, { key: "department_id", label: "Department", type: "department", optional: true },
    { key: "gmp_critical", step: "GMP use", label: "GMP-critical (affects product quality; needs qualification)", type: "bool" },
    { key: "calibration_days", label: "Calibration interval (days)", type: "number", optional: true, hint: "Leave empty when it is not calibrated." },
    { key: "manufacturer", step: "Maker", label: "Manufacturer", type: "text", optional: true }, { key: "model", label: "Model", type: "text", optional: true },
    { key: "serial_no", label: "Serial number", type: "text", optional: true },
  ],
  columns: [["Asset", (r) => <>{r.name}<div className="hint">{w(r.kind)} · {r.location}</div></>], ["Use", (r) => fit(r)],
            ["Calibration due", (r) => calDue(r)], ["Qualification", (r) => (r.gmp_critical ? QUAL[r.qualification]?.[0] ?? "" : "—")]],
  status: { active: ["in service", "good"], out_of_service: ["out of service", "warn"], retired: ["retired", "neutral"] },
  flags: (r) => (r.gmp_critical ? ["GMP-critical"] : []),
  heading: (r) => r.name, subtitle: (r) => `${w(r.kind)} in ${r.location}${r.department_name ? `, ${r.department_name}` : ""}`,
  banner: (r) => (r.status === "active" && !r.fit_for_use ? "Not fit for use: see calibration, qualification and open breakdowns below." : null),
  sections: (r) => [
    ["Asset", [["Fit for use", fit(r)], ["GMP-critical", r.gmp_critical ? "Yes" : "No"], ["Manufacturer", r.manufacturer], ["Model", r.model],
               ["Serial number", r.serial_no], ["Status reason", r.status_reason]]],
    ["Calibration and qualification", [["Calibration interval", r.calibration_days ? `${r.calibration_days} days` : "not calibrated"],
               ["Calibration due", calDue(r)], ["Qualification", r.gmp_critical ? <span className={`chip chip-${QUAL[r.qualification]?.[1]}`}>{QUAL[r.qualification]?.[0]}</span> : "not needed"],
               ["Qualified until", r.qualified_until]]],
  ],
  steps: [
    { action: "update", label: "Change", done: "Asset changed.", when: (c) => c.rec.status !== "retired" && c.can("asset.manage"),
      fields: [{ key: "name", label: "Name", type: "text", initial: (r) => str(r?.name) }, { key: "location", label: "Location", type: "text", initial: (r) => str(r?.location) },
               { key: "calibration_days", label: "Calibration interval (days)", type: "number", optional: true, initial: (r) => str(r?.calibration_days) },
               { key: "manufacturer", label: "Manufacturer", type: "text", optional: true, initial: (r) => str(r?.manufacturer) },
               { key: "model", label: "Model", type: "text", optional: true, initial: (r) => str(r?.model) },
               { key: "serial_no", label: "Serial number", type: "text", optional: true, initial: (r) => str(r?.serial_no) }, reason] },
    { action: "status", label: "Take out of service", fixed: { status: "out_of_service" }, done: "Asset taken out of service.", fields: [reason],
      when: (c) => c.rec.status === "active" && c.can("asset.manage") },
    { action: "status", label: "Return to service", fixed: { status: "active" }, done: "Asset back in service.", fields: [reason],
      when: (c) => c.rec.status === "out_of_service" && c.can("asset.manage") },
    { action: "status", label: "Retire", fixed: { status: "retired" }, done: "Asset retired.", fields: [reason],
      when: (c) => c.rec.status !== "retired" && c.can("asset.manage") },
  ],
  children: [
    { key: "plans", title: "Preventive maintenance",
      columns: [["Task", (p) => p.task], ["Every", (p) => `${p.interval_days} days`],
                ["Next due", (p) => <>{p.next_due}{p.overdue && <span className="chip chip-bad">overdue</span>}</>],
                ["Work", (p) => (!p.active ? "stopped" : p.open_work ?? "—")]],
      add: { action: "add_plan", label: "Add a plan", done: "Maintenance planned.", noVersion: true,
             when: (c) => c.rec.status !== "retired" && c.can("asset.manage"),
             fields: [{ key: "task", label: "Task", type: "text" }, { key: "interval_days", label: "Every (days)", type: "number" },
                      { key: "next_due", label: "First due", type: "date", initial: () => today() }] },
      rowSteps: [
        { action: "raise_pm", label: "Raise the work order", primary: true, noVersion: true, done: "Work order raised.", when: () => true,
          rowWhen: (c, p) => p.active && !p.open_work && c.can("maintenance.request") && c.rec.status === "active" },
        { action: "stop_plan", label: "Stop", noVersion: true, done: "Plan stopped.", when: () => true, fields: [reason],
          rowWhen: (c, p) => p.active && c.can("asset.manage") },
      ] },
    { key: "cleaning", title: "Last cleaning", columns: [["Record", (c) => c.number], ["Status", (c) => w(c.status)],
      ["Clean until", (c) => (c.clean_until ? <>{formatDateTime(c.clean_until, "UTC")}{!c.clean && <span className="chip chip-bad">hold time over</span>}</> : "—")]] },
    { key: "calibrations", title: "Calibrations", columns: [["Record", (c) => <Link to={`/engineering/calibrations/${c.id}`}>{c.number}</Link>],
      ["Done", (c) => c.performed_on], ["As found", (c) => (c.result === "pass" ? "within tolerance" : <span className="chip chip-bad">out of tolerance</span>)],
      ["Review", (c) => w(c.status)], ["By", (c) => c.performed_by_name]] },
    { key: "qualifications", title: "Qualification", columns: [["Record", (q) => <Link to={`/engineering/qualifications/${q.id}`}>{q.number}</Link>],
      ["Stage", (q) => STAGE[q.stage]], ["Executed", (q) => q.executed_on], ["Outcome", (q) => w(q.outcome)], ["Valid until", (q) => q.valid_until ?? ""],
      ["Status", (q) => w(q.status)]] },
    { key: "work", title: "Work orders", columns: [["Order", (x) => <Link to={`/engineering/work_orders/${x.id}`}>{x.number}</Link>],
      ["Kind", (x) => w(x.kind)], ["What", (x) => x.description], ["Status", (x) => w(x.status)]] },
  ],
};

const pointCols: FieldSpec[] = [
  { key: "point", label: "Point", type: "text", optional: true, hint: "e.g. 100 g" }, { key: "nominal", label: "Nominal", type: "number" },
  { key: "as_found", label: "As found", type: "number" }, { key: "as_left", label: "As left (after adjustment)", type: "number", optional: true },
  { key: "tolerance", label: "Tolerance (±)", type: "number" }, { key: "unit", label: "Unit", type: "text", optional: true },
];
const off = (p: Rec, v: unknown) => Math.abs(Number(v) - Number(p.nominal)) > Number(p.tolerance);

const calibrations: KindSpec = {
  base: E, plural: "Calibrations", intro: "Each calibration with its readings against the reference standard. The system decides whether it was within tolerance as found; out of tolerance names the deviation that assesses the product made since the last calibration. Someone other than the technician reviews it.",
  createLabel: "Record a calibration", createPermission: "calibration.perform", searchHint: "Record or asset number", openLabel: "To review only",
  create: [
    { key: "asset_number", label: "Asset number", type: "text" }, { key: "performed_on", label: "Done on", type: "date", initial: () => today() },
    { key: "standard_ref", label: "Reference standard and certificate", type: "text" },
    { key: "points", label: "Readings", type: "rows", columns: pointCols, addLabel: "Add a point", itemLabel: "Point" },
    { key: "deviation_ref", label: "Deviation number", type: "text", optional: true, hint: "Needed when a reading was out of tolerance as found." },
  ],
  columns: [["Asset", (r) => <>{r.asset_name}<div className="hint">{r.asset_number} · {r.performed_on}</div></>],
            ["As found", (r) => (r.result === "pass" ? "within tolerance" : <span className="chip chip-bad">out of tolerance</span>)],
            ["As left", (r) => (r.as_left_ok ? "within tolerance" : <span className="chip chip-bad">out of tolerance</span>)]],
  status: { recorded: ["to review", "warn"], approved: ["approved", "good"], rejected: ["rejected", "bad"] },
  heading: (r) => `${r.asset_number} ${r.asset_name}`, subtitle: (r) => `Done ${formatDate(r.performed_on)} by ${r.performed_by_name}`,
  banner: (r) => (r.result === "out_of_tolerance" ? `Out of tolerance as found: impact assessed under ${r.deviation_ref}.` : null),
  sections: (r) => [["Calibration", [["Reference standard", r.standard_ref], ["Result as found", w(r.result)],
    ["As left", r.as_left_ok ? "within tolerance" : "out of tolerance"], ["Deviation", r.deviation_ref], ["Reviewed by", r.reviewed_by_name], ["Note", r.review_note]]]],
  steps: [
    { action: "review", label: "Approve", primary: true, fixed: { approve: true }, sign: "Approved", done: "Calibration approved.",
      summary: (r) => `You reviewed ${r.number} for ${r.asset_number}: readings, reference standard and certificate.`,
      when: (c) => c.rec.status === "recorded" && c.rec.as_left_ok && c.can("calibration.review") && c.rec.performed_by !== c.me },
    { action: "review", label: "Reject", fixed: { approve: false }, sign: "Rejected", done: "Calibration rejected.",
      fields: [{ key: "review_note", label: "Why", type: "textarea" }],
      when: (c) => c.rec.status === "recorded" && c.can("calibration.review") && c.rec.performed_by !== c.me },
  ],
  children: [{ key: "points", title: "Readings", columns: [["Point", (p) => p.point], ["Nominal", (p) => `${n(p.nominal)} ${p.unit ?? ""}`],
    ["As found", (p) => <>{n(p.as_found)}{off(p, p.as_found) && <span className="chip chip-bad">out</span>}</>],
    ["As left", (p) => (p.as_left === null ? "—" : <>{n(p.as_left)}{off(p, p.as_left) && <span className="chip chip-bad">out</span>}</>)],
    ["Tolerance", (p) => `± ${n(p.tolerance)}`]] }],
  signatureLabel: (m) => (m === "approved" ? "Reviewed and approved" : "Rejected"),
};

const qualifications: KindSpec = {
  base: E, plural: "Qualifications", intro: "DQ, IQ, OQ, PQ and requalification of GMP-critical assets, in order, each with its protocol and report. QA approves each record; a PQ or requalification says until when the asset is qualified.",
  createLabel: "Record a qualification", createPermission: "qualification.manage", searchHint: "Record or asset number", openLabel: "To approve only",
  create: [
    { key: "asset_number", label: "Asset number", type: "text" },
    { key: "stage", label: "Stage", type: "select", options: Object.entries(STAGE) },
    { key: "protocol_ref", label: "Protocol", type: "text" }, { key: "report_ref", label: "Report", type: "text" },
    { key: "executed_on", label: "Executed on", type: "date" },
    { key: "outcome", label: "Outcome", type: "select", options: [["pass", "Pass"], ["pass_with_deviations", "Pass with deviations"], ["fail", "Fail"]] },
    { key: "deviations", label: "Deviations", type: "list", showIf: (v) => v.outcome === "pass_with_deviations" },
    { key: "valid_until", label: "Valid until", type: "date", showIf: (v) => ["pq", "requalification"].includes(v.stage) },
    { key: "summary", label: "Summary of the results", type: "textarea" },
  ],
  columns: [["Asset", (r) => <>{r.asset_name}<div className="hint">{r.asset_number}</div></>], ["Stage", (r) => STAGE[r.stage]],
            ["Outcome", (r) => w(r.outcome)], ["Valid until", (r) => r.valid_until ?? "—"]],
  status: { draft: ["to approve", "warn"], approved: ["approved", "good"], rejected: ["rejected", "bad"] },
  heading: (r) => `${STAGE[r.stage]} of ${r.asset_number} ${r.asset_name}`, subtitle: (r) => `Executed ${formatDate(r.executed_on)}; written by ${r.author_name}`,
  sections: (r) => [["Qualification", [["Protocol", r.protocol_ref], ["Report", r.report_ref], ["Outcome", w(r.outcome)],
    ["Deviations", (r.deviations ?? []).join(", ")], ["Valid until", r.valid_until], ["Summary", r.summary], ["Approved by", r.approved_by_name], ["Note", r.approval_note]]]],
  steps: [
    { action: "decide", label: "Approve", primary: true, fixed: { approve: true }, sign: "Approved", done: "Qualification approved.",
      summary: (r) => `You approve the ${STAGE[r.stage]} of ${r.asset_number} (${w(r.outcome)}), report ${r.report_ref}.`,
      when: (c) => c.rec.status === "draft" && c.can("qualification.approve") && c.rec.author_id !== c.me },
    { action: "decide", label: "Reject", fixed: { approve: false }, sign: "Rejected", done: "Qualification rejected.",
      fields: [{ key: "approval_note", label: "Why", type: "textarea" }],
      when: (c) => c.rec.status === "draft" && c.can("qualification.approve") && c.rec.author_id !== c.me },
  ],
  signatureLabel: (m) => (m === "approved" ? "Approved by QA" : "Rejected"),
};

const workOrders: KindSpec = {
  base: E, plural: "Work orders", intro: "Breakdowns, corrective work, modifications under change control and preventive maintenance from the plans. Someone other than the technician verifies the work; for GMP-critical assets that is a signature that returns the asset to service.",
  createLabel: "Report a breakdown or request work", createPermission: "maintenance.request", searchHint: "Order, asset or description", openLabel: "Open only",
  create: [
    { key: "asset_number", label: "Asset number", type: "text" },
    { key: "kind", label: "Kind", type: "select", options: [["breakdown", "Breakdown"], ["corrective", "Corrective work"], ["modification", "Modification"]] },
    { key: "failed_at", label: "When it failed", type: "datetime", showIf: (v) => v.kind === "breakdown" },
    { key: "change_ref", label: "Change control number", type: "text", showIf: (v) => v.kind === "modification" },
    { key: "description", label: "What is wrong or needed", type: "textarea" },
    { key: "priority", label: "Priority", type: "select", options: [["urgent", "Urgent"], ["high", "High"], ["normal", "Normal"], ["low", "Low"]], initial: () => "normal" },
  ],
  columns: [["Asset", (r) => <>{r.asset_name}<div className="hint">{r.asset_number} · {w(r.kind)}</div></>], ["What", (r) => r.description],
            ["Priority", (r) => (r.priority === "urgent" ? <span className="chip chip-bad">urgent</span> : w(r.priority))]],
  status: { open: ["open", "warn"], in_progress: ["in progress", "info"], done: ["to verify", "info"], verified: ["verified", "good"], cancelled: ["cancelled", "neutral"] },
  flags: (r) => (r.gmp_critical ? ["GMP-critical asset"] : []),
  heading: (r) => `${r.asset_number} ${r.asset_name}`, subtitle: (r, tz) => `${w(r.kind)}, requested by ${r.requested_by_name} ${formatDateTime(r.requested_at, tz)}`,
  banner: (r) => (r.status === "in_progress" && r.verify_note ? `Returned by the verifier: ${r.verify_note}` : null),
  sections: (r, tz) => [
    ["Request", [["What", r.description], ["Plan", r.plan_task], ["Failed", r.failed_at ? formatDateTime(r.failed_at, tz) : null], ["Change control", r.change_ref],
                 ["Priority", w(r.priority)], ["Assigned to", r.assigned_to_name]]],
    ["Work", [["Work done", r.work_done], ["Parts", r.parts_used], ["Cause", r.failure_cause], ["Affects GMP", r.gmp_impact === null ? null : r.gmp_impact ? "Yes" : "No"],
              ["Done by", r.performed_by_name], ["Verified by", r.verified_by_name], ["Downtime", r.downtime_hours ? `${n(r.downtime_hours)} hours` : null],
              ["Cancelled", r.cancel_reason]]],
  ],
  steps: [
    { action: "start", label: "Start the work", primary: true, done: "Work started.", when: (c) => c.rec.status === "open" && c.can("maintenance.perform") },
    { action: "complete", label: "Record as done", primary: true, done: "Work recorded; someone else verifies it.",
      when: (c) => c.rec.status === "in_progress" && c.can("maintenance.perform"),
      fields: [{ key: "work_done", label: "Work done", type: "textarea" }, { key: "parts_used", label: "Parts used", type: "text", optional: true },
               { key: "failure_cause", label: "Cause of the failure", type: "text", optional: true },
               { key: "gmp_impact", label: "Does the work affect GMP (validated state, product contact, calibration)?", type: "bool" }] },
    { action: "verify", label: "Verify and return to service", primary: true, done: "Work verified; the asset is back in service.",
      when: (c) => c.rec.status === "done" && c.can("maintenance.verify") && c.rec.performed_by !== c.me && !c.rec.gmp_critical,
      fields: [{ key: "verify_note", label: "Note", type: "text", optional: true }] },
    { action: "verify", label: "Verify and return to service", primary: true, sign: "Verified", done: "Work verified; the asset is back in service.",
      summary: (r) => `You checked the work on ${r.asset_number} and return it to GMP use.`,
      when: (c) => c.rec.status === "done" && c.can("maintenance.verify") && c.rec.performed_by !== c.me && c.rec.gmp_critical },
    { action: "return", label: "Return to the technician", done: "Work returned.", fields: [{ key: "verify_note", label: "What is still to do", type: "textarea" }],
      when: (c) => c.rec.status === "done" && c.can("maintenance.verify") && c.rec.performed_by !== c.me },
    { action: "cancel", label: "Cancel", done: "Work order cancelled.", fields: [reason],
      when: (c) => ["open", "in_progress"].includes(c.rec.status) && c.rec.kind !== "preventive" && c.can("maintenance.request") },
  ],
  signatureLabel: () => "Verified and returned to service",
};

// ---- monitoring, cleaning, pest control, waste ----------------------------------------------------------
const LEVEL: Record<string, [string, string]> = { within: ["within limits", "good"], alert: ["alert", "warn"], action: ["action", "bad"] };
const limitText = (r: Rec) => [r.alert_high !== null && r.alert_high !== undefined ? `alert above ${n(r.alert_high)}` : "",
  r.action_high !== null && r.action_high !== undefined ? `action above ${n(r.action_high)}` : "",
  r.alert_low !== null && r.alert_low !== undefined ? `alert below ${n(r.alert_low)}` : "",
  r.action_low !== null && r.action_low !== undefined ? `action below ${n(r.action_low)}` : ""].filter(Boolean).join(", ");
const shortTime = (iso: string) => { const d = new Date(iso); return `${d.getUTCDate()} ${d.toLocaleString("en-GB", { month: "short", timeZone: "UTC" })}`; };

const points: KindSpec = {
  base: E, plural: "Monitoring points", intro: "Environmental and utility monitoring points with their alert and action limits. Each reading is classed by the system; alert and action readings are excursions that QC assesses and QA closes.",
  createLabel: "Set up a point", createPermission: "em.manage", searchHint: "Code or area", openLabel: "In use only",
  create: [
    { key: "code", step: "Where", label: "Code", type: "text", hint: "e.g. B1-SP-01" }, { key: "name", label: "What is measured where", type: "text" },
    { key: "area", label: "Area or room", type: "text" },
    { key: "grade", label: "Grade", type: "select", options: [["A", "Grade A"], ["B", "Grade B"], ["C", "Grade C"], ["D", "Grade D"], ["CNC", "Controlled, not classified"], ["utility", "Utility"]] },
    { key: "kind", step: "What is measured", label: "Measurement", type: "select", options: [["viable", "Viable particles (micro)"], ["non_viable", "Non-viable particles"], ["temperature", "Temperature"],
      ["humidity", "Humidity"], ["pressure", "Pressure differential"], ["conductivity", "Conductivity"], ["toc", "TOC"], ["water_micro", "Water microbiology"],
      ["endotoxin", "Endotoxin"], ["air_quality", "Compressed air quality"], ["other", "Other"]] },
    { key: "unit", label: "Unit", type: "text" },
    { key: "direction", step: "Limits and sampling", label: "Limits", type: "select", options: [["upper", "Upper limits"], ["lower", "Lower limits"], ["both", "Upper and lower"]] },
    { key: "alert_high", label: "Upper alert limit", type: "number", optional: true, showIf: (v) => ["upper", "both"].includes(v.direction) },
    { key: "action_high", label: "Upper action limit", type: "number", showIf: (v) => ["upper", "both"].includes(v.direction) },
    { key: "alert_low", label: "Lower alert limit", type: "number", optional: true, showIf: (v) => ["lower", "both"].includes(v.direction) },
    { key: "action_low", label: "Lower action limit", type: "number", showIf: (v) => ["lower", "both"].includes(v.direction) },
    { key: "frequency_days", label: "Sample every (days)", type: "number", initial: () => "1" },
    { key: "asset_number", label: "Asset (e.g. the water loop)", type: "text", optional: true },
  ],
  columns: [["Point", (r) => <>{r.name}<div className="hint">{r.area} · grade {r.grade}</div></>], ["Last reading", (r) => (r.last_sampled ? formatDateTime(r.last_sampled, "UTC") : "never")],
            ["Excursions", (r) => (Number(r.open_excursions) ? <span className="chip chip-warn">{r.open_excursions} open</span> : "—")]],
  status: { active: ["in use", "good"], inactive: ["not in use", "neutral"] },
  heading: (r) => r.name, subtitle: (r) => `${r.area}, grade ${r.grade}; ${w(r.kind)} in ${r.unit}`,
  sections: (r) => [["Limits", [["Limits", limitText(r)], ["Sampled every", Number(r.frequency_days) === 1 ? "day" : `${r.frequency_days} days`], ["Asset", r.asset_number]]]],
  extra: (r, ch) => {
    const t = ch.trend?.[0];
    if (!t || !t.points?.length) return null;
    const lines = [
      ...(r.action_high !== null ? [{ y: Number(r.action_high), label: `Action ${n(r.action_high)}`, kind: "spec" as const }] : []),
      ...(r.alert_high !== null ? [{ y: Number(r.alert_high), label: `Alert ${n(r.alert_high)}`, kind: "control" as const }] : []),
      ...(r.alert_low !== null ? [{ y: Number(r.alert_low), label: `Alert ${n(r.alert_low)}`, kind: "control" as const }] : []),
      ...(r.action_low !== null ? [{ y: Number(r.action_low), label: `Action ${n(r.action_low)}`, kind: "spec" as const }] : []),
    ];
    return <section className="card"><h2>Trend</h2>
      <TrendChart title={r.code} unit={r.unit} lines={lines} xTitle="Reading, in the order taken"
                  nonNegative={["viable", "non_viable", "water_micro", "endotoxin", "toc", "conductivity"].includes(r.kind)}
                  caption="Solid lines: action limits. Dashed: alert limits. Diamonds break a Nelson rule against the readings before them."
                  points={t.points.map((p: Rec) => ({ label: shortTime(p.label), value: Number(p.value), rules: p.rules }))} /></section>;
  },
  steps: [
    { action: "record", label: "Record a reading", primary: true, noVersion: true, done: "Reading recorded.", when: (c) => c.rec.active && c.can("em.record"),
      fields: [{ key: "value", label: "Reading", type: "number" }, { key: "sampled_at", label: "Taken at", type: "datetime", optional: true, hint: "Leave empty for now." },
               { key: "comment", label: "Comment", type: "text", optional: true }] },
    { action: "active", label: "Stop using the point", fixed: { active: false }, done: "Point stopped.", fields: [reason], when: (c) => c.rec.active && c.can("em.manage") },
    { action: "active", label: "Use the point again", fixed: { active: true }, done: "Point back in use.", fields: [reason], when: (c) => !c.rec.active && c.can("em.manage") },
  ],
  children: [{ key: "results", title: "Readings",
    columns: [["Taken", (x) => formatDateTime(x.sampled_at, "UTC")], ["Reading", (x) => n(x.value)],
              ["Level", (x) => <span className={`chip chip-${LEVEL[x.level][1]}`}>{LEVEL[x.level][0]}</span>],
              ["Excursion", (x) => (x.excursion === "none" ? "—" : <>{w(x.excursion)}{x.deviation_ref && <div className="hint">{x.deviation_ref}</div>}
                {x.assessment && <div className="hint">{x.assessment}</div>}</>)], ["By", (x) => x.entered_by_name]],
    rowSteps: [
      { action: "assess", label: "Assess", primary: true, noVersion: true, done: "Excursion assessed; QA closes it.", when: () => true,
        rowWhen: (c, x) => x.excursion === "open" && c.can("em.assess"),
        fieldsFor: (x) => [{ key: "assessment", label: "Cause and impact on product", type: "textarea" },
                           { key: "deviation_ref", label: "Deviation number", type: "text", optional: x.level !== "action",
                             hint: x.level === "action" ? "An action-level excursion is a deviation." : "Only if one was raised." }] },
      { action: "close", label: "Close", primary: true, noVersion: true, sign: "Approved", done: "Excursion closed.", when: () => true,
        summary: (r) => `You agree with the assessment of this excursion at ${r.code}.`,
        rowWhen: (c, x) => x.excursion === "assessed" && c.can("em.close") && x.assessed_by !== c.me },
      { action: "return", label: "Return", noVersion: true, done: "Assessment returned.", when: () => true, fields: [reason],
        rowWhen: (c, x) => x.excursion === "assessed" && c.can("em.close") && x.assessed_by !== c.me },
    ] }],
  signatureLabel: () => "Excursion closed",
};

const cleanings: KindSpec = {
  base: E, plural: "Cleaning", intro: "Cleaning of equipment and rooms to the SOP, checked by a second person. The clean hold time runs from the check; after it the equipment is cleaned again before use.",
  createLabel: "Record cleaning", createPermission: "cleaning.record", searchHint: "Record or asset", openLabel: "To check only",
  create: [
    { key: "asset_number", label: "Equipment or room (asset number)", type: "text" },
    { key: "cleaning_type", label: "Cleaning", type: "select", options: [["routine", "Routine"], ["change_over", "Product change-over"], ["major", "Major"], ["after_maintenance", "After maintenance"]] },
    { key: "previous_product", label: "Previous product", type: "text", showIf: (v) => v.cleaning_type === "change_over" },
    { key: "sop_ref", label: "SOP", type: "text" }, { key: "agent", label: "Cleaning agents", type: "text", optional: true },
    { key: "hold_hours", label: "Clean hold time (hours)", type: "number", hint: "As validated in the SOP." },
  ],
  columns: [["Asset", (r) => <>{r.asset_name}<div className="hint">{r.asset_number} · {w(r.cleaning_type)}</div></>], ["Cleaned", (r) => formatDateTime(r.done_at, "UTC")],
            ["Clean until", (r) => (r.clean_until ? <>{formatDateTime(r.clean_until, "UTC")}{r.expired && <span className="chip chip-bad">hold time over</span>}</> : "—")]],
  status: { done: ["to check", "warn"], checked: ["clean", "good"], failed: ["not clean", "bad"] },
  heading: (r) => `${r.asset_number} ${r.asset_name}`, subtitle: (r, tz) => `${w(r.cleaning_type)} by ${r.done_by_name} ${formatDateTime(r.done_at, tz)}`,
  banner: (r) => (r.expired ? "The clean hold time is over: clean again before use." : null),
  sections: (r, tz) => [["Cleaning", [["Previous product", r.previous_product], ["SOP", r.sop_ref], ["Agents", r.agent], ["Hold time", `${r.hold_hours} hours`],
    ["Checked by", r.checked_by_name], ["Clean until", r.clean_until ? formatDateTime(r.clean_until, tz) : null], ["Note", r.check_note]]]],
  steps: [
    { action: "check", label: "Visibly clean", primary: true, fixed: { clean: true }, done: "Cleaning checked; the hold time has started.",
      when: (c) => c.rec.status === "done" && c.can("cleaning.verify") && c.rec.done_by !== c.me },
    { action: "check", label: "Not clean", fixed: { clean: false }, done: "Recorded as not clean.", fields: [{ key: "check_note", label: "What was not clean", type: "textarea" }],
      when: (c) => c.rec.status === "done" && c.can("cleaning.verify") && c.rec.done_by !== c.me },
  ],
};

const stations: KindSpec = {
  base: E, plural: "Pest control", intro: "Pest control stations and their checks. High activity records the action taken; no poison bait is placed inside GMP areas.",
  createLabel: "Add a station", createPermission: "em.manage", searchHint: "Code or location", openLabel: "In use only",
  create: [
    { key: "code", label: "Code", type: "text" }, { key: "location", label: "Location", type: "text" },
    { key: "zone", label: "Zone", type: "select", options: [["external", "External"], ["internal_non_gmp", "Inside, non-GMP"], ["internal_gmp", "Inside, GMP area"]] },
    { key: "kind", label: "Kind", type: "select", options: [["rodent_bait", "Rodent bait"], ["rodent_trap", "Rodent trap"], ["insect_light", "Insect light trap"], ["glue_board", "Glue board"], ["pheromone", "Pheromone trap"]] },
  ],
  columns: [["Station", (r) => <>{r.location}<div className="hint">{w(r.kind)} · {w(r.zone)}</div></>], ["Last check", (r) => (r.last_checked ? formatDateTime(r.last_checked, "UTC") : "never")],
            ["Activity", (r) => (r.last_activity === "high" ? <span className="chip chip-bad">high</span> : w(r.last_activity) || "—")]],
  status: { active: ["in use", "good"], inactive: ["removed", "neutral"] },
  heading: (r) => r.location, subtitle: (r) => `${w(r.kind)}, ${w(r.zone)}`,
  sections: () => [],
  steps: [
    { action: "check", label: "Record a check", primary: true, noVersion: true, done: "Check recorded.", when: (c) => c.rec.active && c.can("em.record"),
      fields: [{ key: "activity", label: "Activity", type: "select", options: [["none", "None"], ["low", "Low"], ["high", "High"]] },
               { key: "count", label: "Count", type: "number", optional: true },
               { key: "action", label: "Action taken", type: "text", optional: true, hint: "Needed for high activity." }] },
    { action: "active", label: "Remove the station", fixed: { active: false }, done: "Station removed.", fields: [reason], when: (c) => c.rec.active && c.can("em.manage") },
  ],
  children: [{ key: "checks", title: "Checks", columns: [["Checked", (x) => formatDateTime(x.checked_at, "UTC")], ["Activity", (x) => w(x.activity)],
    ["Count", (x) => (x.count ?? "—")], ["Action", (x) => x.action ?? ""], ["By", (x) => x.checked_by_name]] }],
};

const waste: KindSpec = {
  base: E, plural: "Waste", intro: "Waste from storage to disposal: hazardous, pharmaceutical, biological and controlled-drug waste leaves with its consignment note and is closed with the destruction certificate.",
  createLabel: "Record waste", createPermission: "waste.manage", searchHint: "Number or description", openLabel: "Open only",
  create: [
    { key: "category", label: "Category", type: "select", options: [["pharmaceutical", "Pharmaceutical"], ["hazardous_chemical", "Hazardous chemical"], ["biological", "Biological"],
      ["controlled_drug", "Controlled drug"], ["general", "General"], ["recyclable", "Recyclable"]] },
    { key: "description", label: "What it is", type: "text" }, { key: "quantity", label: "Quantity", type: "number" },
    { key: "unit", label: "Unit", type: "select", options: [["kg", "kg"], ["l", "litres"], ["units", "units"], ["containers", "containers"]] },
    { key: "source_ref", label: "From (lot, batch or record)", type: "text", optional: true }, { key: "location", label: "Stored at", type: "text" },
  ],
  columns: [["Waste", (r) => <>{r.description}<div className="hint">{w(r.category)}</div></>], ["Quantity", (r) => `${n(r.quantity)} ${r.unit}`], ["Contractor", (r) => r.contractor ?? "—"]],
  status: { stored: ["stored", "warn"], handed_over: ["with the contractor", "info"], closed: ["closed", "good"] },
  heading: (r) => r.description, subtitle: (r, tz) => `${w(r.category)}, recorded by ${r.recorded_by_name} ${formatDateTime(r.recorded_at, tz)}`,
  sections: (r, tz) => [["Waste", [["Quantity", `${n(r.quantity)} ${r.unit}`], ["From", r.source_ref], ["Stored at", r.location], ["Contractor", r.contractor],
    ["Consignment note", r.consignment_note], ["Handed over", r.handed_over_at ? `${formatDateTime(r.handed_over_at, tz)} by ${r.handed_over_by_name}` : null],
    ["Certificate", r.certificate_ref]]]],
  steps: [
    { action: "hand_over", label: "Hand to the contractor", primary: true, done: "Handed over.", when: (c) => c.rec.status === "stored" && c.can("waste.manage"),
      fields: [{ key: "contractor", label: "Licensed contractor", type: "text" },
               { key: "consignment_note", label: "Consignment note", type: "text", optional: true, hint: "Needed for all but general and recyclable waste." }] },
    { action: "close", label: "Record the certificate", primary: true, done: "Waste record closed.", when: (c) => c.rec.status === "handed_over" && c.can("waste.manage"),
      fields: [{ key: "certificate_ref", label: "Destruction or disposal certificate", type: "text", optional: true }] },
  ],
};

export const ENG: Record<string, KindSpec> = { assets, calibrations, qualifications, work_orders: workOrders, points, cleanings, stations, waste };
export const ENG_KINDS: [string, string, string[]][] = [["assets", "Assets", ["eng.read"]], ["work_orders", "Work orders", ["eng.read"]],
  ["calibrations", "Calibrations", ["eng.read"]], ["qualifications", "Qualifications", ["eng.read"]], ["points", "Monitoring", ["eng.read"]], ["cleanings", "Cleaning", ["eng.read"]],
  ["stations", "Pest control", ["eng.read"]], ["waste", "Waste", ["eng.read"]], ["reliability", "Reliability", ["eng.read"]]];
