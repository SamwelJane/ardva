// Quality risk assessments: failure modes scored with the scales of the company's QMS settings, as they stood when the
// assessment was started.
import { Chip } from "../components/ui";
import { formatDate } from "../lib/dates";
import { formatDateTime } from "../lib/useApi";
import type { FieldSpec, KindSpec, Rec, Tone } from "./qualitySpecs";

type Band = { name: string; tone: Tone; action: string };
const SOURCES: [string, string][] = [["process", "A process"], ["equipment", "Equipment"], ["facility", "A facility or utility"], ["material", "A material"], ["supplier", "A supplier"], ["change", "A change"], ["deviation", "A deviation"], ["complaint", "A complaint"], ["computer_system", "A computer system"], ["other", "Something else"]];
const source = (v: unknown) => SOURCES.find(([k]) => k === v)?.[1] ?? String(v ?? "");
const text = (key: string, label: string, more: Partial<FieldSpec> = {}): FieldSpec => ({ key, label, type: "textarea", initial: (r) => String(r?.[key] ?? ""), ...more });
const scale = (children: Record<string, Rec[]> | undefined, key: string, label: string, from = key): FieldSpec =>
  ({ key, label, type: "select", initial: (r) => (r?.[from] ? String(r[from]) : ""), options: ((children?.scales?.[0]?.[key] ?? []) as string[]).map((t, i) => [String(i + 1), `${i + 1}: ${t}`]) });
const scores = (ch?: Record<string, Rec[]>, after = false) => [["severity", "Severity"], ["occurrence", "Occurrence"], ["detectability", "Detectability"]].map(([k, l]) => scale(ch, k, l, after ? `after_${k}` : k));
const capa: FieldSpec = { key: "capa_id", label: "CAPA that carries the action", type: "lookup", lookup: "risk/capas", byId: true, optional: true, initial: (r) => String(r?.capa_id ?? "") };
const line = (ch?: Record<string, Rec[]>): FieldSpec[] => [text("step", "Step or item", { type: "text" }), text("failure_mode", "What could go wrong"), text("effect", "What it would do to the product or the patient"), text("cause", "Why it could happen"), text("controls", "What prevents or detects it today", { optional: true }), ...scores(ch), text("action", "Action to lower the risk", { optional: true }), capa];
const head = (edit: boolean): FieldSpec[] => [text("title", "Title", { type: "text" }), { key: "source", label: "About", type: "select", options: SOURCES, initial: (r) => String(r?.source ?? "") }, text("source_ref", "Number of that record", { type: "text", optional: true }), { key: "department_id", label: "Department", type: "department", optional: true, initial: (r) => String(r?.department_id ?? "") },
  text("purpose", "Question to answer"), text("scope", "Scope and limits"), text("references_used", "Documents and data used", { optional: true }),
  { key: "team", label: "Team", type: "rows", addLabel: "Add a person", itemLabel: "Person", optional: true, columns: [{ key: "person", label: "Name", type: "person" }], initial: (r) => JSON.stringify(((r?.team ?? []) as string[]).map((person) => ({ person }))) },
  ...(edit ? [text("conclusion", "Conclusion", { optional: true, hint: "Needed before it goes for approval." }), text("communication", "Who must know of the result", { optional: true })] : [])];
const people = (b: Record<string, unknown>) => ({ ...b, source_ref: b.source_ref ?? null, references_used: b.references_used ?? "", team: ((b.team ?? []) as Rec[]).map((x) => x.person) });
const lineBody = (b: Record<string, unknown>) => ({ ...b, controls: b.controls ?? "", action: b.action ?? "", severity: Number(b.severity), occurrence: Number(b.occurrence), detectability: Number(b.detectability) });
const post = (action: string, shape: (b: Record<string, unknown>) => Record<string, unknown>) => (rec: Rec, row: Rec | undefined, body: Record<string, unknown>): [string, Record<string, unknown>] =>
  [`/api/v1/quality-risk/assessments/${rec.id}/${action}`, { ...shape(body), ...(row ? { child_id: row.id, row_version: row.row_version } : action === "save" ? { row_version: rec.row_version } : {}) }];
const band = (score: unknown, b: Band | null) => (b ? <><Chip tone={b.tone}>{String(score)} {b.name}</Chip><div className="hint">{b.action}</div></> : "—");
const draft = (c: { rec: Rec; can: (p: string) => boolean }) => c.rec.status === "draft" && c.can("risk.manage");
const decides = (c: { rec: Rec; me: string; can: (p: string) => boolean }) => c.can("risk.approve") && c.rec.created_by !== c.me && !(c.rec.team ?? []).includes(c.me);

