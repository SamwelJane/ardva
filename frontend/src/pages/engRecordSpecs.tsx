// Areas, reference standards, impact assessments and permits to work, for the shared record page; and the fields and
// tables that several engineering records have.
import { ConditionChip, LEVEL, words } from "../lib/engWords";
import { formatDate } from "../lib/dates";
import { Link } from "../lib/router";
import { formatDateTime } from "../lib/useApi";
import type { ChildSpec, FieldSpec, KindSpec, Rec, StepSpec } from "./qualitySpecs";

const E = { api: "/api/v1/engineering", page: "/engineering", list: "/modules/engineering" };
const w = (s: unknown) => (s === null || s === undefined ? "" : String(s).replace(/_/g, " "));
const n = (v: unknown) => (v === null || v === undefined ? "" : String(Number(v)));
const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const today = () => new Date().toISOString().slice(0, 10);
const inDays = (days: number) => new Date(Date.now() + days * 86400000).toISOString().slice(0, 10);
const local = (hours = 0) => { const d = new Date(Date.now() + hours * 3600000); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };
const reason: FieldSpec = { key: "reason", label: "Reason", type: "textarea" };

export const assetField = (label = "Asset number", key = "asset_number"): FieldSpec => ({ key, label, type: "lookup", lookup: "eng_assets", free: true });
export const areaField = (label = "Registered area", key = "area_id"): FieldSpec => ({ key, label, type: "lookup", lookup: "eng_areas", byId: true, optional: true });
export const endStep = (action: string, label: string, done: string): StepSpec => ({ action, label, done, noVersion: true, fields: [reason], when: () => true, rowWhen: (c) => c.can("asset.manage") && c.rec.status !== "retired" });

const ROLES: [string, string][] = [["procedure", "Procedure"], ["manual", "Manual"], ["drawing", "Drawing"], ["specification", "Specification"], ["protocol", "Protocol"], ["report", "Report"], ["other", "Other"]];
const linkDocument: StepSpec = {
  action: "link_document", label: "Link a document", done: "Document linked.", noVersion: true, when: (c) => c.on("documents") && c.can("asset.manage") && c.rec.status !== "retired",
  explain: () => "The document stays in document management. Here it always opens in the version in force.",
  fields: [{ key: "document_id", label: "Document", type: "lookup", lookup: "eng_documents", byId: true, hint: "Documents with a version in force." }, { key: "role", label: "It is a", type: "select", options: ROLES, initial: () => "procedure" }],
};
export const linkedDocuments: ChildSpec = {
  key: "documents", title: "Documents", add: linkDocument, rowSteps: [endStep("unlink_document", "Unlink", "Document unlinked.")],
  columns: [["Document", (d) => <Link to={`/documents/${d.document_id}`}>{d.number} {d.title}</Link>], ["Kind", (d) => w(d.role)],
            ["In force", (d) => (d.version_no ? <>version {d.version_no}{d.effective_at && <div className="hint">since {formatDate(String(d.effective_at).slice(0, 10))}</div>}</> : <span className="chip chip-bad">no version in force</span>)]],
};

