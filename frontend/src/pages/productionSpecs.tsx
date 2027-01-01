// Production orders, master records, batches, specifications, samples and reagents for the shared record page. What a step or a test asks
// for comes from the approved master record or specification; the server and the database check every rule again.
import { Files } from "../components/Files";
import { formatDate } from "../lib/dates";
import { Link } from "../lib/router";
import { formatDateTime } from "../lib/useApi";
import type { ChildSpec, FieldSpec, KindSpec, Rec, StepSpec } from "./qualitySpecs";

export const P = { api: "/api/v1/production", page: "/production", list: "/modules/production" };
const w = (s: unknown) => (s === null || s === undefined ? "" : String(s).replace(/_/g, " "));
const n = (v: unknown) => (v === null || v === undefined || v === "" ? "" : String(Number(v)));
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const day = (v: unknown) => (v ? formatDate(String(v)) : "");
const today = () => new Date().toISOString().slice(0, 10);
const reason: FieldSpec = { key: "reason", label: "Reason", type: "textarea" };
export const range = (min: unknown, max: unknown, unit?: unknown) => {
  const has = (v: unknown) => v !== null && v !== undefined && v !== "", u = unit ? ` ${unit}` : "";
  return has(min) && has(max) ? `${n(min)} to ${n(max)}${u}` : has(min) ? `at least ${n(min)}${u}` : has(max) ? `at most ${n(max)}${u}` : "";
};
const PRIORITY: [string, string][] = [["low", "Low"], ["normal", "Normal"], ["high", "High"], ["urgent", "Urgent"]];
const priority: FieldSpec = { key: "priority", label: "Priority", type: "select", options: PRIORITY, initial: (r) => String(r?.priority ?? "normal") };
const hurry = (r: Rec) => (["high", "urgent"].includes(r.priority) ? <span className={`chip chip-${r.priority === "urgent" ? "bad" : "warn"}`}>{r.priority}</span> : null);
const bad = (text: string) => <span className="chip chip-bad">{text}</span>, warn = (text: string) => <span className="chip chip-warn">{text}</span>;
const asset = (label: string, list: "equipment" | "instruments" | "lines", key = "asset_id"): FieldSpec => ({ key, label, type: "lookup", lookup: `production/${list}`, byId: true, optional: true });
const child = (step: Omit<StepSpec, "when"> & { when?: StepSpec["when"] }): StepSpec => ({ when: () => true, noVersion: true, ...step });

/** Controlled documents in force for a master record, specification or method. */
export const documentsChild = (may: boolean): ChildSpec => ({
  key: "documents", title: "Procedures",
  columns: [["Document", (d) => <Link to={`/documents/${d.document_id}`}>{d.number} {d.title}</Link>],
            ["Version", (d) => (d.version_no ? <>{d.version_no}<div className="hint">in force since {day(d.effective_at?.slice(0, 10))}</div></> : bad("no version in force"))]],
  ...(may ? {
    add: child({ action: "link_document", label: "Link a document", done: "Document linked.", when: (c) => c.can("production.settings") && c.on("documents") && c.rec.status !== "retired",
                 fields: [{ key: "document_id", label: "Document", type: "lookup", lookup: "production/documents" }] }),
    rowSteps: [child({ action: "unlink_document", label: "Unlink", done: "Link ended; the document itself did not change.", fields: [reason], rowWhen: (c) => c.can("production.settings") })] } : {}),
});

// ---- production orders ---------------------------------------------------------------------------------
const planFields: FieldSpec[] = [
  { key: "planned_start", label: "First day", type: "date", optional: true, initial: (r) => r?.planned_start ?? "" }, { key: "planned_end", label: "Last day", type: "date", optional: true, initial: (r) => r?.planned_end ?? "" },
  { ...asset("Line or room", "lines", "line_id"), initial: (r) => r?.line_id ?? "", hint: "From the engineering register." },
  { key: "assigned_to", label: "Responsible", type: "person", optional: true, initial: (r) => r?.assigned_to ?? "" },
];
export const orders: KindSpec = {
  base: P, plural: "Production orders", intro: "What is to be made, how much and by when. Someone other than the author approves an order; its batches are made to the approved master record.",
  createLabel: "Write an order", createPermission: "plan.manage", searchHint: "Order, product or reference",
  create: [{ key: "mbr_code", label: "Product (master record)", type: "lookup", lookup: "production/mbrs" }, { key: "quantity", label: "Quantity to make", type: "number" },
           { key: "due_on", label: "Needed by", type: "date" }, priority, { key: "reference", label: "Reference (sales order, forecast)", type: "text", optional: true }],
  columns: [["Product", (r) => <>{r.product} {hurry(r)}<div className="hint">{r.reference || r.mbr_code}</div></>], ["Needed by", (r) => day(r.due_on)], ["Quantity", (r) => `${n(r.quantity)} ${r.unit}`],
            ["In batches", (r) => `${n(r.planned) || 0} ${r.unit}`], ["Released", (r) => `${n(r.released) || 0} ${r.unit}`]],
  status: { draft: ["to approve", "warn"], approved: ["open", "info"], closed: ["closed", "good"], cancelled: ["cancelled", "neutral"] },
  flags: (r) => (r.overdue ? ["late"] : []),
  heading: (r) => r.product, subtitle: (r, tz) => `Written by ${r.created_by_name}, ${formatDateTime(r.created_at, tz)}`,
  sections: (r, tz) => [["Order", [["Master record", r.mbr_code], ["Quantity", `${n(r.quantity)} ${r.unit}`], ["Needed by", day(r.due_on)], ["Priority", cap(r.priority)], ["Reference", r.reference],
    ["In batches", `${n(r.planned) || 0} ${r.unit}`], ["Released", `${n(r.released) || 0} ${r.unit}`],
    ["Still to plan", Number(r.quantity) > Number(r.planned) && r.status === "approved" ? `${n(Number(r.quantity) - Number(r.planned))} ${r.unit}` : null],
    ["Approved by", r.approved_by_name ? `${r.approved_by_name}, ${formatDateTime(r.approved_at, tz)}` : null], ["Closing note", r.note]]]],
  steps: [
    { action: "approve", label: "Approve", primary: true, done: "Order approved; batches can be planned.", when: (c) => c.rec.status === "draft" && c.can("plan.approve") && c.rec.created_by !== c.me },
    { action: "close", label: "Close", done: "Order closed.", when: (c) => c.rec.status === "approved" && c.can("plan.manage") && (c.children.batches ?? []).length > 0 && (c.children.batches ?? []).every((b) => ["released", "rejected"].includes(b.status)),
      fields: [{ key: "note", label: "What was made against the order", type: "textarea" }] },
    { action: "change", label: "Change", done: "Order changed.", when: (c) => ["draft", "approved"].includes(c.rec.status) && c.can("plan.manage"),
      fields: [{ key: "due_on", label: "Needed by", type: "date", initial: (r) => r?.due_on ?? "" }, priority, { key: "reference", label: "Reference", type: "text", optional: true, initial: (r) => r?.reference ?? "" }, reason] },
    { action: "cancel", label: "Cancel the order", done: "Order cancelled.", fields: [reason], when: (c) => ["draft", "approved"].includes(c.rec.status) && c.can("plan.manage") && !(c.children.batches ?? []).length },
  ],
  children: [{ key: "batches", title: "Batches", columns: [["Batch", (b) => <Link to={`/production/batches/${b.id}`}>{b.number}</Link>], ["Quantity", (b) => n(b.planned_qty)], ["Yield", (b) => n(b.yield_qty) || "—"],
      ["Planned", (b) => (b.planned_start ? `${day(b.planned_start)} to ${day(b.planned_end)}` : "not planned")], ["Status", (b) => w(b.status)]],
    add: child({ action: "batch", label: "Add a batch", done: "Batch added to the order.", when: (c) => c.rec.status === "approved" && (c.can("plan.manage") || c.can("batch.execute")),
      fields: [{ key: "planned_qty", label: "Planned quantity", type: "number", initial: (r) => n(Math.max(Number(r?.quantity ?? 0) - Number(r?.planned ?? 0), 0)) }, ...planFields],
      post: (rec, _row, body) => [`${P.api}/batches`, { ...body, mbr_code: rec.mbr_code, order_id: rec.id }] }) }],
};

