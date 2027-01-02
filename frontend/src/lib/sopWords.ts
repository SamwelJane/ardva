// The words of the SOP coverage register and of the regulations behind it: one word, tone and meaning for each state.
import type { Tone } from "./docStatus";

export type State = "covered" | "being_written" | "none" | "not_applicable";
type Word = { text: string; tone: Tone; meaning: string };
export const STATES: [State, Word][] = [
  ["covered", { text: "Covered", tone: "good", meaning: "A signed decision names the SOP, and a version of it is in use today." }],
  ["being_written", { text: "Being written", tone: "warn", meaning: "An SOP is on its way: drafted, in review, approved, released for a later date, or in use but not yet confirmed by a decision. It does not count as covered." }],
  ["none", { text: "No SOP yet", tone: "bad", meaning: "Nothing covers it: no document, or only a retired one." }],
  ["not_applicable", { text: "Not applicable", tone: "neutral", meaning: "Decided, with a reason, that it does not apply to your company. Left out of the percentage." }],
];
export const STATE = Object.fromEntries(STATES) as Record<State, Word>;

/** Where a line stands inside its state, and what has to happen next. */
export const STAGE: Record<string, { text: string; next?: string }> = {
  required: { text: "Nobody is assigned", next: "Name the person who sees to it, or write it." },
  not_created: { text: "Assigned, not started", next: "Write the SOP." },
  obsolete: { text: "Its document is retired", next: "Name another document or write a new one. An open decision on the retired document has to be ended first." },
  draft: { text: "Draft", next: "The author submits it for review." },
  under_review: { text: "In review", next: "A reviewer signs." },
  awaiting_approval: { text: "In approval", next: "An approver signs." },
  approved: { text: "Approved, not released", next: "Quality assurance releases it." },
  released: { text: "Released, not yet effective", next: "It comes into use on its effective date." },
  to_confirm: { text: "In use, to be confirmed", next: "Quality assurance decides, with a signature, that this document covers it." },
  effective: { text: "Effective" },
  under_revision: { text: "Effective, under revision" },
  not_applicable: { text: "Not applicable" },
};

export const REFERENCE: Record<string, Word> = {
  in_force: { text: "In force", tone: "good", meaning: "Found in force at the last check." },
  revision_in_progress: { text: "Revision in progress", tone: "info", meaning: "The issuer is revising it. The edition in force still counts." },
  newer_version: { text: "Newer version identified", tone: "warn", meaning: "The issuer has a newer version than the one your SOPs were written to. See the impact assessment." },
  superseded: { text: "Superseded", tone: "bad", meaning: "Replaced by another document." },
  pending: { text: "Pending verification", tone: "warn", meaning: "Nobody has recorded a check of the edition at the source yet." },
  body_only: { text: "Body-only citation", tone: "neutral", meaning: "The library names the authority, not one of its documents. There is no version to follow." },
  company_document: { text: "Company document", tone: "neutral", meaning: "A rule of your own company, controlled as a document here." },
};
export const KINDS: Record<string, string> = { guideline: "Guideline", law: "Law", standard: "Standard", body: "Authority", company: "Company" };