// ---- areas ---------------------------------------------------------------------------------------------------
const GRADES: [string, string][] = [["A", "Grade A"], ["B", "Grade B"], ["C", "Grade C"], ["D", "Grade D"], ["CNC", "Controlled, not classified"]];
const areaMore = (change: boolean): FieldSpec[] => [
  { key: "grade", label: "Cleanroom grade", type: "select", options: GRADES, optional: true, initial: (r) => (change ? str(r?.grade) : "") },
  { key: "purpose", label: "Used for", type: "text", optional: true, initial: (r) => (change ? str(r?.purpose) : "") },
  { key: "department_id", label: "Department", type: "department", optional: true, initial: (r) => (change ? str(r?.department_id) : "") },
];
const areas: KindSpec = {
  base: E, plural: "Areas", intro: "Sites, buildings, floors and rooms, one inside the other. Assets, monitoring points and pest control stations stand in an area, so a room shows everything in it.",
  createLabel: "Add an area", createPermission: "asset.manage", searchHint: "Code or name", openLabel: "In use only",
  create: [
    { key: "code", label: "Code", type: "text", hint: "As on the drawing or the door, e.g. B1-R12" }, { key: "name", label: "Name", type: "text" },
    { key: "kind", label: "Kind", type: "select", options: [["site", "Site"], ["building", "Building"], ["floor", "Floor"], ["room", "Room"]] },
    { ...areaField("Inside", "parent_id"), optional: false, showIf: (v) => Boolean(v.kind) && v.kind !== "site" }, ...areaMore(false),
  ],
  columns: [["Area", (r) => <>{r.name}<div className="hint">{r.path}</div></>], ["Kind", (r) => w(r.kind)], ["Grade", (r) => r.grade ?? "—"],
            ["Assets", (r) => <>{r.assets}{Number(r.assets_not_fit) > 0 && <span className="chip chip-bad">{r.assets_not_fit} not fit</span>}</>]],
  views: [{ key: "not_fit", label: "with assets not fit", test: (r) => Number(r.assets_not_fit) > 0 }],
  status: { active: ["in use", "good"], inactive: ["not in use", "neutral"] },
  heading: (r) => r.name, subtitle: (r) => r.path,
  sections: (r) => [["Area", [["Kind", w(r.kind)], ["Inside", r.parent_id ? <Link to={`/engineering/areas/${r.parent_id}`}>{r.parent_code} {r.parent_name}</Link> : null], ["Cleanroom grade", r.grade], ["Used for", r.purpose],
    ["Department", r.department_name], ["Registered by", r.created_by_name]]]],
  steps: [
    { action: "update", label: "Change", done: "Area changed.", when: (c) => c.can("asset.manage"),
      fieldsFor: (r) => [{ key: "name", label: "Name", type: "text", initial: (x) => str(x?.name) }, ...(r.kind === "site" ? [] : [{ ...areaField("Inside", "parent_id"), optional: false, initial: (x?: Rec) => str(x?.parent_id) }]), ...areaMore(true), reason],
      lookups: [areaField(), ...areaMore(true)] },
    { action: "active", label: "Take out of use", fixed: { active: false }, done: "Area taken out of use.", fields: [reason], when: (c) => c.rec.active && c.can("asset.manage") },
    { action: "active", label: "Use again", fixed: { active: true }, done: "Area back in use.", fields: [reason], when: (c) => !c.rec.active && c.can("asset.manage") },
  ],
  children: [
    { key: "inside", title: "Areas inside", columns: [["Area", (x) => <Link to={`/engineering/areas/${x.id}`}>{x.number}</Link>], ["Name", (x) => x.name], ["Kind", (x) => w(x.kind)], ["Grade", (x) => x.grade ?? "—"], ["Assets", (x) => String(x.assets)]] },
    { key: "assets", title: "Assets here", columns: [["Asset", (x) => <Link to={`/engineering/assets/${x.id}`}>{x.number}</Link>], ["Name", (x) => x.name], ["Area", (x) => x.area_code], ["Condition", (x) => <ConditionChip code={x.condition} />], ["Why", (x) => words(x.blocks, "blocks")]] },
    { key: "points", title: "Monitoring points", columns: [["Point", (x) => <Link to={`/engineering/points/${x.id}`}>{x.number}</Link>], ["Measured", (x) => x.name],
      ["Latest reading", (x) => (x.sampled_at ? <>{n(x.value)} {x.unit} <span className={`chip chip-${LEVEL[x.level]?.[1]}`}>{LEVEL[x.level]?.[0]}</span></> : "none")], ["Taken", (x, tz) => (x.sampled_at ? formatDateTime(x.sampled_at, tz) : "—")]] },
    linkedDocuments,
  ],
};

