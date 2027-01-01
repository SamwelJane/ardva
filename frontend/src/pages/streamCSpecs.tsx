// Warehouse, production and QC laboratory records for the shared record page.
import { Link } from "../lib/router";
import { formatDateTime } from "../lib/useApi";
import { P, batches, documentsChild, mbrs, orders as productionOrders, reagents, samples, specs } from "./productionSpecs";
import type { FieldSpec, KindSpec, Rec, StepSpec } from "./qualitySpecs";
import { LotLinks, STORAGE, SUPPLY, cash, dispatchSteps, lotChildren, materialChildren, materialSteps, soon } from "./supplySpecs";

const W = { api: "/api/v1/warehouse", page: "/warehouse", list: "/modules/warehouse" };
const w = (s: unknown) => (s === null || s === undefined ? "" : String(s).replace(/_/g, " "));
const n = (v: unknown) => (v === null || v === undefined ? "" : String(Number(v)));
const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const opts = (...xs: string[]): [string, string][] => xs.map((x) => [x, w(x)]);
const reason: FieldSpec = { key: "reason", label: "Reason", type: "textarea" };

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
            ["In stock", (r) => `${n(r.on_hand)} ${r.unit}`], ["Available", (r) => `${n(r.available)} ${r.unit}`], ["Reorder level", (r) => n(r.reorder_level) || "—"]],
  flags: (r) => (r.low_stock ? ["low stock"] : []),
  status: { active: ["in use", "good"], inactive: ["not in use", "neutral"] },
  heading: (r) => r.name,
  sections: (r) => [["Material", [["Kind", w(r.kind)], ["Unit", r.unit], ["Shelf life", `${r.shelf_life_months} months`], ["Storage", r.storage],
                                  ["Controlled substance", r.controlled ? "Yes: movements are witnessed" : "No"],
                                  ["GTIN", r.gtin ? `${r.gtin} (serial number per pack)` : null], ["Category", r.category], ["Storage class", STORAGE.find(([k]) => k === r.storage_class)?.[1]],
                                  ["Description", r.description]]],
    ["Stock", [["In stock", `${n(r.on_hand)} ${r.unit}`], ["Available to issue", `${n(r.available)} ${r.unit}`], ["Reserved", `${n(r.reserved)} ${r.unit}`], ["In quarantine", `${n(r.quarantine)} ${r.unit}`],
               ["Rejected or blocked", `${n(r.rejected)} ${r.unit}`], ["Minimum stock", n(r.min_stock)], ["Reorder level", n(r.reorder_level)], ["Maximum stock", n(r.max_stock)],
               ["Days from order to delivery", str(r.lead_time_days)]]]],
  steps: [...materialSteps, { action: "update", label: "Change", done: "Material changed.", when: (c) => c.can("material.manage"),
            fields: [{ key: "name", label: "Name", type: "text", initial: (r) => str(r?.name) },
                     { key: "storage", label: "Storage", type: "text", optional: true, initial: (r) => str(r?.storage) },
                     { key: "shelf_life_months", label: "Shelf life (months)", type: "number", initial: (r) => str(r?.shelf_life_months) },
                     { key: "active", label: "In use", type: "check", optional: true, initial: (r) => (r?.active ? "yes" : "") }, reason] }],
  children: [{ key: "lots", title: "Lots", columns: [["Lot", (l) => <Link to={`/warehouse/lots/${l.id}`}>{l.number}</Link>], ["Status", (l) => w(l.status)], ["Expiry", (l) => l.expiry_date],
                                                       ["Location", (l) => l.location], ["In stock", (l) => n(l.balance)], ["Reserved", (l) => n(l.reserved)], ["Available", (l) => n(l.available)]] },
             ...materialChildren],
  signatureLabel: () => "Supplier approved",
};

