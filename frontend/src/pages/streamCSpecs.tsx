// Warehouse, production and QC laboratory records for the shared record page.
import { Link } from "../lib/router";
import { formatDateTime } from "../lib/useApi";
import type { FieldSpec, KindSpec, Rec, StepSpec } from "./qualitySpecs";

const W = { api: "/api/v1/warehouse", page: "/warehouse", list: "/modules/warehouse" };
const P = { api: "/api/v1/production", page: "/production", list: "/modules/production" };
const w = (s: unknown) => (s === null || s === undefined ? "" : String(s).replace(/_/g, " "));
const n = (v: unknown) => (v === null || v === undefined ? "" : String(Number(v)));
const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const opts = (...xs: string[]): [string, string][] => xs.map((x) => [x, w(x)]);
const reason: FieldSpec = { key: "reason", label: "Reason", type: "textarea" };
const limits = (r: Rec) => (r.min_value !== null && r.max_value !== null ? `${n(r.min_value)} to ${n(r.max_value)}`
  : r.min_value !== null ? `at least ${n(r.min_value)}` : r.max_value !== null ? `at most ${n(r.max_value)}` : "");

// ---- warehouse ----------------------------------------------------------------------------------------
const materials: KindSpec = {
  base: W, plural: "Materials", intro: "Material masters: what is stocked, in which unit, how long it keeps and whether it is a controlled substance.",
  createLabel: "Add a material", createPermission: "material.manage", searchHint: "Code or name", openLabel: "In use only",
  create: [
    { key: "code", label: "Code", type: "text", hint: "e.g. PARA-API" }, { key: "name", label: "Name", type: "text" },
    { key: "kind", label: "Kind", type: "select", options: opts("active_substance", "excipient", "packaging", "intermediate", "finished", "other") },
    { key: "unit", label: "Unit", type: "select", options: opts("kg", "g", "mg", "l", "ml", "units", "packs") },
    { key: "shelf_life_months", label: "Shelf life (months)", type: "number", initial: () => "24" },
    { key: "storage", label: "Storage", type: "text", optional: true, hint: "e.g. Below 25 °C, dry" },
    { key: "controlled", label: "Controlled substance (every movement is witnessed)", type: "check", optional: true },
    { key: "gtin", label: "GTIN (serialised packs)", type: "text", optional: true, hint: "14 digits with the GS1 check digit; finished packs only.",
      showIf: (v) => v.kind === "finished" },
  ],
  columns: [["Material", (r) => <>{r.name}<div className="hint">{w(r.kind)}{r.controlled ? " · controlled" : ""}</div></>],
            ["Released stock", (r) => `${n(r.available)} ${r.unit}`]],
  status: { active: ["in use", "good"], inactive: ["not in use", "neutral"] },
  heading: (r) => r.name,
  sections: (r) => [["Material", [["Kind", w(r.kind)], ["Unit", r.unit], ["Shelf life", `${r.shelf_life_months} months`], ["Storage", r.storage],
                                  ["Controlled substance", r.controlled ? "Yes: movements are witnessed" : "No"],
                                  ["GTIN", r.gtin ? `${r.gtin} (serial number per pack)` : null]]]],
  steps: [{ action: "update", label: "Change", done: "Material changed.", when: (c) => c.can("material.manage"),
            fields: [{ key: "name", label: "Name", type: "text", initial: (r) => str(r?.name) },
                     { key: "storage", label: "Storage", type: "text", optional: true, initial: (r) => str(r?.storage) },
                     { key: "shelf_life_months", label: "Shelf life (months)", type: "number", initial: (r) => str(r?.shelf_life_months) },
                     { key: "active", label: "In use", type: "check", optional: true, initial: (r) => (r?.active ? "yes" : "") }, reason] }],
  children: [{ key: "lots", title: "Lots", columns: [["Lot", (l) => l.number], ["Status", (l) => w(l.status)], ["Expiry", (l) => l.expiry_date],
                                                       ["Location", (l) => l.location], ["Balance", (l) => n(l.balance)]] }],
};

