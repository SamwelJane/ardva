// What each quality record type looks like and which steps it has. The
// server decides; these specs only say what to show and ask for.
import type React from "react";
import { formatDate } from "../lib/dates";
import { formatDateTime } from "../lib/useApi";

export type Rec = Record<string, any>;  // eslint-disable-line @typescript-eslint/no-explicit-any
export type Tone = "neutral" | "good" | "warn" | "bad" | "info";
export type Ctx = { rec: Rec; me: string; can: (p: string) => boolean; children: Record<string, Rec[]>; on: (module: string) => boolean };
export type FieldSpec = {
  key: string; label: string; optional?: boolean; step?: string;  // step: a long form is asked in steps, and this field starts one
  hint?: string; options?: [string, string][];
  type: "text" | "textarea" | "date" | "datetime" | "number" | "select" | "bool" | "check" | "person" | "department" | "supplier" | "lookup" | "list" | "rows" | "upload";  // upload: a file, stored at once; the record keeps its id
  lookup?: string; byId?: boolean; free?: boolean;  // lookup: a list of another register (LOOKUPS in QualityRecords); free: typed freely while that list is empty
  lines?: boolean;  // a text whose lines are sent as a list
  file?: string;  // the text can come from a file, whose name goes into this other field
  columns?: FieldSpec[]; addLabel?: string; itemLabel?: string;
  initial?: (rec?: Rec) => string; showIf?: (values: Record<string, string>) => boolean;
};
export type StepSpec = {
  action: string; label: string; title?: string | ((rec: Rec, row?: Rec) => string); primary?: boolean;
  fields?: FieldSpec[]; fieldsFor?: (row: Rec, children?: Record<string, Rec[]>) => FieldSpec[]; lookups?: FieldSpec[]; fixed?: Record<string, unknown>; sign?: string; done: string | ((row: Rec) => string); noVersion?: boolean;
  summary?: (rec: Rec, values: Record<string, string>) => string; explain?: (rec: Rec, row?: Rec) => string;
  when: (c: Ctx) => boolean; rowWhen?: (c: Ctx, row: Rec) => boolean;
  post?: (rec: Rec, row: Rec | undefined, body: Record<string, unknown>) => [string, Record<string, unknown>];
};
export type LinkSpec = { to: string; label: string; file?: boolean };  // file: the server answers with a file, not a page
export type ChildSpec = { key: string; title: string; columns: [string, (r: Rec, tz: string) => React.ReactNode][]; add?: StepSpec; rowSteps?: StepSpec[] };
export type KindSpec = {
  base?: { api: string; page: string; list: string };
  /** An address that says whether the person leads others; leaders may then create these records without a permission. */
  leadersCreate?: string;
  showAll?: boolean;  // the list starts with every record, not only the open ones
  plural: string; intro: string; createLabel: string; createPermission: string | string[]; searchHint?: string; openLabel?: string; lateLabel?: string;
  create: FieldSpec[]; createBody?: (body: Record<string, unknown>) => Record<string, unknown>; columns: [string, (r: Rec, tz: string) => React.ReactNode][]; status: Record<string, [string, Tone]>;
  views?: { key: string; label: string; test: (r: Rec) => boolean; quiet?: boolean }[];  // more ways to narrow the list, opened by the figures; quiet: shown only when chosen
  flags?: (r: Rec) => string[]; heading: (r: Rec) => string; subtitle?: (r: Rec, tz: string) => string;
  banner?: (r: Rec) => string | null; stepHint?: (r: Rec) => string | null;
  sections: (r: Rec, tz: string) => [string, [string, React.ReactNode][]][];
  extra?: (r: Rec, children: Record<string, Rec[]>) => React.ReactNode;
  after?: (r: Rec, children: Record<string, Rec[]>, reload: () => Promise<unknown>) => React.ReactNode;  // after the lists: files
  top?: (r: Rec, children: Record<string, Rec[]>) => React.ReactNode;  // between the title and the next step
  links?: (c: Ctx) => (LinkSpec | false | null | undefined)[];  // beside the title: where to go on from this record
  below?: () => React.ReactNode;  // shown under the list
  steps: StepSpec[]; children?: ChildSpec[]; showCapas?: boolean; signatureLabel?: (meaning: string) => string;
};

const w = (s: unknown) => (s === null || s === undefined ? "" : String(s).replace(/_/g, " "));
const yn = (v: unknown) => (v === true ? "Yes" : v === false ? "No" : "");
const asBool = (v: unknown) => (v === true ? "yes" : v === false ? "no" : "");
const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const today = () => new Date().toISOString().slice(0, 10);
const inDays = (n: number) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
const nowLocal = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };
const opts = (...xs: string[]): [string, string][] => xs.map((x) => [x, w(x)]);
const reason: FieldSpec = { key: "reason", label: "Reason", type: "textarea" };
const signed = (m: string) => ({ approved: "Approved", rejected: "Rejected", verified: "Verified" } as Record<string, string>)[m] ?? m;

