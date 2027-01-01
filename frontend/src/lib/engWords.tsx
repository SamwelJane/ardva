// The words for what keeps an asset from GMP use, what needs attention soon, and its condition. The database works them
// out (eng.blocks, eng.warnings, eng.condition); a code without a word here is shown as it is.
import type { Rec } from "../pages/qualitySpecs";

type Tone = "good" | "warn" | "bad" | "neutral" | "info";
const plain = (s: unknown) => String(s ?? "").replace(/_/g, " ");

const BLOCKS: Record<string, string> = {
  out_of_service: "taken out of service", retired: "retired", never_calibrated: "never calibrated", calibration_overdue: "calibration overdue", calibration_failed: "last calibration failed",
  calibration_to_review: "calibration not reviewed yet", not_qualified: "not qualified", qualification_expired: "qualification expired", breakdown: "broken down", under_maintenance: "under maintenance",
  work_to_verify: "work not verified yet", impact_to_assess: "impact not assessed yet", recalibration_needed: "to be calibrated again", requalification_needed: "to be requalified",
};
const WARNINGS: Record<string, string> = {
  calibration_soon: "calibration due soon", requalification_soon: "requalification due soon", maintenance_overdue: "maintenance overdue", cleaning_overdue: "cleaning overdue",
  excursion_open: "monitoring excursion open", failure_to_assess: "calibration failure to assess", replacement_due: "due for replacement",
};
export const CONDITIONS: Record<string, [string, Tone]> = {
  fit: ["fit for use", "good"], attention: ["fit, needs attention", "warn"], not_fit: ["not fit for use", "bad"], breakdown: ["broken down", "bad"], under_maintenance: ["under maintenance", "warn"],
  awaiting_release: ["awaiting release", "warn"], out_of_service: ["out of service", "warn"], retired: ["retired", "neutral"],
};
export const blockWord = (code: string) => BLOCKS[code] ?? plain(code);
export const words = (codes: string[] | null | undefined, of: "blocks" | "warnings") => (codes ?? []).map((c) => (of === "blocks" ? BLOCKS : WARNINGS)[c] ?? plain(c)).join(", ");
/** A report or file holds the codes in one text. */
export const wordsOf = (list: string) => words(list.split(",").map((x) => x.trim()).filter(Boolean), "blocks");

export function ConditionChip({ code }: { code: string | null | undefined }) {
  if (!code) return <>—</>;
  const [label, tone] = CONDITIONS[code] ?? [plain(code), "neutral"];
  return <span className={`chip chip-${tone}`}>{label}</span>;
}

/** Whether the asset may be used, and in words why not. The status alone never says it. */
export function Fitness({ r }: { r: Rec }) {
  const why = words(r.blocks, "blocks"), soon = words(r.warnings, "warnings");
  return <>{r.fit_for_use ? <span className="chip chip-good">fit for use</span> : <span className="chip chip-bad">not fit for use</span>}
    {why ? <div className="hint">{why}</div> : soon && <div className="hint">{soon}</div>}</>;
}

const RATING: Record<string, [string, Tone]> = { high: ["high", "bad"], medium: ["medium", "warn"], low: ["low", "neutral"] };
export function Criticality({ value }: { value: string | null | undefined }) {
  if (!value) return <span className="hint">not rated</span>;
  const [label, tone] = RATING[value] ?? [value, "neutral"];
  return <span className={`chip chip-${tone}`}>{label}</span>;
}

export const LEVEL: Record<string, [string, Tone]> = { within: ["within limits", "good"], alert: ["alert", "warn"], action: ["action", "bad"] };
export const SOURCE: Record<string, string> = { manual: "entered by hand", import: "imported" };
