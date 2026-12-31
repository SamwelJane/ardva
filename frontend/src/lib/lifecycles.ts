// The steps each kind of record goes through, for the timeline on its page. A step is done, current or to come only
// from the record's own status, and it names a person and a date only when the record holds them. Registers (assets,
// materials, monitoring points) have no steps and are not listed.
import type { Rec } from "../pages/qualitySpecs";

export type Stage = {
  label: string;
  /** The statuses in which the record waits for this step. Empty: done as soon as the record exists. */
  at: string[];
  by?: string;          // field with the name of who did it
  on?: string;          // field with the date or time it was done
  wait?: string | ((r: Rec, children: Record<string, Rec[]>) => string);  // who or what it waits for
};
/** off: the statuses that end the record without the remaining steps, in words. */
export type Lifecycle = { stages: Stage[]; off?: Record<string, string> };

const n = (x: number, one: string, many = `${one}s`) => `${x} ${x === 1 ? one : many}`;
const open = (rows: Rec[] | undefined) => (rows ?? []).filter((a) => a.status === "open").length;
const VERSIONED = (approver: string): Lifecycle => ({ stages: [
  { label: "Written", at: [], by: "author_name" },
  { label: "Approved", at: ["draft"], by: "approved_by_name", on: "approved_at", wait: `waiting for ${approver}, not the author` }] });