function capaStep(source: string, label: string, ref: (rec: Rec, row?: Rec) => string, when: StepSpec["when"],
                  rowWhen?: StepSpec["rowWhen"]): StepSpec {
  return {
    action: "plan_capa", label, when, rowWhen, done: "CAPA planned.", noVersion: true,
    title: (rec, row) => `Plan a CAPA for ${ref(rec, row)}`,
    fields: [
      { key: "kind", label: "Kind", type: "select", options: [["corrective", "Corrective: removes the cause"], ["preventive", "Preventive: stops it elsewhere"]], initial: () => "corrective" },
      { key: "action", label: "Action", type: "textarea" },
      { key: "owner_id", label: "Owner", type: "person", initial: (r) => str(r?.owner_id ?? r?.investigator_id) },
      { key: "due_date", label: "Due", type: "date", initial: () => inDays(30) },
      { key: "effectiveness_criteria", label: "How its effect will be judged", type: "textarea", hint: "Measurable, e.g. no repeat in three months." },
      { key: "effectiveness_due", label: "Effectiveness check on", type: "date", initial: () => inDays(120) },
    ],
    post: (rec, row, body) => ["/api/v1/capas", { ...body, source, source_id: row?.id ?? rec.id, source_ref: ref(rec, row), deviation_id: null }],
  };
}

// ---- change control ------------------------------------------------------------------------------
const changes: KindSpec = {
  plural: "Changes", intro: "Change control: every planned change to a GMP process, system or document is assessed and approved before it is made, and reviewed afterwards.",
  createLabel: "Propose a change", createPermission: "change.propose", searchHint: "Number or title",
  create: [
    { key: "title", label: "Change, in a few words", type: "text" },
    { key: "change_type", label: "Kind of change", type: "select", options: opts("process", "equipment", "facility", "document", "material", "supplier", "computer_system", "organisation", "other") },
    { key: "description", label: "What will change", type: "textarea" },
    { key: "justification", label: "Why", type: "textarea" },
    { key: "department_id", label: "Department", type: "department", optional: true },
    { key: "temporary_until", label: "Temporary until", type: "date", optional: true, hint: "Leave empty for a permanent change." },
  ],
  columns: [["Change", (r) => <>{r.title}<div className="hint">{w(r.change_type)} · proposed by {r.proposed_by_name}</div></>],
            ["Risk", (r) => w(r.risk) || "—"], ["Open actions", (r) => str(r.open_actions)]],
  status: { proposed: ["to assess", "warn"], approval: ["awaiting decision", "info"], implementation: ["being implemented", "info"],
            review: ["awaiting review", "info"], closed: ["closed", "good"], rejected: ["rejected", "neutral"] },
  heading: (r) => r.title, subtitle: (r, tz) => `Proposed by ${r.proposed_by_name} ${formatDateTime(r.proposed_at, tz)}`,
  banner: (r) => (r.status === "proposed" && r.returned_reason ? `Returned by the approver: ${r.returned_reason}` : null),
  sections: (r) => [
    ["Proposal", [["Kind", w(r.change_type)], ["What will change", r.description], ["Why", r.justification], ["Department", r.department_name],
                  ["Temporary until", r.temporary_until]]],
    ["Assessment", [["Risk", w(r.risk)], ["Impact", r.impact_assessment], ["Regulatory impact", yn(r.regulatory_impact)],
                    ["Validation needed", yn(r.validation_needed)], ["Training needed", yn(r.training_needed)],
                    ["Documents affected", r.documents_affected], ["Assessed by", r.assessed_by_name]]],
    ["Decision and review", [["Approved by", r.status !== "rejected" ? r.approved_by_name : null], ["Rejected", r.rejected_reason],
                             ["How it was implemented", r.implemented_note], ["Review after the change", r.review_text], ["Closed by", r.closed_by_name]]],
  ],
  steps: [
    { action: "assess", label: "Assess the impact", primary: true, done: "Assessment saved; the change waits for a decision.",
      when: (c) => c.rec.status === "proposed" && c.can("change.assess") && c.rec.proposed_by !== c.me,
      fields: [{ key: "risk", label: "Risk", type: "select", options: opts("low", "medium", "high") },
               { key: "impact_assessment", label: "Impact on product, process and validated state", type: "textarea" },
               { key: "regulatory_impact", label: "Needs a regulatory variation or notification", type: "bool" },
               { key: "validation_needed", label: "Needs qualification or validation", type: "bool" },
               { key: "training_needed", label: "Needs training", type: "bool" },
               { key: "documents_affected", label: "Documents to change", type: "text", optional: true }] },
    { action: "return", label: "Return the assessment", done: "Returned to the assessor.", fields: [reason],
      when: (c) => c.rec.status === "approval" && c.can("change.approve") && c.rec.assessed_by !== c.me },
    { action: "decide", label: "Approve", primary: true, fixed: { approve: true }, sign: "Approved", done: "Change approved: it can now be implemented.",
      summary: (r) => `You approve ${r.number} (${w(r.risk)} risk). Nothing is implemented before this approval.`,
      when: (c) => c.rec.status === "approval" && c.can("change.approve") && ![c.rec.proposed_by, c.rec.assessed_by].includes(c.me) },
    { action: "decide", label: "Reject", fixed: { approve: false }, sign: "Rejected", done: "Change rejected.", fields: [reason],
      when: (c) => c.rec.status === "approval" && c.can("change.approve") && ![c.rec.proposed_by, c.rec.assessed_by].includes(c.me) },
    { action: "implemented", label: "Record as implemented", primary: true, done: "Implemented; waiting for the review after the change.",
      fields: [{ key: "implemented_note", label: "How the change was implemented", type: "textarea" }],
      when: (c) => c.rec.status === "implementation" && (c.rec.proposed_by === c.me || c.can("change.assess")) },
    { action: "close", label: "Review and close", primary: true, sign: "Verified", done: "Change reviewed and closed.",
      fields: [{ key: "review_text", label: "Did the change achieve its aim without side effects?", type: "textarea" }],
      when: (c) => c.rec.status === "review" && c.can("change.approve") && c.rec.proposed_by !== c.me },
  ],
  children: [{
    key: "actions", title: "Implementation actions",
    columns: [["No.", (a) => a.seq], ["Action", (a) => a.description], ["Owner", (a) => a.owner_name],
              ["Due", (a) => <>{a.due_date}{a.overdue && <span className="chip chip-bad">overdue</span>}</>],
              ["Status", (a) => <>{w(a.status)}{a.note && <div className="hint">{a.note}</div>}</>]],
    add: { action: "add_action", label: "Add an action", done: "Action added.", noVersion: true,
           when: (c) => ["proposed", "approval", "implementation"].includes(c.rec.status) && (c.can("change.assess") || c.can("change.approve")),
           fields: [{ key: "description", label: "Action", type: "textarea" }, { key: "owner_id", label: "Owner", type: "person" },
                    { key: "due_date", label: "Due", type: "date", initial: () => inDays(30) }] },
    rowSteps: [
      { action: "action_done", label: "Record as done", primary: true, done: "Action recorded as done.", when: () => true,
        rowWhen: (c, a) => a.status === "open" && c.rec.status === "implementation" && a.owner_id === c.me,
        fields: [{ key: "note", label: "What was done, with references", type: "textarea" }] },
      { action: "action_cancel", label: "Cancel", done: "Action cancelled.", when: () => true,
        rowWhen: (c, a) => a.status === "open" && c.can("change.assess") && !["closed", "rejected"].includes(c.rec.status),
        fields: [{ key: "note", label: "Why it is cancelled", type: "textarea" }] },
    ],
  }],
  signatureLabel: (m) => ({ approved: "Approved", rejected: "Rejected", verified: "Reviewed after the change and closed" } as Record<string, string>)[m] ?? m,
};