// ---- master batch records ----------------------------------------------------------------------------------
const stepColumns: FieldSpec[] = [
  { key: "instruction", label: "Instruction", type: "text" },
  { key: "kind", label: "Kind", type: "select", options: [["check", "Check"], ["value", "Value with limits"], ["material", "Dispense a material"]], initial: () => "check" },
  { key: "stage", label: "Stage", type: "text", optional: true, hint: "e.g. Dispensing, Granulation, Compression" },
  { key: "unit", label: "Unit", type: "text", optional: true, showIf: (v) => v.kind !== "check" },
  { key: "min", label: "Lower limit", type: "number", optional: true, showIf: (v) => v.kind === "value" },
  { key: "max", label: "Upper limit", type: "number", optional: true, showIf: (v) => v.kind === "value" },
  { key: "readings", label: "In-process readings at least", type: "number", optional: true, showIf: (v) => v.kind === "value", hint: "Empty: one value. A number: repeated readings, whose mean is recorded." },
  { key: "every_minutes", label: "A reading every (minutes)", type: "number", optional: true, showIf: (v) => v.kind === "value" && !!v.readings },
  { key: "material_code", label: "Material code", type: "text", showIf: (v) => v.kind === "material" },
  { key: "qty", label: "Quantity", type: "number", optional: true, showIf: (v) => v.kind === "material", hint: "For the batch size above. A smaller or larger batch is scaled." },
  { key: "tolerance", label: "Tolerance (± %)", type: "number", optional: true, showIf: (v) => v.kind === "material" && !!v.qty },
  { key: "equipment", label: "Equipment to name", type: "text", optional: true, hint: "e.g. Tablet press. Asked for when the step is recorded." },
  { key: "critical", label: "Critical: verified by a second person", type: "check", optional: true, showIf: (v) => v.kind !== "material" },
];
const mbrRequired = (s: Rec) => (s.kind === "material" ? `${s.material_code} ${n(s.qty)} ${s.unit ?? ""}${s.tolerance ? ` ± ${n(s.tolerance)} %` : ""}`
  : range(s.min, s.max, s.unit) ? `${range(s.min, s.max, s.unit)}${s.readings ? `; ${s.readings} readings${s.every_minutes ? `, one every ${s.every_minutes} min` : ""}` : ""}` : "done as written");

export const mbrs: KindSpec = {
  base: P, plural: "Master batch records", intro: "How each product is made: approved versions; each batch record is copied from the approved one.",
  createLabel: "Write a master record", createPermission: "mbr.author", searchHint: "Code or product", openLabel: "Hide retired",
  create: [{ key: "code", label: "Code", type: "text", step: "Product", hint: "A new version is made when the code exists." }, { key: "product", label: "Product", type: "text" },
           { key: "kind", label: "For", type: "select", options: [["manufacturing", "Manufacturing (bulk)"], ["packaging", "Packaging of a bulk batch"]], initial: () => "manufacturing" },
           { key: "batch_size", label: "Batch size", type: "number" }, { key: "unit", label: "Unit", type: "text", initial: () => "packs" },
           { key: "steps", label: "Steps", type: "rows", step: "Steps", columns: stepColumns, addLabel: "Add a step", itemLabel: "Step", hint: "Dispensing steps are always verified by a second person." },
           { key: "yield_min_pct", label: "Lowest yield (%)", type: "number", step: "Yield and release", optional: true, hint: "Of the planned quantity. Outside the limits a deviation is needed." }, { key: "yield_max_pct", label: "Highest yield (%)", type: "number", optional: true },
           { key: "spec_code", label: "Specification for release", type: "lookup", lookup: "production/specs", optional: true, hint: "A batch is released only on an approved sample tested to it." },
           { key: "reconcile", label: "Items to reconcile", type: "rows", optional: true, itemLabel: "Item", addLabel: "Add an item", hint: "Bulk, labels, cartons: issued against used, sampled, returned and destroyed.",
             columns: [{ key: "item", label: "Item", type: "text" }, { key: "unit", label: "Unit", type: "text" }, { key: "limit_pct", label: "Largest difference (%)", type: "number", optional: true }] }],
  columns: [["Product", (r) => <>{r.product}{r.kind === "packaging" && <div className="hint">packaging</div>}</>], ["Batch size", (r) => `${n(r.batch_size)} ${r.unit}`], ["Steps", (r) => r.steps_count]],
  status: { draft: ["draft", "warn"], approved: ["approved", "good"], retired: ["retired", "neutral"] },
  heading: (r) => r.product, subtitle: (r) => `Written by ${r.author_name}`,
  sections: (r) => [["Master record", [["For", w(r.kind)], ["Batch size", `${n(r.batch_size)} ${r.unit}`], ["Yield limits", range(r.yield_min_pct, r.yield_max_pct, "%")], ["Specification for release", r.spec_code],
    ["To reconcile", (r.reconcile ?? []).map((x: Rec) => `${x.item} (${x.unit}${x.limit_pct !== undefined ? `, at most ${n(x.limit_pct)} %` : ""})`).join(", ")], ["Approved by", r.approved_by_name]]]],
  steps: [{ action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Approved; the previous version is retired.",
            summary: (r) => `You approve ${r.number}: batches of ${r.product} are made to it from now on.`,
            when: (c) => c.rec.status === "draft" && c.can("mbr.approve") && c.rec.author_id !== c.me }],
  children: [{ key: "steps", title: "Steps", columns: [["No.", (s) => s.seq], ["Stage", (s) => s.stage ?? ""], ["Instruction", (s) => <>{s.instruction}{s.critical && warn("critical")}{s.equipment && <div className="hint">on: {s.equipment}</div>}</>],
    ["Kind", (s) => w(s.kind)], ["Required", mbrRequired]] }, documentsChild(true)],
  signatureLabel: () => "Approved",
};

// ---- batches ---------------------------------------------------------------------------------------------------
const deviationField: FieldSpec = { key: "deviation_ref", label: "Deviation number", type: "text", optional: true, hint: "Needed when the value is outside the limits." };
const weightFields = (unit: unknown): FieldSpec[] => [
  { key: "gross", label: `Gross weight${unit ? ` (${unit})` : ""}`, type: "number", optional: true, hint: "With the tare, instead of the net quantity." }, { key: "tare", label: `Tare${unit ? ` (${unit})` : ""}`, type: "number", optional: true },
  asset("Balance", "equipment")];
const recordFields = (r: Rec): FieldSpec[] => {
  const weighed = Number(r.dispensed ?? 0) > 0, unit = r.unit ? ` (${r.unit})` : "";
  return [
    ...(r.kind === "check" ? [{ key: "confirmed", label: "Done as written", type: "check" as const }] : []),
    ...(r.kind === "value" && !r.readings ? [{ key: "value", label: `Value${unit}`, type: "number" as const, hint: range(r.min_value, r.max_value) ? `Limits ${range(r.min_value, r.max_value)}` : undefined }] : []),
    ...(r.kind === "material" ? [
      { key: "value", label: `Quantity dispensed${unit}`, type: "number" as const, optional: true,
        hint: [r.target_qty ? `Target ${n(r.target_qty)}` : "", weighed ? `${n(r.dispensed)} weighed so far: leave this and the lot empty if that is all of it` : ""].filter(Boolean).join(". ") || undefined },
      { key: "lot_number", label: `Lot of ${r.material_code}`, type: "text" as const, optional: weighed }, ...weightFields(r.unit)] : []),
    ...(r.kind !== "material" && r.equipment ? [{ ...asset(r.equipment, "equipment"), hint: "Named by the master record." }] : []),
    deviationField, { key: "comment", label: "Comment", type: "text", optional: true },
  ];
};
const nextStep = (c: { children: Record<string, Rec[]> }, s: Rec) => s.status === "pending" && !(c.children.steps ?? []).some((p) => p.seq < s.seq && p.status === "pending");
const running = (r: Rec) => r.status === "in_progress" && !r.hold_reason;
const enough = (s: Rec) => !s.readings || Number(s.readings_taken) >= Number(s.readings);
const required = (s: Rec) => (s.kind === "material" ? <>{s.material_code} {n(s.target_qty)} {s.unit}{range(s.min_value, s.max_value) && <div className="hint">{range(s.min_value, s.max_value)}</div>}</>
  : range(s.min_value, s.max_value) ? <>{range(s.min_value, s.max_value, s.unit)}{s.readings && <div className="hint">mean of at least {s.readings} readings</div>}</> : "done as written");