const qty: FieldSpec = { key: "quantity", label: "Quantity", type: "number" };
const lots: KindSpec = {
  base: W, plural: "Lots", intro: "Every delivery and every lot of our own product: in quarantine until QA releases it; the stock is the sum of its movements.",
  createLabel: "Receive a delivery", createPermission: "stock.receive", searchHint: "Lot, material or supplier lot", openLabel: "With stock only",
  create: [
    { key: "material_code", label: "Material code", type: "text" },
    { key: "supplier_name", label: "Supplier", type: "text", optional: true },
    { key: "supplier_lot", label: "Supplier lot (or our batch number)", type: "text", optional: true },
    { key: "received_qty", label: "Quantity received", type: "number" },
    { key: "expiry_date", label: "Expiry or retest date", type: "date", optional: true, hint: "Leave empty to use the material's shelf life." },
    { key: "location", label: "Quarantine location", type: "text" },
    { key: "delivery_note", label: "Delivery note", type: "text", optional: true },
  ],
  columns: [["Material", (r) => <>{r.material_name}<div className="hint">{r.material_code}{r.supplier_name ? ` · ${r.supplier_name}` : ""}</div></>],
            ["Balance", (r) => `${n(r.balance)} ${r.unit}`], ["Expiry", (r) => r.expiry_date], ["Location", (r) => r.location]],
  status: { quarantine: ["quarantine", "warn"], released: ["released", "good"], rejected: ["rejected", "bad"], blocked: ["blocked", "bad"] },
  flags: (r) => [...(r.expired ? ["expired"] : []), ...(r.controlled ? ["controlled"] : [])],
  heading: (r) => `${r.material_name}`, subtitle: (r, tz) => `Received ${formatDateTime(r.received_at, tz)} by ${r.received_by_name}`,
  sections: (r) => [
    ["Lot", [["Material", `${r.material_code} ${r.material_name}`], ["Supplier", r.supplier_name], ["Supplier lot", r.supplier_lot],
             ["Received", `${n(r.received_qty)} ${r.unit}`], ["In stock", `${n(r.balance)} ${r.unit}`], ["Expiry or retest", r.expiry_date],
             ["Location", r.location]]],
    ["QA decision", [["Decided by", r.decided_by_name], ["Basis", r.release_basis], ["Reason", r.status_reason]]],
  ],
  steps: [
    { action: "release", label: "Release", primary: true, sign: "Released", done: "Lot released.",
      summary: (r) => `You release ${r.number} (${r.material_name}) for use. With the laboratory on, its approved QC sample is the basis.`,
      when: (c) => ["quarantine", "blocked"].includes(c.rec.status) && c.can("lot.release") && c.rec.received_by !== c.me,
      fields: [{ key: "note", label: "Basis (e.g. certificate of analysis reviewed)", type: "text", optional: true }] },
    { action: "reject", label: "Reject", sign: "Rejected", done: "Lot rejected.", fields: [reason],
      when: (c) => c.rec.status === "quarantine" && c.can("lot.release") },
    { action: "block", label: "Block", sign: "Rejected", done: "Lot blocked.", fields: [reason],
      when: (c) => c.rec.status === "released" && c.can("lot.release") },
    { action: "issue", label: "Issue", primary: true, done: "Issued.", when: (c) => c.rec.status === "released" && !c.rec.expired && c.can("stock.move"),
      fields: [qty, { key: "reference", label: "For (batch or order)", type: "text" }] },
    { action: "return", label: "Return to stock", done: "Returned.", when: (c) => c.can("stock.move"),
      fields: [qty, { key: "reason", label: "Why", type: "text" }, { key: "reference", label: "Reference", type: "text", optional: true }] },
    { action: "transfer", label: "Move", done: "Moved.", when: (c) => c.can("stock.move"), fields: [{ key: "location", label: "New location", type: "text" }] },
    { action: "destroy", label: "Destroy", done: "Destruction recorded.", when: (c) => c.can("stock.move") && c.rec.balance > 0,
      fields: [qty, { key: "reason", label: "Why", type: "text" }, { key: "reference", label: "Certificate", type: "text", optional: true }] },
    { action: "count", label: "Count", done: "Count recorded.", noVersion: true, when: (c) => c.can("stock.count"),
      fields: [{ key: "counted_qty", label: "Quantity counted", type: "number" }] },
    { action: "commission", label: "Commission serial numbers", done: "Serial numbers commissioned.", noVersion: true,
      when: (c) => !!c.rec.gtin && c.rec.status !== "rejected" && c.can("serial.manage"),
      fields: [{ key: "count", label: "Number of packs", type: "number", hint: "One random serial number per pack; at most one per pack received." }] },
  ],
  children: [
    { key: "movements", title: "Movements",
      columns: [["When", (m) => formatDateTime(m.at, "UTC")], ["What", (m) => <>{w(m.kind)}{m.reference && <div className="hint">{m.reference}</div>}{m.reason && <div className="hint">{m.reason}</div>}</>],
                ["Quantity", (m) => n(m.quantity)], ["Balance", (m) => n(m.balance_after)], ["By", (m) => m.by_name],
                ["Witness", (m) => (!m.needs_witness ? "—" : m.witnessed_at ? m.witness_name : <span className="chip chip-warn">waiting</span>)]],
      rowSteps: [{ action: "witness", label: "Witness", primary: true, noVersion: true, sign: "Witnessed", done: "Movement witnessed.", when: () => true,
                   summary: (r) => `You witnessed this movement of the controlled substance ${r.material_name}, lot ${r.number}.`,
                   rowWhen: (c, m) => m.needs_witness && !m.witnessed_at && m.by_id !== c.me && c.can("controlled.witness") }] },
    { key: "counts", title: "Counts",
      columns: [["Counted", (c) => formatDateTime(c.counted_at, "UTC")], ["System", (c) => n(c.system_qty)], ["Counted", (c) => n(c.counted_qty)],
                ["Difference", (c) => n(c.difference)], ["By", (c) => c.counted_by_name],
                ["Status", (c) => <>{w(c.status)}{c.reason && <div className="hint">{c.reason} ({c.approved_by_name})</div>}</>]],
      rowSteps: [
        { action: "resolve_count", label: "Adjust stock", primary: true, fixed: { adjust: true }, done: "Stock adjusted.", when: () => true,
          rowWhen: (c, x) => x.status === "open" && x.counted_by !== c.me && c.can("stock.count"), fields: [reason] },
        { action: "resolve_count", label: "Count again", fixed: { adjust: false }, done: "Marked for a recount.", when: () => true,
          rowWhen: (c, x) => x.status === "open" && x.counted_by !== c.me && c.can("stock.count"), fields: [reason] },
      ] },
    { key: "serial_counts", title: "Serial numbers", columns: [["Commissioned", (x) => n(x.total)], ["Not yet shipped", (x) => n(x.commissioned)],
                                                              ["Shipped", (x) => n(x.shipped)], ["Decommissioned", (x) => n(x.decommissioned)]] },
    { key: "serials", title: "Packs", columns: [["Serial number", (x) => <code>{x.serial}</code>], ["Status", (x) => <>{w(x.status)}{x.reason && <div className="hint">{x.reason}</div>}</>],
                                                ["Order", (x) => x.dispatch_number ?? ""]],
      rowSteps: [{ action: "decommission", label: "Decommission", done: "Pack decommissioned.", when: () => true,
                   rowWhen: (c, x) => x.status === "commissioned" && c.can("serial.manage"),
                   fields: [{ key: "reason", label: "Why (damaged, sample, destroyed)", type: "text" }],
                   post: (rec, x, body) => [`/api/v1/warehouse/lots/${rec.id}/decommission`, { serial: x?.serial, reason: body.reason }] }] },
    { key: "dispatched", title: "Shipped to", columns: [["Order", (d) => d.number], ["Customer", (d) => d.customer], ["Quantity", (d) => n(d.quantity)],
                                                         ["Shipped", (d) => formatDateTime(d.shipped_at, "UTC")]] },
  ],
  signatureLabel: (m) => ({ released: "Released", rejected: "Rejected or blocked", witnessed: "Witnessed" } as Record<string, string>)[m] ?? m,
};