// ---- complaints ------------------------------------------------------------------------------------
const complaints: KindSpec = {
  plural: "Complaints", intro: "Product complaints: recorded as received, investigated with the batch record and retained samples, and answered.",
  createLabel: "Record a complaint", createPermission: "complaint.record", searchHint: "Number, product or batch",
  create: [
    { key: "received_at", step: "Who and when", label: "Received", type: "datetime", initial: nowLocal },
    { key: "channel", label: "How it came in", type: "select", options: opts("phone", "email", "letter", "visit", "distributor", "regulator", "other") },
    { key: "complainant", label: "From (organisation or person)", type: "text" },
    { key: "contact", label: "Contact details", type: "text", optional: true },
    { key: "product", step: "Product", label: "Product", type: "text" },
    { key: "batch", label: "Batch", type: "text", optional: true },
    { key: "category", step: "What was reported", label: "Kind", type: "select", options: opts("quality", "packaging", "labelling", "efficacy", "adverse_event", "suspected_falsified", "other") },
    { key: "adverse_event", label: "A patient was or may have been harmed (adverse event)", type: "check", optional: true },
    { key: "description", label: "What the complainant reported", type: "textarea" },
  ],
  columns: [["Product", (r) => <>{r.product}<div className="hint">{r.batch ? `batch ${r.batch}` : "batch not known"} · {r.complainant}</div></>],
            ["Kind", (r) => w(r.category)], ["Class", (r) => w(r.classification) || "—"], ["Investigator", (r) => r.investigator_name ?? "—"],
            ["Due", (r) => r.due_date ?? "—"]],
  status: { received: ["to classify", "warn"], investigation: ["under investigation", "info"], approval: ["awaiting approval", "info"], closed: ["closed", "good"] },
  flags: (r) => [...(r.adverse_event ? ["adverse event"] : []), ...(r.overdue ? ["overdue"] : [])],
  heading: (r) => `${r.product}${r.batch ? ` batch ${r.batch}` : ""}`,
  subtitle: (r, tz) => `Received ${formatDateTime(r.received_at, tz)} by ${w(r.channel)} from ${r.complainant}`,
  banner: (r) => (r.status === "investigation" && r.returned_reason ? `Returned by the approver: ${r.returned_reason}` : null),
  sections: (r) => [
    ["Complaint", [["Kind", w(r.category)], ["Adverse event", r.adverse_event ? "Yes: pass it to pharmacovigilance" : "No"],
                   ["What was reported", r.description], ["Contact", r.contact], ["Recorded by", r.recorded_by_name]]],
    ["Investigation", [["Class", w(r.classification)], ["Investigator", r.investigator_name ? `${r.investigator_name}, due ${formatDate(r.due_date)}` : null],
                       ["Batch record reviewed", yn(r.batch_record_reviewed)], ["Retained sample tested", yn(r.retained_sample_tested)],
                       ["Finding", w(r.finding)], ["Cause", r.root_cause], ["Conclusion", r.conclusion],
                       ["Pharmacovigilance reference", r.pv_reference], ["Deviation", r.deviation_number]]],
    ["Reply", [["Reply sent", r.responded_on], ["Reply", r.response], ["Closed by", r.closed_by_name]]],
  ],
  steps: [
    { action: "triage", label: "Classify and assign", primary: true, done: "Classified and assigned.",
      when: (c) => c.rec.status === "received" && c.can("complaint.investigate"),
      fields: [{ key: "classification", label: "Class", type: "select", options: opts("minor", "major", "critical"), hint: "Critical: risk to patients. Investigation due in 7 days, otherwise 30." },
               { key: "investigator_id", label: "Investigator", type: "person" },
               { key: "due_date", label: "Due", type: "date", optional: true }] },
    { action: "save", label: "Write the investigation", primary: true, done: "Investigation saved.",
      when: (c) => c.rec.status === "investigation" && c.rec.investigator_id === c.me,
      fields: [{ key: "batch_record_reviewed", label: "Batch record reviewed", type: "bool", optional: true, initial: (r) => asBool(r?.batch_record_reviewed) },
               { key: "retained_sample_tested", label: "Retained sample tested", type: "bool", optional: true, initial: (r) => asBool(r?.retained_sample_tested) },
               { key: "finding", label: "Finding", type: "select", optional: true, options: opts("confirmed", "not_confirmed", "inconclusive"), initial: (r) => str(r?.finding) },
               { key: "root_cause", label: "Cause", type: "textarea", optional: true, initial: (r) => str(r?.root_cause) },
               { key: "conclusion", label: "Conclusion", type: "textarea", optional: true, initial: (r) => str(r?.conclusion) },
               { key: "pv_reference", label: "Pharmacovigilance reference", type: "text", optional: true, initial: (r) => str(r?.pv_reference), hint: "Needed for an adverse event." },
               { key: "deviation_number", label: "Deviation raised", type: "text", optional: true, initial: (r) => str(r?.deviation_number), hint: "e.g. DEV-2026-0004" }] },
    { action: "submit", label: "Submit for approval", done: "Investigation submitted for approval.",
      when: (c) => c.rec.status === "investigation" && c.rec.investigator_id === c.me },
    capaStep("complaint", "Plan a CAPA", (r) => r.number, (c) => c.rec.status === "investigation" && c.can("capa.manage")),
    { action: "return", label: "Return to the investigator", done: "Returned to the investigator.", fields: [reason],
      when: (c) => c.rec.status === "approval" && c.can("complaint.approve") && c.rec.investigator_id !== c.me },
    { action: "close", label: "Approve and close", primary: true, sign: "Approved", done: "Complaint closed.",
      summary: (r, v) => `You approve the investigation of ${r.number} (${w(r.finding)}) and the reply sent on ${formatDate(v.responded_on)}.`,
      when: (c) => c.rec.status === "approval" && c.can("complaint.approve") && c.rec.investigator_id !== c.me,
      fields: [{ key: "response", label: "Reply sent to the complainant", type: "textarea" },
               { key: "responded_on", label: "Sent on", type: "date", initial: today }] },
  ],
  showCapas: true, signatureLabel: signed,
};