// ---- reference standards ---------------------------------------------------------------------------------------
const standards: KindSpec = {
  base: E, plural: "Reference standards", intro: "The standards that calibrations are made against, each with its certificates and what they are traceable to. A calibration can name a standard only if its certificate covered that day.",
  createLabel: "Register a standard", createPermission: "asset.manage", searchHint: "Number or name", openLabel: "In use only", lateLabel: "certificate expired",
  create: [{ key: "name", label: "Name", type: "text", hint: "e.g. Weight set E2" }, { key: "measures", label: "Measures", type: "text", hint: "e.g. mass" }, { key: "serial_no", label: "Serial number", type: "text", optional: true },
           { key: "range_text", label: "Range", type: "text", optional: true, hint: "e.g. 1 g to 5 kg" }],
  columns: [["Standard", (r) => <>{r.name}<div className="hint">{r.measures}</div></>], ["Certificate valid until", (r) => r.valid_until ?? "no certificate"]],
  views: [{ key: "expiring", label: "ends within 30 days", test: (r) => r.status !== "withdrawn" && (!r.valid_until || r.valid_until <= inDays(30)) }],
  status: { active: ["certificate valid", "good"], expired: ["no valid certificate", "bad"], withdrawn: ["withdrawn", "neutral"] },
  heading: (r) => r.name, subtitle: (r) => r.measures,
  banner: (r) => (r.status === "expired" ? "No valid certificate: no calibration can name this standard until a new one is recorded." : null),
  sections: (r) => [["Standard", [["Measures", r.measures], ["Range", r.range_text], ["Serial number", r.serial_no], ["Certificate valid until", r.valid_until], ["Status reason", r.status_reason], ["Registered by", r.created_by_name]]]],
  steps: [
    { action: "status", label: "Withdraw", fixed: { status: "withdrawn" }, done: "Standard withdrawn.", fields: [reason], when: (c) => c.rec.stored_status === "active" && c.can("asset.manage") },
    { action: "status", label: "Use again", fixed: { status: "active" }, done: "Standard back in use.", fields: [reason], when: (c) => c.rec.stored_status === "withdrawn" && c.can("asset.manage") },
  ],
  children: [
    { key: "certificates", title: "Certificates", columns: [["Certificate", (x) => x.certificate_no], ["Issued by", (x) => x.issued_by], ["Traceable to", (x) => x.traceable_to], ["Uncertainty", (x) => x.uncertainty ?? "—"],
        ["Calibrated", (x) => x.calibrated_on], ["Valid until", (x) => <>{x.valid_until}{x.valid_until < today() && <span className="chip chip-neutral">ended</span>}</>], ["Recorded by", (x) => x.recorded_by_name]],
      add: { action: "add_certificate", label: "Record a certificate", done: "Certificate recorded.", noVersion: true, when: (c) => c.rec.stored_status === "active" && (c.can("asset.manage") || c.can("calibration.review")),
             fields: [{ key: "certificate_no", label: "Certificate number", type: "text" }, { key: "issued_by", label: "Issued by", type: "text", hint: "The calibration laboratory" }, { key: "traceable_to", label: "Traceable to", type: "text", hint: "The national or international standard the certificate names" },
                      { key: "uncertainty", label: "Uncertainty", type: "text", optional: true }, { key: "calibrated_on", label: "Calibrated on", type: "date" }, { key: "valid_until", label: "Valid until", type: "date" }] } },
    { key: "used", title: "Used in calibrations", columns: [["Calibration", (x) => <Link to={`/engineering/calibrations/${x.id}`}>{x.number}</Link>], ["Asset", (x) => <Link to={`/engineering/assets/${x.asset_id}`}>{x.asset_number} {x.asset_name}</Link>],
      ["Done", (x) => x.performed_on], ["As found", (x) => (x.result === "pass" ? "within tolerance" : <span className="chip chip-bad">out of tolerance</span>)], ["Review", (x) => w(x.status)]] },
  ],
};