const recorded = (s: Rec) => (s.status === "pending"
  ? s.readings ? <>{s.readings_taken ?? 0} of {s.readings} readings</> : Number(s.dispensed ?? 0) > 0 ? <>{n(s.dispensed)} {s.unit} weighed so far</> : "—"
  : <>{s.kind === "check" ? "done" : `${n(s.value)} ${s.unit ?? ""}`}{s.original_value !== null && s.original_value !== undefined && <div className="hint">corrected; first entered {n(s.original_value)}</div>}
      {s.lot_number && <div className="hint">lot {s.lot_number}</div>}{s.asset_number && <div className="hint">on {s.asset_number}</div>}
      {s.within_limits === false && <div className="chip chip-bad">outside {range(s.min_value, s.max_value)}</div>}{s.deviation_ref && <div className="hint">{s.deviation_ref}</div>}
      {s.correction_open && <div>{warn("correction waiting")}</div>}{s.comment && <div className="hint">{s.comment}</div>}</>);
const qtyField = (key: string, label: string): FieldSpec => ({ key, label, type: "number", initial: () => "0" });

/** How far each stage of the batch is, when the master record names stages. */
function Stages({ steps }: { steps: Rec[] }) {
  const names = [...new Set(steps.map((s) => s.stage).filter(Boolean))] as string[];
  if (names.length < 2) return null;
  return <section className="card"><h2>Stages</h2><ol className="stages">{names.map((name) => {
    const of = steps.filter((s) => s.stage === name), done = of.filter((s) => s.status !== "pending").length;
    const state = done === of.length ? "done" : done > 0 ? "under way" : "to do";
    return <li key={name} className={`stage stage-${done === of.length ? "done" : done > 0 ? "now" : "next"}`}><strong>{name}</strong><span>{state}, {done} of {of.length} steps</span></li>; })}</ol></section>;
}

const readingFields = (s: Rec): FieldSpec[] => [
  { key: "units", label: `Measured${s.unit ? ` (${s.unit})` : ""}`, type: "list", hint: `Each unit, with a space between. ${range(s.min_value, s.max_value) ? `Limits of the mean ${range(s.min_value, s.max_value)}.` : ""} Decimals with a point.` },
  { key: "action", label: "What was adjusted or stopped", type: "text", optional: true, hint: "Needed when the mean is outside the limits." }, asset("Instrument", "equipment")];
const reconcileFields = (r: Rec): FieldSpec[] => [
  (r.reconcile ?? []).length ? { key: "item", label: "Item", type: "select", options: r.reconcile.map((x: Rec) => [x.item, `${x.item} (${x.unit})`]) } : { key: "item", label: "Item", type: "text" },
  ...((r.reconcile ?? []).length ? [] : [{ key: "unit", label: "Unit", type: "text" as const }]),
  { key: "issued", label: "Issued to the batch", type: "number" }, qtyField("used", "Used"), qtyField("sampled", "Taken as samples"), qtyField("returned", "Returned"), qtyField("destroyed", "Destroyed"),
  { ...deviationField, hint: "Needed when the difference is above the limit." }];

