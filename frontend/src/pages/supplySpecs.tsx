// Warehouse, second part: locations, receipts, requisitions, stocktakes, purchasing, customers, orders and invoices, for the
// shared list and record pages. The server decides every step; these specs only say what to show and ask for. Prices are
// missing from the server's answers for people without the right to see them, and are then left out here too.
import { Link } from "../lib/router";
import { formatDate } from "../lib/dates";
import { formatDateTime } from "../lib/useApi";
import type { FieldSpec, KindSpec, Rec, StepSpec } from "./qualitySpecs";

const W = { api: "/api/v1/warehouse", page: "/warehouse", list: "/modules/warehouse" };
export const w = (s: unknown) => (s === null || s === undefined ? "" : String(s).replace(/_/g, " "));
export const soon = (d: unknown, days: number) => Boolean(d) && String(d) <= inDays(days);
export const n = (v: unknown) => (v === null || v === undefined || v === "" ? "" : Number(v).toLocaleString("en-GB", { maximumFractionDigits: 3 }));
export const cash = (v: unknown, currency?: unknown) => (v === null || v === undefined ? "" : `${currency ? `${currency} ` : ""}${Number(v).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`);
const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const yn = (v: unknown) => (v === true ? "Yes" : v === false ? "No" : "");
const today = () => new Date().toISOString().slice(0, 10);
const inDays = (d: number) => new Date(Date.now() + d * 86400000).toISOString().slice(0, 10);
const opts = (...xs: string[]): [string, string][] => xs.map((x) => [x, w(x)]);
const reason: FieldSpec = { key: "reason", label: "Reason", type: "textarea" };
const seesMoney = (r: Rec) => r.currency !== undefined;
const lotLink = (id: unknown, number: unknown) => <Link to={`/warehouse/lots/${id}`}>{str(number)}</Link>;
const material: FieldSpec = { key: "material_id", label: "Material", type: "lookup", lookup: "materials", byId: true };
const product: FieldSpec = { key: "material_id", label: "Product", type: "lookup", lookup: "products", byId: true };
const place = (label: string, optional = false): FieldSpec => ({ key: "location", label, type: "lookup", lookup: "locations", free: true, optional });
export const STORAGE: [string, string][] = [["ambient", "Ambient (15 to 25 °C)"], ["cool", "Cool (8 to 15 °C)"], ["cold", "Cold (2 to 8 °C)"], ["frozen", "Frozen"]];
const storage: FieldSpec = { key: "storage_class", label: "Storage class", type: "select", optional: true, options: STORAGE, initial: (r) => str(r?.storage_class) };
const storageWord = (v: unknown) => STORAGE.find(([k]) => k === v)?.[1] ?? "";

// ---- documents linked to a material or a location ---------------------------------------------------------------
export const documentsChild = (permission: string) => ({
  key: "documents", title: "Controlled documents",
  columns: [["Document", (d: Rec) => <Link to={`/documents/${d.document_id}`}>{d.number}</Link>], ["Title", (d: Rec) => d.title],
            ["Version in force", (d: Rec) => (d.version_no ? `${d.version_no}, from ${formatDate(str(d.effective_at).slice(0, 10))}` : <span className="chip chip-bad">none in force</span>)]] as [string, (r: Rec) => React.ReactNode][],
  add: { action: "link_document", label: "Link a document", done: "Document linked.", noVersion: true, when: (c) => c.on("documents") && c.can(permission),
         fields: [{ key: "document_id", label: "Document", type: "lookup", lookup: "documents" }] } as StepSpec,
  rowSteps: [{ action: "unlink_document", label: "Unlink", done: "Link ended.", noVersion: true, when: () => true, rowWhen: (c) => c.can(permission), fields: [reason] }] as StepSpec[],
});

// ---- locations -----------------------------------------------------------------------------------------------------
const ZONES: [string, string][] = [["general", "General"], ["quarantine", "Quarantine"], ["released", "Released stock"], ["rejected", "Rejected goods"], ["returns", "Returned goods"], ["dispatch", "Dispatch"]];
const zoneWord = (v: unknown) => ZONES.find(([k]) => k === v)?.[1] ?? w(v);
const locationFields: FieldSpec[] = [
  { key: "name", label: "Name", type: "text", initial: (r) => str(r?.name), hint: "e.g. Raw materials store, rack 4" },
  { key: "zone", label: "Zone", type: "select", options: ZONES, initial: (r) => str(r?.zone), hint: "Decides which lots may be kept here." },
  storage,
  { key: "capacity", label: "Lots that fit", type: "number", optional: true, initial: (r) => str(r?.capacity) },
  { key: "point_id", label: "Monitoring point", type: "lookup", lookup: "points", optional: true, initial: (r) => str(r?.point_id), hint: "Its temperature and humidity readings are shown with the location." },
  { key: "restricted", label: "Restricted access (needed for controlled substances)", type: "check", optional: true, initial: (r) => (r?.restricted ? "yes" : "") },
];
const locations: KindSpec = {
  base: W, plural: "Locations", intro: "Where stock is kept. Once a location is registered here, every lot is kept in a registered one that suits its status and storage conditions.",
  createLabel: "Add a location", createPermission: "location.manage", searchHint: "Code or name", openLabel: "In use only",
  create: [{ key: "code", label: "Code", type: "text", hint: "As on the shelf label, e.g. RM-A-04" }, ...locationFields],
  columns: [["Name", (r) => r.name], ["Zone", (r) => zoneWord(r.zone)], ["Storage", (r) => storageWord(r.storage_class) || "—"],
            ["Lots", (r) => (r.capacity ? `${r.lots} of ${r.capacity}` : String(r.lots))], ["Last reading", (r) => (!r.point_code ? "not monitored" : r.last_level ? w(r.last_level) : "none yet")]],
  status: { active: ["in use", "good"], inactive: ["not in use", "neutral"] },
  views: [{ key: "excursion", label: "outside conditions", test: (r) => r.status === "active" && r.last_level === "action" }],
  flags: (r) => [...(r.last_level === "action" ? ["excursion"] : []), ...(r.restricted ? ["restricted"] : [])],
  heading: (r) => r.name,
  sections: (r) => [["Location", [["Zone", zoneWord(r.zone)], ["Storage class", storageWord(r.storage_class)], ["Restricted access", yn(r.restricted)],
    ["Lots", r.capacity ? `${r.lots} of ${r.capacity}` : String(r.lots)], ["Monitoring point", r.point_code ? `${r.point_code} ${r.point_name}` : null], ["Set up by", r.created_by_name]]]],
  steps: [{ action: "update", label: "Change", done: "Location changed.", when: (c) => c.can("location.manage"),
            explain: () => "Zone, storage class and access change only while the location is empty.",
            fields: [...locationFields, { key: "active", label: "In use", type: "check", optional: true, initial: (r) => (r?.active ? "yes" : "") }, reason] }],
  children: [
    { key: "lots", title: "Lots here", columns: [["Lot", (l) => lotLink(l.id, l.number)], ["Material", (l) => l.material_name], ["Status", (l) => w(l.status)], ["Expiry", (l) => l.expiry_date], ["In stock", (l) => `${n(l.balance)} ${l.unit}`]] },
    { key: "readings", title: "Latest readings", columns: [["When", (x) => formatDateTime(x.sampled_at)], ["Value", (x) => `${n(x.value)} ${x.unit}`],
      ["Level", (x) => (x.level === "action" ? <span className="chip chip-bad">action</span> : x.level === "alert" ? <span className="chip chip-warn">alert</span> : w(x.level))], ["Excursion", (x) => w(x.excursion) || "—"], ["Deviation", (x) => x.deviation_ref ?? "—"]] },
    documentsChild("location.manage"),
  ],
};

