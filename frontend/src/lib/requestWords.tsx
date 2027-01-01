// The words and colours for logbook requests and adaptations, the same for the company and for Ardva.
import { Chip } from "../components/ui";
type Tone = "neutral" | "good" | "warn" | "bad" | "info";
export const STATUS: Record<string, [string, Tone]> = { draft: ["Draft", "neutral"], submitted: ["Submitted", "info"], received: ["Received by Ardva", "info"], under_review: ["Under review", "info"], info_requested: ["More information asked", "warn"],
  accepted: ["Accepted", "info"], in_development: ["In development", "info"], ready_for_company: ["Ready for company review", "warn"], awaiting_change_control: ["Waiting for the company's approval", "warn"], approved: ["Approved by the company", "good"],
  rejected: ["Refused", "bad"], completed: ["Completed", "good"] };
export const ADAPT: Record<string, [string, Tone]> = { draft: ["Being prepared", "neutral"], submitted: ["With the company for review", "warn"], taken_over: ["In the company's approval", "warn"], approved: ["Approved by the company", "good"],
  rejected: ["Sent back", "bad"], replaced: ["Taken back", "neutral"] };
export const KIND: Record<string, string> = { new: "A new logbook", modify: "A change to a logbook in use", add_columns: "More columns", remove_columns: "Fewer columns", layout: "A different page layout", header_fields: "More header fields",
  department: "A logbook for one department", site: "A version for one site", other: "Something else" };
export const PRIORITY: Record<string, string> = { low: "Low", normal: "Normal", high: "High", urgent: "Urgent" };
export const KEEPING: Record<string, string> = { electronic: "Electronic", paper: "On paper", both: "Either" };
export const StatusChip = ({ s, of = STATUS }: { s: string; of?: Record<string, [string, Tone]> }) => <Chip tone={of[s]?.[1] ?? "neutral"}>{of[s]?.[0] ?? s}</Chip>;
export const words = (s: string) => { const t = s.replaceAll("_", " ").toLowerCase(); return t.charAt(0).toUpperCase() + t.slice(1); };