export const batches: KindSpec = {
  base: P, plural: "Batches", intro: "Executed batch records: line clearance by two people, each step by the person who did it, QA release with a signature.",
  createLabel: "Start a batch", createPermission: ["batch.execute", "plan.manage"], searchHint: "Batch, product or order",
  create: [{ key: "mbr_code", label: "Master record", type: "lookup", lookup: "production/mbrs" }, { key: "planned_qty", label: "Planned quantity", type: "number", optional: true, hint: "Empty: the batch size of the master record. Material quantities follow it." },
           { key: "order_id", label: "Production order", type: "lookup", lookup: "production/orders", byId: true, optional: true }, { key: "source_batch_id", label: "Bulk batch, for packaging", type: "lookup", lookup: "production/bulk", byId: true, optional: true },
           ...planFields],
  columns: [["Product", (r) => <>{r.product}<div className="hint">{r.mbr_number}{r.order_number ? ` · ${r.order_number}` : ""}</div></>], ["Planned", (r) => (r.planned_start ? <>{day(r.planned_start)} to {day(r.planned_end)}{r.line && <div className="hint">{r.line}</div>}</> : "—")],
            ["Steps", (r) => `${r.steps_done} of ${r.steps_total}`]],
  lateLabel: "behind the plan",
  views: [{ key: "held", label: "on hold", test: (r) => r.on_hold }, { key: "unplanned", label: "without a plan", test: (r) => r.status === "planned" && !r.planned_start },
          { key: "review", label: "not reviewed by production", test: (r) => r.status === "completed" && !r.reviewed_by }],
  status: { planned: ["line clearance", "warn"], in_progress: ["in progress", "info"], completed: ["awaiting QA", "info"], released: ["released", "good"], rejected: ["rejected", "bad"] },
  flags: (r) => [...(r.on_hold ? ["on hold"] : []), ...(r.overdue ? ["behind the plan"] : [])],
  heading: (r) => r.product, subtitle: (r) => `${r.mbr_number}, ${n(r.planned_qty)} ${r.unit}`,
  banner: (r) => (r.hold_reason ? `On hold since ${formatDateTime(r.held_at)}, set by ${r.held_by_name}: ${r.hold_reason}` : r.status === "planned" && r.mbr_status && r.mbr_status !== "approved" ? `${r.mbr_number} was replaced. Start a new batch from the current version.` : null),
  links: ({ rec: r }) => [{ to: `${P.api}/batches/${r.id}/print`, label: "Batch record (PDF)", file: true }],
  sections: (r, tz) => [
    ["Plan", [["Production order", r.order_id ? <Link to={`/production/orders/${r.order_id}`}>{r.order_number}</Link> : null], ["Bulk batch", r.source_batch_id ? <Link to={`/production/batches/${r.source_batch_id}`}>{r.source_number}</Link> : null],
              ["Quantity", r.batch_size && Number(r.batch_size) !== Number(r.planned_qty) ? `${n(r.planned_qty)} ${r.unit}; material quantities are scaled from ${n(r.batch_size)} ${r.unit}` : null],
              ["Days", r.planned_start ? `${day(r.planned_start)} to ${day(r.planned_end)}` : null], ["First plan", Number(r.moved) > 0 ? `${day(r.first_start)} to ${day(r.first_end)}; moved ${Number(r.moved) === 1 ? "once" : `${r.moved} times`}, last because: ${r.plan_reason}` : null],
              ["Line or room", r.line ? `${r.line} ${r.line_name}` : null], ["Responsible", r.assigned_to_name]]],
    ["Line clearance", [["Checked by", r.clearance_by_name], ["What was checked", r.clearance_note], ["Verified by", r.clearance_verified_by_name],
                        ["Started", r.started_at ? formatDateTime(r.started_at, tz) : null]]],
    ["Completion and release", [["Yield", r.yield_qty !== null && r.yield_qty !== undefined ? `${n(r.yield_qty)} ${r.unit}${r.yield_pct ? ` = ${n(r.yield_pct)} % (${n(r.yield_qty)} ÷ ${n(r.planned_qty)} planned × 100)` : ""}` : null],
                                ["Yield limits", range(r.yield_min_pct, r.yield_max_pct, "%")], ["Yield deviation", r.yield_deviation], ["Completed by", r.completed_by_name], ["Deviations", (r.deviations ?? []).join(", ")],
                                ["Reviewed by production", r.reviewed_by_name ? `${r.reviewed_by_name}, ${formatDateTime(r.reviewed_at, tz)}: ${r.review_note}` : null], ["Decision", r.release_note], ["By", r.released_by_name]]],
  ],
  steps: [
    { action: "clearance", label: "Record line clearance", primary: true, done: "Line clearance recorded; a second person verifies it.",
      when: (c) => c.rec.status === "planned" && !c.rec.clearance_by && !c.rec.hold_reason && c.can("batch.execute"),
      fields: [{ key: "clearance_note", label: "What was checked (previous product, documents, labels, cleanliness)", type: "textarea" }] },
    { action: "verify_clearance", label: "Verify line clearance and start", primary: true, sign: "Verified", done: "Line clearance verified; the batch has started.",
      when: (c) => c.rec.status === "planned" && !!c.rec.clearance_by && c.rec.clearance_by !== c.me && !c.rec.hold_reason && c.can("batch.verify") },
    { action: "complete", label: "Complete the batch", primary: true, done: "Batch completed; waiting for QA.",
      when: (c) => running(c.rec) && c.can("batch.execute") && (c.children.steps ?? []).every((s) => s.status !== "pending" && (!s.critical || s.status === "verified")),
      explain: (r) => `The yield is compared with the planned ${n(r.planned_qty)} ${r.unit}${range(r.yield_min_pct, r.yield_max_pct) ? `; limits ${range(r.yield_min_pct, r.yield_max_pct, "%")}` : ""}.`,
      fields: [{ key: "yield_qty", label: "Yield", type: "number" }, { key: "yield_deviation", label: "Deviation for the yield", type: "text", optional: true, hint: "Needed when the yield is outside its limits." }, { key: "deviations", label: "Other deviations", type: "list", optional: true }] },
    { action: "review", label: "Review the record", primary: true, sign: "Reviewed", done: "Record reviewed; QA decides.", when: (c) => c.rec.status === "completed" && !c.rec.reviewed_by && !c.rec.hold_reason && c.can("batch.review") && c.rec.completed_by !== c.me,
      summary: (r) => `You reviewed every entry of ${r.number} for production.`, fields: [{ key: "review_note", label: "What was reviewed", type: "textarea" }] },
    { action: "release", label: "Release", primary: true, fixed: { release: true }, sign: "Released", done: "Batch released.",
      summary: (r) => `You certify ${r.number} (${r.product}): the record is complete, its deviations closed and QC approved.`,
      when: (c) => c.rec.status === "completed" && c.can("batch.release"), fields: [{ key: "release_note", label: "Basis", type: "textarea" }] },
    { action: "release", label: "Reject", fixed: { release: false }, sign: "Rejected", done: "Batch rejected.",
      when: (c) => c.rec.status === "completed" && c.can("batch.release"), fields: [{ key: "release_note", label: "Why", type: "textarea" }] },
    { action: "plan", label: "Plan", done: "Plan saved.", when: (c) => ["planned", "in_progress"].includes(c.rec.status) && c.can("plan.manage"),
      fields: [...planFields, { key: "reason", label: "Why the plan changes", type: "text", optional: true, hint: "Needed once the batch has a plan. The first plan is kept." }] },
    { action: "hold", label: "Put on hold", done: "Batch on hold: nothing is recorded until QA lifts it.", fields: [reason], when: (c) => !["released", "rejected"].includes(c.rec.status) && !c.rec.hold_reason && (c.can("batch.verify") || c.can("batch.release")) },
    { action: "lift_hold", label: "Lift the hold", primary: true, done: "Hold lifted.", fields: [{ key: "reason", label: "Why work may go on", type: "textarea" }], when: (c) => !!c.rec.hold_reason && c.can("batch.release") && c.rec.held_by !== c.me },
  ],
  extra: (_r, c) => <Stages steps={c.steps ?? []} />,
  children: [
    { key: "checks", title: "Before the next decision", columns: [["Check", (x) => x.check], ["State", (x) => <span className={`chip chip-${x.ok === true ? "good" : x.ok === false ? "bad" : "warn"}`}>{x.ok === true ? "settled" : x.ok === false ? "open" : "look at this"}</span>], ["Detail", (x) => x.detail]] },
    { key: "steps", title: "Steps",
      columns: [["No.", (s) => s.seq], ["Instruction", (s) => <>{s.stage && <div className="hint">{s.stage}</div>}{s.instruction}{s.critical && warn("critical")}{s.equipment && <div className="hint">on: {s.equipment}</div>}</>], ["Required", required],
                ["Recorded", recorded], ["By", (s) => (s.performed_by_name ? <>{s.performed_by_name}{s.performed_at && <div className="hint">{formatDateTime(s.performed_at)}</div>}</> : "")],
                ["Verified", (s) => s.verified_by_name ?? (s.critical && s.status === "done" ? warn("waiting") : "")]],
      rowSteps: [
        { action: "reading", label: "Take a reading", noVersion: true, done: "Reading recorded.", fieldsFor: readingFields, lookups: [asset("", "equipment")], when: () => true, title: (_r, s) => `Reading for step ${s?.seq}: ${s?.instruction}`,
          rowWhen: (c, s) => running(c.rec) && !!s.readings && nextStep(c, s) && c.can("batch.execute") },
        { action: "dispense", label: "Weigh a lot", noVersion: true, done: "Lot weighed and taken from stock.", when: () => true, title: (_r, s) => `Weigh ${s?.material_code} for step ${s?.seq}`, lookups: [asset("", "equipment")],
          explain: (_r, s) => `Use this when more than one lot is needed. ${n(s?.dispensed) || 0} of ${n(s?.target_qty)} ${s?.unit ?? ""} weighed. Record the step after the last lot.`,
          fieldsFor: (s) => [{ key: "lot_number", label: `Lot of ${s.material_code}`, type: "text" }, { key: "quantity", label: `Net quantity${s.unit ? ` (${s.unit})` : ""}`, type: "number", optional: true }, ...weightFields(s.unit)],
          rowWhen: (c, s) => running(c.rec) && s.kind === "material" && nextStep(c, s) && c.can("batch.execute") },
        { action: "record_step", label: "Record", primary: true, done: "Step recorded.", fieldsFor: recordFields, lookups: [asset("", "equipment")], when: () => true, title: (_r, s) => `Step ${s?.seq}: ${s?.instruction}`,
          rowWhen: (c, s) => running(c.rec) && c.can("batch.execute") && nextStep(c, s) && enough(s) },
        { action: "verify_step", label: "Verify", primary: true, noVersion: true, sign: "Verified", done: "Step verified.", when: () => true,
          summary: (r) => `You checked this step of ${r.number} as it was done.`,
          rowWhen: (c, s) => running(c.rec) && s.status === "done" && s.critical && s.performed_by !== c.me && c.can("batch.verify") },
        { action: "correct_step", label: "Correct", noVersion: true, done: "Correction asked for; a second person decides.", when: () => true, title: (_r, s) => `Correct step ${s?.seq}`,
          explain: (_r, s) => `${n(s?.value)} ${s?.unit ?? ""} is on record and stays visible. Use this only for a wrong entry, not to change what was measured.`,
          fields: [{ key: "new_value", label: "Right value", type: "number" }, reason, deviationField],
          rowWhen: (c, s) => ["in_progress", "completed"].includes(c.rec.status) && !c.rec.hold_reason && !c.rec.reviewed_by && s.status !== "pending" && s.kind === "value" && !s.readings && !s.correction_open && c.can("batch.execute") },
      ] },
    { key: "corrections", title: "Corrections", columns: [["Step", (x) => x.seq], ["Entered", (x) => `${n(x.old_value)} ${x.unit ?? ""}`], ["Right value", (x) => `${n(x.new_value)} ${x.unit ?? ""}`], ["Reason", (x) => x.reason], ["Asked by", (x) => x.requested_by_name],
        ["Status", (x) => <>{w(x.status)}{x.decided_by_name && <div className="hint">{x.decided_by_name}</div>}</>]],
      rowSteps: [["Approve", true, "Verified"], ["Refuse", false, "Rejected"]].map(([label, approve, sign]) => child({ action: "decide_correction", label: String(label), primary: approve === true, fixed: { approve }, sign: String(sign), done: approve ? "Correction approved; both values are kept." : "Correction refused.",
        summary: (r) => `You checked the raw data behind this correction of ${r.number}.`, rowWhen: (c, x) => x.status === "requested" && x.requested_by !== c.me && c.can("batch.verify") })) },
    { key: "materials", title: "Materials", columns: [["Material", (m) => (m.material_id ? <Link to={`/warehouse/materials/${m.material_id}`}>{m.material_code}</Link> : m.material_code)], ["Needed", (m) => `${n(m.needed)} ${m.unit ?? ""}`], ["Dispensed", (m) => n(m.dispensed) || "0"],
        ["Released stock", (m) => <>{n(m.available)}{m.short && bad("short")}</>], ["Reserved for this batch", (m) => n(m.reserved)], ["Next expiry", (m) => day(m.next_expiry) || "—"]] },
    { key: "dispensings", title: "Weighings", columns: [["Step", (d) => d.seq], ["Material", (d) => d.material_code], ["Lot", (d) => (d.lot_id ? <Link to={`/warehouse/lots/${d.lot_id}`}>{d.lot_number}</Link> : d.lot_number)],
        ["Net", (d) => <>{n(d.quantity)} {d.unit}{d.gross !== null && <div className="hint">{n(d.gross)} − {n(d.tare)} tare</div>}</>], ["Balance", (d) => d.asset_number ?? "—"], ["By", (d) => <>{d.by_name}<div className="hint">{formatDateTime(d.at)}</div></>]] },
    { key: "readings", title: "In-process readings", columns: [["Step", (x) => `${x.step_seq}: ${x.instruction}`], ["No.", (x) => x.seq], ["Units", (x) => (x.units ?? []).map(n).join(", ")],
        ["Mean", (x) => <>{Number(Number(x.mean).toPrecision(6))} {x.unit}{!x.within_limits && bad("outside")}</>], ["Action", (x) => x.action ?? ""], ["By", (x) => <>{x.by_name}<div className="hint">{formatDateTime(x.at)}</div></>]] },
    { key: "reconciliations", title: "Reconciliation",
      columns: [["Item", (x) => x.item], ["Issued", (x) => `${n(x.issued)} ${x.unit}`], ["Used", (x) => n(x.used)], ["Sampled", (x) => n(x.sampled)], ["Returned", (x) => n(x.returned)], ["Destroyed", (x) => n(x.destroyed)],
                ["Difference", (x) => <>{n(x.difference)} ({n(x.difference_pct)} %){x.within_limit === false && bad("above limit")}{x.limit_pct !== null && <div className="hint">limit {n(x.limit_pct)} %</div>}{x.deviation_ref && <div className="hint">{x.deviation_ref}</div>}</>],
                ["Status", (x) => <>{w(x.status)}<div className="hint">{x.verified_by_name ?? x.recorded_by_name}</div></>]],
      add: child({ action: "reconcile", label: "Reconcile an item", done: "Recorded; a second person verifies it.", fieldsFor: reconcileFields, when: (c) => running(c.rec) && c.can("batch.execute"),
        explain: () => "Difference = issued − used − sampled − returned − destroyed. A new entry for the same item replaces the earlier one, which stays on record." }),
      rowSteps: [child({ action: "verify_reconciliation", label: "Verify", primary: true, sign: "Verified", done: "Reconciliation verified.", summary: (r) => `You counted or checked the figures of this item of ${r.number}.`,
        rowWhen: (c, x) => running(c.rec) && x.status === "recorded" && x.recorded_by !== c.me && c.can("batch.verify") })] },
    { key: "samples", title: "QC samples", columns: [["Sample", (s) => <Link to={`/production/samples/${s.id}`}>{s.number}</Link>], ["Tested to", (s) => s.spec_number ?? ""], ["Status", (s) => <>{w(s.status)}{Number(s.open_oos) > 0 && bad("OOS open")}</>]],
      add: child({ action: "sample", label: "Register a sample", done: "Sample registered.", when: (c) => !["released", "rejected"].includes(c.rec.status) && c.can("sample.manage"),
        fields: [{ key: "spec_code", label: "Test to", type: "lookup", lookup: "production/specs", initial: (r) => r?.spec_code ?? "" },
                 { key: "sample_type", label: "Kind of sample", type: "select", options: [["in_process", "In-process"], ["bulk", "Bulk"], ["finished", "Finished product"]], initial: () => "finished" }, { key: "sampling_point", label: "Taken from", type: "text", optional: true }, { key: "due_on", label: "Result needed by", type: "date", optional: true }],
        post: (rec, _row, body) => [`${P.api}/samples`, { ...body, source_kind: "batch", source_ref: rec.number }] }) },
    { key: "investigations", title: "Open OOS and out-of-trend records", columns: [["Record", (x) => <Link to={`/production/${x.kind}/${x.id}`}>{x.number}</Link>], ["Status", (x) => w(x.status)]] },
    { key: "quality", title: "Quality records that name this batch", columns: [["Record", (q) => q.number], ["Kind", (q) => w(q.kind)], ["About", (q) => q.title], ["Status", (q) => w(q.status)]] },
    { key: "packed", title: "Packed in", columns: [["Batch", (b) => <Link to={`/production/batches/${b.id}`}>{b.number}</Link>], ["Status", (b) => w(b.status)]] },
    documentsChild(false),
  ],
  after: (r, c, reload) => <Files kind="batches" id={r.id} files={c.files ?? []} may={["batch.execute", "batch.verify", "batch.review"]} open={r.status !== "released" && r.status !== "rejected"} reload={reload} />,
  signatureLabel: (m) => ({ verified: "Verified", reviewed: "Reviewed for production", released: "Released", rejected: "Rejected" } as Record<string, string>)[m] ?? m,
};