// ---- receipts --------------------------------------------------------------------------------------------------------
const lotLine: FieldSpec[] = [
  material, { key: "received_qty", label: "Quantity", type: "number" }, { key: "containers", label: "Containers", type: "number", optional: true },
  { key: "supplier_lot", label: "Supplier lot", type: "text", optional: true }, { key: "manufactured_on", label: "Made on", type: "date", optional: true },
  { key: "expiry_date", label: "Expiry date", type: "date", optional: true, hint: "Empty: the material's shelf life." }, { key: "retest_date", label: "Retest date", type: "date", optional: true },
  place("Quarantine location"),
];
const deliveryFields: FieldSpec[] = [
  { key: "delivery_note", label: "Delivery note", type: "text", optional: true }, { key: "vehicle", label: "Vehicle", type: "text", optional: true },
  { key: "arrival_temp", label: "Temperature on arrival (°C)", type: "number", optional: true },
];
const lines = (columns: FieldSpec[], label = "Lots", item = "Lot", add = "Add a lot"): FieldSpec => ({ key: "lines", label, type: "rows", columns, addLabel: add, itemLabel: item, initial: () => JSON.stringify([Object.fromEntries(columns.map((c) => [c.key, c.initial?.() ?? ""]))]) });
const CHECKS: [string, string][] = [["packaging_intact", "Packaging clean and intact"], ["labels_match", "Labels match the delivery note"], ["quantity_right", "Quantity right"],
  ["certificate_received", "Certificate of analysis received"], ["transport_right", "Transport conditions right"]];
const receipts: KindSpec = {
  base: W, plural: "Goods receipts", intro: "Deliveries. Every lot goes into quarantine, a second person inspects the delivery, and only then can QA release its lots.",
  createLabel: "Receive a delivery", createPermission: "stock.receive", searchHint: "Number, supplier or delivery note", openLabel: "To inspect only",
  create: [{ key: "supplier_id", label: "Supplier", type: "lookup", lookup: "vendors", optional: true, hint: "Approved suppliers. For a delivery on a purchase order, open the order and receive it there." },
           { key: "supplier_name", label: "Delivered by", type: "text", showIf: (v) => !v.supplier_id }, ...deliveryFields, lines(lotLine)],
  columns: [["Supplier", (r) => <>{r.supplier_name}<div className="hint">{r.delivery_note}</div></>], ["Order", (r) => r.order_number ?? "—"], ["Lots", (r) => String(r.lots)], ["Received", (r) => formatDateTime(r.received_at)]],
  status: { received: ["to inspect", "warn"], inspected: ["inspected", "good"] }, flags: (r) => (r.not_in_order ? ["not in order"] : []),
  heading: (r) => r.supplier_name, subtitle: (r, tz) => `Received ${formatDateTime(r.received_at, tz)} by ${r.received_by_name}`,
  sections: (r, tz) => [
    ["Delivery", [["Purchase order", r.order_id ? <Link to={`/warehouse/purchase_orders/${r.order_id}`}>{r.order_number}</Link> : null], ["Delivery note", r.delivery_note], ["Vehicle", r.vehicle],
                  ["Temperature on arrival", r.arrival_temp !== null ? `${n(r.arrival_temp)} °C` : null]]],
    ["Inspection", [...CHECKS.map(([k, label]) => [label, yn(r[k])] as [string, React.ReactNode]), ["Findings", r.inspection_note], ["Deviation", r.deviation_ref],
                    ["Inspected by", r.inspected_by_name ? `${r.inspected_by_name}, ${formatDateTime(r.inspected_at, tz)}` : null]]]],
  banner: (r) => (r.status === "inspected" && CHECKS.some(([k]) => r[k] === false) ? "Something was not in order with this delivery. QA sees this before deciding on its lots." : null),
  steps: [{ action: "inspect", label: "Inspect the delivery", primary: true, done: "Inspection recorded. QA can now decide on the lots.",
            when: (c) => c.rec.status === "received" && c.rec.received_by !== c.me && (c.can("stock.receive") || c.can("lot.release")),
            fields: [...CHECKS.map(([key, label]): FieldSpec => ({ key, label, type: "bool" })),
              { key: "inspection_note", label: "What was not in order", type: "textarea", showIf: (v) => CHECKS.some(([k]) => v[k] === "no") },
              { key: "deviation_ref", label: "Deviation raised", type: "text", optional: true, hint: "e.g. DEV-2026-0004", showIf: (v) => CHECKS.some(([k]) => v[k] === "no") }] }],
  stepHint: (r) => (r.status === "received" ? "Inspected by someone other than the person who received it." : null),
  children: [{ key: "lots", title: "Lots", columns: [["Lot", (l) => lotLink(l.id, l.number)], ["Material", (l) => <>{l.material_name}<div className="hint">{l.material_code}</div></>], ["Supplier lot", (l) => l.supplier_lot],
    ["Received", (l) => `${n(l.received_qty)} ${l.unit}${l.containers ? ` in ${l.containers} containers` : ""}`], ["Expiry", (l) => l.expiry_date], ["Location", (l) => l.location], ["Status", (l) => w(l.status)]] }],
};

