// How the state of a document version is shown, everywhere the same: one word, one tone and one icon. Green is in use,
// amber waits for someone, blue is being written, grey is out of use.
import type { IconName } from "../components/icons";

export type Tone = "good" | "warn" | "neutral" | "info" | "bad";
export type DocStatus = { text: string; tone: Tone; icon: IconName; meaning: string };

export const DOC_STATUS: Record<string, DocStatus> = {
  draft: { text: "draft", tone: "info", icon: "pencil", meaning: "Being written. Not for use." },
  in_review: { text: "in review", tone: "warn", icon: "clock", meaning: "Submitted by the author and waiting for a reviewer." },
  in_approval: { text: "in approval", tone: "warn", icon: "clock", meaning: "Reviewed and waiting for an approver." },
  approved: { text: "approved", tone: "good", icon: "check", meaning: "Approved and waiting for quality assurance to release it. Not in use yet." },
  released: { text: "released", tone: "good", icon: "clock", meaning: "Released for a later date. It comes into use on that date." },
  effective: { text: "effective", tone: "good", icon: "check", meaning: "The version in use. Work to this one only." },
  superseded: { text: "superseded", tone: "neutral", icon: "ban", meaning: "Replaced by a newer version. Do not use it." },
  retired: { text: "retired", tone: "neutral", icon: "ban", meaning: "Obsolete: taken out of use and not replaced. Do not use it." },
  new: { text: "not yet effective", tone: "neutral", icon: "dash", meaning: "No version has come into use yet." },
};
export const docStatus = (s: string): DocStatus => DOC_STATUS[s] ?? { text: s.replace(/_/g, " "), tone: "neutral", icon: "dash", meaning: "" };

/** The steps every version goes through, with who takes them and the signature each one leaves. */
export const DOC_STEPS = [
  { status: "draft", label: "Written", meaning: "authored", role: "a document author" },
  { status: "in_review", label: "Reviewed", meaning: "reviewed", role: "a document reviewer" },
  { status: "in_approval", label: "Approved", meaning: "approved", role: "a document approver" },
  { status: "approved", label: "Released", meaning: "released", role: "QA document release" },
  { status: "released", label: "Effective", meaning: null, role: "the system, on the effective date" },
] as const;
export const OPEN_STATES = ["draft", "in_review", "in_approval", "approved", "released"];
