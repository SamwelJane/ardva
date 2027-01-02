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
  REPORT_PRINTED: "Report printed", FORM_PRINTED: "Form printed", LOGBOOK_PRINTED: "Logbook printed", LOGBOOK_PAGES_PRINTED: "Logbook pages printed", ACCESS_DENIED: "Access refused", BATCH_RECORD_PRINTED: "Batch record printed", CERTIFICATE_PRINTED: "Certificate of analysis printed", REPORT_EXPORTED: "Report exported", VALIDATION_REPORT_PRINTED: "Validation report printed",
  AUDIT_EXPORTED: "Audit trail exported", AUDIT_VERIFIED: "Audit trail checked", FILE_INTEGRITY_FAILED: "File check failed",
  MIGRATION_LOADED: "Old data loaded", HISTORY_LOAD: "History loaded", API_REFUSED: "Connection refused", TENANT_PROVISIONED: "Company set up", TENANT_STATUS_CHANGED: "Company status changed",
};
export const actionName = (code: string) => AUDIT_ACTIONS[code] ?? code;
export const actionTone = (code: string): Tone => (/FAIL|LOCK|REFUSED/.test(code) ? "bad" : code === "SIGN" ? "good" : code === "INSERT" || code === "UPDATE" ? "neutral" : "info");

