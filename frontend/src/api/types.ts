// Types of the API bodies used by the foundation screens. In CI these are
// checked against the OpenAPI description the backend publishes.

export type Stage = "mfa" | "mfa_enrol" | "change_password" | "done";

import type { Branding } from "../lib/theme";
export type Me = {
  stage: Stage;
  user: { id: string; username: string; full_name: string };
  tenant: { id: string; code: string; name: string; hosting: string; industry: string; time_zone: string; is_demo: boolean };
  permissions: string[];
  modules: { code: string; name: string; sort: number }[];
  session_idle_minutes: number;
  signature_needs_code: boolean;
  branding?: Branding | null;  // the company's look; none: the platform's own
};

export type RoleRef = {
  id: string; role_id: string; role_code: string; role_name: string;
  department_id: string | null; valid_from: string; valid_to: string | null;
};

export type User = {
  id: string; username: string; full_name: string; email: string | null; job_title: string | null;
  department_id: string | null; department_name: string | null; status: "active" | "locked" | "disabled";
  mfa_enabled: boolean; must_change_password: boolean; last_sign_in_at: string | null; row_version: number;
  roles: RoleRef[]; mobile: string | null; sso_linked: boolean;
};

export type SsoLink = { offered: boolean; issuer: string | null; linked: boolean; linked_at: string | null };

export type SsoSettings = {
  issuer: string; client_id: string; has_secret: boolean; trust_mfa: boolean; enabled: boolean;
  redirect_uri: string; row_version: number;
};

export type Role = {
  id: string; code: string; name: string; description: string; permissions: string[];
  is_system: boolean; active: boolean; row_version: number; holders: number;
};

export type Permission = { code: string; description: string };
export type Site = { id: string; code: string; name: string; address: string | null; active: boolean; row_version: number };
export type Department = {
  id: string; code: string; name: string; site_id: string | null; site_name: string | null; active: boolean; row_version: number;
};

export type CompanySettings = {
  password_min_length: number; password_max_age_days: number; password_history: number;
  lockout_threshold: number; lockout_minutes: number; session_idle_minutes: number;
  mfa_required: boolean; signature_second_factor: boolean; row_version: number;
};

export type ModuleSwitch = {
  code: string; name: string; description: string; sort: number; enabled: boolean; row_version: number; updated_at: string;
};

export type Numbering = { key: string; pattern: string; next_value: number; reset_yearly: boolean; row_version: number };

export type SupportGrant = {
  id: string; clause_ref: string; purpose: string; valid_from: string; valid_to: string;
  revoked_at: string | null; granted_by_name: string; in_force: boolean;
};

export type AuditEvent = {
  id: number; occurred_at: string; user_id: string | null; actor: string; action: string;
  table_name: string | null; record_id: string | null; changes: Record<string, unknown> | null;
  reason: string | null; signature_id: string | null;
};

// ---- documents -------------------------------------------------------------------
export type DocumentRow = {
  id: string; number: string; title: string; group_code: string; doc_type: string; department_id: string | null;
  department_name: string | null; status: "new" | "effective" | "retired"; review_due: string | null;
  review_period_months: number; row_version: number; effective_version: number | null; effective_at: string | null;
  open_version_id: string | null; open_version: number | null; open_status: string | null; review_due_soon: boolean;
  // on each row of the list: the same count for all, and when the document or its versions last changed
  review_overdue?: boolean; changed_at?: string; total_count?: number;
};

export type DocumentSummary = { total: number; effective: number; retired: number; draft: number; in_review: number; in_approval: number;
  approved: number; released: number; review_overdue: number; review_soon: number };

export type SignatureRow = {
  id?: string; meaning: string; signer_user_id: string; signer_name: string; signer_username: string; signed_at: string;
  record_version: number; reason: string | null;
  about?: string | null;  // the part of the record that was signed: a step, a correction
};

export type VersionAction = { name: string; label: string; signature: string | null; needs_reason: boolean };

export type VersionRow = {
  id: string; version_no: number; status: string; title: string; change_summary: string; author_id: string;
  author_name: string; effective_from: string | null; effective_at: string | null; ended_at: string | null;
  created_at: string; row_version: number; file_id: string | null; signatures: SignatureRow[];
  actions: VersionAction[]; editable: boolean; returned?: { occurred_at: string; actor: string; reason: string | null } | null;
};

export type VersionFull = VersionRow & { body: string; number: string; document_title: string; file_name?: string | null; file_sha256?: string | null };

export type CopyRow = {
  id: string; version_id: string; version_no: number; version_status: string; copy_no: number; holder: string;
  location: string | null; status: string; issued_at: string; issued_by_name: string; retrieved_at: string | null;
  retrieved_by_name: string | null; row_version: number; must_retrieve: boolean;
};