// ---- impact assessments -------------------------------------------------------------------------------------------
const SOURCE: Record<string, string> = { calibration: "failed calibration", work: "work that affects GMP", modification: "modification", move: "move to another area", other: "other event" };
const CONCLUSIONS: [string, string][] = [["no_effect", "No effect on the qualified state"], ["recalibrate", "Calibrate again"], ["requalify", "Requalify"], ["both", "Calibrate again and requalify"]];
const conclusion = (v: unknown) => CONCLUSIONS.find(([k]) => k === v)?.[1] ?? "—";
const impacts: KindSpec = {
  base: E, plural: "Impact assessments", intro: "What a failed calibration, work that affects GMP or a move means for the qualified state and for product already made. The system opens one by itself; validation assesses it and QA closes it with a signature.",
  createLabel: "Ask for an assessment", createPermission: "qualification.manage", searchHint: "Number or asset", openLabel: "Not closed only", lateLabel: "open for more than 5 days",
  create: [assetField(), { key: "event_on", label: "Happened on", type: "date", initial: today }, { key: "description", label: "What happened", type: "textarea" },
           { key: "blocks_use", label: "Must the asset stand still until this is closed?", type: "bool" }],
  columns: [["Asset", (r) => <>{r.asset_name}<div className="hint">{r.asset_number}</div></>], ["Because of", (r) => <>{SOURCE[r.source] ?? w(r.source)}{r.source_ref && <div className="hint">{r.source_ref}</div>}</>], ["Happened", (r) => r.event_on],
            ["Conclusion", (r) => (r.conclusion ? conclusion(r.conclusion) : "—")]],
  status: { open: ["to assess", "warn"], assessed: ["to close", "info"], closed: ["closed", "good"] },
  flags: (r) => (r.status !== "closed" && r.blocks_use ? ["asset stands still"] : []),
  heading: (r) => `${r.asset_number} ${r.asset_name}`, subtitle: (r, tz) => `${SOURCE[r.source] ?? w(r.source)}, opened ${formatDateTime(r.raised_at, tz)}`,
  banner: (r) => (r.status === "open" && r.return_reason ? `Returned by QA: ${r.return_reason}`
    : r.recalibration_open || r.requalification_open ? `Closed, but the asset stays not fit for use until it is ${[r.recalibration_open && "calibrated again", r.requalification_open && "requalified"].filter(Boolean).join(" and ")} and that is approved.` : null),
  links: (c) => [c.rec.asset_id && { to: `/engineering/assets/${c.rec.asset_id}`, label: `Open ${c.rec.asset_number}` }, c.can("deviation.report") && c.on("quality") && c.rec.status !== "closed" && { to: "/modules/quality?new=1", label: "Report a deviation" }],
  sections: (r) => [
    ["What happened", [["Event", r.description], ["Because of", r.source_ref], ["Date", r.event_on], ["Product to look at", r.affected_from ? `made since ${formatDate(r.affected_from)}, the last good calibration` : null], ["Asset stands still until closed", r.blocks_use ? "Yes" : "No"]]],
    ["Assessment", [["Assessment", r.assessment], ["Conclusion", r.conclusion ? conclusion(r.conclusion) : null], ["Batches affected", (r.batches ?? []).join(", ")], ["Deviation", r.deviation_ref], ["Assessed by", r.assessed_by_name], ["Closed by", r.closed_by_name]]],
  ],
  steps: [
    { action: "assess", label: "Assess the impact", primary: true, done: "Impact assessed; QA closes it.", when: (c) => c.rec.status === "open" && c.can("qualification.manage"),
      fields: [{ key: "assessment", label: "Effect on the qualified state and on product", type: "textarea", initial: (r) => str(r?.assessment) }, { key: "conclusion", label: "Conclusion", type: "select", options: CONCLUSIONS },
               { key: "batches", label: "Batches affected", type: "list", optional: true, hint: "Batch numbers with commas between them. They are assessed in the deviation." }, { key: "deviation_ref", label: "Deviation number", type: "text", optional: true, hint: "Needed when a batch is affected.", initial: (r) => str(r?.deviation_ref) }] },
    { action: "close", label: "Close", primary: true, sign: "Approved", done: "Impact assessment closed.", summary: (r) => `You agree with the assessment of ${r.asset_number}. Conclusion: ${conclusion(r.conclusion).toLowerCase()}.`,
      when: (c) => c.rec.status === "assessed" && c.can("qualification.approve") && c.rec.assessed_by !== c.me },
    { action: "return", label: "Return", done: "Assessment returned.", fields: [reason], when: (c) => c.rec.status === "assessed" && c.can("qualification.approve") && c.rec.assessed_by !== c.me },
  ],
  children: [{ key: "batches_made", title: "Batches made in this time", columns: [["Batch", (x) => <Link to={`/production/batches/${x.id}`}>{x.number}</Link>], ["Product", (x) => x.product], ["Status", (x) => w(x.status)],
    ["Started", (x, tz) => (x.started_at ? formatDateTime(x.started_at, tz) : "—")]] }],
  extra: (r, ch) => (ch.batches_made?.length && r.status !== "closed" ? <p className="hint">The list of batches holds every batch made in this time. Batch records do not name the equipment, so the assessor decides which of them used {r.asset_number}.</p> : null),
  signatureLabel: () => "Closed for QA",
};

