// What is waiting for the person, from GET /api/v1/tasks: one list of plain tasks for Home, My tasks, the reminders and
// the counts in the frame. Every kind the API reports has its own line here; nothing is kept in the browser.
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { onChange } from "../api/client";
import type { Rec } from "../pages/qualitySpecs";
import { daysUntil, todayIn } from "./dates";
import { MODULES, placeOf } from "./modules";
import { pathOnly, useRouter } from "./router";
import { useSession } from "./session";
import { useApi } from "./useApi";

type Q = { id: string; number: string; title?: string; product?: string; name?: string; status: string; batch?: string };

/** decide: a check, approval or signature on someone else's work. work: something to do. */
export type TaskGroup = "decide" | "work" | "training" | "returned" | "draft" | "notice";
export const TASK_GROUPS: { code: TaskGroup; label: string }[] = [
  { code: "returned", label: "Returned to you" }, { code: "decide", label: "To review or decide" }, { code: "work", label: "To do" },
  { code: "training", label: "Training" }, { code: "notice", label: "To keep an eye on" }, { code: "draft", label: "Your drafts" },
];
export type Task = { id: string; to: string; text: string; hint?: string; due?: string | null; overdue: boolean; group: TaskGroup };

/** The module and screen a task belongs to, by where it opens. */
export function areaOf(task: Task): { code: string; module: string; screen: string } | null {
  const place = placeOf(MODULES, task.to);
  return place && { code: place.module.code, module: place.module.name, screen: place.screen.label };
}

const Q_TASKS: [keyof Tasks, string, string][] = [
  ["changes_to_assess", "changes", "Assess change"], ["changes_to_decide", "changes", "Decide on change"],
  ["complaints_to_handle", "complaints", "Handle complaint"], ["complaints_to_approve", "complaints", "Approve complaint"],
  ["returns_to_decide", "returns", "Decide on returned product"], ["recalls_to_decide", "recalls", "Decide on recall"],
  ["suppliers_to_review", "suppliers", "Approve or review supplier"], ["reviews_to_approve", "reviews", "Approve management review"],
];

export type Tasks = {
  documents_to_sign: { version_id: string; document_id: string; number: string; title: string; version_no: number; status: string }[];
  drafts: { version_id: string; document_id: string; number: string; title: string; version_no: number; returned_reason?: string | null }[];
  templates_to_approve: { id: string; code: string; version_no: number; name: string }[];
  entries_to_verify: { id: string; seq_no: number; logbook_id: string; logbook_number: string; title: string; entered_by_name: string }[];
  copies_to_retrieve: { id: string; document_id: string; number: string; version_no: number; copy_no: number; holder: string }[];
  training: { id: string; number: string; title: string; version_no: number; due_date: string; overdue: boolean }[];
  pages_to_check?: { id: string; book_ref: string; page_no: number; logbook_number: string; title: string; transcribed_by_name: string }[];
  pages_to_transcribe?: { id: string; book_ref: string; page_no: number; logbook_number: string; title: string; returned_reason: string | null }[];
  deviations_to_triage?: { id: string; number: string; title: string; reported_by_name: string }[];
  investigations?: { id: string; number: string; title: string; due_date: string; overdue: boolean }[];
  deviations_to_approve?: { id: string; number: string; title: string; investigator_name: string }[];
  capas_to_do?: { id: string; number: string; action: string; due_date: string; overdue: boolean }[];
  capas_to_verify?: { id: string; number: string; action: string; effectiveness_due: string }[];
  changes_to_assess?: Q[]; changes_to_decide?: Q[]; complaints_to_handle?: Q[]; complaints_to_approve?: Q[];
  returns_to_decide?: Q[]; recalls_to_decide?: Q[]; suppliers_to_review?: Q[]; reviews_to_approve?: Q[];
  findings_to_answer?: { id: string; seq: number; description: string; due_date: string; audit_id: string; audit_number: string; overdue: boolean }[];
  qualifications_expiring: { id: string; code: string; type_name: string; valid_until: string; expired: boolean }[];
  effectiveness_checks: { id: string; full_name: string; number: string; version_no: number; due_date: string }[];
  visitors_on_site: { id: string; visitor_name: string; organisation: string; host_name: string }[];
  total: number;
};