const dispatches: KindSpec = {
  base: W, plural: "Dispatches", intro: "Customer orders, picked first-expiry-first from released lots and shipped. Shipments tell a recall who received each lot.",
  createLabel: "Enter an order", createPermission: "dispatch.manage", searchHint: "Number or customer",
  create: [{ key: "customer", label: "Customer", type: "text" }, { key: "order_ref", label: "Customer order", type: "text", optional: true },
           { key: "material_code", label: "Product code", type: "text" }, { key: "quantity", label: "Quantity", type: "number" }],
  columns: [["Customer", (r) => <>{r.customer}<div className="hint">{r.order_ref}</div></>], ["Product", (r) => r.material_name],
            ["Quantity", (r) => `${n(r.picked)} of ${n(r.quantity)} ${r.unit} picked`]],
  status: { open: ["open", "warn"], shipped: ["shipped", "good"], cancelled: ["cancelled", "neutral"] },
  heading: (r) => r.customer,
  sections: (r, tz) => [["Order", [["Product", `${r.material_code} ${r.material_name}`], ["Quantity", `${n(r.quantity)} ${r.unit}`], ["Customer order", r.order_ref],
                                   ["Shipped", r.shipped_at ? `${formatDateTime(r.shipped_at, tz)} by ${r.shipped_by_name}` : null], ["Cancelled", r.cancel_reason]]]],
  stepHint: (r) => (r.gtin && r.status === "open" ? "A serialised product: shipping takes one commissioned serial number per pack." : null),
  steps: [
    { action: "pick", label: "Pick", primary: true, done: "Picked first expiry, first out.", noVersion: true,
      when: (c) => c.rec.status === "open" && Number(c.rec.picked) < Number(c.rec.quantity) && c.can("dispatch.manage") },
    { action: "ship", label: "Ship", primary: true, done: "Shipped.", when: (c) => c.rec.status === "open" && Number(c.rec.picked) === Number(c.rec.quantity) && c.can("dispatch.manage") },
    { action: "cancel", label: "Cancel the order", done: "Order cancelled.", fields: [reason], when: (c) => c.rec.status === "open" && c.can("dispatch.manage") },
  ],
  children: [{ key: "lines", title: "Picked lots", columns: [["Lot", (l) => l.lot_number], ["Expiry", (l) => l.expiry_date], ["Quantity", (l) => n(l.quantity)]] },
             { key: "serials", title: "Packs shipped", columns: [["Serial number", (x) => <code>{x.serial}</code>], ["Lot", (x) => x.lot_number]] }],
};

// ---- production --------------------------------------------------------------------------------------
const stepColumns: FieldSpec[] = [
  { key: "instruction", label: "Instruction", type: "text" },
  { key: "kind", label: "Kind", type: "select", options: [["check", "Check"], ["value", "Value with limits"], ["material", "Dispense a material"]], initial: () => "check" },
  { key: "unit", label: "Unit", type: "text", optional: true, showIf: (v) => v.kind !== "check" },
  { key: "min", label: "Lower limit", type: "number", optional: true, showIf: (v) => v.kind === "value" },
  { key: "max", label: "Upper limit", type: "number", optional: true, showIf: (v) => v.kind === "value" },
  { key: "material_code", label: "Material code", type: "text", showIf: (v) => v.kind === "material" },
  { key: "qty", label: "Quantity", type: "number", optional: true, showIf: (v) => v.kind === "material" },
  { key: "critical", label: "Critical: verified by a second person", type: "check", optional: true, showIf: (v) => v.kind !== "material" },
];

const mbrs: KindSpec = {
  base: P, plural: "Master batch records", intro: "How each product is made: approved versions; each batch record is copied from the approved one.",
  createLabel: "Write a master record", createPermission: "mbr.author", searchHint: "Code or product", openLabel: "Hide retired",
  create: [{ key: "code", label: "Code", type: "text", hint: "A new version is made when the code exists." }, { key: "product", label: "Product", type: "text" },
           { key: "batch_size", label: "Batch size", type: "number" }, { key: "unit", label: "Unit", type: "text", initial: () => "packs" },
           { key: "steps", label: "Steps", type: "rows", columns: stepColumns, addLabel: "Add a step", itemLabel: "Step", hint: "Dispensing steps are always verified by a second person." }],
  columns: [["Product", (r) => r.product], ["Batch size", (r) => `${n(r.batch_size)} ${r.unit}`], ["Steps", (r) => r.steps_count]],
  status: { draft: ["draft", "warn"], approved: ["approved", "good"], retired: ["retired", "neutral"] },
  heading: (r) => r.product, subtitle: (r) => `Written by ${r.author_name}`,
  sections: (r) => [["Master record", [["Batch size", `${n(r.batch_size)} ${r.unit}`], ["Approved by", r.approved_by_name]]]],
  steps: [{ action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Approved; the previous version is retired.",
            summary: (r) => `You approve ${r.number}: batches of ${r.product} are made to it from now on.`,
            when: (c) => c.rec.status === "draft" && c.can("mbr.approve") && c.rec.author_id !== c.me }],
  children: [{ key: "steps", title: "Steps", columns: [["No.", (s) => s.seq], ["Instruction", (s) => s.instruction], ["Kind", (s) => w(s.kind)],
    ["Target or limits", (s) => (s.kind === "material" ? `${s.material_code} ${s.qty ?? ""} ${s.unit ?? ""}` : s.min !== undefined || s.max !== undefined ? `${s.min ?? ""} to ${s.max ?? ""} ${s.unit ?? ""}` : "—")],
    ["Critical", (s) => (s.critical ? "yes" : "")]] }],
  signatureLabel: () => "Approved",
};