export const LIFECYCLES: Record<string, Lifecycle> = {
  "/quality/changes": { off: { rejected: "Rejected" }, stages: [
    { label: "Proposed", at: [], by: "proposed_by_name", on: "proposed_at" },
    { label: "Impact assessed", at: ["proposed"], by: "assessed_by_name", on: "assessed_at", wait: "waiting for a change assessor, not the proposer" },
    { label: "Approved", at: ["approval"], by: "approved_by_name", on: "approved_at", wait: "waiting for QA, who neither proposed nor assessed it" },
    { label: "Implemented", at: ["implementation"], wait: (_r, c) => (open(c.actions) ? `${n(open(c.actions), "action")} still open` : "every action is done; record it as implemented") },
    { label: "Verified and closed", at: ["review"], by: "closed_by_name", on: "closed_at", wait: "waiting for QA to review its effect, not the proposer" }] },
  "/quality/complaints": { stages: [
    { label: "Received", at: [], by: "recorded_by_name", on: "received_at" },
    { label: "Classified", at: ["received"], by: "triaged_by_name", wait: "waiting for QA to classify and assign it" },
    { label: "Investigated", at: ["investigation"], by: "investigator_name", wait: (r) => `with ${r.investigator_name}` },
    { label: "Approved and closed", at: ["approval"], by: "closed_by_name", on: "closed_at", wait: "waiting for QA, not the investigator" }] },
  "/quality/returns": { stages: [
    { label: "Received into quarantine", at: [], by: "recorded_by_name", on: "received_at" },
    { label: "Decided", at: ["quarantine"], by: "decided_by_name", on: "decided_at", wait: "waiting for QA's decision" },
    { label: "Carried out", at: ["decided"], by: "completed_by_name", on: "completed_at", wait: "waiting for the decision to be carried out" }] },
  "/quality/recalls": { off: { not_recalled: "Not recalled" }, stages: [
    { label: "Proposed", at: [], by: "proposed_by_name", on: "proposed_at" },
    { label: "Decided", at: ["proposed"], by: "decided_by_name", on: "decided_at", wait: "waiting for QA, not the proposer" },
    { label: "Customers told", at: ["in_progress"], wait: (_r, c) => { const left = (c.contacts ?? []).filter((x) => !x.notified_at).length;
      return (c.contacts ?? []).length === 0 ? "no customers listed yet" : left ? `${n(left, "customer")} not told yet` : "every customer has been told"; } },
    { label: "Reconciled and closed", at: [], by: "closed_by_name", on: "closed_at" }] },
  "/quality/suppliers": { off: { disqualified: "Disqualified" }, stages: [
    { label: "Proposed", at: [], by: "proposed_by_name" },
    { label: "Approved", at: ["proposed"], by: "approved_by_name", on: "approved_at", wait: "waiting for approval, not by the proposer" }] },
  "/quality/audits": { off: { cancelled: "Cancelled" }, stages: [
    { label: "Planned", at: [], on: "planned_on" },
    { label: "Held and reported", at: ["planned"], on: "conducted_to", wait: "waiting for the audit report" },
    { label: "Findings closed", at: ["reported"], wait: (_r, c) => { const left = (c.findings ?? []).filter((f) => f.status !== "closed").length;
      return left ? `${n(left, "finding")} still open` : "every finding is closed"; } },
    { label: "Audit closed", at: [], by: "closed_by_name", on: "closed_at" }] },
  "/quality/reviews": { stages: [
    { label: "Prepared", at: [], by: "prepared_by_name" },
    { label: "Meeting held", at: ["draft"], on: "held_on", wait: "waiting for the meeting" },
    { label: "Approved", at: ["held"], by: "approved_by_name", on: "approved_at", wait: "waiting for senior management, not the preparer" }] },
  "/warehouse/lots": { stages: [
    { label: "Received into quarantine", at: [], by: "received_by_name", on: "received_at" },
    { label: "Decided by QA", at: ["quarantine"], by: "decided_by_name", on: "decided_at", wait: "waiting for QA, not the person who received it" }] },
  "/warehouse/dispatches": { off: { cancelled: "Cancelled" }, stages: [
    { label: "Ordered", at: [], by: "created_by_name", on: "created_at" },
    { label: "Picked and shipped", at: ["open"], by: "shipped_by_name", on: "shipped_at", wait: (r) => `${Number(r.picked ?? 0)} of ${Number(r.quantity)} picked` }] },
  "/production/mbrs": VERSIONED("an approver"),
  "/production/specs": VERSIONED("an approver"),
  "/production/methods": VERSIONED("an approver"),
  "/production/batches": { off: { rejected: "Rejected by QA" }, stages: [
    { label: "Created", at: [], by: "created_by_name", on: "created_at" },
    { label: "Line cleared", at: ["planned"], by: "clearance_verified_by_name", wait: (r) => (r.clearance_by_name && !r.clearance_verified_by_name ? "waiting for the second person" : "waiting for line clearance") },
    { label: "Manufactured", at: ["in_progress"], by: "completed_by_name", on: "completed_at", wait: (_r, c) => { const left = (c.steps ?? []).filter((s) => s.status === "pending").length;
      return left ? `${n(left, "step")} to do` : "every step is recorded"; } },
    { label: "Released by QA", at: ["completed"], by: "released_by_name", on: "released_at", wait: "waiting for QA, who took no part in the batch" }] },
  "/production/samples": { off: { rejected: "Rejected" }, stages: [
    { label: "Sampled", at: [], by: "sampled_by_name", on: "sampled_at" },
    { label: "Tested", at: ["testing"], wait: "waiting for results" },
    { label: "Reviewed", at: ["review"], by: "reviewed_by_name", on: "reviewed_at", wait: "waiting for a reviewer who entered no result" }] },
  "/production/oos": { stages: [
    { label: "Found", at: [], on: "opened_at" },
    { label: "Phase I: laboratory", at: ["phase1"], wait: "waiting for the laboratory investigation" },
    { label: "Phase II: full investigation", at: ["phase2"], wait: "no laboratory cause was found" },
    { label: "Outcome approved", at: ["approval"], by: "approved_by_name", on: "approved_at", wait: "waiting for QA, not the investigator or the analyst" }] },
  "/production/oot": { stages: [
    { label: "Found", at: [], on: "opened_at" },
    { label: "Assessed", at: ["open"], by: "assessed_by_name", on: "assessed_at", wait: "waiting for QC's assessment" },
    { label: "Closed by QA", at: ["assessed"], by: "closed_by_name", on: "closed_at", wait: "waiting for QA, not the assessor" }] },
  "/production/studies": { off: { cancelled: "Cancelled" }, stages: [
    { label: "Protocol written", at: [], by: "author_name" },
    { label: "Protocol approved", at: ["draft"], by: "approved_by_name", on: "approved_at", wait: "waiting for an approver, not the author" },
    { label: "On stability", at: ["active"], wait: (_r, c) => { const p = c.pulls ?? []; return `${p.filter((x) => x.sample_id).length} of ${p.length} time points pulled`; } },
    { label: "Completed", at: [], by: "completed_by_name", on: "completed_at" }] },
  "/engineering/calibrations": { off: { rejected: "Rejected" }, stages: [
    { label: "Calibrated", at: [], by: "performed_by_name", on: "performed_on" },
    { label: "Reviewed", at: ["recorded"], by: "reviewed_by_name", on: "reviewed_at", wait: "waiting for a reviewer, not the technician" }] },
  "/engineering/qualifications": { off: { rejected: "Rejected" }, stages: [
    { label: "Executed", at: [], by: "author_name", on: "executed_on" },
    { label: "Approved by QA", at: ["draft"], by: "approved_by_name", on: "approved_at", wait: "waiting for QA, not the author" }] },
  "/engineering/work_orders": { off: { cancelled: "Cancelled" }, stages: [
    { label: "Requested", at: [], by: "requested_by_name", on: "requested_at" },
    { label: "Started", at: ["open"], by: "assigned_to_name", on: "started_at", wait: "waiting for a technician" },
    { label: "Work done", at: ["in_progress"], by: "performed_by_name", on: "completed_at", wait: (r) => (r.assigned_to_name ? `with ${r.assigned_to_name}` : "in progress") },
    { label: "Verified", at: ["done"], by: "verified_by_name", on: "verified_at", wait: "waiting for someone other than the technician" }] },
  "/engineering/cleanings": { off: { failed: "Not clean" }, stages: [
    { label: "Cleaned", at: [], by: "done_by_name", on: "done_at" },
    { label: "Checked", at: ["done"], by: "checked_by_name", on: "checked_at", wait: "waiting for a second person" }] },
  "/engineering/waste": { stages: [
    { label: "Stored", at: [], by: "recorded_by_name", on: "recorded_at" },
    { label: "Handed over", at: ["stored"], by: "handed_over_by_name", on: "handed_over_at", wait: "waiting for the contractor" },
    { label: "Certificate recorded", at: ["handed_over"], by: "closed_by_name", on: "closed_at", wait: "waiting for the destruction certificate" }] },
  "/governance/vmp": { off: { withdrawn: "Withdrawn" }, stages: [
    { label: "Planned", at: [], by: "created_by_name" },
    { label: "Started", at: ["planned"], wait: "not started yet" },
    { label: "Validated", at: ["in_progress"], on: "validated_on", wait: "validation is in progress" }] },
  "/governance/models": { stages: [
    { label: "Registered", at: [], by: "owner_name" },
    { label: "Approved for use", at: ["draft"], by: "approved_by_name", on: "approved_at", wait: "waiting for validation and QA, not the owner" }] },
  "/governance/reports": { off: { withdrawn: "Withdrawn" }, stages: [
    { label: "Prepared", at: ["draft"], by: "prepared_by_name", on: "prepared_at", wait: "waiting for the preparer's signature" },
    { label: "Reviewed", at: ["prepared"], by: "reviewed_by_name", on: "reviewed_at", wait: "waiting for a second person" },
    { label: "Approved", at: ["reviewed"], by: "approved_by_name", on: "approved_at", wait: "waiting for a third person" }] },
  "/governance/runs": { off: { cancelled: "Cancelled", rehearsal_failed: "Rehearsal did not reconcile" }, stages: [
    { label: "Prepared", at: [], by: "created_by_name", on: "created_at" },
    { label: "Rehearsed", at: ["prepared"], on: "rehearsed_at", wait: "waiting for the rehearsal" },
    { label: "Approved", at: ["rehearsed"], by: "approved_by_name", on: "approved_at", wait: "waiting for QA" },
    { label: "Loaded", at: ["approved"], on: "loaded_at", wait: "waiting for the live load" }] },
  "/validation/protocols": { off: { cancelled: "Cancelled" }, stages: [
    { label: "Written", at: [], by: "author_name", on: "created_at" },
    { label: "Approved for execution", at: ["draft"], by: "approved_by_name", on: "approved_at", wait: "waiting for QA, not the author" },
    { label: "Executed and closed", at: ["approved"], by: "closed_by_name", on: "closed_at", wait: "being executed" }] },
  "/validation/test_deviations": { stages: [
    { label: "Raised", at: [], by: "raised_by_name", on: "raised_at" },
    { label: "Closed by QA", at: ["open"], by: "closed_by_name", on: "closed_at", wait: "waiting for QA, not the tester" }] },
  // The two kinds with pages of their own.
  "/deviations": { off: { cancelled: "Cancelled: not a deviation" }, stages: [
    { label: "Reported", at: [], by: "reported_by_name", on: "reported_at" },
    { label: "Classified", at: ["reported"], by: "triaged_by_name", on: "triaged_at", wait: "waiting for QA to classify and assign it" },
    { label: "Investigated", at: ["investigation"], by: "investigator_name", on: "submitted_at", wait: (r) => `with ${r.investigator_name}` },
    { label: "Approved and closed", at: ["approval"], by: "closed_by_name", on: "closed_at", wait: "waiting for QA, who neither reported nor investigated it" }] },
  "/capas": { off: { cancelled: "Cancelled" }, stages: [
    { label: "Planned", at: [], by: "created_by_name", on: "created_at" },
    { label: "Implemented", at: ["open"], by: "owner_name", on: "implemented_at", wait: (r) => `with ${r.owner_name}` },
    { label: "Effectiveness checked", at: ["implemented"], by: "verified_by_name", on: "verified_at", wait: "waiting for someone other than the owner" }] },
};

export type StageState = { stage: Stage; state: "done" | "current" | "next" };
/** Where the record stands. A record that ended early shows only the steps it really passed, then how it ended. */
export function stagesOf(life: Lifecycle, r: Rec): { passed: StageState[]; ended?: string } {
  const status = String(r.status), ended = life.off?.[status];
  if (ended) return { ended, passed: life.stages.filter((s, i) => (s.at.length === 0 && i === 0) || (s.by && r[s.by] && s.on && r[s.on]))
    // who decided against the record is part of how it ended, not a step it passed
    .filter((s) => !(status === "rejected" && s === life.stages.find((x) => x.label === "Approved" || x.label === "Reviewed" || x.label.startsWith("Approved") || x.label.startsWith("Released")))
      && !(status === "not_recalled" && s.label === "Decided")).map((stage) => ({ stage, state: "done" })) };
  const at = life.stages.findIndex((s) => s.at.includes(status));
  return { passed: life.stages.map((stage, i) => ({ stage, state: at === -1 || i < at ? "done" : i === at ? "current" : "next" })) };
}