// ---- returned product ---------------------------------------------------------------------------------
const returns: KindSpec = {
  plural: "Returned product", intro: "Product sent back by customers stays in quarantine until QA decides what happens to it.",
  createLabel: "Record a return", createPermission: "complaint.record", searchHint: "Number, product or batch", openLabel: "Not completed",
  create: [
    { key: "customer", step: "What came back", label: "Returned by", type: "text" }, { key: "product", label: "Product", type: "text" },
    { key: "batch", label: "Batch", type: "text" }, { key: "quantity", label: "Quantity", type: "number" },
    { key: "unit", label: "Unit", type: "text", initial: () => "packs" },
    { key: "received_at", step: "Condition and reason", label: "Received", type: "datetime", initial: nowLocal },
    { key: "packaging_intact", label: "Packaging intact and unopened", type: "bool" },
    { key: "storage_assured", label: "Storage conditions known and kept", type: "bool", hint: "Documented by the customer for the whole time." },
    { key: "reason", label: "Why it was returned", type: "textarea" },
    { key: "complaint_number", label: "Complaint", type: "text", optional: true, hint: "e.g. CMP-2026-0002" },
  ],
  columns: [["Product", (r) => <>{r.product}<div className="hint">batch {r.batch}</div></>], ["Returned by", (r) => r.customer],
            ["Quantity", (r) => `${Number(r.quantity)} ${r.unit}`], ["Decision", (r) => w(r.disposition) || "—"]],
  status: { quarantine: ["in quarantine", "warn"], decided: ["decided", "info"], completed: ["completed", "good"] },
  heading: (r) => `${r.product} batch ${r.batch}`, subtitle: (r, tz) => `From ${r.customer}, received ${formatDateTime(r.received_at, tz)}`,
  sections: (r) => [
    ["Return", [["Quantity", `${Number(r.quantity)} ${r.unit}`], ["Why", r.reason], ["Packaging intact", yn(r.packaging_intact)],
                ["Storage assured", yn(r.storage_assured)], ["Complaint", r.complaint_number], ["Recorded by", r.recorded_by_name]]],
    ["Decision", [["Decision", w(r.disposition)], ["Justification", r.justification], ["Decided by", r.decided_by_name],
                  ["Done", r.completed_note], ["Done by", r.completed_by_name]]],
  ],
  stepHint: (r) => (r.status === "quarantine" && !(r.packaging_intact && r.storage_assured)
    ? "This product cannot go back to stock: its packaging or storage is not assured." : null),
  steps: [
    { action: "decide", label: "Decide", primary: true, sign: "Approved", done: "Decision recorded.",
      summary: (r, v) => `${r.number}: ${w(v.disposition)}. ${v.justification}`,
      when: (c) => c.rec.status === "quarantine" && c.can("return.decide"),
      fields: [{ key: "disposition", label: "What happens to it", type: "select", options: opts("return_to_stock", "destroy", "retain_for_investigation") },
               { key: "justification", label: "Justification", type: "textarea" }] },
    { action: "complete", label: "Record as done", primary: true, done: "Recorded as done.",
      when: (c) => c.rec.status === "decided" && (c.can("complaint.record") || c.can("return.decide")),
      fields: [{ key: "completed_note", label: "What was done (e.g. destruction certificate)", type: "textarea" }] },
  ],
  signatureLabel: (m) => (m === "approved" ? "Decision signed" : signed(m)),
};