const recordFields = (r: Rec): FieldSpec[] => [
  ...(r.kind === "check" ? [{ key: "confirmed", label: "Done as written", type: "check" as const }] : []),
  ...(r.kind !== "check" ? [{ key: "value", label: `${r.kind === "material" ? "Quantity dispensed" : "Value"}${r.unit ? ` (${r.unit})` : ""}`, type: "number" as const,
                              hint: r.kind === "value" && limits(r) ? `Limits ${limits(r)}` : r.target_qty ? `Target ${n(r.target_qty)}` : undefined }] : []),
  ...(r.kind === "material" ? [{ key: "lot_number", label: `Lot of ${r.material_code}`, type: "text" as const }] : []),
  { key: "deviation_ref", label: "Deviation number", type: "text", optional: true, hint: "Needed when the value is outside the limits." },
  { key: "comment", label: "Comment", type: "text", optional: true },
];

const batches: KindSpec = {
  base: P, plural: "Batches", intro: "Executed batch records: line clearance by two people, each step by the person who did it, QA release with a signature.",
  createLabel: "Start a batch", createPermission: "batch.execute", searchHint: "Batch or product",
  create: [{ key: "mbr_code", label: "Master record code", type: "text" }, { key: "planned_qty", label: "Planned quantity", type: "number", optional: true }],
  columns: [["Product", (r) => <>{r.product}<div className="hint">{r.mbr_number}</div></>], ["Steps", (r) => `${r.steps_done} of ${r.steps_total}`]],
  status: { planned: ["line clearance", "warn"], in_progress: ["in progress", "info"], completed: ["awaiting QA", "info"], released: ["released", "good"], rejected: ["rejected", "bad"] },
  heading: (r) => r.product, subtitle: (r) => `${r.mbr_number}, ${n(r.planned_qty)} ${r.unit}`,
  sections: (r, tz) => [
    ["Line clearance", [["Checked by", r.clearance_by_name], ["What was checked", r.clearance_note], ["Verified by", r.clearance_verified_by_name],
                        ["Started", r.started_at ? formatDateTime(r.started_at, tz) : null]]],
    ["Completion and release", [["Yield", r.yield_qty !== null ? `${n(r.yield_qty)} ${r.unit}` : null], ["Completed by", r.completed_by_name],
                                ["Deviations", (r.deviations ?? []).join(", ")], ["Decision", r.release_note], ["By", r.released_by_name]]],
  ],
  steps: [
    { action: "clearance", label: "Record line clearance", primary: true, done: "Line clearance recorded; a second person verifies it.",
      when: (c) => c.rec.status === "planned" && !c.rec.clearance_by && c.can("batch.execute"),
      fields: [{ key: "clearance_note", label: "What was checked (previous product, documents, labels, cleanliness)", type: "textarea" }] },
    { action: "verify_clearance", label: "Verify line clearance and start", primary: true, sign: "Verified", done: "Line clearance verified; the batch has started.",
      when: (c) => c.rec.status === "planned" && !!c.rec.clearance_by && c.rec.clearance_by !== c.me && c.can("batch.verify") },
    { action: "complete", label: "Complete the batch", primary: true, done: "Batch completed; waiting for QA.",
      when: (c) => c.rec.status === "in_progress" && c.can("batch.execute") && (c.children.steps ?? []).every((s) => s.status !== "pending" && (!s.critical || s.status === "verified")),
      fields: [{ key: "yield_qty", label: "Yield", type: "number" }, { key: "deviations", label: "Other deviations", type: "list", optional: true }] },
    { action: "release", label: "Release", primary: true, fixed: { release: true }, sign: "Released", done: "Batch released.",
      summary: (r) => `You certify ${r.number} (${r.product}): the record is complete, its deviations closed and QC approved.`,
      when: (c) => c.rec.status === "completed" && c.can("batch.release"), fields: [{ key: "release_note", label: "Basis", type: "textarea" }] },
    { action: "release", label: "Reject", fixed: { release: false }, sign: "Rejected", done: "Batch rejected.",
      when: (c) => c.rec.status === "completed" && c.can("batch.release"), fields: [{ key: "release_note", label: "Why", type: "textarea" }] },
  ],
  children: [
    { key: "steps", title: "Steps",
      columns: [["No.", (s) => s.seq], ["Instruction", (s) => <>{s.instruction}{s.critical && <span className="chip chip-warn">critical</span>}</>],
                ["Recorded", (s) => (s.status === "pending" ? "—" : <>{s.kind === "check" ? "done" : `${n(s.value)} ${s.unit ?? ""}`}{s.lot_number && <div className="hint">lot {s.lot_number}</div>}
                  {s.within_limits === false && <div className="chip chip-bad">outside {limits(s)}</div>}{s.deviation_ref && <div className="hint">{s.deviation_ref}</div>}</>)],
                ["By", (s) => s.performed_by_name ?? ""], ["Verified", (s) => s.verified_by_name ?? (s.critical && s.status === "done" ? <span className="chip chip-warn">waiting</span> : "")]],
      rowSteps: [
        { action: "record_step", label: "Record", primary: true, done: "Step recorded.", fieldsFor: recordFields, when: () => true,
          rowWhen: (c, s) => c.rec.status === "in_progress" && s.status === "pending" && c.can("batch.execute")
            && !(c.children.steps ?? []).some((p) => p.seq < s.seq && p.status === "pending") },
        { action: "verify_step", label: "Verify", primary: true, noVersion: true, sign: "Verified", done: "Step verified.", when: () => true,
          summary: (r) => `You checked this step of ${r.number} as it was done.`,
          rowWhen: (c, s) => c.rec.status === "in_progress" && s.status === "done" && s.critical && s.performed_by !== c.me && c.can("batch.verify") },
      ] },
    { key: "samples", title: "QC samples", columns: [["Sample", (s) => s.number], ["Status", (s) => w(s.status)]] },
  ],
  signatureLabel: (m) => ({ verified: "Verified", released: "Released", rejected: "Rejected" } as Record<string, string>)[m] ?? m,
};