// ---- requisitions -------------------------------------------------------------------------------------------------------
const requisitions: KindSpec = {
  base: W, plural: "Material requisitions", intro: "Material asked for from the warehouse: approved by someone else, reserved first expiry first, issued, and what is left comes back.",
  createLabel: "Request material", createPermission: "requisition.create", searchHint: "Number or batch",
  create: [{ key: "purpose", label: "For", type: "select", options: opts("production", "packing", "laboratory", "development", "maintenance", "other") },
           { key: "batch_ref", label: "Batch", type: "text", hint: "The number of the batch record.", showIf: (v) => ["production", "packing"].includes(v.purpose) },
           { key: "needed_on", label: "Needed on", type: "date", initial: today }, { key: "note", label: "Note", type: "text", optional: true },
           lines([material, { key: "quantity", label: "Quantity", type: "number" }], "Material", "Material", "Add a material")],
  columns: [["For", (r) => <>{w(r.purpose)}<div className="hint">{r.batch_ref}</div></>], ["Material", (r) => r.materials], ["Needed on", (r) => r.needed_on], ["Requested by", (r) => r.requested_by_name]],
  status: { requested: ["to approve", "warn"], approved: ["being issued", "info"], closed: ["closed", "good"], rejected: ["rejected", "neutral"], cancelled: ["cancelled", "neutral"] },
  flags: (r) => (r.overdue ? ["overdue"] : []), heading: (r) => `for ${w(r.purpose)}${r.batch_ref ? ` of ${r.batch_ref}` : ""}`,
  subtitle: (r, tz) => `Requested ${formatDateTime(r.requested_at, tz)} by ${r.requested_by_name}`,
  sections: (r) => [["Request", [["Needed on", r.needed_on], ["Batch", r.batch_ref], ["Note", r.note], ["Decision", r.decision_note], ["Closing note", r.close_note]]]],
  stepHint: (r) => (r.status === "approved" && r.batch_ref ? "What a dispensing step of the batch record takes is issued there, from this reservation." : null),
  steps: [
    { action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Approved. The warehouse can reserve and issue.", when: (c) => c.rec.status === "requested" && c.rec.requested_by !== c.me && c.can("requisition.approve"),
      summary: (r) => `You approve ${r.number} for ${w(r.purpose)}${r.batch_ref ? ` of ${r.batch_ref}` : ""}.` },
    { action: "reject", label: "Reject", done: "Requisition rejected.", fields: [reason], when: (c) => c.rec.status === "requested" && c.rec.requested_by !== c.me && c.can("requisition.approve") },
    { action: "reserve", label: "Reserve stock", primary: true, noVersion: true, done: "Reserved, first expiry first. Compare the amounts below: what is short is not covered.",
      when: (c) => c.rec.status === "approved" && c.can("stock.move") && (c.children.lines ?? []).some((x) => Number(x.quantity) > Number(x.reserved) + Number(x.issued)) },
    { action: "return", label: "Return material", noVersion: true, done: "Return recorded.",
      when: (c) => c.rec.status === "approved" && c.can("stock.move") && (c.children.issued ?? []).some((x) => Number(x.still_out) > 0),
      fieldsFor: (_r, children) => [
        { key: "lot_id", label: "Lot", type: "select", options: (children?.issued ?? []).filter((x) => Number(x.still_out) > 0).map((x) => [String(x.lot_id), `${x.lot_number} (${n(x.still_out)} ${x.unit} out)`]) },
        { key: "quantity", label: "Quantity", type: "number" },
        { key: "opened", label: "Containers were opened", type: "check", optional: true, hint: "Opened containers become a lot of their own in quarantine, for QA to decide on." },
        { ...place("Quarantine location"), showIf: (v) => v.opened === "yes" }, { key: "reason", label: "Why it comes back", type: "text" }],
      lookups: [place("")] },
    { action: "close", label: "Close", done: "Requisition closed.", when: (c) => c.rec.status === "approved" && c.can("stock.move") && !(c.children.reservations ?? []).some((x) => Number(x.waiting) > 0),
      fields: [{ key: "note", label: "Note (differences between issued and used)", type: "textarea", optional: true }] },
    { action: "cancel", label: "Cancel", done: "Requisition cancelled.", fields: [reason], when: (c) => c.rec.status === "requested" && (c.rec.requested_by === c.me || c.can("requisition.approve")) },
  ],
  children: [
    { key: "lines", title: "Material", columns: [["Material", (x) => <>{x.material_name}<div className="hint">{x.material_code}</div></>], ["Asked for", (x) => `${n(x.quantity)} ${x.unit}`],
      ["Reserved", (x) => n(x.reserved)], ["Issued", (x) => n(x.issued)], ["Returned", (x) => n(x.returned)], ["Used", (x) => n(Number(x.issued) - Number(x.returned))], ["Available now", (x) => n(x.available)]] },
    { key: "reservations", title: "Reserved lots", columns: [["Lot", (x) => lotLink(x.lot_id, x.lot_number)], ["Material", (x) => x.material_code], ["Location", (x) => x.location], ["Expiry", (x) => x.expiry_date],
      ["Reserved", (x) => `${n(x.quantity)} ${x.unit}`], ["Issued", (x) => n(x.issued)], ["Still to issue", (x) => <>{x.released ? "given back" : n(x.waiting)}{!x.usable && Number(x.waiting) > 0 && <span className="chip chip-bad">no longer usable</span>}</>]],
      rowSteps: [
        { action: "issue", label: "Issue", primary: true, noVersion: true, done: "Issued.", when: () => true, rowWhen: (c, x) => c.rec.status === "approved" && Number(x.waiting) > 0 && x.usable && c.can("stock.move"),
          fields: [{ key: "quantity", label: "Quantity", type: "number", initial: (x) => str(x?.waiting === undefined ? "" : Number(x.waiting)) }] },
        { action: "give_back", label: "Give back", noVersion: true, done: "The stock is available to others again.", when: () => true, rowWhen: (c, x) => c.rec.status === "approved" && Number(x.waiting) > 0 && c.can("stock.move"), fields: [reason] }] },
  ],
  signatureLabel: () => "Approved",
};