// ---- recalls ------------------------------------------------------------------------------------------
const recalls: KindSpec = {
  plural: "Recalls", intro: "Recalls and mock recalls: decided by QA, the authority told, every customer contacted and the quantities reconciled.",
  createLabel: "Propose a recall", createPermission: "recall.manage", searchHint: "Number, product or batch",
  create: [
    { key: "product", label: "Product", type: "text" },
    { key: "batches", label: "Batches", type: "list", hint: "Separate with commas" },
    { key: "recall_class", label: "Class", type: "select", options: [["I", "Class I: risk to life or serious harm"], ["II", "Class II: may cause illness or mistreatment"], ["III", "Class III: unlikely to cause harm"]] },
    { key: "recall_level", label: "Down to", type: "select", options: opts("wholesale", "pharmacy", "patient") },
    { key: "reason", label: "Why", type: "textarea" },
    { key: "is_mock", label: "Mock recall (a test of the procedure)", type: "check", optional: true },
  ],
  columns: [["Product", (r) => <>{r.product}<div className="hint">{(r.batches ?? []).join(", ")}</div></>], ["Class", (r) => r.recall_class],
            ["Down to", (r) => w(r.recall_level)], ["Customers", (r) => `${r.contacts}${r.not_notified ? ` (${r.not_notified} not told)` : ""}`]],
  status: { proposed: ["proposed", "warn"], in_progress: ["in progress", "info"], closed: ["closed", "good"], not_recalled: ["not recalled", "neutral"] },
  flags: (r) => (r.is_mock ? ["mock recall"] : []),
  heading: (r) => `${r.product} ${(r.batches ?? []).join(", ")}`, subtitle: (r, tz) => `Class ${r.recall_class}, proposed by ${r.proposed_by_name} ${formatDateTime(r.proposed_at, tz)}`,
  sections: (r, tz) => [
    ["Recall", [["Why", r.reason], ["Down to", w(r.recall_level)], ["Complaint", r.complaint_number], ["Deviation", r.deviation_number]]],
    ["Decision", [["Decided by", r.decided_by_name], ["Decision", r.decision_note],
                  ["Authority told", r.authority_notified_at ? `${formatDateTime(r.authority_notified_at, tz)}${r.authority_reference ? ` (${r.authority_reference})` : ""}` : null]]],
    ["Reconciliation", [["Listed as supplied", r.status !== "proposed" ? Number(r.listed_supplied) : null], ["Listed as returned", r.status !== "proposed" ? Number(r.listed_returned) : null],
                        ["Distributed", r.quantity_distributed !== null ? Number(r.quantity_distributed) : null],
                        ["Recovered", r.quantity_recovered !== null ? Number(r.quantity_recovered) : null], ["Effectiveness", r.effectiveness], ["Closed by", r.closed_by_name]]],
  ],
  steps: [
    { action: "fill_from_shipments", label: "Add customers from shipments", noVersion: true, done: "Customers who received the batches were added.",
      when: (c) => ["proposed", "in_progress"].includes(c.rec.status) && c.can("recall.manage") && c.on("warehouse") },
    { action: "decide", label: "Decide to recall", primary: true, fixed: { recall: true }, sign: "Approved", done: "Recall started.",
      summary: (r) => `You decide to recall ${r.product} ${(r.batches ?? []).join(", ")} (class ${r.recall_class}) down to ${w(r.recall_level)} level.`,
      when: (c) => c.rec.status === "proposed" && c.can("recall.approve") && c.rec.proposed_by !== c.me,
      fields: [{ key: "decision_note", label: "Reason for the decision", type: "textarea" },
               { key: "authority_notified_at", label: "Competent authority told", type: "datetime", optional: true, hint: "Needed for a real recall." },
               { key: "authority_reference", label: "Authority reference", type: "text", optional: true }] },
    { action: "decide", label: "Decide not to recall", fixed: { recall: false }, sign: "Rejected", done: "Recorded: no recall.",
      when: (c) => c.rec.status === "proposed" && c.can("recall.approve") && c.rec.proposed_by !== c.me,
      fields: [{ key: "decision_note", label: "Why there is no recall", type: "textarea" }] },
    { action: "close", label: "Reconcile and close", primary: true, sign: "Verified", done: "Recall closed.",
      when: (c) => c.rec.status === "in_progress" && c.can("recall.approve") && c.rec.proposed_by !== c.me,
      fields: [{ key: "quantity_distributed", label: "Quantity distributed", type: "number", initial: (r) => str(Number(r?.listed_supplied ?? 0)) },
               { key: "quantity_recovered", label: "Quantity recovered", type: "number", initial: (r) => str(Number(r?.listed_returned ?? 0)) },
               { key: "effectiveness", label: "Was the recall effective?", type: "textarea" }] },
  ],
  children: [{
    key: "contacts", title: "Customers who received the batches",
    columns: [["Customer", (c) => c.customer], ["Batch", (c) => c.batch], ["Supplied", (c) => Number(c.quantity_supplied)],
              ["Told", (c) => (c.notified_at ? formatDateTime(c.notified_at, "UTC") : <span className="chip chip-warn">not yet</span>)],
              ["Returned", (c) => (c.quantity_returned === null ? "—" : Number(c.quantity_returned))]],
    add: { action: "add_contact", label: "Add a customer", done: "Customer added.", noVersion: true,
           when: (c) => ["proposed", "in_progress"].includes(c.rec.status) && c.can("recall.manage"),
           fields: [{ key: "customer", label: "Customer", type: "text" }, { key: "batch", label: "Batch", type: "text", initial: (r) => str(r?.batches?.[0]) },
                    { key: "quantity_supplied", label: "Quantity supplied", type: "number" }] },
    rowSteps: [{ action: "update_contact", label: "Update", done: "Customer updated.", when: () => true,
                 rowWhen: (c) => ["proposed", "in_progress"].includes(c.rec.status) && c.can("recall.manage"),
                 fields: [{ key: "notified", label: "The customer has been told", type: "check", optional: true, initial: (r) => (r?.notified_at ? "yes" : "") },
                          { key: "quantity_returned", label: "Quantity returned", type: "number", optional: true, initial: (r) => (r?.quantity_returned === null || r?.quantity_returned === undefined ? "" : str(Number(r.quantity_returned))) },
                          { key: "note", label: "Note", type: "text", optional: true, initial: (r) => str(r?.note) }] }],
  }],
  signatureLabel: (m) => ({ approved: "Recall decided", rejected: "Decided not to recall", verified: "Reconciled and closed" } as Record<string, string>)[m] ?? m,
};