const testColumns: FieldSpec[] = [
  { key: "name", label: "Test", type: "text" }, { key: "method", label: "Method", type: "text", optional: true },
  { key: "unit", label: "Unit", type: "text", optional: true }, { key: "min", label: "Lower limit", type: "number", optional: true },
  { key: "max", label: "Upper limit", type: "number", optional: true },
  { key: "expected", label: "Expected (for a described result)", type: "text", optional: true },
];

const specs: KindSpec = {
  base: P, plural: "Specifications", intro: "What each material and product is tested for, with limits; approved versions.",
  createLabel: "Write a specification", createPermission: "spec.author", searchHint: "Code or subject", openLabel: "Hide retired",
  create: [{ key: "code", label: "Code", type: "text" }, { key: "subject", label: "For (material or product)", type: "text" },
           { key: "tests", label: "Tests", type: "rows", columns: testColumns, addLabel: "Add a test", itemLabel: "Test", hint: "Give limits, or the expected description." }],
  columns: [["For", (r) => r.subject], ["Tests", (r) => r.tests_count]],
  status: { draft: ["draft", "warn"], approved: ["approved", "good"], retired: ["retired", "neutral"] },
  heading: (r) => r.subject, subtitle: (r) => `Written by ${r.author_name}`,
  sections: (r) => [["Specification", [["Approved by", r.approved_by_name]]]],
  steps: [{ action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Approved; the previous version is retired.",
            when: (c) => c.rec.status === "draft" && c.can("mbr.approve") && c.rec.author_id !== c.me }],
  children: [{ key: "tests", title: "Tests", columns: [["Test", (t) => t.name], ["Method", (t) => t.method],
    ["Limits", (t) => t.expected ?? `${t.min ?? ""} to ${t.max ?? ""} ${t.unit ?? ""}`]] }],
  signatureLabel: () => "Approved",
};

const enterFields = (t: Rec): FieldSpec[] => (t.expected
  ? [{ key: "text_value", label: `${t.name}: what was seen`, type: "text", hint: `Expected: ${t.expected}` }]
  : [{ key: "value", label: `${t.name}${t.unit ? ` (${t.unit})` : ""}`, type: "number", hint: `Limits ${t.limits}` }]);

const samples: KindSpec = {
  base: P, plural: "Samples", intro: "QC samples of lots and batches, tested against the approved specification. A result out of specification opens an OOS investigation.",
  createLabel: "Register a sample", createPermission: "sample.manage", searchHint: "Sample, lot or batch",
  create: [{ key: "spec_code", label: "Specification code", type: "text" },
           { key: "source_kind", label: "Sample of", type: "select", options: [["lot", "A lot (delivery)"], ["batch", "A batch"], ["stability", "Stability"], ["other", "Other"]] },
           { key: "source_ref", label: "Lot or batch number", type: "text" }],
  columns: [["Of", (r) => `${w(r.source_kind)} ${r.source_ref}`], ["Specification", (r) => r.spec_number],
            ["Out of specification", (r) => (r.out_of_spec ? <span className="chip chip-bad">{r.out_of_spec}</span> : "—")]],
  status: { testing: ["testing", "warn"], review: ["awaiting review", "info"], approved: ["approved", "good"], rejected: ["rejected", "bad"] },
  flags: (r) => (r.open_oos ? ["OOS open"] : []),
  heading: (r) => `${w(r.source_kind)} ${r.source_ref}`, subtitle: (r, tz) => `${r.spec_number} · sampled ${formatDateTime(r.sampled_at, tz)} by ${r.sampled_by_name}`,
  banner: (r) => (r.status === "testing" && r.review_note ? `Returned by the reviewer: ${r.review_note}` : null),
  sections: (r) => [["Review", [["Reviewed by", r.reviewed_by_name], ["Note", r.review_note]]]],
  steps: [
    { action: "submit", label: "Submit for review", primary: true, done: "Submitted for review.", when: (c) => c.rec.status === "testing" && c.can("sample.manage") },
    { action: "return", label: "Return to the analyst", done: "Returned.", fields: [reason], when: (c) => c.rec.status === "review" && c.can("result.review") },
    { action: "review", label: "Approve", primary: true, fixed: { approve: true }, sign: "Reviewed", done: "Sample approved.",
      summary: (r) => `You reviewed every result of ${r.number} against ${r.spec_number} and the raw data.`,
      when: (c) => c.rec.status === "review" && c.can("result.review") && !(c.children.results ?? []).some((x) => x.entered_by === c.me) },
    { action: "review", label: "Reject", fixed: { approve: false }, sign: "Rejected", done: "Sample rejected.",
      fields: [{ key: "review_note", label: "Why", type: "textarea" }],
      when: (c) => c.rec.status === "review" && c.can("result.review") && !(c.children.results ?? []).some((x) => x.entered_by === c.me) },
  ],
  children: [
    { key: "tests", title: "Tests",
      columns: [["Test", (t) => <>{t.name}<div className="hint">{t.method}</div></>], ["Limits", (t) => t.limits],
                ["Result", (t) => (t.result ? <>{t.result.value !== null ? n(t.result.value) : t.result.text_value}{!t.result.within_spec && <span className="chip chip-bad">out of specification</span>}</> : "—")]],
      rowSteps: [{ action: "enter_result", label: "Enter result", primary: true, done: "Result entered.", noVersion: true, when: () => true,
                   fieldsFor: enterFields, rowWhen: (c, t) => c.rec.status === "testing" && !t.result && c.can("result.enter"),
                   post: (rec, t, body) => [`/api/v1/production/samples/${rec.id}/enter_result`, { ...body, test_key: t?.key }] }] },
    { key: "results", title: "All results, including invalidated",
      columns: [["Test", (r) => r.test_name], ["Result", (r) => (r.value !== null ? n(r.value) : r.text_value)], ["Within", (r) => (r.within_spec ? "yes" : "no")],
                ["Status", (r) => <>{w(r.status)}{r.invalidated_reason && <div className="hint">{r.invalidated_reason}</div>}{r.oos_number && <div className="hint">{r.oos_number}</div>}</>],
                ["By", (r) => r.entered_by_name]] },
  ],
  signatureLabel: (m) => (m === "reviewed" ? "Results reviewed and approved" : m === "rejected" ? "Rejected" : m),
};