// ---- specifications --------------------------------------------------------------------------------------------------
const CALC: [string, string][] = [["external_standard", "Assay against a standard"], ["titration", "Titration"], ["loss_on_drying", "Loss on drying"]];
const FORMULA: Record<string, string> = { external_standard: "sample area ÷ standard area × standard concentration ÷ sample concentration × potency", titration: "(volume − blank) × factor × mg per ml ÷ sample weight × 100",
  loss_on_drying: "(before − after) ÷ (before − tare) × 100" };
const INPUTS: Record<string, [string, string][]> = {
  external_standard: [["sample_area", "Sample area (mean)"], ["standard_area", "Standard area (mean)"], ["standard_conc", "Standard concentration"], ["sample_conc", "Sample concentration (same unit)"], ["potency", "Potency of the standard (%)"]],
  titration: [["sample_volume", "Volume used (ml)"], ["blank_volume", "Blank (ml)"], ["factor", "Factor of the solution"], ["mg_per_ml", "Equivalence (mg per ml)"], ["sample_mg", "Sample weight (mg)"]],
  loss_on_drying: [["before", "Dish and sample before drying (g)"], ["after", "Dish and sample after drying (g)"], ["tare", "Empty dish (g)"]] };
const isNumeric = (v: Record<string, string>) => !!v.min || !!v.max;
const testColumns: FieldSpec[] = [
  { key: "name", label: "Test", type: "text" }, { key: "method", label: "Method", type: "text", optional: true },
  { key: "unit", label: "Unit", type: "text", optional: true }, { key: "min", label: "Lower limit", type: "number", optional: true },
  { key: "max", label: "Upper limit", type: "number", optional: true },
  { key: "expected", label: "Expected (for a described result)", type: "text", optional: true },
  { key: "calc", label: "Worked out by", type: "select", optional: true, options: CALC, showIf: isNumeric, hint: "The analyst enters the raw figures and the system works out the result." },
  { key: "replicates", label: "Replicates", type: "number", optional: true, showIf: (v) => isNumeric(v) && !v.calc, hint: "The result is their mean." },
  { key: "max_rsd", label: "Largest RSD (%)", type: "number", optional: true, showIf: (v) => isNumeric(v) && Number(v.replicates) > 1, hint: "Above it the result is out of specification." },
  { key: "decimals", label: "Decimals", type: "number", optional: true, showIf: isNumeric, hint: "The result is rounded to them, then compared with the limits." },
  { key: "instrument", label: "The instrument is named with the result", type: "check", optional: true },
];
const how = (t: Rec) => [t.calc ? FORMULA[t.calc] : "", t.replicates ? `mean of ${t.replicates}` : "", t.max_rsd ? `RSD at most ${n(t.max_rsd)} %` : "", t.decimals !== undefined ? `${t.decimals} decimals` : "", t.instrument ? "names the instrument" : ""].filter(Boolean).join("; ");