const STEP: Record<string, string> = { in_review: "to review", in_approval: "to approve", approved: "to release" };

// Warehouse, production and laboratory tasks: [task key, where it opens, what it says].
const C_TASKS: [string, (r: Rec) => string, (r: Rec) => string][] = [
  ["lots_to_release", (r) => `/warehouse/lots/${r.id}`, (r) => `Decide on lot ${r.number} ${r.material_name}`],
  ["movements_to_witness", (r) => `/warehouse/lots/${r.lot_id}`, (r) => `Witness the ${String(r.kind).replace(/_/g, " ")} of ${r.material_name}, lot ${r.lot_number}, by ${r.by_name}`],
  ["counts_to_resolve", (r) => `/warehouse/lots/${r.lot_id}`, (r) => `Resolve the count difference of ${Number(r.difference)} on lot ${r.lot_number}`],
  ["receipts_to_inspect", (r) => `/warehouse/receipts/${r.id}`, (r) => `Inspect delivery ${r.number} from ${r.supplier_name}`],
  ["requisitions_to_approve", (r) => `/warehouse/requisitions/${r.id}`, (r) => `Approve requisition ${r.number}${r.batch_ref ? ` for ${r.batch_ref}` : ""} by ${r.requested_by_name}`],
  ["requisitions_to_issue", (r) => `/warehouse/requisitions/${r.id}`, (r) => `Issue material on ${r.number}${r.batch_ref ? ` for ${r.batch_ref}` : ""}`],
  ["purchase_requests_to_decide", (r) => `/warehouse/purchase_requests/${r.id}`, (r) => `Decide on purchase request ${r.number}: ${Number(r.quantity)} ${r.unit} of ${r.material_name}`],
  ["purchase_orders_to_approve", (r) => `/warehouse/purchase_orders/${r.id}`, (r) => `Approve purchase order ${r.number} to ${r.supplier_name}`],
  ["customers_to_approve", (r) => `/warehouse/customers/${r.id}`, (r) => `Approve customer ${r.number} ${r.name}`],
  ["sources_to_approve", (r) => `/warehouse/materials/${r.material_id}`, (r) => `Approve ${r.supplier_name} as a supplier of ${r.material_name}`],
  ["sales_orders_to_approve", (r) => `/warehouse/orders/${r.id}`, (r) => `Approve sales order ${r.number} for ${r.customer_name}`],
  ["dispatches_to_invoice", (r) => `/warehouse/dispatches/${r.id}`, (r) => `Invoice dispatch ${r.number} to ${r.customer}`],
  ["mbrs_to_approve", (r) => `/production/mbrs/${r.id}`, (r) => `Approve master batch record ${r.number} ${r.product}`],
  ["specs_to_approve", (r) => `/production/specs/${r.id}`, (r) => `Approve specification ${r.number} ${r.subject}`],
  ["batches_to_release", (r) => `/production/batches/${r.id}`, (r) => `Release batch ${r.number} ${r.product}`],
  ["orders_to_approve", (r) => `/production/orders/${r.id}`, (r) => `Approve production order ${r.number}: ${Number(r.quantity)} ${r.unit} of ${r.product}`],
  ["my_batches", (r) => `/production/batches/${r.id}`, (r) => `${r.status === "in_progress" ? "Go on with" : "Prepare"} batch ${r.number} ${r.product}`],
  ["clearances_to_verify", (r) => `/production/batches/${r.id}`, (r) => `Verify the line clearance of batch ${r.number}`],
  ["steps_to_verify", (r) => `/production/batches/${r.id}`, (r) => `Verify ${r.steps} critical ${Number(r.steps) === 1 ? "step" : "steps"} of batch ${r.number}`],
  ["step_corrections_open", (r) => `/production/batches/${r.id}`, (r) => `Decide the correction of step ${r.seq} of batch ${r.number}`],
  ["reconciliations_to_verify", (r) => `/production/batches/${r.id}`, (r) => `Verify the reconciliation of ${r.item}, batch ${r.number}`],
  ["batches_to_review", (r) => `/production/batches/${r.id}`, (r) => `Review the record of batch ${r.number} ${r.product}`],
  ["my_tests", (r) => `/production/samples/${r.id}`, (r) => `Test sample ${r.number} (${r.source_ref}): ${r.tests} ${Number(r.tests) === 1 ? "result" : "results"} to enter`],
  ["result_corrections_open", (r) => `/production/samples/${r.id}`, (r) => `Decide the correction of a result of sample ${r.number}`],
  ["reagents_to_approve", (r) => `/production/reagents/${r.id}`, (r) => `Approve ${r.number} ${r.name} for use`],
  ["reagents_expired", (r) => `/production/reagents/${r.id}`, (r) => `Take ${r.number} ${r.name} out of use: past its date`],
  ["samples_to_review", (r) => `/production/samples/${r.id}`, (r) => `Review the results of sample ${r.number} (${r.source_ref})`],
  ["oos_to_investigate", (r) => `/production/oos/${r.id}`, (r) => `Investigate ${r.number}: ${r.test_key} on ${r.sample_number}`],
  ["oos_to_approve", (r) => `/production/oos/${r.id}`, (r) => `Approve the outcome of ${r.number}`],
  ["methods_to_approve", (r) => `/production/methods/${r.id}`, (r) => `Approve method ${r.number} ${r.title}`],
  ["methods_to_review", (r) => `/production/methods/${r.id}`, (r) => `Review method ${r.number}`],
  ["studies_to_approve", (r) => `/production/studies/${r.id}`, (r) => `Approve stability protocol ${r.number} ${r.product} ${r.batch_ref}`],
  ["pulls_due", (r) => `/production/studies/${r.study_id}`, (r) => `Pull month ${r.month} of ${r.study_number} ${r.product}`],
  ["oot_to_assess", (r) => `/production/oot/${r.id}`, (r) => `Assess ${r.number}: ${r.subject}`],
  ["oot_to_close", (r) => `/production/oot/${r.id}`, (r) => `Close ${r.number}: ${r.subject}`],
  ["calibrations_due", (r) => `/engineering/assets/${r.id}`, (r) => `Calibrate ${r.number} ${r.name}${r.due ? "" : ": never calibrated"}`],
  ["calibrations_to_review", (r) => `/engineering/calibrations/${r.id}`, (r) => `Review calibration ${r.number} of ${r.asset_number} by ${r.performed_by_name}`],
  ["qualifications_to_approve", (r) => `/engineering/qualifications/${r.id}`, (r) => `Approve ${String(r.stage).toUpperCase()} ${r.number} of ${r.asset_number}`],
  ["requalification_due", (r) => `/engineering/assets/${r.id}`, (r) => `Qualify ${r.number} ${r.name}: ${String(r.state).replace(/_/g, " ")}`],
  ["pm_due", (r) => `/engineering/assets/${r.asset_id}`, (r) => `Raise maintenance for ${r.asset_number}: ${r.task}`],
  ["work_to_do", (r) => `/engineering/work_orders/${r.id}`, (r) => `${r.status === "open" ? "Start" : "Finish"} ${r.number} on ${r.asset_number}: ${r.description}`],
  ["work_to_verify", (r) => `/engineering/work_orders/${r.id}`, (r) => `Verify ${r.number} on ${r.asset_number}`],
  ["monitoring_due", (r) => `/engineering/points/${r.id}`, (r) => `Take the reading at ${r.number}, ${r.name}`],
  ["excursions_to_assess", (r) => `/engineering/points/${r.id}`, (r) => `Assess the ${r.level} excursion at ${r.number}: ${Number(r.value)} ${r.unit}`],
  ["excursions_to_close", (r) => `/engineering/points/${r.id}`, (r) => `Close the excursion at ${r.number}`],
  ["cleanings_to_check", (r) => `/engineering/cleanings/${r.id}`, (r) => `Check cleaning ${r.number} of ${r.asset_number} by ${r.done_by_name}`],
  ["cleanings_due", (r) => `/modules/engineering/cleanings?new=1&p_asset_number=${encodeURIComponent(r.number)}`, (r) => `Clean ${r.number} ${r.name} (${r.cleaning_type})`],
  ["pest_checks_due", (r) => `/engineering/stations/${r.id}`, (r) => `Check pest control station ${r.number}, ${r.location}`],
  ["work_to_plan", (r) => `/engineering/work_orders/${r.id}`, (r) => `Plan ${r.number} on ${r.asset_number}: ${r.description}`],
  ["permits_to_issue", (r) => `/engineering/permits/${r.id}`, (r) => `Decide on permit ${r.number} for ${r.work_number}`],
  ["permits_to_close", (r) => `/engineering/permits/${r.id}`, (r) => `Close permit ${r.number}: its time is over`],
  ["impacts_to_assess", (r) => `/engineering/impacts/${r.id}`, (r) => `Assess ${r.number}: ${r.asset_number} ${r.asset_name}`],
  ["impacts_to_close", (r) => `/engineering/impacts/${r.id}`, (r) => `Close ${r.number}: ${r.asset_number} ${r.asset_name}`],
  ["standards_expiring", (r) => `/engineering/standards/${r.id}`, (r) => `Renew the certificate of ${r.number} ${r.name}`],
  ["training_sessions_to_sign", (r) => `/training/sessions/${r.id}`, (r) => `Record who was present at ${r.number} ${r.title}`],
  ["training_to_confirm", (r) => `/training/practicals/${r.id}`, (r) => `Confirm your practical training ${r.number} ${r.title}`],
  ["training_to_supervise", (r) => `/training/practicals/${r.id}`, (r) => `Train ${r.full_name}: ${r.title}, ${r.runs} of ${r.min_runs} runs done`],
  ["training_to_assess", (r) => `/training/practicals/${r.id}`, (r) => `Assess ${r.full_name}: ${r.title}`],
  ["training_to_authorise", (r) => `/training/practicals/${r.id}`, (r) => `Authorise ${r.full_name}: ${r.title}`],
  ["training_versions_to_approve", (r) => `/training/${r.kind}/${r.id}`, (r) => `Approve ${r.kind === "courses" ? "course" : "activity"} ${r.number} ${r.title}`],
  ["training_waivers_to_decide", (r) => `/training/waivers/${r.id}`, (r) => `Decide on training exception ${r.number} for ${r.title}`],
  ["training_impacts_to_decide", () => "/modules/training/documents?view=undecided", (r) => `Decide whether ${r.number} v${r.version_no} needs new training`],
  ["training_needs_to_decide", (r) => `/training/needs/${r.id}`, (r) => `Decide on training need ${r.number} ${r.title}`],
  ["training_to_mark", (r) => `/training/attempts/${r.id}`, (r) => `Mark the answers of ${r.full_name}: ${r.code} ${r.title}`],
  ["governance_to_approve", (r) => `/governance/systems/${r.id}`, (r) => `Approve the ${r.what} of ${r.number} ${r.name} by ${r.by_name}`],
  ["models_to_approve", (r) => `/governance/models/${r.id}`, (r) => `Approve model ${r.number} ${r.name} for use`],
  ["drift_alerts", (r) => `/governance/models/${r.id}`, (r) => `Close the drift alert on ${r.number}: ${r.metric} ${Number(r.value)}`],
  ["at_reviews_due", (r) => `/governance/systems/${r.id}`, (r) => `Review the audit trail of ${r.number} ${r.name}`],
  ["periodic_reviews_due", (r) => `/governance/systems/${r.id}`, (r) => `Periodic review of ${r.number} ${r.name}`],
  ["model_monitoring_due", (r) => `/governance/models/${r.id}`, (r) => `Record this month's monitoring of ${r.number} ${r.name}`],
  ["protocols_to_approve", (r) => `/validation/protocols/${r.id}`, (r) => `Approve protocol ${r.number} ${r.title} for execution`],
  ["test_deviations_to_close", (r) => `/validation/test_deviations/${r.id}`, (r) => `Close test deviation ${r.number}: ${r.description}`],
  ["runs_in_progress", (r) => `/validation/runs/${r.id}`, (r) => `Finish ${r.number}: ${r.title}`],
  ["configuration_to_sign", (r) => `/admin/company/changes/${r.id}`, (r) => `Sign ${r.number} ${r.title}: ${r.label}`],
  ["adaptations_to_decide", (r) => `/logbook-adaptations/${r.id}`, (r) => `Decide on the logbook Ardva prepared: ${r.name}`],
  ["requests_to_answer", (r) => `/logbook-requests/${r.id}`, (r) => `Ardva has a question on ${r.number} ${r.title}`],
  ["pages_set_aside", () => "/modules/documents/scans", (r) => `Compare the scan of page ${r.page_no} of ${r.logbook_number}`],
  ["conversions_to_decide", (r) => `/logbooks/${r.logbook_id}`, (r) => `Decide whether ${r.logbook_number} goes electronic`],
  ["formats_to_review", () => "/modules/documents/format-reviews", (r) => `Review ${r.subject_name} after the change of ${r.document_number}`],
  ["copies_requested", () => "/modules/documents/copies", (r) => `Issue ${r.copies} ${Number(r.copies) === 1 ? "copy" : "copies"} of ${r.document_number} for ${r.location}`],
  ["coverage_to_confirm", (r) => `/modules/documents/coverage?tab=register&by=sop&line=${r.id}`, (r) => `Decide whether ${r.document_number} covers ${r.code} ${r.title}`],
  ["impacts_to_close", (r) => `/modules/documents/impacts/${r.id}`, (r) => `Assess ${r.number}, ${r.reference_no} ${r.new_version}: ${r.decided} of ${r.lines} SOPs decided`],
  ["reviews_due", (r) => `/documents/${r.id}`, (r) => `Periodic review of ${r.number} ${r.title}`],
  ["extensions_to_decide", () => "/modules/documents/reviews", (r) => `Decide on more time for ${r.document_number}`],
  ["risks_to_approve", (r) => `/quality-risk/assessments/${r.id}`, (r) => `Approve risk assessment ${r.number} ${r.title}`],
  ["risks_to_finish", (r) => `/quality-risk/assessments/${r.id}`, (r) => `Finish risk assessment ${r.number} ${r.title}`],
  ["waste_to_close", (r) => `/engineering/waste/${r.id}`, (r) => `Record the certificate for ${r.number} ${r.description}`],
];