export type DocumentDetail = {
  document: DocumentRow & { created_at: string };
  versions: VersionRow[];
  copies: CopyRow[];
};

// ---- logbooks --------------------------------------------------------------------
export type Calc = { op: "duration" | "difference" | "sum" | "average"; from?: string; to?: string; a?: string; b?: string; of?: string[] };

export type Column = {
  key: string; label: string; type: "text" | "number" | "date" | "time" | "select" | "boolean" | "calc";
  required?: boolean; critical?: boolean; unit?: string; decimals?: number; min?: number; max?: number;
  options?: string[]; max_length?: number; calc?: Calc;
};

export type Template = {
  id: string; code: string; version_no: number; name: string; purpose: string; status: "draft" | "effective" | "retired";
  header: { key: string; label: string }[]; library_id: string | null;
  verify_all: boolean; columns: Column[]; created_by: string; created_by_name: string; created_at: string; row_version: number;
};

export type LogbookRow = {
  id: string; number: string; title: string; status: "open" | "closed"; location: string | null;
  department_id: string | null; department_name: string | null; template_code: string; template_version: number;
  template_name: string; opened_at: string; row_version: number; awaiting: number; format_no?: string | null; book_no?: number | null; keeping?: string;
};

export type Entry = {
  id: string; seq_no: number; values: Record<string, unknown>; comment: string | null;
  status: "recorded" | "awaiting_verification" | "verified" | "corrected"; needs_verification: boolean;
  entered_by: string; entered_by_name: string; entered_at: string; verified_by: string | null;
  verified_by_name: string | null; verified_at: string | null; corrects_id: string | null;
  correction_reason: string | null; row_version: number; corrected_by_seq: number | null;
  source?: "electronic" | "paper"; paper_page_id?: string | null; paper_line?: number | null;
  written_on?: string | null; written_by?: string | null; book_ref?: string | null; page_no?: number | null;
};

export type LogbookDetail = { logbook: LogbookRow & { columns: Column[]; verify_all: boolean;
  header: { key: string; label: string }[]; header_values: Record<string, string>; template_id: string; site_name?: string | null; asset_number?: string | null; asset_name?: string | null; continues_number?: string | null; continued_by_number?: string | null; continued_by_id?: string | null }; entries: Entry[] };

// ---- logbook library and training ---------------------------------------------------
export type HeaderField = { key: string; label: string };
export type LibraryLogbook = { id: string; category: string; category_name: string; name: string; header: HeaderField[];
  columns: Column[]; imported_as: string | null };
export type Library = { categories: { code: string; name: string; logbooks: number }[]; logbooks: LibraryLogbook[] };

export type MyAssignment = {
  id: string; status: "assigned" | "completed" | "cancelled"; due_date: string; assigned_at: string; completed_at: string | null;
  score: number | null; row_version: number; source: string; number: string; title: string; version_no: number;
  version_id: string; document_id: string; overdue: boolean; questions: number;
};
export type OpenAssignment = {
  assignment: MyAssignment & { body: string; change_summary: string; document_title: string; user_id: string; source_ref?: string | null; programme?: string | null;
    version_status?: string; effective_from?: string | null; file_id?: string | null; file_name?: string | null; cancelled_reason?: string | null };
  questions: { id: string; text: string; options: string[] }[];
  pass_mark: number;
};
export type Question = { id: string; sort: number; text: string; options: string[]; correct: number };

export type QualificationType = { id: string; code: string; name: string; description: string; valid_months: number;
  document_id: string | null; document_number: string | null; active: boolean; row_version: number };
export type Qualification = { id: string; user_id: string; full_name: string; code: string; type_name: string;
  status: "active" | "superseded" | "revoked"; granted_at: string; valid_until: string; assessor_name: string; evidence: string;
  revoked_reason: string | null; row_version: number; expired: boolean; expiring: boolean };
export type Visit = { id: string; visitor_name: string; organisation: string; purpose: string; host_name: string;
  areas: "office" | "non_gmp" | "gmp" | "clean"; badge_no: string | null; health_ok: boolean; briefing_given: boolean;
  arrived_at: string; departed_at: string | null; signed_in_by_name: string; signed_out_by_name: string | null };
export type VisitForm = { health_questions: Record<string, string>; areas: Record<string, string> };
export type EffectivenessCheck = { id: string; assignment_id: string | null; enrolment_id?: string | null; criteria?: string | null; user_id: string; full_name: string; number: string;
  title: string; version_no: number; due_date: string; status: "pending" | "effective" | "not_effective";
  observation: string | null; checked_at: string | null; checked_by_name: string | null; retraining_id: string | null; retraining_enrolment_id?: string | null;
  row_version: number; due: boolean };