export const specs: KindSpec = {
  base: P, plural: "Specifications", intro: "What each material and product is tested for, with limits; approved versions.",
  createLabel: "Write a specification", createPermission: "spec.author", searchHint: "Code or subject", openLabel: "Hide retired",
  create: [{ key: "code", label: "Code", type: "text" }, { key: "subject", label: "For (material or product)", type: "text" },
           { key: "material_code", label: "Material code", type: "text", optional: true, hint: "Lots of another material cannot be tested to it." },
           { key: "tests", label: "Tests", type: "rows", columns: testColumns, addLabel: "Add a test", itemLabel: "Test", hint: "Give limits, or the expected description." }],
  columns: [["For", (r) => r.subject], ["Tests", (r) => r.tests_count]],
  status: { draft: ["draft", "warn"], approved: ["approved", "good"], retired: ["retired", "neutral"] },
  heading: (r) => r.subject, subtitle: (r) => `Written by ${r.author_name}`,
  sections: (r) => [["Specification", [["Material", r.material_code], ["Approved by", r.approved_by_name]]]],
  steps: [{ action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Approved; the previous version is retired.",
            when: (c) => c.rec.status === "draft" && c.can("mbr.approve") && c.rec.author_id !== c.me }],
  children: [{ key: "tests", title: "Tests", columns: [["Test", (t) => t.name], ["Method", (t) => t.method],
    ["Limits", (t) => t.expected ?? range(t.min, t.max, t.unit)], ["How the result is made", (t) => how(t) || "as entered"]] }, documentsChild(true)],
  signatureLabel: () => "Approved",
};

// ---- samples ----------------------------------------------------------------------------------------------------------------
const valueFields = (t: Rec): FieldSpec[] => (t.expected
  ? [{ key: "text_value", label: `${t.name}: what was seen`, type: "text", hint: `Expected: ${t.expected}` }]
  : t.calc ? INPUTS[t.calc].map(([key, label]) => ({ key: `in_${key}`, label, type: "number" as const }))
  : t.replicates ? [{ key: "replicates", label: `${t.name}${t.unit ? ` (${t.unit})` : ""}: ${t.replicates} values`, type: "list", hint: `With a space between, decimals with a point. Limits ${t.limits}` }]
  : [{ key: "value", label: `${t.name}${t.unit ? ` (${t.unit})` : ""}`, type: "number", hint: `Limits ${t.limits}` }]);
const enterFields = (t: Rec): FieldSpec[] => [...valueFields(t),
  { ...asset("Instrument", "instruments"), hint: t.instrument ? "Asked for by the specification." : undefined },
  { key: "reagents", label: "Reagents and standards used", type: "rows", optional: true, addLabel: "Add one", itemLabel: "Item", columns: [{ key: "id", label: "Reagent or standard", type: "lookup", lookup: "production/reagents", byId: true }] },
  { key: "comment", label: "Comment", type: "text", optional: true }];
/** The raw figures of a calculated test go to the server under one heading, the reagents as their ids. */
const resultBody = (body: Record<string, unknown>) => {
  const { reagents, ...rest } = body;
  const plain = Object.fromEntries(Object.entries(rest).filter(([k]) => !k.startsWith("in_")));
  const inputs = Object.fromEntries(Object.entries(rest).filter(([k]) => k.startsWith("in_")).map(([k, v]) => [k.slice(3), v]));
  return { ...plain, ...(Object.keys(inputs).length ? { inputs } : {}), ...(Array.isArray(reagents) && reagents.length ? { reagents: reagents.map((r: Rec) => r.id) } : {}) };
};
const resultText = (r: Rec) => (r.value !== null && r.value !== undefined ? n(r.value) : r.text_value);
const basis = (r: Rec) => (r.replicates ? <div className="hint">mean of {(r.replicates as unknown[]).map(n).join(", ")}{r.rsd !== null && r.rsd !== undefined ? `; RSD ${Number(Number(r.rsd).toFixed(2))} %` : ""}</div>
  : r.inputs ? <div className="hint">{FORMULA[r.calculation]}: {Object.entries(r.inputs).map(([k, v]) => `${w(k)} ${n(v)}`).join(", ")}</div> : null);
const testing = (r: Rec) => r.status === "testing";
const TYPES: [string, string][] = [["raw_material", "Raw material"], ["packaging_material", "Packaging material"], ["in_process", "In-process"], ["bulk", "Bulk"], ["finished", "Finished product"], ["water", "Water"], ["environmental", "Environmental"],
  ["cleaning", "Cleaning"], ["other", "Other"]];