const oos: KindSpec = {
  base: P, plural: "OOS investigations", intro: "Every result out of specification: phase I in the laboratory, phase II when no laboratory cause is found, outcome approved by QA.",
  createLabel: "", createPermission: "never", searchHint: "OOS or sample number",
  create: [],
  columns: [["Sample", (r) => `${r.sample_number} (${r.source_ref})`], ["Test", (r) => `${r.test_key}: ${n(r.value)}`], ["Outcome", (r) => w(r.outcome) || "—"]],
  status: { phase1: ["phase I", "warn"], phase2: ["phase II", "warn"], approval: ["awaiting QA", "info"], closed: ["closed", "good"] },
  heading: (r) => `${r.test_key} ${n(r.value)} on ${r.sample_number}`, subtitle: (r) => `${r.spec_number}; result by ${r.analyst_name}`,
  sections: (r) => [["Investigation", [["Phase I", r.phase1], ["Assignable laboratory cause", r.assignable_cause === null ? null : r.assignable_cause ? "Yes" : "No"],
                                       ["Phase II", r.phase2], ["Outcome", w(r.outcome)], ["Conclusion", r.conclusion], ["Deviation", r.deviation_ref],
                                       ["Investigator", r.investigator_name], ["Approved by", r.approved_by_name]]]],
  steps: [
    { action: "phase1", label: "Record phase I", primary: true, done: "Phase I recorded.", when: (c) => c.rec.status === "phase1" && c.can("oos.investigate"),
      fields: [{ key: "phase1", label: "Laboratory investigation (calculations, method, equipment, standards)", type: "textarea" },
               { key: "assignable_cause", label: "An assignable laboratory error was found", type: "bool" },
               { key: "conclusion", label: "Conclusion", type: "textarea", optional: true, showIf: (v) => v.assignable_cause === "yes" }] },
    { action: "phase2", label: "Record phase II", primary: true, done: "Phase II recorded.", when: (c) => c.rec.status === "phase2" && c.can("oos.investigate"),
      fields: [{ key: "phase2", label: "Full investigation (process, batch record, other batches)", type: "textarea" },
               { key: "outcome", label: "Outcome", type: "select", options: [["confirmed", "Confirmed: the result stands"], ["invalidated", "Invalidated: a cause was found"]] },
               { key: "conclusion", label: "Conclusion", type: "textarea" },
               { key: "deviation_ref", label: "Deviation", type: "text", optional: true, hint: "Needed for a confirmed OOS." }] },
    { action: "approve", label: "Approve the outcome", primary: true, sign: "Approved", done: "Outcome approved.",
      summary: (r) => `You approve the outcome of ${r.number}: ${w(r.outcome)}. ${r.outcome === "invalidated" ? "The result is invalidated and the test repeated." : ""}`,
      when: (c) => c.rec.status === "approval" && c.can("oos.approve") && ![c.rec.investigator_id, c.rec.analyst_id].includes(c.me) },
    { action: "return", label: "Return", done: "Returned to phase II.", fields: [reason],
      when: (c) => c.rec.status === "approval" && c.can("oos.approve") && c.rec.investigator_id !== c.me },
  ],
  signatureLabel: () => "Outcome approved",
};