const DECIDE = /_to_(inspect|release|witness|resolve|approve|review|close|verify|check|decide|issue|sign)$|^(pages_set_aside|copies_requested)$|^training_to_(assess|authorise|mark)$/;

export function taskList(data: unknown, timeZone: string): Task[] {
  const t = (data && typeof data === "object" ? data : {}) as Partial<Tasks>;
  const any = t as unknown as Record<string, Rec[] | undefined>;
  const today = todayIn(timeZone);
  const make = (group: TaskGroup, id: string, to: string, text: string, hint?: string | null, due?: string | null, overdue?: boolean): Task =>
    ({ group, id, to, text, hint: hint || undefined, due, overdue: overdue ?? Boolean(due && due.slice(0, 10) < today) });
  return [
    ...(t.drafts ?? []).filter((d) => d.returned_reason).map((d) => make("returned", d.version_id, `/documents/${d.document_id}?version=${d.version_no}`,
      `Your draft: ${d.number} ${d.title} v${d.version_no}`, d.returned_reason)),
    ...(t.pages_to_transcribe ?? []).map((p) => make(p.returned_reason ? "returned" : "work", p.id, `/paper-pages/${p.id}`,
      `Transcribe paper page ${p.book_ref ? `${p.book_ref} ` : ""}p.${p.page_no} of ${p.logbook_number}`, p.returned_reason && `returned: ${p.returned_reason}`)),
    ...(t.training ?? []).map((a) => make("training", a.id, `/training/${a.id}`, `Training: ${a.number} ${a.title} v${a.version_no}`, null, a.due_date, a.overdue)),
    ...(any.training_courses ?? []).map((e) => make("training", e.id, `/training/enrolments/${e.id}`, `Course: ${e.code} ${e.title} v${e.version_no}`, e.to_mark ? "your answers are being marked" : null, e.due_date, e.overdue)),
    ...(t.documents_to_sign ?? []).map((d) => make("decide", d.version_id, `/documents/${d.document_id}?version=${d.version_no}`,
      `${d.number} ${d.title} v${d.version_no}`, STEP[d.status])),
    ...(t.entries_to_verify ?? []).map((e) => make("decide", e.id, `/logbooks/${e.logbook_id}`, `Verify entry ${e.seq_no} in ${e.logbook_number} ${e.title}`, `by ${e.entered_by_name}`)),
    ...Q_TASKS.flatMap(([key, kind, label]) => ((t[key] as Q[] | undefined) ?? []).map((r) =>
      make(key === "changes_to_assess" || key === "complaints_to_handle" ? "work" : "decide", `${kind}-${r.id}`, `/quality/${kind}/${r.id}`, `${label} ${r.number} ${r.title ?? r.product ?? r.name ?? ""}`.trim()))),
    ...C_TASKS.flatMap(([key, href, label]) => (any[key] ?? []).map((r) => {
      const due = (r.due ?? r.due_date ?? r.next_due ?? r.next_review ?? r.review_due ?? r.due_on ?? r.valid_until ?? (key === "requisitions_to_approve" || key === "requisitions_to_issue" || key === "purchase_requests_to_decide" ? r.needed_on : null) ?? null) as string | null;
      return { ...make(DECIDE.test(key) ? "decide" : "work", `${key}-${r.id}`, href(r), label(r), null, due, r.overdue === undefined ? undefined : Boolean(r.overdue)) };
    })),
    ...(t.findings_to_answer ?? []).map((f) => make("work", f.id, `/quality/audits/${f.audit_id}`, `Answer finding ${f.seq} of ${f.audit_number}`, null, f.due_date, f.overdue)),
    ...(t.deviations_to_triage ?? []).map((d) => make("decide", d.id, `/deviations/${d.id}`, `Classify ${d.number} ${d.title}`, `reported by ${d.reported_by_name}`)),
    ...(t.investigations ?? []).map((d) => make("work", d.id, `/deviations/${d.id}`, `Investigate ${d.number} ${d.title}`, null, d.due_date, d.overdue)),
    ...(t.deviations_to_approve ?? []).map((d) => make("decide", d.id, `/deviations/${d.id}`, `Approve the investigation of ${d.number} ${d.title}`, `by ${d.investigator_name}`)),
    ...(t.capas_to_do ?? []).map((c) => make("work", c.id, `/capas/${c.id}`, `Do ${c.number}: ${c.action}`, null, c.due_date, c.overdue)),
    ...(t.capas_to_verify ?? []).map((c) => make("decide", c.id, `/capas/${c.id}`, `Check whether ${c.number} worked`, null, c.effectiveness_due)),
    ...(t.pages_to_check ?? []).map((p) => make("decide", p.id, `/paper-pages/${p.id}`,
      `Check paper page ${p.book_ref ? `${p.book_ref} ` : ""}p.${p.page_no} of ${p.logbook_number} ${p.title}`, `typed by ${p.transcribed_by_name}`)),
    ...(t.templates_to_approve ?? []).map((x) => make("decide", x.id, `/logbook-formats/${x.id}`, `Approve logbook template ${x.code} v${x.version_no}`)),
    ...(t.copies_to_retrieve ?? []).map((c) => make("work", c.id, `/documents/${c.document_id}`, `Retrieve ${c.number} v${c.version_no} copy ${c.copy_no}`, `from ${c.holder}`)),
    ...(t.qualifications_expiring ?? []).map((q) => make("notice", q.id, "/modules/training/qualifications",
      `Your ${q.type_name} qualification ${q.expired ? "has expired" : "expires soon"}`, "ask an assessor to requalify you", q.valid_until, q.expired)),
    ...(t.effectiveness_checks ?? []).map((c) => make("decide", c.id, "/modules/training/effectiveness", `Check training of ${c.full_name} on ${c.number} v${c.version_no}`, null, c.due_date)),
    ...(t.visitors_on_site ?? []).map((x) => make("notice", x.id, "/modules/training/visitors", `Visitor on site: ${x.visitor_name}`, `${x.organisation} · host ${x.host_name}`, null, false)),
    ...(t.drafts ?? []).filter((d) => !d.returned_reason).map((d) => make("draft", d.version_id, `/documents/${d.document_id}?version=${d.version_no}`, `Your draft: ${d.number} ${d.title} v${d.version_no}`)),
  ].sort((a, b) => rank(a) - rank(b) || (a.due ?? "9999").localeCompare(b.due ?? "9999"));
}