// ---- stocktakes ---------------------------------------------------------------------------------------------------------------
const stocktakes: KindSpec = {
  base: W, plural: "Stocktakes", intro: "Counts of an area or a material. What the system expects is shown only after a lot is counted; a second person resolves every difference.",
  createLabel: "Start a stocktake", createPermission: "stock.count", searchHint: "Number or scope",
  create: [{ key: "scope", label: "What is counted", type: "text", hint: "e.g. Cold store, December" }, { ...place("Only this location", true) },
           { ...material, label: "Only this material", optional: true }],
  columns: [["Scope", (r) => r.scope], ["Counted", (r) => `${r.counted} of ${r.lots}`], ["Started", (r) => formatDateTime(r.created_at)], ["By", (r) => r.created_by_name]],
  status: { open: ["counting", "info"], closed: ["closed", "good"], cancelled: ["cancelled", "neutral"] }, heading: (r) => r.scope,
  sections: (r) => [["Stocktake", [["Counted", `${r.counted} of ${r.lots} lots`], ["Closed by", r.closed_by_name], ["Note", r.close_note]]]],
  steps: [
    { action: "close", label: "Close the stocktake", primary: true, done: "Stocktake closed.", fields: [{ key: "note", label: "Note", type: "textarea", optional: true }],
      when: (c) => c.rec.status === "open" && c.can("stock.count") && (c.children.lines ?? []).every((x) => ["matched", "adjusted"].includes(x.status)) },
    { action: "cancel", label: "Cancel", done: "Stocktake cancelled.", fields: [reason], when: (c) => c.rec.status === "open" && c.can("stock.count") }],
  children: [{ key: "lines", title: "Lots to count",
    columns: [["Location", (x) => x.location], ["Lot", (x) => lotLink(x.lot_id, x.lot_number)], ["Material", (x) => x.material_name], ["Counted", (x) => (x.count_id ? `${n(x.counted_qty)} ${x.unit}` : "—")],
              ["System", (x) => (x.count_id ? n(x.system_qty) : "shown after counting")], ["Difference", (x) => (x.count_id ? n(x.difference) : "—")],
              ["Status", (x) => <>{w(x.status)}{x.reason && <div className="hint">{x.reason}</div>}</>]],
    rowSteps: [
      { action: "count", label: "Count", primary: true, noVersion: true, done: "Count recorded.", when: () => true, rowWhen: (c, x) => c.rec.status === "open" && ["to_count", "recount"].includes(x.status) && c.can("stock.count"),
        title: (_r, x) => `Count lot ${x?.lot_number} at ${x?.location}`, fields: [{ key: "counted_qty", label: "Quantity counted", type: "number" }] },
      ...([["Adjust stock", true, "Stock adjusted."], ["Count again", false, "Marked for a recount."]] as [string, boolean, string][]).map(([label, adjust, done]): StepSpec => ({
        action: "resolve", label, fixed: { adjust }, noVersion: true, done, when: () => true, fields: [reason], rowWhen: (c, x) => c.rec.status === "open" && x.status === "open" && x.counted_by !== c.me && c.can("stock.count") }))] }],
};

// ---- purchasing -----------------------------------------------------------------------------------------------------------------
const purchase_requests: KindSpec = {
  base: W, plural: "Purchase requests", intro: "Material someone asks to have bought. An approved request is ordered by purchasing.",
  createLabel: "Ask for material", createPermission: "purchase.request", searchHint: "Number or material",
  create: [material, { key: "quantity", label: "Quantity", type: "number" }, { key: "needed_on", label: "Needed on", type: "date", initial: () => inDays(30) }, { key: "justification", label: "Why", type: "textarea" }],
  columns: [["Material", (r) => <>{r.material_name}<div className="hint">{r.material_code}</div></>], ["Quantity", (r) => `${n(r.quantity)} ${r.unit}`], ["Needed on", (r) => r.needed_on], ["Requested by", (r) => r.requested_by_name]],
  status: { requested: ["to decide", "warn"], approved: ["to order", "info"], ordered: ["ordered", "good"], rejected: ["rejected", "neutral"], cancelled: ["cancelled", "neutral"] },
  flags: (r) => (r.overdue ? ["overdue"] : []), heading: (r) => r.material_name,
  sections: (r) => [["Request", [["Material", `${r.material_code} ${r.material_name}`], ["Quantity", `${n(r.quantity)} ${r.unit}`], ["Needed on", r.needed_on], ["Why", r.justification], ["Decision", r.decision_note],
    ["Purchase order", r.order_id ? <Link to={`/warehouse/purchase_orders/${r.order_id}`}>{r.order_number}</Link> : null]]]],
  steps: [
    { action: "approve", label: "Approve", primary: true, done: "Approved. Purchasing can order it.", when: (c) => c.rec.status === "requested" && c.rec.requested_by !== c.me && c.can("purchase.approve"), fields: [{ key: "note", label: "Note", type: "text", optional: true }] },
    { action: "reject", label: "Reject", done: "Request rejected.", fields: [reason], when: (c) => c.rec.status === "requested" && c.rec.requested_by !== c.me && c.can("purchase.approve") },
    { action: "cancel", label: "Cancel", done: "Request cancelled.", fields: [reason], when: (c) => ["requested", "approved"].includes(c.rec.status) && (c.rec.requested_by === c.me || c.can("purchase.approve")) }],
};
const buyLine: FieldSpec[] = [material, { key: "quantity", label: "Quantity", type: "number" }, { key: "unit_price", label: "Price per unit", type: "number" },
  { key: "request_id", label: "Purchase request", type: "lookup", lookup: "purchase_requests", optional: true }];