// ---- permits to work --------------------------------------------------------------------------------------------------
const PERMIT_KINDS: [string, string][] = [["isolation", "Isolation, lockout and tagout"], ["electrical", "Electrical work"], ["hot_work", "Hot work"], ["confined_space", "Confined space"], ["height", "Work at height"], ["chemical", "Chemicals or gases"], ["other", "Other"]];
const permitKind = (v: unknown) => PERMIT_KINDS.find(([k]) => k === v)?.[1] ?? w(v);
const permits: KindSpec = {
  base: E, plural: "Permits to work", intro: "Permission for dangerous work on a work order: the hazards, the precautions and each point that is isolated and locked. Someone other than who asked issues it with a signature, and closes it when people, tools and locks are clear.",
  createLabel: "Ask for a permit", createPermission: "maintenance.perform", searchHint: "Permit, work order or asset", openLabel: "Open only", lateLabel: "time is over",
  create: [
    { key: "work_order_number", step: "The work", label: "Work order", type: "lookup", lookup: "eng_work_orders", free: true }, { key: "kind", label: "Kind of work", type: "select", options: PERMIT_KINDS },
    { key: "valid_from", label: "From", type: "datetime", initial: () => local() }, { key: "valid_to", label: "To", type: "datetime", initial: () => local(8), hint: "At most 7 days." },
    { key: "hazards", step: "Safety", label: "Hazards", type: "textarea" }, { key: "precautions", label: "Precautions", type: "textarea" },
    { key: "isolations", label: "Isolation points", type: "rows", optional: true, addLabel: "Add a point", itemLabel: "Point", hint: "Every source of energy that is isolated. Needed for isolation, lockout and tagout.",
      columns: [{ key: "point", label: "What is isolated", type: "text", hint: "e.g. main switch QF1" }, { key: "method", label: "How", type: "text", hint: "e.g. switched off, locked and tagged" }, { key: "lock", label: "Lock or tag number", type: "text", optional: true }] },
  ],
  columns: [["Work", (r) => <>{permitKind(r.kind)}<div className="hint">{r.work_number} · {r.asset_number} {r.asset_name}</div></>], ["Where", (r) => r.location], ["Until", (r, tz) => formatDateTime(r.valid_to, tz)], ["Asked by", (r) => r.requested_by_name]],
  status: { requested: ["to issue", "warn"], issued: ["issued", "info"], refused: ["refused", "neutral"], closed: ["closed", "good"] },
  flags: (r) => (r.overdue ? ["time is over"] : []),
  heading: (r) => `${permitKind(r.kind)} on ${r.asset_number}`, subtitle: (r, tz) => `Asked for by ${r.requested_by_name} ${formatDateTime(r.requested_at, tz)}`,
  banner: (r) => (r.overdue ? "The time of this permit is over: stop the work, make the place safe and close the permit." : null),
  links: (c) => [c.rec.work_order_id && { to: `/engineering/work_orders/${c.rec.work_order_id}`, label: `Open ${c.rec.work_number}` }],
  sections: (r, tz) => [["Permit", [["Work order", `${r.work_number}: ${r.work_description}`], ["Where", r.location], ["From", formatDateTime(r.valid_from, tz)], ["To", formatDateTime(r.valid_to, tz)], ["Hazards", r.hazards], ["Precautions", r.precautions],
    [r.status === "refused" ? "Refused by" : "Issued by", r.issued_by_name], ["Refused because", r.refuse_reason], ["Closed by", r.closed_by_name], ["How the place was left", r.close_note]]]],
  steps: [
    { action: "issue", label: "Issue", primary: true, sign: "Approved", done: "Permit issued.", when: (c) => c.rec.status === "requested" && c.can("permit.issue") && c.rec.requested_by !== c.me,
      summary: (r) => `You checked the place, the precautions and every isolation point of ${r.number}, and allow the work.` },
    { action: "refuse", label: "Refuse", done: "Permit refused.", fields: [reason], when: (c) => c.rec.status === "requested" && c.can("permit.issue") && c.rec.requested_by !== c.me },
    { action: "close", label: "Close", primary: true, done: "Permit closed.", when: (c) => c.rec.status === "issued" && c.can("permit.issue") && c.rec.requested_by !== c.me,
      fields: [{ key: "all_clear", label: "Are all people, tools and locks clear?", type: "bool" }, { key: "close_note", label: "How the place was left", type: "textarea" }] },
  ],
  children: [{ key: "isolations", title: "Isolation points", columns: [["No.", (x) => x.seq], ["Point", (x) => x.point], ["How", (x) => x.method], ["Lock or tag", (x) => x.lock || "—"]] }],
  signatureLabel: () => "Permit issued",
};

export const ENG_RECORDS: Record<string, KindSpec> = { areas, standards, impacts, permits };