export const samples: KindSpec = {
  base: P, plural: "Samples", intro: "QC samples of lots and batches, tested against the approved specification. A result out of specification opens an OOS investigation.",
  createLabel: "Register a sample", createPermission: "sample.manage", searchHint: "Sample, lot or batch",
  create: [{ key: "spec_code", label: "Specification", type: "lookup", lookup: "production/specs" },
           { key: "source_kind", label: "Sample of", type: "select", options: [["lot", "A lot (delivery)"], ["batch", "A batch"], ["stability", "Stability"], ["other", "Other"]] },
           { key: "batch_number", label: "Batch", type: "lookup", lookup: "production/batches", showIf: (v) => v.source_kind === "batch" },
           { key: "source_ref", label: "Lot number, place or other reference", type: "text", showIf: (v) => v.source_kind !== "batch" },
           { key: "sample_type", label: "Kind of sample", type: "select", options: TYPES, optional: true }, { key: "sampling_point", label: "Sampling point or container", type: "text", optional: true },
           { key: "quantity", label: "Quantity taken", type: "number", optional: true }, { key: "unit", label: "Unit", type: "text", optional: true }, priority,
           { key: "due_on", label: "Result needed by", type: "date", optional: true }, { key: "storage", label: "Storage", type: "text", optional: true }],
  createBody: ({ batch_number, ...b }) => ({ ...b, source_ref: b.source_kind === "batch" ? batch_number : b.source_ref }),
  columns: [["Of", (r) => <>{w(r.source_kind)} {r.source_ref} {hurry(r)}{r.sample_type && <div className="hint">{w(r.sample_type)}</div>}</>], ["Specification", (r) => r.spec_number], ["Needed by", (r) => day(r.due_on) || "—"],
            ["Results", (r) => <>{r.tests_done ?? 0} of {r.tests_total ?? "?"}{r.analysts && <div className="hint">{r.analysts}</div>}</>], ["Out of specification", (r) => (r.out_of_spec ? bad(String(r.out_of_spec)) : "—")]],
  views: [{ key: "receive", label: "not received", test: (r) => testing(r) && !r.received_at && r.source_kind !== "stability" }, { key: "unassigned", label: "without an analyst", test: (r) => testing(r) && !r.analysts },
          { key: "dispose", label: "kept long enough", test: (r) => !!r.keep_until && !r.disposed_at && r.keep_until < today() && ["approved", "rejected"].includes(r.status) }],
  status: { testing: ["testing", "warn"], review: ["awaiting review", "info"], approved: ["approved", "good"], rejected: ["rejected", "bad"] },
  flags: (r) => [...(r.open_oos ? ["OOS open"] : []), ...(r.overdue ? ["late"] : [])],
  heading: (r) => `${w(r.source_kind)} ${r.source_ref}`, subtitle: (r, tz) => `${r.spec_number} · sampled ${formatDateTime(r.sampled_at, tz)} by ${r.sampled_by_name}`,
  banner: (r) => (testing(r) && r.review_note ? `Returned by the reviewer: ${r.review_note}` : r.spec_status === "retired" && ["testing", "review"].includes(r.status) ? `${r.spec_number} was replaced after this sample was registered. Its limits are the ones shown here; the reviewer decides whether they may be used.` : null),
  links: ({ rec: r }) => [{ to: `${P.api}/samples/${r.id}/label`, label: "Label", file: true }, ["approved", "rejected"].includes(r.status) && { to: `${P.api}/samples/${r.id}/certificate`, label: r.status === "approved" ? "Certificate of analysis" : "Report of analysis", file: true }],
  sections: (r, tz) => [
    ["Sample", [["Kind", w(r.sample_type)], ["Batch", r.batch_id ? <Link to={`/production/batches/${r.batch_id}`}>{r.source_ref}</Link> : null], ["Stability study", r.study_id ? <Link to={`/production/studies/${r.study_id}`}>Open the study</Link> : null],
                ["Taken at", r.sampling_point], ["Quantity", r.quantity ? `${n(r.quantity)} ${r.unit ?? ""}` : null], ["Priority", r.priority && r.priority !== "normal" ? cap(r.priority) : null], ["Needed by", day(r.due_on)],
                ["Received", r.received_at ? `${formatDateTime(r.received_at, tz)} by ${r.received_by_name}: ${r.receipt_note}` : null], ["Storage", r.storage], ["Submitted by", r.submitted_by_name],
                ["Kept until", r.keep_until ? `${day(r.keep_until)}${r.retained_qty ? `, ${n(r.retained_qty)} ${r.unit ?? ""}` : ""}` : null], ["Disposed of", r.disposed_at ? `${formatDateTime(r.disposed_at, tz)} by ${r.disposed_by_name}: ${r.disposal_note}` : null]]],
    ["Review", [["Reviewed by", r.reviewed_by_name], ["Note", r.review_note]]]],
  steps: [
    { action: "receive", label: "Receive", primary: true, done: "Sample received.", when: (c) => testing(c.rec) && !c.rec.received_at && c.rec.source_kind !== "stability" && c.can("sample.manage"),
      fields: [{ key: "receipt_note", label: "Condition (seal, label, temperature)", type: "text" }, { key: "storage", label: "Kept at", type: "text", optional: true, initial: (r) => r?.storage ?? "" }] },
    { action: "submit", label: "Submit for review", primary: true, done: "Submitted for review.", when: (c) => testing(c.rec) && c.can("sample.manage") },
    { action: "return", label: "Return to the analyst", done: "Returned.", fields: [reason], when: (c) => c.rec.status === "review" && c.can("result.review") },
    { action: "review", label: "Approve", primary: true, fixed: { approve: true }, sign: "Reviewed", done: "Sample approved.",
      summary: (r) => `You reviewed every result of ${r.number} against ${r.spec_number} and the raw data.`,
      when: (c) => c.rec.status === "review" && c.can("result.review") && !(c.children.results ?? []).some((x) => x.entered_by === c.me) },
    { action: "review", label: "Reject", fixed: { approve: false }, sign: "Rejected", done: "Sample rejected.",
      fields: [{ key: "review_note", label: "Why", type: "textarea" }],
      when: (c) => c.rec.status === "review" && c.can("result.review") && !(c.children.results ?? []).some((x) => x.entered_by === c.me) },
    { action: "assign", label: "Assign all open tests", noVersion: true, done: "Tests assigned.", when: (c) => testing(c.rec) && c.can("sample.assign"),
      fields: [{ key: "assigned_to", label: "Analyst", type: "person" }, { key: "due_on", label: "Due", type: "date", optional: true, initial: (r) => r?.due_on ?? "" }] },
    { action: "retain", label: "Keep a part", done: "Retention recorded.", when: (c) => !c.rec.disposed_at && c.can("sample.manage"),
      fields: [{ key: "keep_until", label: "Keep until", type: "date", initial: (r) => r?.keep_until ?? "" }, { key: "retained_qty", label: "Quantity kept", type: "number", optional: true, initial: (r) => n(r?.retained_qty) }, { key: "storage", label: "Kept at", type: "text", optional: true, initial: (r) => r?.storage ?? "" }] },
    { action: "dispose", label: "Dispose of it", done: "Disposal recorded.", when: (c) => ["approved", "rejected"].includes(c.rec.status) && !c.rec.disposed_at && (!c.rec.keep_until || c.rec.keep_until <= today()) && c.can("sample.manage"),
      fields: [{ key: "note", label: "How it was disposed of", type: "text" }] },
  ],
  children: [
    { key: "tests", title: "Tests",
      columns: [["Test", (t) => <>{t.name}<div className="hint">{t.method}</div></>], ["Limits", (t) => t.limits], ["Analyst", (t) => (t.assigned_to_name ? <>{t.assigned_to_name}{t.test_due_on && <div className="hint">by {day(t.test_due_on)}</div>}</> : "—")],
                ["Result", (t) => (t.result ? <>{resultText(t.result)}{!t.result.within_spec && bad("out of specification")}</> : "—")]],
      rowSteps: [{ action: "enter_result", label: "Enter result", primary: true, done: "Result entered.", noVersion: true, when: () => true, title: (_r, t) => t?.name ?? "Result",
                   explain: (_r, t) => (t?.calc ? `Result = ${FORMULA[t.calc]}. Enter the raw figures; the system works it out and keeps them.` : "What you enter is kept. A wrong entry is corrected with a reason and a second person."),
                   lookups: [asset("", "instruments"), { key: "x", label: "", type: "lookup", lookup: "production/reagents" }],
                   fieldsFor: enterFields, rowWhen: (c, t) => testing(c.rec) && !t.result && c.can("result.enter") && (!t.assigned_to || t.assigned_to === c.me),
                   post: (rec, t, body) => [`${P.api}/samples/${rec.id}/enter_result`, { ...resultBody(body), test_key: t?.key }] },
                 { action: "assign", label: "Assign", noVersion: true, done: "Test assigned.", when: () => true, rowWhen: (c, t) => testing(c.rec) && !t.result && c.can("sample.assign"),
                   fields: [{ key: "assigned_to", label: "Analyst", type: "person" }, { key: "due_on", label: "Due", type: "date", optional: true }],
                   post: (rec, t, body) => [`${P.api}/samples/${rec.id}/assign`, { ...body, test_key: t?.key }] }] },
    { key: "results", title: "All results, including invalidated",
      columns: [["Test", (r) => r.test_name], ["Result", (r) => <>{resultText(r)}{basis(r)}</>], ["Within", (r) => (r.within_spec ? "yes" : "no")],
                ["Status", (r) => <>{w(r.status)}{r.invalidated_reason && <div className="hint">{r.invalidated_reason}</div>}{r.oos_number && <div className="hint">{r.oos_number}</div>}{r.correction_open && warn("correction waiting")}</>],
                ["Made with", (r) => <>{r.asset_number ? `${r.asset_number} ${r.asset_name ?? ""}` : ""}{r.method_number && <div className="hint">{r.method_number}</div>}{r.reagents && <div className="hint">{r.reagents}</div>}</>],
                ["By", (r) => <>{r.entered_by_name}{r.entered_at && <div className="hint">{formatDateTime(r.entered_at)}</div>}{r.comment && <div className="hint">{r.comment}</div>}</>]],
      rowSteps: [child({ action: "correct_result", label: "Correct", done: "Correction asked for; a reviewer decides.", title: (_r, x) => `Correct ${x?.test_name ?? "the result"}`,
        explain: () => "Only for a value that was written down wrongly. The first entry stays on record. A result out of specification is settled by its OOS investigation.",
        fieldsFor: (x, c) => [...valueFields((c?.tests ?? []).find((t) => t.key === x.test_key) ?? { name: x.test_name, limits: "" }), reason],
        rowWhen: (c, x) => testing(c.rec) && x.status === "valid" && x.within_spec && !x.correction_open && x.entered_by === c.me && c.can("result.enter"),
        post: (rec, x, body) => [`${P.api}/samples/${rec.id}/correct_result`, { ...resultBody(body), child_id: x?.id }] })] },
    { key: "corrections", title: "Corrections", columns: [["Test", (x) => x.test_name], ["Entered", (x) => (x.old_value !== null ? n(x.old_value) : x.old_text)],
        ["Right entry", (x) => (x.new_value !== null ? n(x.new_value) : x.new_text ?? (x.new_replicates ? x.new_replicates.map(n).join(", ") : Object.entries(x.new_inputs ?? {}).map(([k, v]) => `${w(k)} ${n(v)}`).join(", ")))],
        ["Reason", (x) => x.reason], ["Asked by", (x) => x.requested_by_name], ["Status", (x) => <>{w(x.status)}{x.decided_by_name && <div className="hint">{x.decided_by_name}</div>}</>]],
      rowSteps: [["Approve", true, "Reviewed"], ["Refuse", false, "Rejected"]].map(([label, approve, sign]) => child({ action: "decide_correction", label: String(label), primary: approve === true, fixed: { approve }, sign: String(sign),
        done: approve ? "Correction approved; the first entry is kept as invalidated." : "Correction refused.", summary: (r) => `You compared this correction of ${r.number} with the raw data.`,
        rowWhen: (c, x) => x.status === "requested" && x.requested_by !== c.me && c.can("result.review") })) },
    documentsChild(false),
  ],
  after: (r, c, reload) => <Files kind="samples" id={r.id} files={c.files ?? []} may={["result.enter", "sample.manage"]} open={["testing", "review"].includes(r.status)} reload={reload} />,
  signatureLabel: (m) => (m === "reviewed" ? "Results reviewed and approved" : m === "rejected" ? "Rejected" : m),
};