const purchase_orders: KindSpec = {
  base: W, plural: "Purchase orders", intro: "Orders to approved suppliers: written, approved with a signature by someone else, and received in one or more deliveries.",
  createLabel: "Write an order", createPermission: "purchase.manage", searchHint: "Number or supplier",
  create: [{ key: "supplier_id", label: "Supplier", type: "lookup", lookup: "vendors", hint: "Only suppliers approved in the supplier register." }, { key: "expected_on", label: "Expected on", type: "date", initial: () => inDays(30) },
           { key: "terms", label: "Terms", type: "text", optional: true, hint: "Payment and delivery terms" }, lines(buyLine, "Material", "Line", "Add a line")],
  columns: [["Supplier", (r) => r.supplier_name], ["Expected on", (r) => r.expected_on], ["Value", (r) => (seesMoney(r) ? cash(r.order_value, r.currency) : "—")], ["Written by", (r) => r.created_by_name]],
  status: { draft: ["draft", "neutral"], submitted: ["to approve", "warn"], approved: ["ordered", "info"], received: ["received", "good"], closed: ["closed", "good"], cancelled: ["cancelled", "neutral"] },
  flags: (r) => (r.overdue ? ["overdue"] : []), heading: (r) => r.supplier_name, subtitle: (r, tz) => `Written ${formatDateTime(r.created_at, tz)} by ${r.created_by_name}`,
  banner: (r) => (r.status === "draft" && r.note ? `Returned by the approver: ${r.note}` : !["approved", "conditional"].includes(r.supplier_status) && ["draft", "submitted", "approved"].includes(r.status) ? "The supplier register does not approve this supplier at present." : null),
  sections: (r) => [["Order", [["Supplier", <Link key="s" to={`/quality/suppliers/${r.supplier_id}`}>{`${r.supplier_number} ${r.supplier_name}`}</Link>], ["Expected on", r.expected_on], ["Terms", r.terms],
    ["Value", seesMoney(r) ? cash(r.order_value, r.currency) : null], ["Note", r.status !== "draft" ? r.note : null]]]],
  steps: [
    { action: "submit", label: "Submit for approval", primary: true, done: "Submitted for approval.", when: (c) => c.rec.status === "draft" && c.can("purchase.manage") },
    { action: "update", label: "Change", done: "Order changed.", when: (c) => c.rec.status === "draft" && c.can("purchase.manage"), lookups: buyLine,
      fieldsFor: (r, children) => [{ key: "expected_on", label: "Expected on", type: "date", initial: () => str(r.expected_on) }, { key: "terms", label: "Terms", type: "text", optional: true, initial: () => str(r.terms) },
        { ...lines([...buyLine.slice(0, 3), { key: "request_id", label: "Purchase request", type: "select", optional: true, options: (children?.lines ?? []).filter((x) => x.request_id).map((x): [string, string] => [String(x.request_id), str(x.request_number)]) }], "Material", "Line", "Add a line"),
          initial: () => JSON.stringify((children?.lines ?? []).map((x) => ({ material_id: str(x.material_id), quantity: str(Number(x.quantity)), unit_price: str(Number(x.unit_price)), request_id: str(x.request_id) }))) }] },
    { action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Approved. Goods can be received on it.", when: (c) => c.rec.status === "submitted" && c.rec.created_by !== c.me && c.can("purchase.approve"),
      summary: (r) => `You approve ${r.number} to ${r.supplier_name}${seesMoney(r) ? ` for ${cash(r.order_value, r.currency)}` : ""}.` },
    { action: "return", label: "Return to the writer", done: "Returned to the writer.", fields: [reason], when: (c) => c.rec.status === "submitted" && c.can("purchase.approve") },
    { action: "receive", label: "Receive a delivery", primary: true, done: "Delivery received into quarantine. A second person inspects it.", when: (c) => c.rec.status === "approved" && c.can("stock.receive"), lookups: lotLine,
      fieldsFor: (_r, children) => { const open = (children?.lines ?? []).filter((x) => Number(x.received) < Number(x.quantity)); return [...deliveryFields,
        { ...lines([{ key: "material_id", label: "Material", type: "select", options: (children?.lines ?? []).map((x) => [String(x.material_id), `${x.material_code} ${x.material_name} (${n(Number(x.quantity) - Number(x.received))} ${x.unit} to come)`]) }, ...lotLine.slice(1)]),
          hint: "One entry for each supplier lot. Take out what did not come.",
          initial: () => JSON.stringify(open.map((x) => ({ material_id: String(x.material_id), received_qty: str(Number(x.quantity) - Number(x.received)) }))) }]; } },
    { action: "close", label: "Close short", done: "Order closed.", fields: [reason], explain: () => "Close the order when the rest will not be delivered.", when: (c) => c.rec.status === "approved" && Number(c.rec.receipts) > 0 && (c.can("purchase.manage") || c.can("purchase.approve")) },
    { action: "cancel", label: "Cancel the order", done: "Order cancelled.", fields: [reason], when: (c) => ["draft", "submitted", "approved"].includes(c.rec.status) && Number(c.rec.receipts) === 0 && (c.can("purchase.manage") || (c.rec.status !== "draft" && c.can("purchase.approve"))) }],
  children: [
    { key: "lines", title: "Ordered", columns: [["Material", (x) => <>{x.material_name}<div className="hint">{x.material_code}{x.request_number ? ` · ${x.request_number}` : ""}</div></>], ["Ordered", (x) => `${n(x.quantity)} ${x.unit}`],
      ["Received", (x) => n(x.received)], ["Price", (x) => cash(x.unit_price) || "—"], ["Value", (x) => cash(x.line_value) || "—"]] },
    { key: "receipts", title: "Deliveries", columns: [["Receipt", (x) => <Link to={`/warehouse/receipts/${x.id}`}>{x.number}</Link>], ["Received", (x) => formatDateTime(x.received_at)], ["Delivery note", (x) => x.delivery_note], ["Lots", (x) => String(x.lots)], ["Status", (x) => (x.status === "received" ? "to inspect" : "inspected")]] }],
  signatureLabel: () => "Approved",
};