// ---- methods register, stability, out-of-trend -------------------------------------------------------
const methods: KindSpec = {
  base: P, plural: "Methods", intro: "The analytical methods register: technique, validation basis and review date. A specification names a registered method only once it is approved.",
  createLabel: "Add a method", createPermission: "method.author", searchHint: "Code or title", openLabel: "Hide retired",
  create: [
    { key: "code", label: "Code", type: "text", hint: "A new version is made when the code exists." },
    { key: "title", label: "Title", type: "text" },
    { key: "technique", label: "Technique", type: "select", options: [["hplc", "HPLC"], ["gc", "GC"], ["titration", "Titration"], ["uv_vis", "UV-Vis"],
      ["ir", "IR"], ["karl_fischer", "Karl Fischer"], ["dissolution", "Dissolution"], ["microbiology", "Microbiology"], ["physical", "Physical"], ["other", "Other"]] },
    { key: "basis", label: "Basis", type: "select", options: [["compendial", "Compendial (pharmacopoeia)"], ["validated", "Validated in house"],
      ["verified", "Compendial, verified in house"], ["transferred", "Transferred"]] },
    { key: "reference", label: "Reference (monograph or report)", type: "text" },
    { key: "validated_on", label: "Validated, verified or transferred on", type: "date", showIf: (v) => !!v.basis && v.basis !== "compendial" },
    { key: "review_due", label: "Review due", type: "date" },
  ],
  columns: [["Method", (r) => <>{r.title}<div className="hint">{w(r.technique)}, {w(r.basis)}</div></>],
            ["Review due", (r) => <>{r.review_due}{r.review_overdue && <span className="chip chip-bad">overdue</span>}</>]],
  status: { draft: ["draft", "warn"], approved: ["approved", "good"], retired: ["retired", "neutral"] },
  heading: (r) => r.title, subtitle: (r) => `Entered by ${r.author_name}`,
  banner: (r) => (r.review_overdue ? "The periodic review is overdue: review the method and enter a new version." : null),
  sections: (r) => [["Method", [["Technique", w(r.technique)], ["Basis", w(r.basis)], ["Reference", r.reference], ["Validated on", r.validated_on],
                                ["Review due", r.review_due], ["Approved by", r.approved_by_name]]]],
  steps: [{ action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Method approved; the previous version is retired.",
            summary: (r) => `You approve ${r.number}, ${r.title}, on the basis of ${r.reference}.`,
            when: (c) => c.rec.status === "draft" && c.can("mbr.approve") && c.rec.author_id !== c.me }],
  children: [{ key: "specs", title: "Used in", columns: [["Specification", (x) => x.number], ["For", (x) => x.subject], ["Status", (x) => w(x.status)]] }],
  signatureLabel: () => "Approved",
};

const CONDITIONS: [string, string][] = [["25C_60RH", "25 °C / 60% RH"], ["30C_65RH", "30 °C / 65% RH"], ["30C_75RH", "30 °C / 75% RH"],
  ["40C_75RH", "40 °C / 75% RH"], ["5C", "5 °C"], ["minus20C", "−20 °C"], ["other", "Other"]];
const condition = (r: Rec) => (CONDITIONS.find(([k]) => k === r.condition)?.[1] ?? "") + (r.condition_note ? ` (${r.condition_note})` : "");

const studies: KindSpec = {
  base: P, plural: "Stability studies", intro: "Stability protocols: the batch, the storage condition and the time points; each pull is a QC sample tested against the specification, and a result that moves too far from the start opens an out-of-trend record.",
  createLabel: "Write a protocol", createPermission: "stability.manage", searchHint: "Study, product or batch", openLabel: "Open studies only",
  create: [
    { key: "product", label: "Product", type: "text" }, { key: "batch_ref", label: "Batch", type: "text" },
    { key: "spec_code", label: "Specification code", type: "text" },
    { key: "study_type", label: "Study", type: "select", options: opts("long_term", "intermediate", "accelerated", "ongoing", "in_use", "photostability") },
    { key: "condition", label: "Storage condition", type: "select", options: CONDITIONS },
    { key: "condition_note", label: "Condition", type: "text", showIf: (v) => v.condition === "other" },
    { key: "start_date", label: "Placed on stability", type: "date" },
    { key: "timepoints", label: "Time points (months)", type: "list", hint: "For example 0, 3, 6, 9, 12, 18, 24, 36", initial: () => "0, 3, 6, 9, 12, 18, 24, 36" },
    { key: "oot", label: "Out-of-trend limits", type: "rows", optional: true, addLabel: "Add a limit", itemLabel: "Limit",
      hint: "The largest change from the month 0 result before a result is out of trend.",
      columns: [{ key: "test", label: "Test (as in the specification)", type: "text" }, { key: "limit", label: "Largest change", type: "number" }] },
  ],
  createBody: (b) => {
    const rows = (b.oot as Record<string, unknown>[] | null) ?? [];
    const limits = Object.fromEntries(rows.map((r) => [String(r.test).trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, ""), r.limit]));
    const { oot: _drop, ...rest } = b;
    void _drop;
    return { ...rest, oot_limits: limits };
  },
  columns: [["Product", (r) => <>{r.product}<div className="hint">{r.batch_ref} · {w(r.study_type)}</div></>],
            ["Pulled", (r) => `${r.pulled} of ${r.points}`], ["Next due", (r) => r.next_due ?? "—"],
            ["Out of trend", (r) => (Number(r.open_oot) ? <span className="chip chip-warn">{r.open_oot} open</span> : "—")]],
  status: { draft: ["protocol draft", "warn"], active: ["on stability", "info"], completed: ["completed", "good"], cancelled: ["cancelled", "neutral"] },
  heading: (r) => `${r.product}, ${r.batch_ref}`, subtitle: (r) => `${w(r.study_type)} at ${condition(r)}; ${r.spec_number}`,
  sections: (r) => [["Protocol", [["Placed on stability", r.start_date], ["Time points", (r.timepoints ?? []).map((m: number) => `${m} m`).join(", ")],
                                  ["Out-of-trend limits", Object.entries(r.oot_limits ?? {}).map(([k, v]) => `${k}: ${v}`).join("; ") || "none"],
                                  ["Written by", r.author_name], ["Approved by", r.approved_by_name]]],
                    ["Conclusion", [["Conclusion", r.conclusion], ["By", r.completed_by_name], ["Cancelled", r.cancel_reason]]]],
  steps: [
    { action: "approve", label: "Approve the protocol", primary: true, sign: "Approved", done: "Protocol approved; the time points are scheduled.",
      summary: (r) => `You approve ${r.number}: ${r.product} ${r.batch_ref} at ${condition(r)}, tested at ${(r.timepoints ?? []).join(", ")} months.`,
      when: (c) => c.rec.status === "draft" && c.can("mbr.approve") && c.rec.author_id !== c.me },
    { action: "complete", label: "Complete the study", primary: true, done: "Study completed.",
      when: (c) => c.rec.status === "active" && c.can("stability.manage")
        && (c.children.pulls ?? []).every((x) => ["approved", "rejected"].includes(x.sample_status)) && (c.children.oot ?? []).every((o) => o.status === "closed"),
      fields: [{ key: "conclusion", label: "Conclusion (shelf life supported, trends seen)", type: "textarea" }] },
    { action: "cancel", label: "Cancel the study", done: "Study cancelled.", when: (c) => ["draft", "active"].includes(c.rec.status) && c.can("stability.manage"),
      fields: [reason] },
  ],
  children: [
    { key: "pulls", title: "Time points",
      columns: [["Month", (x) => x.month], ["Due", (x) => <>{x.due_date}{x.overdue && <span className="chip chip-bad">overdue</span>}</>],
                ["Sample", (x) => (x.sample_id ? <Link to={`/production/samples/${x.sample_id}`}>{x.sample_number}</Link> : "—")],
                ["Results", (x) => w(x.sample_status) || "—"], ["Pulled by", (x) => x.pulled_by_name ?? ""]],
      rowSteps: [{ action: "pull", label: "Pull the sample", primary: true, noVersion: true, done: "Sample pulled; enter its results on the sample.", when: () => true,
                   rowWhen: (c, x) => c.rec.status === "active" && !x.sample_id && (c.can("stability.manage") || c.can("sample.manage")) }] },
    { key: "results", title: "Results", columns: [["Test", (x) => x.test_key], ["Month", (x) => x.month],
      ["Result", (x) => (x.value !== null ? n(x.value) : x.text_value)], ["Within specification", (x) => (x.within_spec ? "yes" : <span className="chip chip-bad">no</span>)]] },
    { key: "oot", title: "Out-of-trend records", columns: [["Record", (o) => <Link to={`/production/oot/${o.id}`}>{o.number}</Link>], ["What", (o) => o.subject],
      ["Value", (o) => n(o.value)], ["Status", (o) => w(o.status)]] },
  ],
  signatureLabel: () => "Protocol approved",
};

