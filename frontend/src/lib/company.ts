// The controlled configuration of a company: what the API gives, and how a place inside it is said in words.
export type Licence = { authority: string; number: string; kind: string; valid_to: string | null };
export type CompanyContent = { legal_name: string; trading_name: string; registration_no: string; tax_no: string; registered_address: string; postal_address: string; phone: string; email: string; website: string; licences: Licence[]; logo_file_id: string | null; main_site_id: string | null; print_name: "legal" | "trading" };
export type SiteContent = { code: string; name: string; address: string | null; postal_address: string | null; phone: string | null; email: string | null; licences: Licence[] };
export type Step = { label: string; meaning: "reviewed" | "approved"; role: string | null; user_id: string | null; department_head: boolean; due_days: number | null };
export type Chain = { name: string; doc_types: string[]; department_ids: string[]; site_ids: string[]; steps: Step[] };
export type Klass = { code: string; name: string; definition: string; n: number | null; unit: "days" | "months"; depth: string };
export type Mark = { words: string; colour: string; position: string };
export type Settings = { numbering: Record<string, { label: string; pattern: string; reset_yearly: boolean; scope: string }>; classes: Record<string, Klass[]>; deadlines: Record<string, Klass>; document_chains: Chain[]; template_steps: Step[]; configuration_steps: Step[]; change_control_for: string[];
  risk: { severity: string[]; occurrence: string[]; detectability: string[]; bands: { name: string; low: number; high: number; action: string; tone: "good" | "warn" | "bad" }[] };
  review: { period_months: number; period_by_type: Record<string, number>; window_days: number; extensions_allowed: number; extension_months: number; index_review_months: number };
  editions: { label: string; digits: number; first: number }; forms: { format_no: string; annexure_label: "roman" | "number" | "letter" }; marks: Record<string, Mark> };
export type SectionKind = "text" | "table" | "abbreviations" | "references" | "revision_history" | "annexures" | "signatures" | "distribution";
export type TableStyle = { columns: string[]; rows: number; borders: "all" | "horizontal" | "none"; header_shade: boolean };
export type Section = { title: string; kind: SectionKind; required: boolean; guidance: string; page_break_before: boolean; table: TableStyle | null };
export type DocTemplate = { name: string; description: string; doc_types: string[]; department_ids: string[]; page: { size: "A4" | "A5" | "A3" | "Letter"; orientation: "portrait" | "landscape"; top: number; right: number; bottom: number; left: number };
  font: { family: "sans" | "serif"; size: number; heading_size: number; line_spacing: number }; header: { logo: "left" | "right" | "none"; fields: string[]; per_row: number; labels: Record<string, string> }; footer: { text: string; fields: string[] };
  sections: Section[]; numbering: "decimal" | "decimal_dot" | "letter" | "none"; bullets: "disc" | "dash" | "square"; signature_rows: { label: string; step: number }[]; signatures_at: "first_page" | "end"; edition_label: string; end_line: string; extra_sections: boolean };
export type FormContent = { title: string; document_id: string | null; form_no: string; format_no: string; version: number; orientation: "portrait" | "landscape"; columns: string[]; note: string; active: boolean };
export type Kind = "company" | "site" | "department" | "qms_settings" | "document_template" | "form";

export type Difference = { field: string; before: unknown; after: unknown };
export type ChangeRow = { id: string; number: string; kind: Kind; subject: string; title: string; base_version: number; reason: string; effective_on: string; status: string; created_by: string; created_by_name: string; created_at: string; submitted_at: string | null; implemented_at: string | null; row_version: number; waiting_for: string | null; due_on: string | null };
export type FullChange = ChangeRow & { before: Record<string, unknown>; after: Record<string, unknown>; impact: string | null; affected: { documents?: number; logbooks?: number; document_numbers?: string[]; logbook_numbers?: string[]; numbering?: string[] }; quality_change_id: string | null; quality_change_number: string | null; quality_change_status: string | null; decided_reason: string | null; implemented_by_name: string | null };
export type Version = { id: string; version_no: number; status: string; basis: string; content: Record<string, unknown>; effective_at: string | null; ended_at: string | null; change_id: string | null; change_number: string | null; reason: string | null; proposed_by_name: string | null };
export type Config = { kind: Kind; subject: string; label: string; current: { version_no: number; content: Record<string, unknown>; effective_at: string } | null; live: Record<string, unknown>; versions: Version[]; changes: ChangeRow[] };

export const KIND_NAME: Record<Kind, string> = { company: "Company identity", site: "Site", department: "Department", qms_settings: "QMS settings", document_template: "Document template", form: "Standard form" };
const PLACE: Record<string, string> = { n: "time allowed", per_row: "fields in a row", n_unit: "unit", doc_types: "document types", logo_file_id: "logo", main_site_id: "main site", user_id: "person", template_steps: "approval of templates", configuration_steps: "approval of configuration" };
/** "classes.change[2].definition" as "Classes › change 2 › definition". */
export function place(field: string): string {
  const words = field.split(".").map((p) => { const m = p.match(/^(.*?)((\[\d+\])*)$/)!; return [PLACE[m[1]] ?? m[1].replaceAll("_", " "), m[2].replace(/\[(\d+)\]/g, " $1")].join(""); }).join(" › ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
export function said(v: unknown): string {
  if (v === null || v === undefined || v === "") return "nothing";
  if (v === true) return "yes"; if (v === false) return "no";
  if (Array.isArray(v)) return v.length ? v.map(said).join(", ") : "nothing";
  if (typeof v === "object") return Object.entries(v as object).filter(([, x]) => x !== null && x !== "" && !(Array.isArray(x) && !x.length)).map(([k, x]) => `${place(k).toLowerCase()}: ${said(x)}`).join("; ") || "nothing";
  return String(v);
}