// ---- customers, quotations, orders, invoices --------------------------------------------------------------------------------------------
const customerFields: FieldSpec[] = [
  { key: "name", label: "Name", type: "text", initial: (r) => str(r?.name) }, { key: "kind", label: "Kind", type: "select", options: opts("wholesaler", "pharmacy", "hospital", "government", "export", "other"), initial: (r) => str(r?.kind) },
  { key: "address", label: "Address", type: "textarea", initial: (r) => str(r?.address) }, { key: "contact", label: "Contact", type: "text", optional: true, initial: (r) => str(r?.contact) },
  { key: "licence_no", label: "Licence number", type: "text", optional: true, initial: (r) => str(r?.licence_no) }, { key: "licence_expiry", label: "Licence valid until", type: "date", optional: true, initial: (r) => str(r?.licence_expiry) },
  { key: "payment_days", label: "Days to pay", type: "number", initial: (r) => str(r?.payment_days ?? 30) },
];
const customers: KindSpec = {
  base: W, plural: "Customers", intro: "Who may be supplied. QA approves a customer after checking its authorisation; nothing is shipped to a customer that is not approved.",
  createLabel: "Propose a customer", createPermission: "customer.manage", searchHint: "Number or name", openLabel: "Hide suspended", lateLabel: "review or licence due", create: customerFields,
  columns: [["Name", (r) => r.name], ["Kind", (r) => w(r.kind)], ["Licence", (r) => (r.licence_no ? <>{r.licence_no}{r.licence_expiry && <div className="hint">until {formatDate(r.licence_expiry)}</div>}</> : "—")], ["Next review", (r) => r.next_review ?? "—"]],
  status: { proposed: ["to approve", "warn"], approved: ["approved", "good"], suspended: ["suspended", "bad"] },
  flags: (r) => [...(r.licence_expired ? ["licence expired"] : []), ...(r.review_due ? ["review due"] : [])], heading: (r) => r.name, subtitle: (r) => `Proposed by ${r.proposed_by_name}`,
  banner: (r) => (r.status === "suspended" ? `Suspended: ${r.suspended_reason}` : null),
  sections: (r) => [["Customer", [["Kind", w(r.kind)], ["Address", r.address], ["Contact", r.contact], ["Licence", r.licence_no], ["Licence valid until", r.licence_expiry], ["Days to pay", str(r.payment_days)]]],
    ["Approval", [["Basis", r.approval_basis], ["Approved by", r.approved_by_name], ["Next review", r.next_review]]]],
  steps: [
    { action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Customer approved.", when: (c) => c.rec.proposed_by !== c.me && c.can("customer.approve") && (c.rec.status !== "approved" || c.rec.review_due),
      summary: (r) => `You approve ${r.name} to be supplied.`,
      fields: [{ key: "approval_basis", label: "How the authorisation was checked", type: "textarea", hint: "e.g. licence PH-1234 seen in the public register" }, { key: "next_review", label: "Next review", type: "date", initial: () => inDays(365) }] },
    { action: "suspend", label: "Suspend", sign: "Suspended", done: "Customer suspended. Nothing is shipped to it.", fields: [reason], when: (c) => c.rec.status === "approved" && c.can("customer.approve") },
    { action: "update", label: "Change", done: "Customer changed.", fields: [...customerFields, reason], when: (c) => c.can("customer.manage"), explain: () => "A new name, kind, address or licence needs a new approval. Contact and days to pay do not." }],
  children: [
    { key: "orders", title: "Orders", columns: [["Order", (o) => <Link to={`/warehouse/orders/${o.id}`}>{o.number}</Link>], ["Wanted on", (o) => o.requested_on], ["Status", (o) => w(o.status)]] },
    { key: "dispatches", title: "Dispatches", columns: [["Dispatch", (d) => <Link to={`/warehouse/dispatches/${d.id}`}>{d.number}</Link>], ["Product", (d) => d.material_name], ["Quantity", (d) => `${n(d.quantity)} ${d.unit}`], ["Status", (d) => w(d.status)], ["Shipped", (d) => (d.shipped_at ? formatDateTime(d.shipped_at) : "—")]] }],
  signatureLabel: (m) => (m === "rejected" ? "Suspended" : "Approved"),
};
const sellLine: FieldSpec[] = [product, { key: "quantity", label: "Quantity", type: "number" }, { key: "unit_price", label: "Price per unit", type: "number", optional: true, hint: "Empty: the price list." }];
const customer: FieldSpec = { key: "customer_id", label: "Customer", type: "lookup", lookup: "customers", hint: "Approved customers." };
const orderFields: FieldSpec[] = [{ key: "customer_ref", label: "Customer's order number", type: "text", optional: true }, { key: "requested_on", label: "Wanted on", type: "date", initial: () => inDays(7) },
  { key: "deliver_to", label: "Deliver to", type: "textarea", initial: (r) => str(r?.customer_address) }];
const soldLines = (extra: [string, (r: Rec) => React.ReactNode][] = []): [string, (r: Rec) => React.ReactNode][] => [["Product", (x) => <>{x.material_name}<div className="hint">{x.material_code}</div></>], ["Quantity", (x) => `${n(x.quantity)} ${x.unit}`],
  ["Price", (x) => <>{cash(x.unit_price) || "—"}{x.list_price !== undefined && x.list_price !== null && Number(x.list_price) !== Number(x.unit_price) && <div className="hint">list {cash(x.list_price)}</div>}</>], ["Value", (x) => cash(x.line_value) || "—"], ...extra];
