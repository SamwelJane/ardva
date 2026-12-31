// Plain names for what the audit trail stores as codes. The stored codes are unchanged, stay in the exports and show
// when a name is pointed at; a code without a name here is shown as it is.
import type { Tone } from "./docStatus";

export const AUDIT_ACTIONS: Record<string, string> = {
  INSERT: "Created", UPDATE: "Changed", SIGN: "Signed", SIGNATURE_FAILED: "Signature failed",
  SIGN_IN: "Signed in", SIGN_OUT: "Signed out", SIGN_IN_FAILED: "Sign-in failed", SIGN_IN_REFUSED: "Sign-in refused", ACCOUNT_LOCKED: "Account locked",
  SESSION_ENDED: "Session ended", PASSWORD_CHANGED: "Password changed", PASSWORD_CHANGE_FAILED: "Password change failed", PASSWORD_RESET: "Password reset",
  MFA_ENROLLED: "Sign-in code set up", MFA_VERIFIED: "Sign-in code accepted", MFA_FAILED: "Sign-in code failed",
  SSO_LINKED: "Company account linked", SSO_LINK_FAILED: "Company account link failed", ROLES_SYNCED: "Roles updated from the directory",
  DOCUMENT_PRINTED: "Document printed", DOCUMENT_EXPORTED: "Document exported", TRAINING_RECORD_PRINTED: "Training record printed",
  REPORT_PRINTED: "Report printed", VALIDATION_REPORT_PRINTED: "Validation report printed",
  AUDIT_EXPORTED: "Audit trail exported", AUDIT_VERIFIED: "Audit trail checked", FILE_INTEGRITY_FAILED: "File check failed",
  MIGRATION_LOADED: "Old data loaded", HISTORY_LOAD: "History loaded", API_REFUSED: "Connection refused", TENANT_PROVISIONED: "Company set up", TENANT_STATUS_CHANGED: "Company status changed",
};
export const actionName = (code: string) => AUDIT_ACTIONS[code] ?? code;
export const actionTone = (code: string): Tone => (/FAIL|LOCK|REFUSED/.test(code) ? "bad" : code === "SIGN" ? "good" : code === "INSERT" || code === "UPDATE" ? "neutral" : "info");

/** The kinds of record under audit, by module, with the few whose table name does not say it plainly. */
const TABLES: [string, string][] = [
  ["docs", "document document_version controlled_copy layout"], ["logbook", "logbook template entry paper_page paper_line"],
  ["quality", "deviation capa change_request change_action complaint product_return recall recall_contact supplier audit audit_finding management_review"],
  ["training", "assignment attempt curriculum curriculum_role curriculum_document question effectiveness_check qualification qualification_type visit"],
  ["stock", "material lot movement dispatch dispatch_line serial stock_count"], ["prod", "mbr batch batch_step"],
  ["lab", "sample result spec method oos oot stability_study stability_pull"],
  ["eng", "asset calibration cleaning work_order pm_plan qualification monitoring_point monitoring_result pest_station pest_check waste"],
  ["gov", "system system_review at_review alcoa_assessment ai_model ai_monitoring import_run vmp_item"],
  ["val", "protocol script run run_step test_deviation"], ["analytics", "report kpi_target kpi_snapshot"], ["migration", "run"],
  ["", "auth"], ["core", "app_user role role_assignment department site tenant_setting tenant_module number_sequence file_object support_access_grant sso_provider sso_identity"],
  ["integration", "api_key webhook notify_rule"],
];
const NAMES: Record<string, string> = { auth: "Sign-in and account", "core.app_user": "Person's account", "core.role_assignment": "Role of a person", "core.tenant_setting": "Company setting",
  "core.tenant_module": "Module switch", "core.number_sequence": "Record numbering", "core.file_object": "Stored file", "core.support_access_grant": "Support access",
  "core.sso_provider": "Single sign-on", "core.sso_identity": "Linked company account", "docs.layout": "Document layout", "quality.capa": "CAPA", "quality.product_return": "Return",
  "logbook.template": "Logbook template", "logbook.entry": "Logbook entry", "logbook.paper_page": "Paper logbook page", "logbook.paper_line": "Paper logbook line",
  "prod.mbr": "Master batch record", "eng.pm_plan": "Maintenance plan", "eng.qualification": "Equipment qualification", "training.qualification": "Person's qualification",
  "training.assignment": "Training", "training.attempt": "Assessment attempt", "training.visit": "Visitor", "gov.system": "Computerised system", "gov.at_review": "Audit trail review",
  "gov.alcoa_assessment": "ALCOA+ assessment", "gov.ai_model": "AI model", "gov.ai_monitoring": "AI monitoring", "gov.import_run": "Import", "gov.vmp_item": "Validation master plan item",
  "lab.oos": "Out of specification result", "lab.oot": "Out of trend result", "lab.spec": "Specification", "lab.method": "Test method", "integration.api_key": "API key",
  "analytics.kpi_target": "KPI target", "analytics.kpi_snapshot": "KPI figure", "migration.run": "Old data load", "val.run": "Validation run", "val.run_step": "Validation run step",
  "val.script": "Validation script", "val.protocol": "Validation protocol", "val.test_deviation": "Validation test deviation" };
export function recordName(table: string | null): string {
  if (!table) return "—";
  const words = (table.split(".")[1] ?? table).replace(/_/g, " ");
  return NAMES[table] ?? words.charAt(0).toUpperCase() + words.slice(1);
}
export const AUDIT_TABLES = TABLES.flatMap(([schema, names]) => names.split(" ").map((n) => (schema ? `${schema}.${n}` : n)))
  .map((value) => ({ value, label: recordName(value) })).sort((a, b) => a.label.localeCompare(b.label));
export const fieldName = (f: string) => f.replace(/_/g, " ");