// ---- reagents, reference standards, solutions ------------------------------------------------------------------------------------
const REAGENT: [string, string][] = [["reagent", "Reagent"], ["reference_standard", "Reference standard"], ["working_standard", "Working standard"], ["volumetric_solution", "Volumetric solution"], ["mobile_phase", "Mobile phase"], ["indicator", "Indicator"],
  ["culture_media", "Culture media"], ["column", "Column"], ["other", "Other"]];
const needsStrength = (v: Record<string, string>) => ["reference_standard", "working_standard", "volumetric_solution"].includes(v.kind);
export const reagents: KindSpec = {
  base: P, plural: "Reagents and standards", intro: "What the laboratory tests with: approved by a second person, used only within its dates, and traceable to every result. The warehouse keeps the stock; this register keeps what is on the bench.",
  createLabel: "Register one", createPermission: "reagent.manage", searchHint: "Number, name or lot", openLabel: "In use only",
  create: [{ key: "kind", label: "Kind", type: "select", options: REAGENT }, { key: "name", label: "Name", type: "text" }, { key: "source", label: "Supplier, or prepared by", type: "text" }, { key: "source_lot", label: "Lot of the supplier", type: "text", optional: true },
           { key: "lot_number", label: "Our lot number, if from the warehouse", type: "text", optional: true },
           { key: "parent_id", label: "Prepared from or standardised against", type: "lookup", lookup: "production/reagents", byId: true, optional: true }, { key: "preparation", label: "Preparation", type: "textarea", optional: true },
           { key: "received_on", label: "Received or prepared on", type: "date", initial: today }, { key: "expiry_date", label: "Expiry date", type: "date" }, { key: "open_days", label: "Days it keeps once opened", type: "number", optional: true },
           { key: "strength", label: "Potency or factor", type: "number", showIf: needsStrength }, { key: "strength_unit", label: "Unit of the potency or factor", type: "text", showIf: needsStrength, initial: () => "%" }, { key: "storage", label: "Storage", type: "text", optional: true }],
  columns: [["Name", (r) => <>{r.name}<div className="hint">{w(r.kind)}{r.source_lot ? ` · lot ${r.source_lot}` : ""}</div></>], ["Strength", (r) => (r.strength ? `${n(r.strength)} ${r.strength_unit}` : "—")], ["Use by", (r) => day(r.use_by)], ["Used for results", (r) => r.uses]],
  views: [{ key: "expired", label: "past its date", test: (r) => r.expired }, { key: "expiring", label: "expiring in 30 days", test: (r) => r.expiring }],
  status: { waiting: ["to approve", "warn"], approved: ["approved", "good"], rejected: ["rejected", "bad"], finished: ["finished", "neutral"] },
  flags: (r) => (r.expired ? ["expired"] : r.expiring ? ["expires soon"] : []),
  heading: (r) => r.name, subtitle: (r) => `${cap(w(r.kind))}, registered by ${r.registered_by_name}`,
  banner: (r) => (r.expired ? "Past its date: it can no longer be named with a result. Finish it and register a new one." : null),
  links: ({ rec: r }) => [{ to: `${P.api}/reagents/${r.id}/label`, label: "Label", file: true }],
  sections: (r) => [["Details", [["Source", r.source], ["Lot of the supplier", r.source_lot], ["Warehouse lot", r.lot_id ? <Link to={`/warehouse/lots/${r.lot_id}`}>{r.lot_number}</Link> : r.lot_number], ["Made from", r.parent_id ? <Link to={`/production/reagents/${r.parent_id}`}>{r.parent_number} {r.parent_name}</Link> : null],
    ["Preparation", r.preparation], ["Strength", r.strength ? `${n(r.strength)} ${r.strength_unit}` : null], ["Storage", r.storage], ["Received or prepared", day(r.received_on)], ["Expiry date", day(r.expiry_date)], ["Opened", day(r.opened_on)], ["Use by", r.open_days ? `${day(r.use_by)} (${r.open_days} days once opened)` : day(r.use_by)],
    ["Approved by", r.approved_by_name], ["Note", r.note]]]],
  steps: [
    { action: "decide", label: "Approve for use", primary: true, fixed: { approve: true }, sign: "Approved", done: "Approved for use.", when: (c) => c.rec.status === "waiting" && c.can("reagent.approve") && c.rec.registered_by !== c.me,
      summary: (r) => `You checked the certificate or preparation record of ${r.number} ${r.name}.`, fields: [{ key: "note", label: "Note", type: "text", optional: true }] },
    { action: "decide", label: "Reject", fixed: { approve: false }, sign: "Rejected", done: "Rejected.", when: (c) => c.rec.status === "waiting" && c.can("reagent.approve") && c.rec.registered_by !== c.me, fields: [{ key: "note", label: "Why", type: "textarea" }] },
    { action: "open", label: "Record the opening", primary: true, done: "Opening recorded.", when: (c) => c.rec.status === "approved" && !c.rec.opened_on && !c.rec.expired && c.can("reagent.manage"), fields: [{ key: "opened_on", label: "Opened on", type: "date", initial: today }] },
    { action: "finish", label: "Finish or discard", done: "Taken out of use.", when: (c) => ["waiting", "approved"].includes(c.rec.status) && c.can("reagent.manage"), fields: [{ key: "note", label: "Reason", type: "text" }] },
  ],
  children: [{ key: "results", title: "Results it was used for", columns: [["Sample", (x) => <Link to={`/production/samples/${x.id}`}>{x.number}</Link>], ["Of", (x) => x.source_ref], ["Test", (x) => w(x.test_key)], ["Result", (x) => <>{resultText(x)}{!x.within_spec && bad("out of specification")}</>],
      ["By", (x) => <>{x.entered_by_name}<div className="hint">{formatDateTime(x.entered_at)}</div></>]] },
    { key: "prepared", title: "Prepared from it", columns: [["Number", (x) => <Link to={`/production/reagents/${x.id}`}>{x.number}</Link>], ["Name", (x) => x.name], ["Use by", (x) => day(x.use_by)], ["Status", (x) => w(x.status)]] }],
  after: (r, c, reload) => <Files kind="reagents" id={r.id} files={c.files ?? []} may={["reagent.manage"]} open={["waiting", "approved"].includes(r.status)} reload={reload} />,
  signatureLabel: (m) => (m === "rejected" ? "Rejected" : "Approved for use"),
};