const oot: KindSpec = {
  base: P, plural: "Out-of-trend results", intro: "Results within specification that do not fit the trend: a stability result that moved too far from the start, or a batch value that breaks a control-chart rule against earlier batches. QC assesses each one and QA closes it.",
  createLabel: "", createPermission: "never", searchHint: "Number or subject", create: [],
  columns: [["What", (r) => <>{r.subject}<div className="hint">{r.source === "process" ? "process" : "stability"}</div></>], ["Value", (r) => n(r.value)],
            ["Rule", (r) => String(r.rule).replace(/nelson_/g, "Nelson ").replace("change_from_initial", "change from initial")]],
  status: { open: ["to assess", "warn"], assessed: ["awaiting QA", "info"], closed: ["closed", "good"] },
  heading: (r) => r.subject, subtitle: (r, tz) => `Found ${formatDateTime(r.opened_at, tz)}`,
  sections: (r) => [
    ["What was found", [["Value", n(r.value)], ["Why it is out of trend", r.detail],
                        ["Sample", r.sample_id ? <Link to={`/production/samples/${r.sample_id}`}>{r.sample_number}</Link> : null],
                        ["Batch", r.batch_id ? <Link to={`/production/batches/${r.batch_id}`}>{r.batch_number}</Link> : null], ["Study", r.study_number]]],
    ["Assessment", [["Assessment", r.assessment], ["What follows", w(r.action)], ["Deviation", r.deviation_ref], ["Assessed by", r.assessed_by_name],
                    ["Closed by", r.closed_by_name]]],
  ],
  steps: [
    { action: "assess", label: "Assess", primary: true, done: "Assessment recorded; QA closes it.", when: (c) => c.rec.status === "open" && c.can("oot.assess"),
      fields: [{ key: "assessment", label: "Cause and significance", type: "textarea" },
               { key: "action", label: "What follows", type: "select", options: [["none", "Nothing further: explained"], ["monitor", "Watch the next results"], ["deviation", "A deviation is raised"]] },
               { key: "deviation_ref", label: "Deviation number", type: "text", showIf: (v) => v.action === "deviation" }] },
    { action: "close", label: "Close", primary: true, sign: "Approved", done: "Out-of-trend record closed.",
      summary: (r) => `You agree with the assessment of ${r.number}: ${w(r.action)}.`,
      when: (c) => c.rec.status === "assessed" && c.can("oos.approve") && c.rec.assessed_by !== c.me },
    { action: "return", label: "Return the assessment", done: "Returned to QC.", fields: [reason],
      when: (c) => c.rec.status === "assessed" && c.can("oos.approve") && c.rec.assessed_by !== c.me },
  ],
  signatureLabel: () => "Closed",
};

export const STREAM_C: Record<string, KindSpec> = { materials, lots, dispatches, mbrs, batches, specs, samples, oos, methods, studies, oot };
export const WAREHOUSE_KINDS: [string, string, string[]][] = [["materials", "Materials", ["stock.read"]], ["lots", "Lots", ["stock.read"]],
                                                              ["dispatches", "Dispatches", ["stock.read"]], ["verify", "Check a pack", ["stock.read"]]];
export const PRODUCTION_KINDS: [string, string, string[]][] = [["batches", "Batches", ["production.read"]], ["mbrs", "Master batch records", ["production.read"]],
  ["samples", "QC samples", ["production.read"]], ["oos", "OOS investigations", ["production.read"]], ["oot", "Out-of-trend results", ["production.read"]],
  ["studies", "Stability studies", ["production.read"]], ["trends", "Process trends", ["production.read"]], ["specs", "Specifications", ["production.read"]],
  ["methods", "Methods register", ["production.read"]]];
export type { StepSpec };