// ---- suppliers ----------------------------------------------------------------------------------------
const suppliers: KindSpec = {
  plural: "Suppliers", intro: "Approved suppliers of materials and services. GMP suppliers need a quality agreement; high-risk suppliers need an audit.",
  createLabel: "Propose a supplier", createPermission: "supplier.manage", searchHint: "Code, name or material", openLabel: "Hide disqualified",
  create: [
    { key: "name", label: "Name", type: "text" },
    { key: "kind", label: "Supplies", type: "select", options: opts("active_substance", "excipient", "packaging", "laboratory", "service", "equipment", "distributor", "other") },
    { key: "materials", label: "Materials or services", type: "text" },
    { key: "risk", label: "Risk", type: "select", options: opts("low", "medium", "high"), hint: "High: active substances or sterile components, usually." },
    { key: "address", label: "Address", type: "text", optional: true },
  ],
  columns: [["Supplier", (r) => <>{r.name}<div className="hint">{w(r.kind)}</div></>], ["Materials", (r) => r.materials],
            ["Risk", (r) => w(r.risk)], ["Next review", (r) => r.next_review ?? "—"]],
  status: { proposed: ["proposed", "warn"], approved: ["approved", "good"], conditional: ["approved with conditions", "info"], disqualified: ["disqualified", "bad"] },
  flags: (r) => (r.review_due ? ["review due"] : []), lateLabel: "review due",
  heading: (r) => r.name,
  stepHint: (r) => (r.risk === "high" && !r.last_audit ? "High risk: a closed audit of this supplier is needed before approval." : null),
  sections: (r) => [
    ["Supplier", [["Supplies", w(r.kind)], ["Materials or services", r.materials], ["Risk", w(r.risk)], ["Address", r.address], ["Proposed by", r.proposed_by_name]]],
    ["Qualification", [["Basis", r.qualification_basis], ["Quality agreement", r.quality_agreement_on], ["Conditions", r.conditions],
                       ["Approved by", r.approved_by_name], ["Next review", r.next_review], ["Last closed audit", r.last_audit],
                       ["Disqualified because", r.disqualified_reason]]],
  ],
  steps: [
    { action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Supplier approved.",
      summary: (r, v) => `You approve ${r.name} for ${r.materials}${v.conditional === "yes" ? " with conditions" : ""} until review on ${formatDate(v.next_review)}.`,
      when: (c) => c.rec.status !== "disqualified" && c.can("supplier.approve") && c.rec.proposed_by !== c.me,
      fields: [{ key: "qualification_basis", label: "Basis of the approval", type: "textarea", hint: "Audit, questionnaire, certificates, history." },
               { key: "quality_agreement_on", label: "Quality agreement signed on", type: "date", optional: true, initial: (r) => str(r?.quality_agreement_on) },
               { key: "next_review", label: "Next review", type: "date", initial: () => inDays(730) },
               { key: "conditional", label: "Approved with conditions", type: "check", optional: true },
               { key: "conditions", label: "Conditions", type: "textarea", optional: true, showIf: (v) => v.conditional === "yes" }] },
    { action: "disqualify", label: "Disqualify", sign: "Rejected", done: "Supplier disqualified.", fields: [reason],
      when: (c) => c.rec.status !== "disqualified" && c.can("supplier.approve") },
  ],
  children: [{ key: "audits", title: "Audits", columns: [["Number", (a) => a.number], ["Title", (a) => a.title], ["Status", (a) => w(a.status)], ["Held", (a) => a.conducted_to ?? "—"]] }],
  signatureLabel: (m) => (m === "approved" ? "Approved" : m === "rejected" ? "Disqualified" : m),
};