const ORDER: TaskGroup[] = ["returned", "decide", "work", "training", "notice", "draft"];
const rank = (t: Task) => (t.overdue ? 0 : 1 + ORDER.indexOf(t.group));

type TasksValue = { tasks: Task[]; loaded: boolean; failed: boolean; reminders: Task[] };
const TasksContext = createContext<TasksValue>({ tasks: [], loaded: false, failed: false, reminders: [] });
export const useTasks = () => useContext(TasksContext);

const STALE_MS = 60_000;

/** Loads the list once, then again after a change and when the person moves to another page. Never on a timer: a request
 *  the person did not cause would keep an unattended session alive past its idle limit. */
export function TasksProvider({ children }: { children: React.ReactNode }) {
  const { me } = useSession();
  const { path } = useRouter();
  const [round, setRound] = useState(0);
  const api = useApi<unknown>("/api/v1/tasks");
  const at = useRef(Date.now());
  const reload = useCallback(() => { at.current = Date.now(); setRound((n) => n + 1); }, []);
  useEffect(() => { if (round) void api.reload(); }, [round]);
  useEffect(() => onChange(reload), [reload]);
  const page = pathOnly(path);
  useEffect(() => { if (Date.now() - at.current > (page === "/" || page === "/tasks" ? 2000 : STALE_MS)) reload(); }, [page]);
  const value = useMemo(() => {
    const tasks = taskList(api.data, me.tenant.time_zone);
    return { tasks, loaded: api.data !== undefined, failed: Boolean(api.error) && api.data === undefined,
      // only what has a date that is near or past, or came back: the rest is in My tasks
      reminders: tasks.filter((t) => t.overdue || t.group === "returned" || (t.due && daysUntil(t.due, me.tenant.time_zone) <= 7)) };
  }, [api.data, api.error, me.tenant.time_zone]);
  return <TasksContext.Provider value={value}>{children}</TasksContext.Provider>;
}