const qty: FieldSpec = { key: "quantity", label: "Quantity", type: "number" };
const lots: KindSpec = {
  base: W, plural: "Lots", intro: "Every delivery and every lot of our own product: in quarantine until QA releases it; the stock is the sum of its movements.",
  createLabel: "Receive a delivery", createPermission: "stock.receive", searchHint: "Lot, material or supplier lot", openLabel: "With stock only",
  create: [
    { key: "material_code", label: "Material", type: "lookup", lookup: "materials" },
    { key: "supplier_name", label: "Supplier", type: "text", optional: true },
    { key: "supplier_lot", label: "Supplier lot (or our batch number)", type: "text", optional: true },
    { key: "received_qty", label: "Quantity received", type: "number" },
    { key: "containers", label: "Containers", type: "number", optional: true },
    { key: "manufactured_on", label: "Made on", type: "date", optional: true },
    { key: "expiry_date", label: "Expiry date", type: "date", optional: true, hint: "Leave empty to use the material's shelf life." },
    { key: "retest_date", label: "Retest date", type: "date", optional: true, hint: "The lot is not issued after it until it is tested again." },
    { key: "location", label: "Quarantine location", type: "lookup", lookup: "locations", free: true },
    { key: "delivery_note", label: "Delivery note", type: "text", optional: true },
    { key: "return_number", label: "Return from a customer", type: "text", optional: true, hint: "Only for product back from a customer that QA decided to put back in stock, e.g. RET-2026-0001." },
  ],
  columns: [["Material", (r) => <>{r.material_name}<div className="hint">{r.material_code}{r.supplier_name ? ` · ${r.supplier_name}` : ""}</div></>],
            ["Balance", (r) => <>{n(r.balance)} {r.unit}{Number(r.reserved) > 0 && <div className="hint">{n(r.reserved)} reserved</div>}</>], ["Expiry", (r) => r.expiry_date], ["Location", (r) => r.location]],
  lateLabel: "released but expired",
  views: [{ key: "expired", label: "expired", test: (r) => r.expired }, { key: "expiring", label: "expiring in 90 days", test: (r) => !r.expired && soon(r.expiry_date, 90) },
          { key: "retest", label: "retest due", test: (r) => ["released", "quarantine"].includes(r.status) && soon(r.retest_date, 29) }, { key: "held", label: "rejected or blocked", test: (r) => ["rejected", "blocked"].includes(r.status) },
          { key: "count_open", label: "count difference", test: (r) => r.count_open }, { key: "unwitnessed", label: "to witness", test: (r) => r.unwitnessed }],
  status: { quarantine: ["quarantine", "warn"], released: ["released", "good"], rejected: ["rejected", "bad"], blocked: ["blocked", "bad"] },
  flags: (r) => [...(r.expired ? ["expired"] : []), ...(r.retest_due ? ["retest due"] : []), ...(r.wrong_zone ? ["wrong location"] : []), ...(r.controlled ? ["controlled"] : [])],
  heading: (r) => `${r.material_name}`, subtitle: (r, tz) => `Received ${formatDateTime(r.received_at, tz)} by ${r.received_by_name}`,
  sections: (r) => [
    ["Lot", [["Material", `${r.material_code} ${r.material_name}`], ["Supplier", r.supplier_name], ["Supplier lot", r.supplier_lot],
             ["Received", `${n(r.received_qty)} ${r.unit}${r.containers ? ` in ${r.containers} containers` : ""}`], ["In stock", `${n(r.balance)} ${r.unit}`], ["Reserved", Number(r.reserved) > 0 ? `${n(r.reserved)} ${r.unit}` : null],
             ["Available to issue", `${n(r.available)} ${r.unit}`], ["Made on", r.manufactured_on], ["Expiry date", r.expiry_date], ["Retest date", r.retest_date],
             ["Location", r.location], ["Storage", r.storage], ["Cost per unit", cash(r.unit_cost)],
             ["Delivery", r.receipt_id ? <Link to={`/warehouse/receipts/${r.receipt_id}`}>{r.receipt_number}</Link> : null], ["Purchase order", r.order_id ? <Link to={`/warehouse/purchase_orders/${r.order_id}`}>{r.order_number}</Link> : null],
             ["Taken back from lot", r.parent_lot_id ? <Link to={`/warehouse/lots/${r.parent_lot_id}`}>{r.parent_number}</Link> : null], ["Customer return", r.return_number]]],
    ["QA decision", [["Decided by", r.decided_by_name], ["Basis", r.release_basis], ["Reason", r.status_reason]]],
  ],
  banner: (r) => (r.wrong_zone ? `This lot is ${w(r.status)}, but ${r.location} is not a location for ${w(r.status)} stock. Move it.`
    : r.status === "quarantine" && r.receipt_status === "received" ? "The delivery of this lot has not been inspected yet; it can be released after that." : null),
  extra: (r) => <LotLinks rec={r} />,
  steps: [
    { action: "release", label: "Release", primary: true, sign: "Released", done: "Lot released.",
      summary: (r) => `You release ${r.number} (${r.material_name}) for use. With the laboratory on, its approved QC sample is the basis.`,
      when: (c) => ["quarantine", "blocked"].includes(c.rec.status) && c.can("lot.release") && c.rec.received_by !== c.me,
      fields: [{ key: "note", label: "Basis (e.g. certificate of analysis reviewed)", type: "text", optional: true }] },
    { action: "reject", label: "Reject", sign: "Rejected", done: "Lot rejected.", fields: [reason],
      when: (c) => c.rec.status === "quarantine" && c.can("lot.release") },
    { action: "block", label: "Block", sign: "Rejected", done: "Lot blocked.", fields: [reason],
      when: (c) => c.rec.status === "released" && c.can("lot.release") },
    { action: "issue", label: "Issue", primary: true, done: "Issued.", when: (c) => c.rec.status === "released" && !c.rec.expired && !c.rec.retest_due && Number(c.rec.available) > 0 && c.can("stock.move"),
      explain: (r) => `${n(r.available)} ${r.unit} available.`,
      fields: [qty, { key: "reference", label: "For (batch or order)", type: "text" },
               { key: "reason", label: "Reason, if another lot expires sooner", type: "text", optional: true, hint: "Stock is issued first expiry first. Another order needs a reason, which is kept." }] },
    { action: "retest", label: "Record a retest", sign: "Approved", done: "New retest date recorded.", when: (c) => !!c.rec.retest_date && ["released", "quarantine"].includes(c.rec.status) && c.can("lot.release"),
      summary: (r, v) => `You extend the retest date of ${r.number} to ${v.retest_date}.`,
      fields: [{ key: "retest_date", label: "New retest date", type: "date", hint: "Not after the expiry date." }, { key: "note", label: "Basis (e.g. QC sample and result)", type: "textarea" }] },
    { action: "return", label: "Return to stock", done: "Returned.", when: (c) => c.can("stock.move") && Number(c.rec.still_out) > 0,
      fields: [qty, { key: "reason", label: "Why", type: "text" }, { key: "reference", label: "Reference", type: "text", optional: true }] },
    { action: "transfer", label: "Move", done: "Moved.", when: (c) => c.can("stock.move"), fields: [{ key: "location", label: "New location", type: "lookup", lookup: "locations", free: true }] },
    { action: "destroy", label: "Destroy", done: "Destruction recorded.", when: (c) => c.can("stock.move") && c.rec.balance > 0,
      fields: [qty, { key: "reason", label: "Why", type: "text" }, { key: "reference", label: "Certificate", type: "text", optional: true }] },
    { action: "count", label: "Count", done: "Count recorded.", noVersion: true, when: (c) => c.can("stock.count"),
      fields: [{ key: "counted_qty", label: "Quantity counted", type: "number" }] },
    { action: "commission", label: "Commission serial numbers", done: "Serial numbers commissioned.", noVersion: true,
      when: (c) => !!c.rec.gtin && c.rec.status !== "rejected" && c.can("serial.manage"),
      fields: [{ key: "count", label: "Number of packs", type: "number", hint: "One random serial number per pack; at most one per pack received." }] },
  ],
  children: [
    ...lotChildren,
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
  signatureLabel: (m) => ({ released: "Released", rejected: "Rejected or blocked", witnessed: "Witnessed", approved: "Retest approved" } as Record<string, string>)[m] ?? m,
};

const dispatches: KindSpec = {
  base: W, plural: "Dispatches", intro: "Customer orders, picked first-expiry-first from released lots and shipped. Shipments tell a recall who received each lot.",
  createLabel: "Enter an order", createPermission: "dispatch.manage", searchHint: "Number or customer",
  create: [{ key: "customer", label: "Customer", type: "text" }, { key: "order_ref", label: "Customer order", type: "text", optional: true },
           { key: "material_code", label: "Product", type: "lookup", lookup: "products" }, { key: "quantity", label: "Quantity", type: "number" }],
  columns: [["Customer", (r) => <>{r.customer}<div className="hint">{r.sales_order ?? r.order_ref}</div></>], ["Product", (r) => r.material_name],
            ["Quantity", (r) => `${n(r.picked)} of ${n(r.quantity)} ${r.unit} picked`]],
  status: { open: ["open", "warn"], shipped: ["shipped", "good"], cancelled: ["cancelled", "neutral"] },
  views: [{ key: "in_transit", label: "not confirmed as delivered", test: (r) => r.awaiting_delivery }],
  flags: (r) => (r.delivery_ok === false ? ["delivery not in order"] : []),
  heading: (r) => r.customer,
  sections: (r, tz) => [["Order", [["Product", `${r.material_code} ${r.material_name}`], ["Quantity", `${n(r.quantity)} ${r.unit}`], ["Customer order", r.order_ref],
                                   ["Shipped", r.shipped_at ? `${formatDateTime(r.shipped_at, tz)} by ${r.shipped_by_name}` : null], ["Cancelled", r.cancel_reason],
                                   ["Sales order", r.sales_order_id ? <Link to={`/warehouse/orders/${r.sales_order_id}`}>{r.sales_order}</Link> : null], ["Customer record", r.customer_id ? <Link to={`/warehouse/customers/${r.customer_id}`}>{r.customer_number}</Link> : null],
                                   ["Deliver to", r.deliver_to]]],
    ["Packing and transport", [["Packages", str(r.packages)], ["Packing note", r.pack_note], ["Packed by", r.packed_by_name], ["Carrier", r.carrier], ["Vehicle", r.vehicle], ["Transport conditions", r.transport_note]]],
    ["Delivery and invoice", [["Delivered on", r.delivered_on], ["Received by", r.delivered_to], ["Complete and in good condition", r.delivery_ok === null || r.delivery_ok === undefined ? null : r.delivery_ok ? "Yes" : "No"], ["Findings", r.delivery_note],
                              ["Invoice", r.invoice_id ? <Link to={`/warehouse/invoices/${r.invoice_id}`}>{r.invoice_number}</Link> : null]]]],
  stepHint: (r) => (r.gtin && r.status === "open" ? "A serialised product: shipping takes one commissioned serial number per pack." : null),
  steps: [
    { action: "pick", label: "Pick", primary: true, done: "Picked first expiry, first out.", noVersion: true,
      when: (c) => c.rec.status === "open" && Number(c.rec.picked) < Number(c.rec.quantity) && c.can("dispatch.manage") },
    ...dispatchSteps,
    { action: "cancel", label: "Cancel the order", done: "Order cancelled.", fields: [reason], when: (c) => c.rec.status === "open" && c.can("dispatch.manage") },
  ],
  children: [{ key: "lines", title: "Picked lots", columns: [["Lot", (l) => (l.lot_id ? <Link to={`/warehouse/lots/${l.lot_id}`}>{l.lot_number}</Link> : l.lot_number)], ["Location", (l) => l.location], ["Expiry", (l) => l.expiry_date], ["Quantity", (l) => n(l.quantity)]] },
             { key: "serials", title: "Packs shipped", columns: [["Serial number", (x) => <code>{x.serial}</code>], ["Lot", (x) => x.lot_number]] }],
};

// ---- laboratory investigations (orders, master records, batches, specifications, samples and reagents are in productionSpecs) ----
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
  children: [{ key: "specs", title: "Used in", columns: [["Specification", (x) => x.number], ["For", (x) => x.subject], ["Status", (x) => w(x.status)]] }, documentsChild(true)],
  signatureLabel: () => "Approved",
};