// ---- paper logbook pages ----------------------------------------------------------------
export type PaperPageStatus = "queued" | "read" | "transcribed" | "checked" | "set_aside" | "rejected";
export type PaperPageRow = { id: string; book_ref: string; page_no: number; status: PaperPageStatus; uploaded_at: string;
  uploaded_by_name: string; read_at: string | null; read_error: string | null; read_confidence: number | null;
  transcribed_at: string | null; transcribed_by_name: string | null; returned_reason: string | null;
  checked_at: string | null; checked_by_name: string | null; row_version: number; lines_proposed: number;
  lines_transcribed: number; verdict?: string; match_score?: number | null; review_note?: string | null };
export type PaperLine = { line_no: number; raw_text: string; proposed: Record<string, unknown>;
  confidence: Record<string, number>; unsure: string[] };
export type PaperEntry = { id: string; seq_no: number; paper_line: number; values: Record<string, unknown>;
  comment: string | null; status: Entry["status"]; written_on: string | null; written_by: string; entered_by: string;
  entered_by_name: string; entered_at: string; corrects_id: string | null; correction_reason: string | null;
  row_version: number; verified_by_name: string | null };
export type PaperPageDetail = {
  page: PaperPageRow & { logbook_id: string; logbook_number: string; logbook_title: string; logbook_status: string;
    read_engine: string | null; read_text: string | null; transcribed_by: string | null; uploaded_by: string;
    file_sha256: string; file_name: string; checked_by: string | null };
  columns: Column[]; lines: PaperLine[]; entries: PaperEntry[] };

// ---- quality ---------------------------------------------------------------------------------
export type DeviationRow = { id: string; number: string; title: string; category: string;
  status: "reported" | "investigation" | "approval" | "closed" | "cancelled";
  classification: "minor" | "major" | "critical" | null; batches: string[]; reported_at: string; discovered_at: string;
  due_date: string | null; reported_by_name: string; investigator_name: string | null; department_name: string | null;
  department_id: string | null; investigator_id: string | null; reported_by: string; reported_late: boolean;
  overdue: boolean; capas: number };
export type Deviation = DeviationRow & { description: string; location: string | null; occurred_at: string;
  immediate_action: string; classification_reason: string | null; triaged_by_name: string | null;
  root_cause_method: string | null; root_cause_category: string | null; root_cause: string | null;
  product_impact: string | null; other_batches: string | null; conclusion: string | null; no_capa_reason: string | null;
  returned_reason: string | null; triaged_at?: string | null; submitted_at?: string | null; closed_by_name: string | null; closed_at: string | null; cancel_reason: string | null;
  row_version: number };
export type Capa = { id: string; number: string; source: string; deviation_id: string | null; deviation_number: string | null;
  kind: "corrective" | "preventive"; action: string; owner_id: string; owner_name: string; due_date: string;
  effectiveness_due: string; status: "open" | "implemented" | "effective" | "not_effective" | "cancelled";
  row_version: number; implemented_at: string | null; verified_at: string | null; verified_by_name: string | null;
  effectiveness_criteria: string; implementation: string | null; effectiveness_result: string | null;
  cancel_reason: string | null; overdue: boolean; check_due: boolean };
type Counts = Record<string, number>;
/** Home's figures (GET /api/v1/overview): a section only for modules that are on and records the person may read. */
export type Overview = {
  quality?: { counts: Counts; deviation_months: { month: string; reported: number; minor: number; major: number; critical: number; unclassified: number }[];
    capa_months: { month: string; implemented: number; effective: number; not_effective: number }[]; open_by_department: { label: string; n: number }[];
    recurring: { category: string; root_cause_category: string; n: number }[] };
  production?: { counts: Counts }; engineering?: { counts: Counts }; warehouse?: { counts: Counts }; training?: { counts: Counts } };
/** One CAPA on its own page (GET /api/v1/capas/{id}). */
export type CapaDetail = { capa: Capa & { source_ref: string | null; source_id: string | null; created_by_name: string; created_at: string; deviation_title: string | null;
  deviation_root_cause: string | null; evidence_file_id: string | null; evidence_name: string | null }; signatures: SignatureRow[] };
export type DeviationDetail = { deviation: Deviation; capas: Capa[]; signatures: SignatureRow[] };
export type DeviationForm = { categories: string[]; investigation_days: Record<string, number>;
  root_cause_methods: string[]; root_cause_categories: string[] };