// ---- audits -------------------------------------------------------------------------------------------
const audits: KindSpec = {
  plural: "Audits and inspections", intro: "Self-inspections, supplier audits, client audits and authority inspections, with their findings.",
  createLabel: "Plan an audit", createPermission: "audit.manage", searchHint: "Number or title",
  create: [
    { key: "kind", label: "Kind", type: "select", options: [["internal", "Self-inspection"], ["supplier", "Supplier audit"], ["client", "Client audit of us"], ["inspection", "Authority inspection"]] },
    { key: "title", label: "Title", type: "text" }, { key: "scope", label: "Scope", type: "textarea" },
    { key: "auditor", label: "Auditors or inspectorate", type: "text" }, { key: "planned_on", label: "Planned for", type: "date" },
    { key: "department_id", label: "Department audited", type: "department", optional: true, showIf: (v) => v.kind === "internal" },
    { key: "lead_auditor_id", label: "Lead auditor", type: "person", showIf: (v) => v.kind === "internal", hint: "Not from the department audited." },
    { key: "supplier_id", label: "Supplier", type: "supplier", showIf: (v) => v.kind === "supplier" },
  ],
  columns: [["Audit", (r) => <>{r.title}<div className="hint">{({ internal: "self-inspection", supplier: "supplier audit", client: "client audit", inspection: "inspection" } as Record<string, string>)[r.kind]}</div></>],
            ["Of", (r) => r.supplier_name ?? r.department_name ?? "—"], ["Planned", (r) => r.planned_on], ["Open findings", (r) => str(r.open_findings)]],
  status: { planned: ["planned", "warn"], reported: ["findings open", "info"], closed: ["closed", "good"], cancelled: ["cancelled", "neutral"] },
  heading: (r) => r.title, subtitle: (r) => `${r.auditor}, planned for ${formatDate(r.planned_on)}`,
  sections: (r) => [
    ["Audit", [["Scope", r.scope], ["Supplier", r.supplier_name], ["Department", r.department_name], ["Lead auditor", r.lead_auditor_name]]],
    ["Report", [["Held", r.conducted_from ? `${formatDate(r.conducted_from)} to ${formatDate(r.conducted_to)}` : null], ["Summary", r.summary],
                ["Closed by", r.closed_by_name], ["Cancelled because", r.cancel_reason]]],
  ],
  steps: [
    { action: "report", label: "Record the report", primary: true, done: "Report recorded; add the findings.",
      when: (c) => c.rec.status === "planned" && c.can("audit.manage"),
      fields: [{ key: "conducted_from", label: "From", type: "date", initial: today }, { key: "conducted_to", label: "To", type: "date", initial: today },
               { key: "summary", label: "Summary", type: "textarea" }] },
    { action: "cancel", label: "Cancel the audit", done: "Audit cancelled.", fields: [reason], when: (c) => c.rec.status === "planned" && c.can("audit.manage") },
    { action: "close", label: "Close the audit", primary: true, sign: "Approved", done: "Audit closed.",
      summary: (r) => `You close ${r.number}: every finding is closed.`,
      when: (c) => c.rec.status === "reported" && c.can("audit.close") && (c.children.findings ?? []).every((f) => f.status === "closed") },
  ],
  children: [{
    key: "findings", title: "Findings",
    columns: [["No.", (f) => f.seq], ["Class", (f) => w(f.classification)], ["Finding", (f) => <>{f.description}<div className="hint">{f.requirement}</div>
                {f.response && <div className="hint">Response: {f.response}</div>}{f.close_note && <div className="hint">QA: {f.close_note}</div>}</>],
              ["Owner", (f) => f.owner_name], ["Due", (f) => <>{f.due_date}{f.overdue && <span className="chip chip-bad">overdue</span>}</>],
              ["Status", (f) => <>{w(f.status)}{f.capas && <div className="hint">{f.capas}</div>}</>]],
    add: { action: "add_finding", label: "Add a finding", done: "Finding added.", noVersion: true,
           when: (c) => c.rec.status === "reported" && c.can("audit.manage"),
           fields: [{ key: "classification", label: "Class", type: "select", options: opts("critical", "major", "minor", "observation") },
                    { key: "requirement", label: "Requirement", type: "text", hint: "e.g. EU GMP Chapter 5.18" },
                    { key: "description", label: "Finding", type: "textarea" }, { key: "owner_id", label: "Owner", type: "person" },
                    { key: "due_date", label: "Response due", type: "date", initial: () => inDays(30) }] },
    rowSteps: [
      { action: "respond", label: "Respond", primary: true, done: "Response recorded.", when: () => true,
        rowWhen: (c, f) => f.status === "open" && f.owner_id === c.me, fields: [{ key: "response", label: "Cause and what will be done", type: "textarea" }] },
      { action: "judge", label: "Accept", primary: true, fixed: { accept: true }, done: "Finding closed.", when: () => true,
        rowWhen: (c, f) => f.status === "responded" && c.can("audit.manage") && f.owner_id !== c.me,
        fields: [{ key: "close_note", label: "Why the response is accepted", type: "textarea" }] },
      { action: "judge", label: "Not accepted", fixed: { accept: false }, done: "Returned to the owner.", when: () => true,
        rowWhen: (c, f) => f.status === "responded" && c.can("audit.manage") && f.owner_id !== c.me,
        fields: [{ key: "close_note", label: "What is still missing", type: "textarea" }] },
      capaStep("audit", "Plan a CAPA", (r, f) => `${r.number} finding ${f?.seq}`, () => true,
               (c, f) => f.status !== "closed" && c.can("capa.manage") && ["critical", "major"].includes(f.classification) && !f.capas),
    ],
  }],
  showCapas: true, signatureLabel: (m) => (m === "approved" ? "Closed" : m),
};