const quotations: KindSpec = {
  base: W, plural: "Quotations", intro: "Offers to customers. Accepting one enters the sales order.", createLabel: "Write a quotation", createPermission: "sales.manage", searchHint: "Number or customer",
  create: [customer, { key: "valid_until", label: "Valid until", type: "date", initial: () => inDays(30) }, { key: "note", label: "Note", type: "text", optional: true }, lines(sellLine, "Products", "Product", "Add a product")],
  columns: [["Customer", (r) => r.customer_name], ["Value", (r) => cash(r.order_value, r.currency)], ["Valid until", (r) => r.valid_until], ["Written by", (r) => r.created_by_name]],
  status: { open: ["open", "info"], accepted: ["accepted", "good"], declined: ["declined", "neutral"] }, flags: (r) => (r.expired ? ["expired"] : []), heading: (r) => r.customer_name,
  sections: (r) => [["Quotation", [["Customer", <Link key="c" to={`/warehouse/customers/${r.customer_id}`}>{r.customer_name}</Link>], ["Value", cash(r.order_value, r.currency)], ["Valid until", r.valid_until], ["Note", r.note],
    ["Sales order", r.order_id ? <Link to={`/warehouse/orders/${r.order_id}`}>{r.order_number}</Link> : null], ["Declined", r.decline_note]]]],
  steps: [{ action: "accept", label: "Accepted: enter the order", primary: true, done: "Sales order entered; it waits for approval.", fields: orderFields, when: (c) => c.rec.status === "open" && !c.rec.expired && c.can("sales.manage") },
          { action: "decline", label: "Declined", done: "Quotation declined.", fields: [reason], when: (c) => c.rec.status === "open" && c.can("sales.manage") }],
  children: [{ key: "lines", title: "Products", columns: soldLines() }],
};
const orders: KindSpec = {
  base: W, plural: "Sales orders", intro: "Customer orders, from approval to delivery. Goods leave in one or more dispatches, picked first expiry first from released lots.",
  createLabel: "Enter a sales order", createPermission: "sales.manage", searchHint: "Number, customer or their order number",
  create: [customer, ...orderFields, lines(sellLine, "Products", "Product", "Add a product")],
  columns: [["Customer", (r) => <>{r.customer_name}<div className="hint">{r.customer_ref}</div></>], ["Shipped", (r) => `${n(r.shipped)} of ${n(r.ordered)}`], ["Value", (r) => (seesMoney(r) ? cash(r.order_value, r.currency) : "—")], ["Wanted on", (r) => r.requested_on]],
  status: { submitted: ["to approve", "warn"], approved: ["being delivered", "info"], completed: ["completed", "good"], rejected: ["rejected", "neutral"], cancelled: ["cancelled", "neutral"] },
  flags: (r) => (r.overdue ? ["overdue"] : []), heading: (r) => r.customer_name, subtitle: (r, tz) => `Entered ${formatDateTime(r.created_at, tz)} by ${r.created_by_name}`,
  banner: (r) => (!r.customer_ok && ["submitted", "approved"].includes(r.status) ? "The customer is not approved, or its licence has expired: the order cannot be approved or shipped." : null),
  sections: (r) => [["Order", [["Customer", <Link key="c" to={`/warehouse/customers/${r.customer_id}`}>{`${r.customer_number} ${r.customer_name}`}</Link>], ["Customer's order number", r.customer_ref], ["Quotation", r.quotation_number], ["Wanted on", r.requested_on],
    ["Deliver to", r.deliver_to], ["Value", seesMoney(r) ? cash(r.order_value, r.currency) : null], ["Note", r.note]]]],
  steps: [
    { action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Approved. The warehouse can dispatch.", when: (c) => c.rec.status === "submitted" && c.rec.customer_ok && c.rec.created_by !== c.me && c.can("sales.approve"),
      summary: (r) => `You approve ${r.number} for ${r.customer_name}${seesMoney(r) ? `, ${cash(r.order_value, r.currency)}` : ""}.` },
    { action: "reject", label: "Reject", done: "Order rejected.", fields: [reason], when: (c) => c.rec.status === "submitted" && c.rec.created_by !== c.me && c.can("sales.approve") },
    { action: "complete", label: "Complete short", done: "Order completed.", fields: [reason], explain: () => "Complete the order when the customer does not want the rest.",
      when: (c) => c.rec.status === "approved" && Number(c.rec.shipped) > 0 && !(c.children.dispatches ?? []).some((d) => d.status === "open") && (c.can("sales.manage") || c.can("sales.approve")) },
    { action: "cancel", label: "Cancel the order", done: "Order cancelled.", fields: [reason], when: (c) => ["submitted", "approved"].includes(c.rec.status) && !(c.children.dispatches ?? []).some((d) => d.status !== "cancelled") && (c.can("sales.manage") || c.can("sales.approve")) }],
  children: [
    { key: "lines", title: "Products", columns: soldLines([["Dispatched", (x) => n(x.dispatched)], ["Shipped", (x) => n(x.shipped)],
      ["Available now", (x) => <>{n(x.available)}{Number(x.available) < Number(x.quantity) - Number(x.dispatched) && <span className="chip chip-warn">short</span>}</>]]),
      rowSteps: [{ action: "dispatch", label: "Dispatch", primary: true, noVersion: true, done: "Dispatch started: open it below to pick, pack and ship.", when: () => true, rowWhen: (c, x) => c.rec.status === "approved" && Number(x.dispatched) < Number(x.quantity) && c.can("dispatch.manage"),
        title: (_r, x) => `Dispatch ${x?.material_name}`, fields: [{ key: "quantity", label: "Quantity", type: "number", hint: "Less than the whole line makes a part delivery.", initial: (x) => str(Number(x?.quantity ?? 0) - Number(x?.dispatched ?? 0)) }] }] },
    { key: "dispatches", title: "Dispatches", columns: [["Dispatch", (d) => <Link to={`/warehouse/dispatches/${d.id}`}>{d.number}</Link>], ["Product", (d) => d.material_name], ["Quantity", (d) => `${n(d.quantity)} ${d.unit}`], ["Status", (d) => w(d.status)],
      ["Delivered", (d) => (d.delivered_on ? <>{formatDate(d.delivered_on)}{d.delivery_ok === false && <span className="chip chip-bad">not in order</span>}</> : "—")], ["Invoice", (d) => d.invoice_number ?? "—"]] }],
  signatureLabel: () => "Approved",
};
const invoices: KindSpec = {
  base: W, plural: "Invoices", intro: "Invoices for shipped dispatches, with their payments. The amounts come from the sales order. This is not the company's ledger.",
  createLabel: "Issue an invoice", createPermission: "", searchHint: "Number or customer", create: [],
  columns: [["Customer", (r) => r.customer_name], ["Dispatch", (r) => r.dispatch_number], ["Total", (r) => cash(r.total, r.currency)], ["Open", (r) => cash(r.open_amount, r.currency)], ["Due", (r) => r.due_on]],
  status: { issued: ["to be paid", "warn"], paid: ["paid", "good"], void: ["void", "neutral"] }, flags: (r) => (r.overdue ? ["overdue"] : []), heading: (r) => r.customer_name, subtitle: (r) => `Issued ${formatDate(r.issued_on)} by ${r.created_by_name}`,
  sections: (r) => [["Invoice", [["Customer", `${r.customer_number} ${r.customer_name}`], ["Address", r.customer_address], ["Sales order", <Link key="o" to={`/warehouse/orders/${r.order_id}`}>{r.order_number}</Link>],
    ["Dispatch", <Link key="d" to={`/warehouse/dispatches/${r.dispatch_id}`}>{r.dispatch_number}</Link>], ["Goods", `${n(r.quantity)} ${r.unit} of ${r.material_code} ${r.material_name}`], ["Price per unit", cash(r.unit_price, r.currency)],
    ["Net", cash(r.net, r.currency)], [`Tax (${n(r.tax_pct)}%)`, cash(r.tax, r.currency)], ["Total", cash(r.total, r.currency)], ["Still open", r.status === "issued" ? cash(r.open_amount, r.currency) : null], ["Due", r.due_on], ["Voided", r.void_reason]]]],
  steps: [{ action: "pay", label: "Record a payment", primary: true, done: "Payment recorded.", when: (c) => c.rec.status === "issued" && c.can("invoice.manage"),
            fields: [{ key: "amount", label: "Amount", type: "number", initial: (r) => str(r?.open_amount) }, { key: "paid_on", label: "Paid on", type: "date", initial: today }, { key: "reference", label: "Reference", type: "text", hint: "e.g. the bank's reference" }] },
          { action: "void", label: "Void", done: "Invoice voided. The dispatch can be invoiced again.", fields: [reason], when: (c) => c.rec.status === "issued" && Number(c.rec.open_amount) === Number(c.rec.total) && c.can("invoice.manage") }],
  children: [{ key: "payments", title: "Payments", columns: [["Paid on", (p) => p.paid_on], ["Amount", (p) => cash(p.amount)], ["Reference", (p) => p.reference], ["Recorded by", (p) => p.recorded_by_name]] }],
};

export const SUPPLY: Record<string, KindSpec> = { locations, receipts, requisitions, stocktakes, purchase_requests, purchase_orders, customers, quotations, orders, invoices };

