// Facility and engineering records for the shared record page.
import { TrendChart } from "../components/TrendChart";
import { Link } from "../lib/router";
import { formatDate } from "../lib/dates";
import { formatDateTime } from "../lib/useApi";
import { Criticality, Fitness, LEVEL, SOURCE, words, ConditionChip } from "../lib/engWords";
import { ENG_RECORDS, areaField, assetField, endStep, linkedDocuments } from "./engRecordSpecs";
import type { FieldSpec, KindSpec, Rec, StepSpec } from "./qualitySpecs";

const E = { api: "/api/v1/engineering", page: "/engineering", list: "/modules/engineering" };
const w = (s: unknown) => (s === null || s === undefined ? "" : String(s).replace(/_/g, " "));
const n = (v: unknown) => (v === null || v === undefined ? "" : String(Number(v)));
const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const inDays = (days: number) => new Date(Date.now() + days * 86400000).toISOString().slice(0, 10);
const today = () => new Date().toISOString().slice(0, 10);
const reason: FieldSpec = { key: "reason", label: "Reason", type: "textarea" };
const QUAL: Record<string, [string, "good" | "warn" | "bad" | "neutral"]> = {
  qualified: ["qualified", "good"], due_soon: ["requalification due", "warn"], expired: ["qualification expired", "bad"],
  not_qualified: ["not qualified", "bad"], not_required: ["no qualification needed", "neutral"],
};
const STAGE: Record<string, string> = { dq: "DQ", iq: "IQ", oq: "OQ", pq: "PQ", requalification: "Requalification" };
const fit = (r: Rec) => Fitness({ r });  // called, not rendered, so that the list can sort by its words
const has = (r: Rec, code: string) => (r.blocks ?? []).includes(code) || (r.warnings ?? []).includes(code);
const deviationField = (optional: boolean, hint?: string): FieldSpec => ({ key: "deviation_ref", label: "Deviation number", type: "text", optional, hint });
const CONCLUSION: Record<string, string> = { no_effect: "no effect", recalibrate: "calibrate again", requalify: "requalify", both: "calibrate again and requalify" };
const planFields = (change: boolean): FieldSpec[] => [
  { key: "task", label: "Task", type: "text", ...(change ? { initial: (p?: Rec) => str(p?.task) } : {}) },
  { key: "interval_days", label: "Every (days)", type: "number", ...(change ? { initial: (p?: Rec) => str(p?.interval_days) } : {}) },
  { key: "next_due", label: change ? "Next due" : "First due", type: "date", initial: (p?: Rec) => (change ? str(p?.next_due) : today()) },
  { key: "kind", label: "Kind", type: "select", options: [["maintenance", "Preventive maintenance"], ["inspection", "Inspection"]], initial: (p?: Rec) => (change ? str(p?.kind) : "") || "maintenance" },
  { key: "checklist", label: "Checklist", type: "textarea", lines: true, optional: true, hint: "One item a line. Each work order gets its own copy, and every item is answered before the work is done.",
    initial: (p?: Rec) => (change ? (p?.checklist ?? []).join("\n") : "") },
  { key: "planned_hours", label: "Planned hours", type: "number", optional: true, initial: (p?: Rec) => (change ? n(p?.planned_hours) : "") },
  { key: "document_id", label: "Procedure", type: "lookup", lookup: "eng_documents", byId: true, optional: true, hint: "Opens in document management, in the version in force.", initial: (p?: Rec) => (change ? str(p?.document_id) : "") },
  { key: "permit_needed", label: "Needs a permit to work", type: "check", initial: (p?: Rec) => (change && p?.permit_needed ? "yes" : "") },
];
/** Verified and open breakdowns in the last 12 months, and what is open and due: counted from the records on this page. */
function Performance({ r, ch }: { r: Rec; ch: Record<string, Rec[]> }) {
  const work = ch.work ?? [], since = inDays(-365);
  const broke = work.filter((x) => x.kind === "breakdown" && x.status !== "cancelled" && String(x.failed_at ?? "") >= since);
  const down = broke.filter((x) => x.failed_at && x.completed_at).reduce((t, x) => t + (Date.parse(x.completed_at) - Date.parse(x.failed_at)) / 3600000, 0);
  const next = (ch.plans ?? []).filter((x) => x.active).map((x) => String(x.next_due)).sort()[0];
  if (!work.length && !next) return null;
  return <section className="card"><div className="card-head"><h2>Performance</h2><Link to="/modules/engineering/reliability">Compare with other assets</Link></div>
    <dl className="facts">
      <dt>Breakdowns in 12 months</dt><dd>{broke.length}{broke.length > 0 && down > 0 && <span className="hint"> · {Math.round(down * 10) / 10} hours from failure to repair</span>}</dd>
      <dt>Open work orders</dt><dd>{work.filter((x) => ["open", "in_progress", "done"].includes(x.status)).length}</dd>
      {next && <><dt>Next planned maintenance</dt><dd>{formatDate(next)}{" "}{next < today() && <span className="chip chip-bad">overdue</span>}</dd></>}
      {r.replace_on && <><dt>Planned replacement</dt><dd>{formatDate(r.replace_on)}</dd></>}</dl></section>;
}
const calDue = (r: Rec) => (r.calibration_due === undefined ? "" : r.calibration_due === null ? (r.calibration_days ? "never calibrated" : "—")
  : <>{r.calibration_due}{r.calibration_due < today() && <span className="chip chip-bad">overdue</span>}</>);