export const CONDITIONS: [string, string][] = [["25C_60RH", "25 °C / 60% RH"], ["30C_65RH", "30 °C / 65% RH"], ["30C_75RH", "30 °C / 75% RH"],
  ["40C_75RH", "40 °C / 75% RH"], ["5C", "5 °C"], ["minus20C", "−20 °C"], ["other", "Other"]];
const condition = (r: Rec) => (CONDITIONS.find(([k]) => k === r.condition)?.[1] ?? "") + (r.condition_note ? ` (${r.condition_note})` : "");

const studies: KindSpec = {
  base: P, plural: "Stability studies", intro: "Stability protocols: the batch, the storage condition and the time points; each pull is a QC sample tested against the specification, and a result that moves too far from the start opens an out-of-trend record.",
  createLabel: "Write a protocol", createPermission: "stability.manage", searchHint: "Study, product or batch", openLabel: "Open studies only",
  create: [
    { key: "product", label: "Product", type: "text" }, { key: "batch_ref", label: "Batch", type: "text" },
    { key: "spec_code", label: "Specification", type: "lookup", lookup: "production/specs" },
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

export const STREAM_C: Record<string, KindSpec> = { materials, lots, dispatches, ...SUPPLY, mbrs, batches, specs, samples, oos, methods, studies, oot };
export const WAREHOUSE_KINDS: [string, string, string[]][] = [["materials", "Materials", ["stock.read"]], ["lots", "Lots", ["stock.read"]],
                                                              ["dispatches", "Dispatches", ["stock.read"]], ["verify", "Check a pack", ["stock.read"]]];
/** Production kinds by themselves: "orders" is a production order here and a sales order in the warehouse. */
export const PRODUCTION: Record<string, KindSpec> = { orders: productionOrders, mbrs, batches, specs, samples, reagents, oos, methods, studies, oot };
export const PRODUCTION_KINDS: [string, string, string[]][] = [["batches", "Batches", ["production.read"]], ["mbrs", "Master batch records", ["production.read"]],
  ["samples", "QC samples", ["production.read"]], ["oos", "OOS investigations", ["production.read"]], ["oot", "Out-of-trend results", ["production.read"]],
  ["studies", "Stability studies", ["production.read"]], ["trends", "Process trends", ["production.read"]], ["specs", "Specifications", ["production.read"]],
  ["methods", "Methods register", ["production.read"]]];
export type { StepSpec };