// ---- additions to the records of the first part --------------------------------------------------------------------------------------------
export const materialSteps: StepSpec[] = [
  { action: "planning", label: "Stock levels", done: "Saved.", when: (c) => c.can("material.manage"), explain: () => "Below the reorder level the material is listed as low. Levels are in the material's own unit.",
    fields: [{ key: "min_stock", label: "Minimum stock", type: "number", optional: true, initial: (r) => str(r?.min_stock ?? "") }, { key: "reorder_level", label: "Reorder level", type: "number", optional: true, initial: (r) => str(r?.reorder_level ?? "") },
             { key: "max_stock", label: "Maximum stock", type: "number", optional: true, initial: (r) => str(r?.max_stock ?? "") }, { key: "lead_time_days", label: "Days from order to delivery", type: "number", optional: true, initial: (r) => str(r?.lead_time_days ?? "") },
             { ...storage, hint: "A lot is kept only in a location of the same class." }, { key: "category", label: "Category", type: "text", optional: true, initial: (r) => str(r?.category) },
             { key: "description", label: "Description", type: "textarea", optional: true, initial: (r) => str(r?.description) }, reason] },
  { action: "set_price", label: "Set the price", done: "Price set.", noVersion: true, when: (c) => c.rec.kind === "finished" && c.can("price.manage"),
    fields: [{ key: "unit_price", label: "Price per unit", type: "number" }, { key: "valid_from", label: "From", type: "date", initial: today }] },
];
export const materialChildren: NonNullable<KindSpec["children"]> = [
  { key: "sources", title: "Approved suppliers", columns: [["Supplier", (x) => <>{x.supplier_name}<div className="hint">{x.supplier_number}</div></>], ["Manufacturer", (x) => x.manufacturer || "—"],
    ["Status", (x) => <>{w(x.status)}{!["approved", "conditional"].includes(x.supplier_status) && <span className="chip chip-bad">supplier {w(x.supplier_status)}</span>}{x.reason && <div className="hint">{x.reason}</div>}</>], ["Approved by", (x) => x.approved_by_name ?? "—"]],
    add: { action: "propose_source", label: "Propose a supplier", done: "Proposed; QA approves it.", noVersion: true, when: (c) => c.rec.kind !== "finished" && c.on("quality") && (c.can("material.manage") || c.can("purchase.manage")),
           explain: () => "Once a supplier is approved for this material, it is bought only from approved ones.", fields: [{ key: "supplier_id", label: "Supplier", type: "lookup", lookup: "vendors" }, { key: "manufacturer", label: "Manufacturer and site", type: "text", optional: true }] },
    rowSteps: [{ action: "approve_source", label: "Approve", primary: true, noVersion: true, sign: "Approved", done: "Supplier approved for this material.", when: () => true, rowWhen: (c, x) => x.status === "proposed" && x.proposed_by !== c.me && c.can("source.approve") },
               { action: "withdraw_source", label: "Withdraw", noVersion: true, done: "Withdrawn.", fields: [reason], when: () => true, rowWhen: (c, x) => x.status !== "withdrawn" && c.can("source.approve") }] },
  { key: "prices", title: "Sales prices", columns: [["From", (p) => p.valid_from], ["Price", (p) => cash(p.unit_price, p.currency)], ["Set by", (p) => p.set_by_name]] },
  documentsChild("location.manage"),
];
const QUALITY_PAGE: Record<string, string> = { deviations: "/deviations/", complaints: "/quality/complaints/", returns: "/quality/returns/", recalls: "/quality/recalls/" };
export const lotChildren: NonNullable<KindSpec["children"]> = [
  { key: "reservations", title: "Reserved for", columns: [["Requisition", (x) => <Link to={`/warehouse/requisitions/${x.requisition_id}`}>{x.number}</Link>], ["Still to issue", (x) => n(x.waiting)], ["Reserved by", (x) => x.by_name]] },
  { key: "quality", title: "Quality records that name this lot", columns: [["Record", (x) => <Link to={`${QUALITY_PAGE[x.kind]}${x.id}`}>{x.number}</Link>], ["Kind", (x) => w(x.kind).replace(/s$/, "")], ["About", (x) => x.title], ["Status", (x) => w(x.status)]] },
];
export function LotLinks({ rec }: { rec: Rec }) {
  return <section className="card"><h2>This lot elsewhere</h2><div className="action-row">
    <a className="btn btn-secondary" href={`/api/v1/warehouse/lots/${rec.id}/label`}>Status label (PDF)</a>
    <Link className="btn btn-secondary" to={`/modules/warehouse/trace?ref=${encodeURIComponent(rec.number)}`}>Where it came from and went</Link>
    {rec.receipt_id && <Link className="btn btn-secondary" to={`/warehouse/receipts/${rec.receipt_id}`}>Delivery {rec.receipt_number}</Link>}
    <Link className="btn btn-secondary" to={`/modules/quality?report=${encodeURIComponent(rec.number)}`}>Report a deviation</Link></div></section>;
}
export const dispatchSteps: StepSpec[] = [
  { action: "pack", label: "Record packing", primary: true, done: "Packed.", when: (c) => c.rec.status === "open" && Number(c.rec.picked) === Number(c.rec.quantity) && !c.rec.packed_by && c.can("dispatch.manage"),
    fields: [{ key: "packages", label: "Packages", type: "number" }, { key: "pack_note", label: "Packing note", type: "text", optional: true }] },
  { action: "ship", label: "Ship", primary: true, done: "Shipped.", when: (c) => c.rec.status === "open" && Number(c.rec.picked) === Number(c.rec.quantity) && (c.rec.packed_by || !c.rec.sales_line_id) && c.can("dispatch.manage"),
    fields: [{ key: "carrier", label: "Carrier", type: "text", optional: true }, { key: "vehicle", label: "Vehicle", type: "text", optional: true }, { key: "transport_note", label: "Transport conditions", type: "text", optional: true, hint: "e.g. data logger number, 2 to 8 °C" }] },
  { action: "deliver", label: "Record the delivery", primary: true, done: "Delivery recorded.", when: (c) => c.rec.status === "shipped" && !c.rec.delivered_on && c.can("dispatch.manage"),
    fields: [{ key: "delivered_on", label: "Delivered on", type: "date", initial: today }, { key: "delivered_to", label: "Received by", type: "text" }, { key: "delivery_ok", label: "Complete and in good condition", type: "bool" },
             { key: "note", label: "What was wrong", type: "textarea", showIf: (v) => v.delivery_ok === "no" }] },
  { action: "invoice", label: "Issue the invoice", noVersion: true, done: "Invoice issued.", when: (c) => c.rec.status === "shipped" && !!c.rec.sales_line_id && !c.rec.invoice_id && c.can("invoice.manage"),
    explain: () => "The amount comes from the sales order. Enter the tax that applies.", fields: [{ key: "tax_pct", label: "Tax (%)", type: "number", initial: () => "0" }],
    post: (rec, _row, body) => ["/api/v1/warehouse/invoices", { dispatch_id: rec.id, tax_pct: body.tax_pct }] },
];