const assets: KindSpec = {
  base: E, plural: "Assets", intro: "The equipment, instrument, utility, room and computer system register. Whether an asset is fit for use follows from its records, and each reason why it is not is shown.",
  createLabel: "Register an asset", createPermission: "asset.manage", searchHint: "Number, name or location", openLabel: "Hide retired",
  create: [
    { key: "number", step: "What it is", label: "Asset number", type: "text", hint: "As on its label, e.g. TP-01" }, { key: "name", label: "Name", type: "text" },
    { key: "kind", label: "Kind", type: "select", options: [["equipment", "Equipment"], ["instrument", "Instrument"], ["utility", "Utility"], ["room", "Room or area"], ["computer_system", "Computer system"], ["tooling", "Tooling or change part"]] },
    { key: "location", label: "Location", type: "text" }, { key: "department_id", label: "Department", type: "department", optional: true }, areaField(),
    { key: "gmp_critical", step: "GMP use", label: "GMP-critical (affects product quality; needs qualification)", type: "bool" },
    { key: "calibration_days", label: "Calibration interval (days)", type: "number", optional: true, hint: "Leave empty when it is not calibrated." },
    { key: "manufacturer", step: "Maker", label: "Manufacturer", type: "text", optional: true }, { key: "model", label: "Model", type: "text", optional: true },
    { key: "serial_no", label: "Serial number", type: "text", optional: true },
  ],
  columns: [["Asset", (r) => <>{r.name}<div className="hint">{w(r.kind)} · {r.location}</div></>], ["Use", (r) => fit(r)], ["Criticality", (r) => Criticality({ value: r.criticality })],
            ["Calibration due", (r) => calDue(r)], ["Qualification", (r) => (r.gmp_critical ? QUAL[r.qualification]?.[0] ?? "" : "—")]],
  lateLabel: "calibration overdue",
  views: [
    { key: "critical_not_fit", label: "GMP-critical and not fit", test: (r) => r.gmp_critical && !r.fit_for_use, quiet: true },
    { key: "calibration_soon", label: "calibration in 30 days", test: (r) => r.status === "active" && Boolean(r.calibration_due) && r.calibration_due >= today() && r.calibration_due <= inDays(30) },
    { key: "not_qualified", label: "not qualified", test: (r) => r.status === "active" && ["expired", "not_qualified"].includes(r.qualification) },
    { key: "qualification_soon", label: "requalification due", test: (r) => r.status === "active" && r.qualification === "due_soon", quiet: true },
    { key: "maintenance_overdue", label: "maintenance overdue", test: (r) => has(r, "maintenance_overdue") }, { key: "cleaning_overdue", label: "cleaning overdue", test: (r) => has(r, "cleaning_overdue") },
    { key: "under_maintenance", label: "under maintenance", test: (r) => has(r, "under_maintenance"), quiet: true },
    { key: "not_rated", label: "GMP-critical and not rated", test: (r) => r.gmp_critical && !r.criticality, quiet: true }, { key: "no_area", label: "without an area", test: (r) => !r.area_id, quiet: true },
  ],
  links: (c) => [
    c.can("maintenance.request") && c.rec.status !== "retired" && { to: `/modules/engineering/work_orders?new=1&p_asset_number=${encodeURIComponent(c.rec.number)}`, label: "Request work" },
    c.can("calibration.perform") && c.rec.status === "active" && Boolean(c.rec.calibration_days) && { to: `/modules/engineering/calibrations?new=1&p_asset_number=${encodeURIComponent(c.rec.number)}`, label: "Record a calibration" },
    { to: `/api/v1/engineering/assets/${c.rec.id}/label`, label: "Status label (PDF)", file: true },
  ],
  signatureLabel: () => "Returned to GMP use",
  status: { active: ["in service", "good"], out_of_service: ["out of service", "warn"], retired: ["retired", "neutral"] },
  flags: (r) => (r.gmp_critical ? ["GMP-critical"] : []),
  heading: (r) => r.name, subtitle: (r) => `${w(r.kind)} in ${r.location}${r.department_name ? `, ${r.department_name}` : ""}`,
  banner: (r) => (r.status === "retired" ? null : !r.fit_for_use ? `Not fit for use: ${words(r.blocks, "blocks") || "see calibration, qualification and open breakdowns below"}.`
    : r.warnings?.length ? `Fit for use, but needs attention: ${words(r.warnings, "warnings")}.` : null),
  sections: (r) => [
    ["Overview", [["Fit for use", fit(r)], ["Condition", r.condition ? <ConditionChip code={r.condition} /> : null], ["GMP-critical", r.gmp_critical ? "Yes" : "No"],
               ["Criticality", r.condition ? <Criticality value={r.criticality} /> : null], ["Rated because", r.criticality_basis], ["Intended use", r.intended_use],
               ["Status reason", r.status_reason], ["Status set by", r.status_by_name]]],
    ["Location and ownership", [["Location", r.location], ["Registered area", r.area_id ? <Link to={`/engineering/areas/${r.area_id}`}>{r.area_path}</Link> : null], ["Department", r.department_name],
               ["Owner", r.owner_name], ["Part of", r.parent_id ? <Link to={`/engineering/assets/${r.parent_id}`}>{r.parent_number} {r.parent_name}</Link> : null]]],
    ["Specification and life", [["Specification", r.specification], ["Manufacturer", r.manufacturer], ["Model", r.model],
               ["Serial number", r.serial_no], ["Supplier", r.supplier_name], ["Installed", r.installed_on], ["Commissioned", r.commissioned_on], ["Warranty until", r.warranty_until], ["Planned replacement", r.replace_on]]],
    ["Calibration and qualification", [["Calibration interval", r.calibration_days ? `${r.calibration_days} days` : "not calibrated"],
               ["Calibration due", calDue(r)], ["Qualification", r.gmp_critical ? <span className={`chip chip-${QUAL[r.qualification]?.[1]}`}>{QUAL[r.qualification]?.[0]}</span> : "not needed"],
               ["Qualified until", r.qualified_until]]],
  ],
  extra: (r, ch) => <Performance r={r} ch={ch} />,
  steps: [
    { action: "update", label: "Change", done: "Asset changed.", when: (c) => c.rec.status !== "retired" && c.can("asset.manage"),
      fields: [{ key: "name", label: "Name", type: "text", initial: (r) => str(r?.name) }, { key: "location", label: "Location", type: "text", initial: (r) => str(r?.location) },
               { key: "calibration_days", label: "Calibration interval (days)", type: "number", optional: true, initial: (r) => str(r?.calibration_days) },
               { key: "manufacturer", label: "Manufacturer", type: "text", optional: true, initial: (r) => str(r?.manufacturer) },
               { key: "model", label: "Model", type: "text", optional: true, initial: (r) => str(r?.model) },
               { key: "serial_no", label: "Serial number", type: "text", optional: true, initial: (r) => str(r?.serial_no) }, reason] },
    { action: "details", label: "Change place, owner and life", done: "Asset changed.", when: (c) => c.rec.status !== "retired" && c.can("asset.manage"),
      explain: (r) => (r.gmp_critical ? "Moving a qualified asset to another area opens an impact assessment." : ""),
      fields: [{ key: "location", label: "Location", type: "text", initial: (r) => str(r?.location) }, { ...areaField(), initial: (r) => str(r?.area_id) },
               { ...assetField("Part of", "parent_number"), optional: true, initial: (r) => str(r?.parent_number) }, { key: "owner_id", label: "Owner", type: "person", optional: true, initial: (r) => str(r?.owner_id) },
               { key: "department_id", label: "Department", type: "department", optional: true, initial: (r) => str(r?.department_id) },
               { key: "supplier_id", label: "Supplier", type: "lookup", lookup: "eng_contractors", byId: true, optional: true, initial: (r) => str(r?.supplier_id) },
               { key: "intended_use", label: "Intended use", type: "textarea", optional: true, initial: (r) => str(r?.intended_use) }, { key: "specification", label: "Specification", type: "textarea", optional: true, initial: (r) => str(r?.specification) },
               ...([["installed_on", "Installed"], ["commissioned_on", "Commissioned"], ["warranty_until", "Warranty until"], ["replace_on", "Planned replacement"]] as const)
                 .map(([key, label]): FieldSpec => ({ key, label, type: "date", optional: true, initial: (r) => str(r?.[key]) })), reason] },
    { action: "rate", label: "Rate criticality", done: "Criticality rated.", when: (c) => c.rec.status !== "retired" && c.can("asset.manage"),
      explain: () => "What a failure would mean for product, people and supply. It decides the order of the work, not whether the asset may be used.",
      fields: [{ key: "criticality", label: "Criticality", type: "select", options: [["high", "High"], ["medium", "Medium"], ["low", "Low"]], initial: (r) => str(r?.criticality) },
               { key: "criticality_basis", label: "What the rating is based on", type: "textarea", initial: (r) => str(r?.criticality_basis) }] },
    { action: "status", label: "Take out of service", fixed: { status: "out_of_service" }, done: "Asset taken out of service.", fields: [reason],
      when: (c) => c.rec.status === "active" && (c.can("asset.manage") || c.can("maintenance.verify")) },
    { action: "status", label: "Return to service", fixed: { status: "active" }, done: "Asset back in service.", fields: [reason],
      when: (c) => c.rec.status === "out_of_service" && !c.rec.gmp_critical && c.can("asset.manage") },
    { action: "status", label: "Release and return to service", primary: true, fixed: { status: "active" }, sign: "Released", done: "Asset released and back in service.", fields: [reason],
      summary: (r) => `You release ${r.number} for GMP use. It was taken out of service because: ${r.status_reason ?? "no reason recorded"}.`,
      when: (c) => c.rec.status === "out_of_service" && c.rec.gmp_critical && (c.can("maintenance.verify") || c.can("qualification.approve")) && c.rec.status_by !== c.me },
    { action: "status", label: "Retire", fixed: { status: "retired" }, done: "Asset retired.", fields: [reason],
      when: (c) => c.rec.status !== "retired" && c.can("asset.manage") },
  ],
  children: [
    { key: "components", title: "Components", columns: [["Asset", (x) => <Link to={`/engineering/assets/${x.id}`}>{x.number}</Link>], ["Name", (x) => x.name], ["Condition", (x) => <ConditionChip code={x.condition} />],
      ["Why", (x) => words(x.blocks, "blocks")]] },
    { key: "impacts", title: "Impact assessments", columns: [["Record", (x) => <Link to={`/engineering/impacts/${x.id}`}>{x.number}</Link>], ["Because of", (x) => `${w(x.source)}${x.source_ref ? ` ${x.source_ref}` : ""}`],
      ["Happened", (x) => x.event_on], ["Status", (x) => w(x.status)], ["Conclusion", (x) => CONCLUSION[x.conclusion] ?? "—"]] },
    { key: "plans", title: "Maintenance and inspection plans",
      columns: [["Task", (p) => <>{p.task}<div className="hint">{[p.kind === "inspection" ? "inspection" : "", p.checklist?.length ? `${p.checklist.length} checks` : "", p.document_number, p.permit_needed ? "permit needed" : ""].filter(Boolean).join(" · ")}</div></>], ["Every", (p) => `${p.interval_days} days`],
                ["Next due", (p) => <>{p.next_due} {p.overdue && <span className="chip chip-bad">overdue</span>}</>],
                ["Work", (p) => (!p.active ? "stopped" : p.open_work ?? "—")]],
      add: { action: "add_plan", label: "Add a plan", done: "Maintenance planned.", noVersion: true,
             when: (c) => c.rec.status !== "retired" && c.can("asset.manage"),
             fields: planFields(false) },
      rowSteps: [
        { action: "raise_pm", label: "Raise the work order", primary: true, noVersion: true, done: "Work order raised.", when: () => true,
          rowWhen: (c, p) => p.active && !p.open_work && c.can("maintenance.request") && c.rec.status === "active" },
        { action: "change_plan", label: "Change", noVersion: true, done: "Plan changed.", when: () => true, fields: [...planFields(true), reason], rowWhen: (c, p) => p.active && c.can("asset.manage") },
        { action: "stop_plan", label: "Stop", noVersion: true, done: "Plan stopped.", when: () => true, fields: [reason],
          rowWhen: (c, p) => p.active && c.can("asset.manage") },
      ] },
    { key: "cleaning_plans", title: "Cleaning schedule",
      columns: [["Cleaning", (p) => w(p.cleaning_type)], ["Every", (p) => (p.every_hours % 24 ? `${p.every_hours} hours` : `${p.every_hours / 24} days`)],
                ["Due", (p, tz) => <>{formatDateTime(p.due, tz)}{p.overdue && <span className="chip chip-bad">overdue</span>}</>], ["SOP", (p) => p.sop_ref], ["Clean hold time", (p) => `${p.hold_hours} hours`]],
      add: { action: "add_cleaning_plan", label: "Schedule cleaning", done: "Cleaning scheduled.", noVersion: true, when: (c) => c.rec.status !== "retired" && c.can("asset.manage"),
             fields: [{ key: "cleaning_type", label: "Cleaning", type: "select", options: [["routine", "Routine"], ["major", "Major"]], initial: () => "routine" }, { key: "every_hours", label: "Every (hours)", type: "number", hint: "24 is once a day, 168 once a week." },
                      { key: "sop_ref", label: "SOP", type: "text" }, { key: "agent", label: "Cleaning agents", type: "text", optional: true }, { key: "hold_hours", label: "Clean hold time (hours)", type: "number", hint: "As validated in the SOP." },
                      { key: "starts_at", label: "From", type: "datetime", optional: true, hint: "Leave empty for now." }] },
      rowSteps: [endStep("end_cleaning_plan", "End", "Cleaning schedule ended.")] },
    { key: "cleaning", title: "Last cleaning", columns: [["Record", (c) => c.number], ["Status", (c) => w(c.status)],
      ["Clean until", (c, tz) => (c.clean_until ? <>{formatDateTime(c.clean_until, tz)}{!c.clean && <span className="chip chip-bad">hold time over</span>}</> : "—")]] },
    { key: "calibrations", title: "Calibrations", columns: [["Record", (c) => <Link to={`/engineering/calibrations/${c.id}`}>{c.number}</Link>],
      ["Done", (c) => c.performed_on], ["As found", (c) => (c.result === "pass" ? "within tolerance" : <span className="chip chip-bad">out of tolerance</span>)],
      ["Review", (c) => w(c.status)], ["By", (c) => c.performed_by_name]] },
    { key: "qualifications", title: "Qualification", columns: [["Record", (q) => <Link to={`/engineering/qualifications/${q.id}`}>{q.number}</Link>],
      ["Stage", (q) => STAGE[q.stage]], ["Executed", (q) => q.executed_on], ["Outcome", (q) => w(q.outcome)], ["Valid until", (q) => q.valid_until ?? ""],
      ["Status", (q) => w(q.status)]] },
    { key: "requirements", title: "User requirements and their tests",
      columns: [["Requirement", (q) => <>{q.ref}{q.critical && <span className="chip chip-warn">critical</span>}<div className="hint">{q.text}</div></>],
                ["Latest test", (q) => (q.outcome ? <>{q.test_title} <span className={`chip chip-${q.outcome === "pass" ? "good" : "bad"}`}>{q.outcome === "pass" ? "passed" : "failed"}</span></> : <span className="chip chip-warn">not tested</span>)],
                ["In", (q) => (q.qualification_id ? <Link to={`/engineering/qualifications/${q.qualification_id}`}>{q.qualification_number} ({STAGE[q.stage]})</Link> : "—")]],
      add: { action: "add_requirement", label: "Add a requirement", done: "Requirement recorded.", noVersion: true, when: (c) => c.rec.gmp_critical && c.rec.status !== "retired" && c.can("qualification.manage"),
             fields: [{ key: "ref", label: "Number", type: "text", hint: "As in the user requirement specification, e.g. URS-01" }, { key: "text", label: "Requirement", type: "textarea" }, { key: "critical", label: "Critical for product quality", type: "check" }] },
      rowSteps: [endStep("end_requirement", "End", "Requirement ended.")] },
    { key: "work", title: "Work orders", columns: [["Order", (x) => <Link to={`/engineering/work_orders/${x.id}`}>{x.number}</Link>],
      ["Kind", (x) => w(x.kind)], ["What", (x) => x.description], ["Requested", (x) => (x.requested_at ? formatDate(String(x.requested_at).slice(0, 10)) : "")], ["Status", (x) => w(x.status)]] },
    { key: "parts", title: "Spare parts",
      columns: [["Part", (x) => <><Link to={`/warehouse/materials/${x.material_id}`}>{x.code}</Link><div className="hint">{x.name}</div></>], ["Needed", (x) => `${n(x.quantity)} ${x.unit}`],
                ["Available in the warehouse", (x) => <>{n(x.available)} {x.unit}{Number(x.available) < Number(x.quantity) && <span className="chip chip-bad">too few</span>}</>], ["Note", (x) => x.note]],
      add: { action: "add_part", label: "Name a spare part", done: "Spare part named.", noVersion: true, when: (c) => c.rec.status !== "retired" && c.on("warehouse") && c.can("asset.manage"),
             fields: [{ key: "material_id", label: "Material", type: "lookup", lookup: "eng_materials", byId: true, hint: "From the warehouse, which keeps the stock." }, { key: "quantity", label: "Needed at hand", type: "number" }, { key: "note", label: "Note", type: "text", optional: true }] },
      rowSteps: [endStep("end_part", "Take off", "Spare part taken off the list.")] },
    { key: "monitoring", title: "Monitoring", columns: [["Point", (x) => <Link to={`/engineering/points/${x.id}`}>{x.number}</Link>], ["Measured", (x) => x.name],
      ["Latest reading", (x, tz) => (x.sampled_at ? <>{n(x.value)} {x.unit} <span className={`chip chip-${LEVEL[x.level]?.[1]}`}>{LEVEL[x.level]?.[0]}</span><div className="hint">{formatDateTime(x.sampled_at, tz)}, {SOURCE[x.source] ?? w(x.source)}</div></> : "none")]] },
    { key: "quality", title: "Quality records", columns: [["Record", (x) => <Link to={x.kind === "deviations" ? `/deviations/${x.id}` : `/quality/changes/${x.id}`}>{x.number}</Link>],
      ["Kind", (x) => (x.kind === "deviations" ? "Deviation" : "Change")], ["About", (x) => x.title], ["Status", (x) => w(x.status)]] },
    linkedDocuments,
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
    assetField(), { key: "performed_on", label: "Done on", type: "date", initial: () => today() },
    { key: "standard_id", label: "Reference standard", type: "lookup", lookup: "eng_standards", byId: true, optional: true, hint: "Its certificate must cover the day of the calibration." },
    { key: "provider_id", label: "Outside calibration provider", type: "lookup", lookup: "eng_contractors", byId: true, optional: true, hint: "Approved suppliers only." },
    { key: "certificate_ref", label: "Certificate of the provider", type: "text", showIf: (v) => Boolean(v.provider_id), hint: "A certificate alone does not make the result acceptable: enter the readings and tolerances too." },
    { key: "standard_ref", label: "Reference standard and certificate", type: "text", showIf: (v) => !v.standard_id && !v.provider_id, hint: "Only while the standard is not registered." },
    { key: "method_ref", label: "Method or SOP", type: "text", optional: true },
    { key: "points", label: "Readings", type: "rows", columns: pointCols, addLabel: "Add a point", itemLabel: "Point" },
    deviationField(true, "Needed when a reading was out of tolerance as found."),
  ],
  columns: [["Asset", (r) => <>{r.asset_name}<div className="hint">{r.asset_number} · {r.performed_on}</div></>],
            ["As found", (r) => (r.result === "pass" ? "within tolerance" : <span className="chip chip-bad">out of tolerance</span>)],
            ["As left", (r) => (r.as_left_ok ? "within tolerance" : <span className="chip chip-bad">out of tolerance</span>)]],
  status: { recorded: ["to review", "warn"], approved: ["approved", "good"], rejected: ["rejected", "bad"] },
  heading: (r) => `${r.asset_number} ${r.asset_name}`, subtitle: (r) => `Done ${formatDate(r.performed_on)} by ${r.performed_by_name}`,
  banner: (r) => (r.result === "out_of_tolerance" ? `Out of tolerance as found: impact assessed under ${r.deviation_ref}.` : null),
  links: (c) => [c.rec.asset_id && { to: `/engineering/assets/${c.rec.asset_id}`, label: `Open ${c.rec.asset_number}` }],
  sections: (r) => [["Calibration", [["Reference standard", r.standard_id ? <Link to={`/engineering/standards/${r.standard_id}`}>{r.standard_ref}</Link> : r.standard_ref],
    ["Done by", r.provider_name ? `${r.provider_name}, an outside provider` : null], ["Provider in the supplier register", r.provider_status], ["Certificate", r.certificate_ref], ["Method", r.method_ref],
    ["Impact assessment", r.impact_id ? <Link to={`/engineering/impacts/${r.impact_id}`}>{r.impact_number}</Link> : null], ["Result as found", w(r.result)],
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

const testFields = (change: boolean): FieldSpec[] => [
  { key: "result", label: "Result", type: "textarea", initial: (t) => (change ? str(t?.result) : "") }, { key: "outcome", label: "Outcome", type: "select", options: [["pass", "Passed"], ["fail", "Failed"]], initial: (t) => (change ? str(t?.outcome) : "") },
  { ...deviationField(false, "A failed test is a deviation."), showIf: (v) => v.outcome === "fail", initial: (t) => (change ? str(t?.deviation_ref) : "") },
  { key: "evidence_ref", label: "Evidence", type: "text", optional: true, hint: "Document, printout or file number", initial: (t) => (change ? str(t?.evidence_ref) : "") }];

const qualifications: KindSpec = {
  base: E, plural: "Qualifications", intro: "DQ, IQ, OQ, PQ and requalification of GMP-critical assets, in order, each with its protocol, tests and report. QA approves each record; a PQ or requalification says until when the asset is qualified. Validation of processes and of computer systems is kept in their own modules.",
  createLabel: "Record a qualification", createPermission: "qualification.manage", searchHint: "Record or asset number", openLabel: "To approve only",
  create: [
    assetField(),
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
  links: (c) => [c.rec.asset_id && { to: `/engineering/assets/${c.rec.asset_id}`, label: `Open ${c.rec.asset_number}` }],
  children: [{ key: "tests", title: "Tests",
    columns: [["Test", (t) => <>{t.title}<div className="hint">{t.requirement_ref ? `for requirement ${t.requirement_ref}` : "no requirement named"}</div></>], ["Acceptance criterion", (t) => t.criterion], ["Result", (t) => t.result],
              ["Outcome", (t) => <><span className={`chip chip-${t.outcome === "pass" ? "good" : "bad"}`}>{t.outcome === "pass" ? "passed" : "failed"}</span>{t.deviation_ref && <div className="hint">{t.deviation_ref}</div>}</>],
              ["Evidence", (t) => t.evidence_ref ?? "—"], ["By", (t) => t.executed_by_name]],
    add: { action: "add_test", label: "Record a test", done: "Test recorded.", noVersion: true, when: (c) => c.rec.status === "draft" && c.can("qualification.manage"),
           fields: [{ key: "requirement_ref", label: "User requirement", type: "text", optional: true, hint: "Its number on the asset, e.g. URS-01" }, { key: "title", label: "Test", type: "text" },
                    { key: "criterion", label: "Acceptance criterion", type: "textarea" }, ...testFields(false)] },
    rowSteps: [{ action: "correct_test", label: "Correct", done: "Test corrected.", when: () => true, rowWhen: (c) => c.rec.status === "draft" && c.can("qualification.manage"),
                 explain: () => "The first result stays in the activity history.", fields: [...testFields(true), reason] }] }],
};

const doing = (c: { rec: Rec; can: (p: string) => boolean }) => c.rec.status === "in_progress" && !c.rec.on_hold && c.can("maintenance.perform");
// the same rule as eng.work_order_impact in the database
const opensImpact = (r: Rec) => r.gmp_critical && (r.gmp_impact || r.kind === "modification");
const verifiedDone = (r: Rec) => (opensImpact(r) ? "Work verified. The asset is not fit for use until the impact assessment is closed." : "Work verified; the asset is back in service.");
const partLine: FieldSpec[] = [{ key: "material_id", label: "Material", type: "lookup", lookup: "eng_materials", byId: true }, { key: "quantity", label: "Quantity", type: "number" }];
/** The warehouse keeps the stock: this only writes its requisition, with the number of the work order on it. */
const requestParts: StepSpec = {
  action: "request_parts", label: "Request parts", done: "Requisition sent to the warehouse.", explain: () => "This makes a requisition in the warehouse, which approves and issues it as any other.",
  when: (c) => ["open", "in_progress"].includes(c.rec.status) && c.children.spares !== undefined && c.on("warehouse") && c.can("requisition.create"), lookups: [{ key: "lines", label: "", type: "rows", columns: partLine }],
  fieldsFor: (_r, ch) => [{ key: "lines", label: "Parts", type: "rows", columns: partLine, addLabel: "Add a part", itemLabel: "Part",
                            initial: () => JSON.stringify((ch?.spares ?? []).length === 1 ? [{ material_id: String(ch!.spares[0].material_id), quantity: n(ch!.spares[0].quantity) }] : [{ material_id: "", quantity: "" }]) },
                          { key: "needed_on", label: "Needed on", type: "date", initial: () => today() }, { key: "note", label: "Note", type: "text", optional: true }],
  post: (rec, _row, body) => ["/api/v1/warehouse/requisitions", { ...body, purpose: "maintenance", batch_ref: rec.number }],
};

const workOrders: KindSpec = {
  base: E, plural: "Work orders", intro: "Breakdowns, corrective work, modifications under change control and preventive maintenance from the plans. Someone other than the technician verifies the work; for GMP-critical assets that is a signature that returns the asset to service.",
  createLabel: "Report a breakdown or request work", createPermission: "maintenance.request", searchHint: "Order, asset or description", openLabel: "Open only",
  create: [
    assetField(),
    { key: "kind", label: "Kind", type: "select", options: [["breakdown", "Breakdown"], ["corrective", "Corrective work"], ["modification", "Modification"]] },
    { key: "failed_at", label: "When it failed", type: "datetime", showIf: (v) => v.kind === "breakdown" },
    { key: "change_ref", label: "Change control number", type: "text", showIf: (v) => v.kind === "modification" },
    { key: "description", label: "What is wrong or needed", type: "textarea" },
    { key: "priority", label: "Priority", type: "select", options: [["urgent", "Urgent"], ["high", "High"], ["normal", "Normal"], ["low", "Low"]], initial: () => "normal" },
  ],
  columns: [["Asset", (r) => <>{r.asset_name}<div className="hint">{r.asset_number} · {w(r.kind)}</div></>], ["What", (r) => r.description],
            ["Priority", (r) => (r.priority === "urgent" ? <span className="chip chip-bad">urgent</span> : w(r.priority))],
            ["Assigned to", (r) => <>{r.assigned_to_name ?? "—"}{r.contractor_name && <div className="hint">{r.contractor_name}</div>}</>], ["Due", (r) => r.due_on ?? r.planned_on ?? "—"]],
  views: [{ key: "breakdowns", label: "broken down", test: (r) => r.kind === "breakdown" && ["open", "in_progress"].includes(r.status) }, { key: "to_plan", label: "to plan", test: (r) => r.stage === "to_plan" },
          { key: "mine", label: "without a technician", test: (r) => ["open", "in_progress"].includes(r.status) && !r.assigned_to_name, quiet: true }],
  status: { open: ["open", "warn"], in_progress: ["in progress", "info"], done: ["to verify", "info"], verified: ["verified", "good"], cancelled: ["cancelled", "neutral"] },
  flags: (r) => [...(r.gmp_critical ? ["GMP-critical asset"] : []), ...(r.on_hold ? ["on hold"] : []), ...(r.overdue ? ["overdue"] : [])],
  heading: (r) => `${r.asset_number} ${r.asset_name}`, subtitle: (r, tz) => `${w(r.kind)}, requested by ${r.requested_by_name} ${formatDateTime(r.requested_at, tz)}`,
  links: (c) => [
    c.rec.asset_id && { to: `/engineering/assets/${c.rec.asset_id}`, label: `Open ${c.rec.asset_number}` },
    ["open", "in_progress"].includes(c.rec.status) && c.can("maintenance.perform") && { to: `/modules/engineering/permits?new=1&p_work_order_number=${encodeURIComponent(c.rec.number)}`, label: "Ask for a permit to work" },
    c.can("deviation.report") && c.on("quality") && c.rec.status !== "cancelled" && { to: "/modules/quality?new=1", label: "Report a deviation" },
  ],
  banner: (r) => (r.on_hold ? `On hold: ${r.hold_reason}` : r.status === "in_progress" && r.verify_note ? `Returned by the verifier: ${r.verify_note}` : null),
  sections: (r, tz) => [
    ["Request", [["What", r.description], ["Plan", r.plan_task], ["Failed", r.failed_at ? formatDateTime(r.failed_at, tz) : null], ["Change control", r.change_ref],
                 ["Priority", w(r.priority)]]],
    ["Planning", [["Assigned to", r.assigned_to_name], ["Contractor", r.contractor_name], ["Planned for", r.planned_on], ["Due", r.due_on], ["Planned hours", r.planned_hours ? n(r.planned_hours) : null],
                  ["Permit to work", r.permit_needed ? "needed before the work starts" : null], ["Note", r.plan_note], ["Procedure", r.plan_document_id ? <Link to={`/documents/${r.plan_document_id}`}>{r.plan_document}</Link> : null],
                  ["Planned by", r.planned_by_name]]],
    ["Work", [["Work done", r.work_done], ["Parts", r.parts_used], ["Cause", r.failure_cause], ["Affects GMP", r.gmp_impact === null ? null : r.gmp_impact ? "Yes" : "No"],
              ["Done by", r.performed_by_name], ["Verified by", r.verified_by_name], ["Downtime", r.downtime_hours ? `${n(r.downtime_hours)} hours` : null],
              ["Hours worked", Number(r.labour_hours) ? n(r.labour_hours) : null], ["Service report", r.service_ref],
              ["Impact assessment", r.impact_id ? <><Link to={`/engineering/impacts/${r.impact_id}`}>{r.impact_number}</Link> {w(r.impact_status)}</> : null],
              ["Cancelled", r.cancel_reason]]],
  ],
  steps: [
    { action: "plan", label: "Plan and assign", done: "Work planned.", when: (c) => ["open", "in_progress"].includes(c.rec.status) && c.can("maintenance.plan"),
      fields: [{ key: "assigned_to", label: "Technician", type: "lookup", lookup: "eng_technicians", byId: true, optional: true, hint: "Only this person can then start the work.", initial: (r) => str(r?.assigned_to) },
               { key: "contractor_id", label: "Contractor", type: "lookup", lookup: "eng_contractors", byId: true, optional: true, hint: "Approved suppliers only.", initial: (r) => str(r?.contractor_id) },
               { key: "planned_on", label: "Planned for", type: "date", optional: true, initial: (r) => str(r?.planned_on) }, { key: "due_on", label: "Due", type: "date", optional: true, initial: (r) => str(r?.due_on) },
               { key: "planned_hours", label: "Planned hours", type: "number", optional: true, initial: (r) => n(r?.planned_hours) }, { key: "permit_needed", label: "Needs a permit to work", type: "check", initial: (r) => (r?.permit_needed ? "yes" : "") },
               { key: "plan_note", label: "Note for the technician", type: "textarea", optional: true, initial: (r) => str(r?.plan_note) }] },
    { action: "start", label: "Start the work", primary: true, done: "Work started.",
      when: (c) => c.rec.status === "open" && c.can("maintenance.perform") && !c.rec.on_hold && (!c.rec.assigned_to || c.rec.assigned_to === c.me) && (!c.rec.permit_needed || (c.children.permits ?? []).some((x) => x.status === "issued")) },
    { action: "resume", label: "Go on with the work", primary: true, done: "Work goes on.", when: (c) => c.rec.on_hold === true && (c.can("maintenance.perform") || c.can("maintenance.plan")) },
    { action: "complete", label: "Record as done", primary: true, done: "Work recorded; someone else verifies it.",
      when: (c) => c.rec.status === "in_progress" && !c.rec.on_hold && c.can("maintenance.perform"),
      fieldsFor: (r) => [{ key: "work_done", label: "Work done", type: "textarea" }, { key: "parts_used", label: "Parts used", type: "text", optional: true },
               { key: "failure_cause", label: "Cause of the failure", type: "text", optional: true, hint: r.kind === "breakdown" ? "Needed for a breakdown. The same words for the same cause show what comes back." : undefined },
               ...(r.contractor_id ? [{ key: "service_ref", label: "Service report of the contractor", type: "text", optional: true } as FieldSpec] : []),
               { key: "gmp_impact", label: "Does the work affect GMP (validated state, product contact, calibration)?", type: "bool" }] },
    { action: "verify", label: "Verify and return to service", primary: true, done: verifiedDone,
      when: (c) => c.rec.status === "done" && c.can("maintenance.verify") && c.rec.performed_by !== c.me && !c.rec.gmp_critical,
      fields: [{ key: "verify_note", label: "Note", type: "text", optional: true }] },
    { action: "verify", label: "Verify and return to service", primary: true, sign: "Verified", done: verifiedDone,
      summary: (r) => (opensImpact(r) ? `You checked the work on ${r.asset_number}. Its effect on the qualified state is still to be assessed, so the asset stays out of use until its impact assessment is closed.` : `You checked the work on ${r.asset_number} and return it to GMP use.`),
      when: (c) => c.rec.status === "done" && c.can("maintenance.verify") && c.rec.performed_by !== c.me && c.rec.gmp_critical },
    { action: "return", label: "Return to the technician", done: "Work returned.", fields: [{ key: "verify_note", label: "What is still to do", type: "textarea" }],
      when: (c) => c.rec.status === "done" && c.can("maintenance.verify") && c.rec.performed_by !== c.me },
    { action: "hold", label: "Put on hold", done: "Work on hold.", fields: [{ ...reason, label: "What the work waits for" }],
      when: (c) => ["open", "in_progress"].includes(c.rec.status) && c.rec.on_hold === false && (c.can("maintenance.perform") || c.can("maintenance.plan")) },
    requestParts,
    { action: "cancel", label: "Cancel", done: "Work order cancelled.", fields: [reason],
      when: (c) => ["open", "in_progress"].includes(c.rec.status) && c.rec.kind !== "preventive" && c.can("maintenance.request")
        && !(c.rec.gmp_critical && c.rec.kind === "breakdown" && (!c.can("maintenance.verify") || c.rec.requested_by === c.me)) },
  ],
  children: [
    { key: "checks", title: "Checklist", columns: [["No.", (x) => x.seq], ["Check", (x) => x.item],
        ["Answer", (x) => (x.result ? <><span className={`chip chip-${x.result === "ok" ? "good" : x.result === "not_ok" ? "bad" : "neutral"}`}>{{ ok: "in order", not_ok: "not in order", not_applicable: "does not apply" }[x.result as string]}</span>
          {x.remark && <div className="hint">{x.remark}</div>}</> : "—")], ["By", (x) => x.done_by_name ?? ""]],
      add: { action: "check_rest", label: "The rest is in order", done: "The rest of the checklist is answered.", noVersion: true, when: (c) => doing(c) && (c.children.checks ?? []).some((x) => !x.result) },
      rowSteps: [
        { action: "check", label: "In order", noVersion: true, fixed: { result: "ok" }, done: "Checked.", when: () => true, rowWhen: (c, x) => doing(c) && !x.result },
        { action: "check", label: "Not in order", noVersion: true, fixed: { result: "not_ok" }, done: "Recorded.", when: () => true, rowWhen: (c, x) => doing(c) && !x.result, fields: [{ key: "remark", label: "What was found", type: "textarea" }] },
        { action: "check", label: "Does not apply", noVersion: true, fixed: { result: "not_applicable" }, done: "Recorded.", when: () => true, rowWhen: (c, x) => doing(c) && !x.result, fields: [{ key: "remark", label: "Why not", type: "text" }] },
      ] },
    { key: "permits", title: "Permits to work", columns: [["Permit", (x) => <Link to={`/engineering/permits/${x.id}`}>{x.number}</Link>], ["Kind", (x) => w(x.kind)], ["Status", (x) => w(x.status)],
      ["Valid", (x, tz) => `${formatDateTime(x.valid_from, tz)} to ${formatDateTime(x.valid_to, tz)}`], ["Issued by", (x) => x.issued_by_name ?? "—"]] },
    { key: "labour", title: "Hours worked", columns: [["Who", (x) => <>{x.who}{x.outside && <div className="hint">from outside</div>}</>], ["Day", (x) => x.worked_on], ["Hours", (x) => n(x.hours)], ["Note", (x) => x.note]],
      add: { action: "add_labour", label: "Record hours", done: "Hours recorded.", noVersion: true, when: (c) => ["in_progress", "done"].includes(c.rec.status) && (c.can("maintenance.perform") || c.can("maintenance.plan")) && c.children.labour !== undefined,
             fields: [{ key: "worked_on", label: "Day", type: "date", initial: () => today() }, { key: "hours", label: "Hours", type: "number" },
                      { key: "person_id", label: "Who", type: "lookup", lookup: "eng_technicians", byId: true, optional: true, hint: "Leave empty for yourself.", showIf: (v) => !v.outside }, { key: "outside", label: "Someone from outside", type: "text", optional: true, hint: "Name and company", showIf: (v) => !v.person_id },
                      { key: "note", label: "Note", type: "text", optional: true }] } },
    { key: "material", title: "Material from the warehouse", columns: [["Requisition", (x) => <Link to={`/warehouse/requisitions/${x.id}`}>{x.number}</Link>], ["Material", (x) => <>{x.code}<div className="hint">{x.name}</div></>],
      ["Asked for", (x) => `${n(x.quantity)} ${x.unit}`], ["Issued", (x) => `${n(x.issued)} ${x.unit}`], ["Status", (x) => w(x.status)]] },
    { key: "spares", title: "Spare parts named for this asset", columns: [["Part", (x) => <>{x.code}<div className="hint">{x.name}</div></>], ["Needed", (x) => `${n(x.quantity)} ${x.unit}`],
      ["Available", (x) => <>{n(x.available)} {x.unit}{Number(x.available) < Number(x.quantity) && <span className="chip chip-bad">too few</span>}</>]] },
  ],
  signatureLabel: () => "Verified and returned to service",
};

// ---- monitoring, cleaning, pest control, waste ----------------------------------------------------------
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
    { key: "area", label: "Area or room", type: "text" }, areaField(),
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
    { ...assetField("Asset (e.g. the water loop)"), optional: true },
  ],
  lateLabel: "reading due", views: [{ key: "excursion", label: "open excursions", test: (r) => Number(r.open_excursions) > 0 }],
  columns: [["Point", (r) => <>{r.name}<div className="hint">{r.area} · grade {r.grade}</div></>], ["Last reading", (r, tz) => (r.last_sampled ? <>{r.last_value !== null && r.last_value !== undefined && <>{n(r.last_value)} {r.unit} <span className={`chip chip-${LEVEL[r.last_level]?.[1]}`}>{LEVEL[r.last_level]?.[0]}</span></>}
              <div className="hint">{formatDateTime(r.last_sampled, tz)}</div></> : "never")],
            ["Excursions", (r) => (Number(r.open_excursions) ? <span className="chip chip-warn">{r.open_excursions} open</span> : "—")]],
  status: { active: ["in use", "good"], inactive: ["not in use", "neutral"] },
  heading: (r) => r.name, subtitle: (r) => `${r.area}, grade ${r.grade}; ${w(r.kind)} in ${r.unit}`,
  sections: (r) => [["Limits", [["Limits", limitText(r)], ["Sampled every", Number(r.frequency_days) === 1 ? "day" : `${r.frequency_days} days`], ["Asset", r.asset_id ? <Link to={`/engineering/assets/${r.asset_id}`}>{r.asset_number}</Link> : r.asset_number],
    ["Registered area", r.area_id ? <Link to={`/engineering/areas/${r.area_id}`}>{r.area_path}</Link> : null]]]],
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
    { action: "place", label: "Change place", done: "Place changed.", when: (c) => c.rec.active && c.can("em.manage"),
      fields: [{ ...assetField("Asset"), optional: true, initial: (r) => str(r?.asset_number) }, { ...areaField(), initial: (r) => str(r?.area_id) }, reason] },
    { action: "active", label: "Stop using the point", fixed: { active: false }, done: "Point stopped.", fields: [reason], when: (c) => c.rec.active && c.can("em.manage") },
    { action: "active", label: "Use the point again", fixed: { active: true }, done: "Point back in use.", fields: [reason], when: (c) => !c.rec.active && c.can("em.manage") },
  ],
  children: [{ key: "results", title: "Readings",
    columns: [["Taken", (x, tz) => formatDateTime(x.sampled_at, tz)], ["Reading", (x) => <>{n(x.value)}{x.source === "import" && <div className="hint">{SOURCE.import}</div>}</>],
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
    assetField("Equipment or room (asset number)"),
    { key: "cleaning_type", label: "Cleaning", type: "select", options: [["routine", "Routine"], ["change_over", "Product change-over"], ["major", "Major"], ["after_maintenance", "After maintenance"]] },
    { key: "previous_product", label: "Previous product", type: "text", showIf: (v) => v.cleaning_type === "change_over" },
    { key: "sop_ref", label: "SOP", type: "text" }, { key: "agent", label: "Cleaning agents", type: "text", optional: true },
    { key: "hold_hours", label: "Clean hold time (hours)", type: "number", hint: "As validated in the SOP." },
  ],
  columns: [["Asset", (r) => <>{r.asset_name}<div className="hint">{r.asset_number} · {w(r.cleaning_type)}</div></>], ["Cleaned", (r, tz) => formatDateTime(r.done_at, tz)],
            ["Clean until", (r, tz) => (r.clean_until ? <>{formatDateTime(r.clean_until, tz)}{r.expired && <span className="chip chip-bad">hold time over</span>}</> : "—")]],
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
    { key: "check_days", label: "Check every (days)", type: "number", optional: true, hint: "Empty: no reminder and no overdue mark." }, areaField(),
  ],
  lateLabel: "check overdue", views: [{ key: "high", label: "high activity", test: (r) => r.last_activity === "high" }],
  columns: [["Station", (r) => <>{r.location}<div className="hint">{w(r.kind)} · {w(r.zone)}</div></>], ["Last check", (r, tz) => (r.last_checked ? formatDateTime(r.last_checked, tz) : "never")],
            ["Activity", (r) => (r.last_activity === "high" ? <span className="chip chip-bad">high</span> : w(r.last_activity) || "—")]],
  status: { active: ["in use", "good"], inactive: ["removed", "neutral"] },
  heading: (r) => r.location, subtitle: (r) => `${w(r.kind)}, ${w(r.zone)}`,
  sections: (r) => [["Station", [["Checked every", r.check_days ? `${r.check_days} days` : null]]]],
  steps: [
    { action: "check", label: "Record a check", primary: true, noVersion: true, done: "Check recorded.", when: (c) => c.rec.active && c.can("em.record"),
      fields: [{ key: "activity", label: "Activity", type: "select", options: [["none", "None"], ["low", "Low"], ["high", "High"]] },
               { key: "count", label: "Count", type: "number", optional: true },
               { key: "action", label: "Action taken", type: "text", optional: true, hint: "Needed for high activity." },
               { key: "contractor_id", label: "Pest control contractor", type: "lookup", lookup: "eng_contractors", byId: true, optional: true }, { key: "report_ref", label: "Service report", type: "text", optional: true }] },
    { action: "plan", label: "Change the interval", done: "Interval changed.", when: (c) => c.rec.active && c.can("em.manage"),
      fields: [{ key: "check_days", label: "Check every (days)", type: "number", optional: true, initial: (r) => str(r?.check_days) }, { ...areaField(), initial: (r) => str(r?.area_id) }, reason] },
    { action: "active", label: "Remove the station", fixed: { active: false }, done: "Station removed.", fields: [reason], when: (c) => c.rec.active && c.can("em.manage") },
  ],
  children: [{ key: "checks", title: "Checks", columns: [["Checked", (x, tz) => formatDateTime(x.checked_at, tz)], ["Activity", (x) => w(x.activity)],
    ["Count", (x) => (x.count ?? "—")], ["Action", (x) => x.action ?? ""], ["By", (x) => <>{x.checked_by_name}{x.contractor_name && <div className="hint">{x.contractor_name}{x.report_ref ? `, ${x.report_ref}` : ""}</div>}</>]] }],
};

const waste: KindSpec = {
  base: E, plural: "Waste", lateLabel: "certificate missing", intro: "Waste from storage to disposal: hazardous, pharmaceutical, biological and controlled-drug waste leaves with its consignment note and is closed with the destruction certificate.",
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
      fields: [{ key: "contractor_id", label: "Contractor in the supplier register", type: "lookup", lookup: "eng_contractors", byId: true, optional: true, hint: "Approved suppliers. Their name is written on the record." },
               { key: "contractor", label: "Licensed contractor", type: "text", showIf: (v) => !v.contractor_id },
               { key: "consignment_note", label: "Consignment note", type: "text", optional: true, hint: "Needed for all but general and recyclable waste." }] },
    { action: "close", label: "Record the certificate", primary: true, done: "Waste record closed.", when: (c) => c.rec.status === "handed_over" && c.can("waste.manage"),
      fields: [{ key: "certificate_ref", label: "Destruction or disposal certificate", type: "text", optional: true }] },
  ],
};

export const ENG: Record<string, KindSpec> = { assets, calibrations, qualifications, work_orders: workOrders, points, cleanings, stations, waste, ...ENG_RECORDS };