// ---- management review --------------------------------------------------------------------------------
function inputsFacts(i: Rec | null): [string, React.ReactNode][] {
  if (!i) return [];
  const d = i.deviations ?? {}, c = i.capas ?? {}, ch = i.changes ?? {}, cm = i.complaints ?? {}, a = i.audits ?? {}, s = i.suppliers ?? {}, rc = i.recalls ?? {};
  return [
    ["Deviations", `${d.reported} reported (${d.critical} critical, ${d.major} major, ${d.minor} minor); ${d.open} open, ${d.overdue} overdue`],
    ["CAPAs", `${c.planned} planned; ${c.overdue} overdue now; ${c.effective} found effective, ${c.not_effective} not effective`],
    ["Changes", `${ch.proposed} proposed, ${ch.closed} closed; ${ch.open} open now`],
    ["Complaints", `${cm.received} received, ${cm.confirmed} confirmed, ${cm.adverse_events} adverse events; ${cm.open} open`],
    ["Recalls", `${rc.real} recalls, ${rc.mock} mock recalls`], ["Returned product", `${i.returns} returns`],
    ["Audits", `${a.held} held; ${a.critical_findings} critical and ${a.major_findings} major findings; ${a.open_findings} findings open`],
    ["Suppliers", `${s.approved} approved, ${s.review_overdue} overdue for review, ${s.disqualified} disqualified`],
    ["Calculated", i.calculated_at],
  ];
}

const reviews: KindSpec = {
  plural: "Management reviews", intro: "Senior management reviews the quality system on figures taken from the records, and records its decisions.",
  createLabel: "Prepare a review", createPermission: "review.manage", openLabel: "Not approved",
  create: [{ key: "period_from", label: "Period from", type: "date", initial: () => inDays(-182) }, { key: "period_to", label: "Period to", type: "date", initial: today }],
  columns: [["Period", (r) => `${formatDate(r.period_from)} to ${formatDate(r.period_to)}`], ["Prepared by", (r) => r.prepared_by_name], ["Held", (r) => r.held_on ?? "—"]],
  status: { draft: ["draft", "warn"], held: ["awaiting approval", "info"], approved: ["approved", "good"] },
  heading: (r) => `${formatDate(r.period_from)} to ${formatDate(r.period_to)}`, subtitle: (r) => `Prepared by ${r.prepared_by_name}`,
  sections: (r) => [["Figures from the quality records", inputsFacts(r.inputs)],
                    ["Meeting", [["Held on", r.held_on], ["Attendees", r.attendees], ["Conclusions", r.conclusions], ["Decisions", r.decisions],
                                 ["Approved by", r.approved_by_name]]]],
  steps: [
    { action: "refresh", label: "Recalculate the figures", done: "Figures recalculated.", when: (c) => c.rec.status === "draft" && c.can("review.manage") },
    { action: "hold", label: "Record the meeting", primary: true, done: "Meeting recorded; waiting for approval.",
      when: (c) => c.rec.status === "draft" && c.can("review.manage"),
      fields: [{ key: "held_on", label: "Held on", type: "date", initial: today }, { key: "attendees", label: "Attendees", type: "text" },
               { key: "conclusions", label: "Conclusions on the quality system", type: "textarea" }, { key: "decisions", label: "Decisions and resources", type: "textarea" }] },
    capaStep("management_review", "Plan a CAPA", (r) => r.number, (c) => c.rec.status !== "approved" && c.can("capa.manage")),
    { action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Management review approved.",
      summary: (r) => `You approve the management review ${r.number} for ${formatDate(r.period_from)} to ${formatDate(r.period_to)}.`,
      when: (c) => c.rec.status === "held" && c.can("review.approve") && c.rec.prepared_by !== c.me },
  ],
  showCapas: true, signatureLabel: signed,
};

export const SPECS: Record<string, KindSpec> = { changes, complaints, returns, recalls, suppliers, audits, reviews };
export const QUALITY_KINDS: [string, string, string[]][] = [
  ["changes", "Change control", ["quality.read", "change.propose"]], ["complaints", "Complaints", ["quality.read"]],
  ["returns", "Returned product", ["quality.read"]], ["recalls", "Recalls", ["quality.read"]],
  ["audits", "Audits and inspections", ["quality.read"]], ["suppliers", "Suppliers", ["quality.read"]],
  ["reviews", "Management reviews", ["quality.read"]],
];