export const RISK: Record<string, KindSpec> = { assessments: {
  base: { api: "/api/v1/quality-risk", page: "/quality-risk", list: "/modules/quality/risks" },
  plural: "Risk assessments", intro: "What could go wrong, how bad and how likely it is, and what is done about it.", createLabel: "Start a risk assessment", createPermission: "risk.manage", searchHint: "Number or title",
  create: head(false), createBody: people,
  columns: [["Assessment", (r) => <>{r.title}<div className="hint">{source(r.source)}{r.source_ref && ` ${r.source_ref}`}, by {r.created_by_name}</div></>], ["Department", (r) => r.department_name ?? "—"], ["Lines", (r) => String(r.lines ?? 0)], ["Highest risk", (r) => (r.highest ? <Chip tone={r.highest_tone}>{r.highest} {r.highest_band}</Chip> : "—")], ["Actions open", (r) => String(r.open_actions ?? 0)]],
  status: { draft: ["draft", "neutral"], in_review: ["waiting for approval", "warn"], approved: ["approved", "info"], closed: ["closed", "good"], cancelled: ["cancelled", "neutral"] },
  heading: (r) => r.title, subtitle: (r, tz) => `Started by ${r.created_by_name} ${formatDateTime(r.created_at, tz)}`,
  sections: (r) => [["Assessment", [["About", `${source(r.source)}${r.source_ref ? ` ${r.source_ref}` : ""}`], ["Department", r.department_name], ["Question to answer", r.purpose], ["Scope and limits", r.scope], ["Documents and data used", r.references_used]]],
    ["Result", [["Conclusion", r.conclusion], ["Who must know", r.communication], ["Approved by", r.approved_by_name && `${r.approved_by_name}, ${formatDate(r.approved_at)}`], ["Closed by", r.closed_by_name && `${r.closed_by_name}, ${formatDate(r.closed_at)}`]]]],
  steps: [
    { action: "submit", label: "Send for approval", primary: true, sign: "Authored", done: "Sent for approval.", when: (c) => draft(c) && Boolean(c.rec.conclusion) && (c.children.lines ?? []).length > 0 },
    { action: "save", label: "Edit", done: "Saved.", fields: head(true), when: draft, post: post("save", people) },
    { action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Approved.", when: (c) => c.rec.status === "in_review" && decides(c), summary: (r) => `You approve ${r.number}, its scores and the actions in it.` },
    { action: "return", label: "Return", done: "Returned.", fields: [{ key: "reason", label: "Reason", type: "textarea" }], when: (c) => c.rec.status === "in_review" && decides(c) },
    { action: "close", label: "Close", primary: true, sign: "Verified", done: "Closed.", when: (c) => c.rec.status === "approved" && decides(c), summary: (r) => `The actions of ${r.number} are done and the risks were scored again.` },
    { action: "cancel", label: "Cancel", done: "Cancelled.", fields: [{ key: "reason", label: "Reason", type: "textarea" }], when: draft }],
  children: [{ key: "lines", title: "Risks",
    columns: [["No.", (l) => l.seq], ["Step", (l) => l.step], ["What could go wrong", (l) => <>{l.failure_mode}<div className="hint">{l.effect}</div></>], ["Cause and controls", (l) => <>{l.cause}<div className="hint">{l.controls}</div></>], ["S × O × D", (l) => `${l.severity} × ${l.occurrence} × ${l.detectability}`], ["Risk", (l) => band(l.score, l.band)], ["Action", (l) => <>{l.action || "—"}{l.capa_number && <div className="hint">{l.capa_number}</div>}</>],
      ["After the action", (l) => <>{band(l.after_score, l.after_band)}{l.after_score && <div className="hint">{l.after_severity} × {l.after_occurrence} × {l.after_detectability}</div>}</>]],
    add: { action: "add_line", label: "Add a risk", done: "Added.", noVersion: true, fieldsFor: (_r, ch) => line(ch).map((f) => ({ ...f, initial: undefined })), lookups: [capa], when: draft, post: (rec, _row, b) => post("add_line", lineBody)(rec, undefined, b) },
    rowSteps: [{ action: "save_line", label: "Edit", done: "Saved.", fieldsFor: (_r, ch) => line(ch), lookups: [capa], when: draft, post: post("save_line", lineBody) },
      { action: "remove_line", label: "Take out", done: "Taken out.", when: draft, post: post("remove_line", (b) => b), explain: () => "The line stays in the audit trail." },
      { action: "after", label: "Score again", done: "Scored.", fieldsFor: (_r, ch) => [...scores(ch, true), capa], lookups: [capa], when: (c) => c.rec.status === "approved" && c.can("risk.manage"), post: post("after", (b) => ({ severity: Number(b.severity), occurrence: Number(b.occurrence), detectability: Number(b.detectability), capa_id: b.capa_id ?? null })) }] },
    { key: "team", title: "Team", columns: [["Name", (t) => t.full_name], ["Job title", (t) => t.job_title ?? "—"]] }],
  signatureLabel: (m) => ({ authored: "Prepared", approved: "Approved", verified: "Closed" })[m] ?? m,
} };
