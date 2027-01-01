// The words and colours for where training, competence and authorisation stand. The five states of a person's readiness
// are kept apart everywhere: assigned, completed, knowledge passed, practical competence shown, authorised.
import { Chip } from "../components/ui";
import type { Rec } from "../pages/qualitySpecs";

type Tone = "neutral" | "good" | "warn" | "bad" | "info";

/** What somebody must hold (a document read, a course completed). */
export const STATE: Record<string, [string, Tone]> = {
  done: ["in place", "good"], waived: ["exception approved", "good"], updating: ["new version to read", "info"], assigned: ["to do", "warn"],
  overdue: ["overdue", "bad"], failed: ["assessment failed", "bad"], due_again: ["refresher missed", "bad"], missing: ["not assigned", "warn"],
  expiring: ["ends soon", "warn"], expired: ["expired", "bad"],
};
/** What somebody may do. Only the first two allow the work. */
export const MAY: Record<string, [string, Tone]> = {
  authorised: ["authorised", "good"], attention: ["authorised, act soon", "info"], competent: ["competent, not authorised", "warn"], in_training: ["in practical training", "warn"],
  suspended: ["suspended", "bad"], expired: ["expired", "bad"], lapsed: ["training not in place", "bad"], not_authorised: ["not authorised", "neutral"],
};
const chip = (list: Record<string, [string, Tone]>, code: string) => { const [label, tone] = list[code] ?? [code.replace(/_/g, " "), "neutral" as Tone]; return <Chip tone={tone}>{label}</Chip>; };
export const StateChip = ({ code }: { code: string }) => chip(STATE, code);
export const MayChip = ({ code }: { code: string }) => chip(MAY, code);
/** What stands in the way of an activity: the server names each training with its state in brackets, such as "GMP-1 (overdue)". */
export const because = (text: unknown) => String(text ?? "").replace(/\((\w+)\)/g, (all, code: string) => (STATE[code] ? `(${STATE[code][0]})` : all));
export const HELD = ["done", "waived", "updating"], LATE = ["overdue", "failed", "due_again"];
export const mayWork = (state: string) => state === "authorised" || state === "attention";

export const CATEGORY: Record<string, string> = { induction: "Induction", gmp: "GMP principles", hygiene: "Hygiene and gowning", data_integrity: "Data integrity", documentation: "Documentation", quality: "Quality systems",
  technical: "Technical", computer_system: "Computerised systems", safety: "Health and safety", other: "Other", sop: "SOP", policy: "Policy", manual: "Manual", wi: "Work instruction" };
export const FORMAT: Record<string, string> = { self_study: "Self-study", classroom: "Classroom", online: "Live online", practical: "Practical session" };
export const WORK: Record<string, string> = { manufacturing: "Manufacturing", packaging: "Packaging", sampling: "Sampling", weighing: "Weighing and dispensing", gowning: "Gowning", cleaning: "Cleaning", equipment: "Equipment operation",
  laboratory: "Laboratory testing", warehouse: "Warehouse", maintenance: "Maintenance", documentation: "Documentation and review", other: "Other" };
export const OPERATION: Record<string, string> = { batch_step: "Record a step of a batch", lab_result: "Enter a laboratory result", calibration: "Record a calibration", maintenance: "Start a work order", cleaning: "Record cleaning", issue: "Issue material from stock" };
/** Why somebody has a piece of training, in words for that person. */
const SOURCE: Record<string, string> = { manual: "Assigned to you by hand", retraining: "Retraining after a check of its effect", refresher: "Refresher: the earlier training is about to lapse", need: "Because of a training need", session: "You are on the list of a session" };
export const why = (r: Rec) => (r.source === "curriculum" ? (r.programme ? `Part of the programme ${r.programme}` : "Part of a programme for your work") : `${SOURCE[r.source] ?? String(r.source)}${r.source_ref ? ` (${r.source_ref})` : ""}`);
export const minutes = (m: unknown) => { const n = Number(m); return !n ? "" : n < 60 ? `${n} min` : `${Math.floor(n / 60)} h${n % 60 ? ` ${n % 60} min` : ""}`; };
/** Every percentage goes with its count, so a small group is not mistaken for a trend. */
export const share = (r: { held: number; required: number; pct: number | null }) => (r.pct === null || !r.required ? "nothing required" : `${Math.floor(r.pct)}% (${r.held} of ${r.required})`);