/** The kinds of record under audit, by module, with the few whose table name does not say it plainly. */
const TABLES: [string, string][] = [
  ["docs", "document document_version controlled_copy layout sop_requirement sop_decision regulation_check regulation_impact regulation_impact_item document_event"], ["logbook", "logbook template entry paper_page paper_line"],
  ["quality", "deviation capa change_request change_action complaint product_return recall recall_contact supplier audit audit_finding management_review"],
  ["training", "assignment attempt curriculum curriculum_role curriculum_document question effectiveness_check qualification qualification_type visit profile course course_item course_question enrolment course_attempt session session_person curriculum_audience curriculum_course curriculum_activity version_impact waiver activity activity_need practical practical_run authorisation need"],
  ["stock", "material lot movement dispatch dispatch_line serial stock_count location goods_receipt requisition reservation stocktake purchase_request purchase_order customer quotation sales_order invoice payment price material_source document_link setting requisition_line purchase_line quotation_line sales_line stocktake_line"], ["prod", "production_order mbr batch batch_step dispensing ipc_reading step_correction reconciliation attachment document_link setting"],
  ["lab", "sample result result_correction assignment reagent result_reagent spec method oos oot stability_study stability_pull"],
  ["eng", "asset calibration cleaning work_order pm_plan qualification monitoring_point monitoring_result pest_station pest_check waste area standard standard_certificate requirement qualification_test impact labour work_check permit asset_part cleaning_plan document_link"],
  ["gov", "system system_review at_review alcoa_assessment ai_model ai_monitoring import_run vmp_item"],
  ["val", "protocol script run run_step test_deviation"], ["analytics", "report kpi_target kpi_snapshot kpi_governance data_source saved_view"], ["migration", "run"],
  ["", "auth"], ["core", "app_user role role_assignment department site tenant_setting tenant_branding tenant_module number_sequence file_object support_access_grant sso_provider sso_identity"],
  ["integration", "api_key webhook notify_rule"], ["ident", "code template setting"],
];
const NAMES: Record<string, string> = { auth: "Sign-in and account", "core.app_user": "Person's account", "core.role_assignment": "Role of a person", "core.tenant_setting": "Company setting", "core.tenant_branding": "Branding of the workspace",
  "core.tenant_module": "Module switch", "core.number_sequence": "Record numbering", "core.file_object": "Stored file", "core.support_access_grant": "Support access",
  "core.sso_provider": "Single sign-on", "core.sso_identity": "Linked company account", "docs.layout": "Document layout", "docs.sop_requirement": "Required SOP", "docs.sop_decision": "Coverage decision", "docs.regulation_check": "Check of a reference", "docs.regulation_impact": "Impact assessment of a reference", "docs.regulation_impact_item": "SOP in an impact assessment", "docs.document_event": "Quality event of a document", "quality.capa": "CAPA", "quality.product_return": "Return",
  "logbook.template": "Logbook template", "logbook.entry": "Logbook entry", "logbook.paper_page": "Paper logbook page", "logbook.paper_line": "Paper logbook line",
  "prod.mbr": "Master batch record", "eng.pm_plan": "Maintenance plan", "eng.qualification": "Equipment qualification", "eng.area": "Area", "eng.standard": "Reference standard", "eng.standard_certificate": "Certificate of a standard", "eng.requirement": "User requirement",
  "eng.qualification_test": "Qualification test", "eng.impact": "Impact assessment", "eng.labour": "Hours worked", "eng.work_check": "Checklist item", "eng.permit": "Permit to work", "eng.asset_part": "Spare part of an asset", "eng.cleaning_plan": "Cleaning schedule", "eng.document_link": "Document linked to engineering", "training.qualification": "Person's qualification",
  "training.assignment": "Training", "training.attempt": "Assessment attempt", "training.visit": "Visitor", "training.profile": "Training file of a person", "training.course": "Training course", "training.course_item": "Course material", "training.course_question": "Course question",
  "training.enrolment": "Course assigned to a person", "training.course_attempt": "Course assessment attempt", "training.session": "Training session", "training.session_person": "Attendance at a session", "training.curriculum": "Training programme", "training.curriculum_audience": "Department or job title of a programme",
  "training.curriculum_role": "Role of a programme", "training.curriculum_document": "Document of a programme", "training.curriculum_course": "Course of a programme", "training.curriculum_activity": "Activity of a programme", "training.version_impact": "Training impact of a new version",
  "training.waiver": "Training exception", "training.activity": "Activity that needs authorisation", "training.activity_need": "Requirement of an activity", "training.practical": "Practical training", "training.practical_run": "Supervised run", "training.authorisation": "Authorisation for an activity", "training.need": "Training need", "gov.system": "Computerised system", "gov.at_review": "Audit trail review",
  "gov.alcoa_assessment": "ALCOA+ assessment", "gov.ai_model": "AI model", "gov.ai_monitoring": "AI monitoring", "gov.import_run": "Import", "gov.vmp_item": "Validation master plan item",
  "prod.ipc_reading": "In-process check reading", "prod.dispensing": "Material dispensing", "prod.step_correction": "Correction of a batch step", "prod.attachment": "File on a production or laboratory record", "prod.document_link": "Procedure for production or the laboratory", "prod.setting": "Production settings",
  "lab.result_correction": "Correction of a result", "lab.assignment": "Test assignment", "lab.reagent": "Reagent or standard", "lab.result_reagent": "Reagent used for a result",
  "lab.oos": "Out of specification result", "lab.oot": "Out of trend result", "lab.spec": "Specification", "lab.method": "Test method", "integration.api_key": "API key",
  "analytics.kpi_target": "KPI target", "analytics.kpi_snapshot": "KPI figure", "analytics.kpi_governance": "KPI definition", "analytics.data_source": "Data source owner", "analytics.saved_view": "Saved view", "migration.run": "Old data load", "val.run": "Validation run", "val.run_step": "Validation run step",
  "val.script": "Validation script", "val.protocol": "Validation protocol", "val.test_deviation": "Validation test deviation", "stock.location": "Warehouse location", "stock.requisition": "Material requisition",
  "stock.material_source": "Supplier of a material", "stock.document_link": "Linked document", "stock.setting": "Warehouse settings", "stock.price": "Sales price",
  "ident.code": "Code of a record", "ident.template": "Label template", "ident.setting": "Public page for codes" };
export function recordName(table: string | null): string {
  if (!table) return "—";
  const words = (table.split(".")[1] ?? table).replace(/_/g, " ");
  return NAMES[table] ?? words.charAt(0).toUpperCase() + words.slice(1);
}
export const AUDIT_TABLES = TABLES.flatMap(([schema, names]) => names.split(" ").map((n) => (schema ? `${schema}.${n}` : n)))
  .map((value) => ({ value, label: recordName(value) })).sort((a, b) => a.label.localeCompare(b.label));
export const fieldName = (f: string) => f.replace(/_/g, " ");
