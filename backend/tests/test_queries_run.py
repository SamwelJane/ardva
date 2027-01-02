"""Runs every named query used by the services against a migrated database,
as the role the service uses (ardva_app or ardva_platform), inside a
transaction that is rolled back. Catches typos, wrong columns, type errors and
privilege gaps without needing the API to run."""

import re
import uuid
from pathlib import Path

import pytest

from app.db.queries import BIND, SQL, params_of
from tests.pgutil import migrate, psql, quote, requires_pg

pytestmark = requires_pg
DB = "ardva_querytest"

SERVICES = Path(__file__).parents[1] / "app/services"
CONSOLE_SIDE = {n for f in ("platform.py", "platform_console.py") for n in re.findall(r'db\.(?:one|all|must|scalar|run)\(\s*"(\w+)"', (SERVICES / f).read_text(encoding="utf-8")) if n in SQL}  # asked for by Ardva's side
PLATFORM_QUERIES = {name for name in SQL if name.startswith("staff") or name in CONSOLE_SIDE or name in {
    "platform_event", "list_tenants", "provision_tenant", "set_tenant_status", "list_catalogue"}}

SETUP = """
SET ROLE ardva_platform;
SELECT core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', 'Africa/Nairobi', true,
  'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff');
INSERT INTO platform.staff (email, full_name, password_hash) VALUES ('ops@ardva.test', 'Ops Person', 'scrypt$s');
RESET ROLE;
"""

SEED_MODULE = """
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', '{tenant}', false);
SELECT set_config('app.user_id', (SELECT id::text FROM core.app_user WHERE username = 'admin.alpha'), false);
SELECT set_config('app.reason', 'Query test set-up', false);
UPDATE core.tenant_module SET enabled = true WHERE module_code = 'documents';
INSERT INTO docs.document (number, title, group_code, doc_type, created_by)
  VALUES ('SOP-0001', 'Seed document', 'sop_bmr', 'sop', core.current_user_id());
INSERT INTO docs.document_version (document_id, version_no, title, body, change_summary, author_id)
  SELECT id, 1, 'Seed document', 'Body', 'First issue', core.current_user_id() FROM docs.document;
UPDATE docs.document_version SET status = 'effective';
INSERT INTO logbook.template (code, version_no, name, columns, created_by)
  VALUES ('TEMP-HUM', 1, 'Seed template', '[{"key":"temp","label":"Temperature","type":"number"}]', core.current_user_id());
UPDATE logbook.template SET status = 'effective';
INSERT INTO logbook.logbook (number, title, template_id, opened_by)
  SELECT 'LB-00001', 'Seed logbook', id, core.current_user_id() FROM logbook.template;
INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status)
  SELECT id, 1, '{"temp": 20}', core.current_user_id(), false, 'recorded' FROM logbook.logbook;
INSERT INTO core.number_sequence (key, pattern) VALUES ('quality.deviation', 'DEV-{YYYY}-{SEQ:4}');
UPDATE core.tenant_module SET enabled = true WHERE module_code = 'training';
INSERT INTO docs.document (number, title, group_code, doc_type, created_by)
  VALUES ('SOP-0002', 'Draft document', 'sop_bmr', 'sop', core.current_user_id());
INSERT INTO docs.document_version (document_id, version_no, title, body, change_summary, author_id)
  SELECT id, 1, 'Draft document', 'Body', 'First issue', core.current_user_id() FROM docs.document WHERE number = 'SOP-0002';
INSERT INTO training.curriculum (code, name) VALUES ('PRD-OPS', 'Operators');
INSERT INTO training.assignment (user_id, document_id, version_id, source, due_date)
  SELECT core.current_user_id(), document_id, id, 'manual', current_date + 7 FROM docs.document_version WHERE status = 'effective';
INSERT INTO core.app_user (username, full_name, email, password_hash)
  VALUES ('second.person', 'Second Person', 's@alpha.test', 'scrypt$x');
INSERT INTO training.qualification_type (code, name, valid_months) VALUES ('GOWN', 'Gowning', 12);
INSERT INTO core.file_object (sha256, size_bytes, content_type, original_name, storage_key, created_by)
  VALUES (repeat('f', 64), 10, 'image/png', 'page.png', 'alpha/seed-page', core.current_user_id());
INSERT INTO logbook.paper_page (logbook_id, book_ref, page_no, file_id, uploaded_by)
  SELECT l.id, 'Book 1', n, f.id, core.current_user_id() FROM logbook.logbook l, core.file_object f, generate_series(1, 2) n;
UPDATE logbook.paper_page SET status = 'read', read_engine = 'tesseract 5' WHERE page_no = 2;
UPDATE core.tenant_module SET enabled = true WHERE module_code = 'quality';
INSERT INTO quality.change_request (number, title, description, justification, change_type, proposed_by)
  VALUES ('CC-SEED', 'Seed change', 'Seed change description', 'Seed justification', 'other', core.current_user_id());
INSERT INTO quality.recall (number, product, batches, reason, recall_class, recall_level, is_mock, proposed_by)
  VALUES ('RCL-SEED', 'Product A', '{B1}', 'Seed recall for the query test', 'III', 'wholesale', true, core.current_user_id());
INSERT INTO quality.audit (number, kind, title, scope, auditor, planned_on, created_by)
  VALUES ('AUD-SEED', 'inspection', 'Seed inspection', 'Seed scope', 'Inspector', current_date, core.current_user_id());
UPDATE quality.audit SET status = 'reported', reported_by = core.current_user_id(), conducted_from = current_date,
  conducted_to = current_date, summary = 'Seed summary text';
INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username,
                              signer_name, content_sha256, auth_method, reason)
  VALUES ('training.qualification', 'seed', 1, 'qualified', core.current_user_id(), '', '', repeat('e', 64), 'password',
          'Query test set-up');
RESET ROLE;
"""


@pytest.fixture(scope="module")
def ids():
    migrate(DB)
    psql(DB, SETUP)
    out = psql(DB, """SELECT (SELECT id FROM platform.tenant WHERE code='ALPHA') || ',' ||
                             (SELECT id FROM platform.staff LIMIT 1)""")
    tenant, staff = out.splitlines()[-1].split(",")
    user = psql(DB, f"SET ROLE ardva_app; SELECT set_config('app.tenant_id', {quote(tenant)}, false);"
                    " SELECT id FROM core.app_user WHERE username = 'admin.alpha';").splitlines()[-1]
    role = psql(DB, f"SET ROLE ardva_app; SELECT set_config('app.tenant_id', {quote(tenant)}, false);"
                    " SELECT id FROM core.role WHERE code = 'auditor';").splitlines()[-1]
    psql(DB, SEED_MODULE.replace("{tenant}", tenant))
    found = psql(DB, f"""SET ROLE ardva_app; SELECT set_config('app.tenant_id', {quote(tenant)}, false);
      SELECT (SELECT id FROM docs.document WHERE number = 'SOP-0001') || ',' ||
             (SELECT id FROM docs.document_version WHERE status = 'effective') || ',' ||
             (SELECT id FROM logbook.template) || ',' || (SELECT id FROM logbook.logbook) || ',' ||
             (SELECT id FROM logbook.entry) || ',' || (SELECT id FROM docs.document_version WHERE status = 'draft') || ',' ||
             (SELECT id FROM training.curriculum) || ',' || (SELECT id FROM training.assignment) || ',' ||
             (SELECT id FROM core.app_user WHERE username = 'second.person') || ',' ||
             (SELECT id FROM training.qualification_type) || ',' ||
             (SELECT id FROM core.e_signature WHERE meaning = 'qualified') || ',' ||
             (SELECT id FROM logbook.paper_page WHERE page_no = 1) || ',' || (SELECT id FROM logbook.paper_page WHERE page_no = 2)
             || ',' || (SELECT id FROM core.file_object WHERE original_name = 'page.png') || ',' ||
             (SELECT id FROM quality.change_request) || ',' || (SELECT id FROM quality.recall) || ',' ||
             (SELECT id FROM quality.audit);""").splitlines()[-1].split(",")
    (doc, version, template, logbook, entry, draft, curriculum, training_assignment, second, qtype, qsig,
     page_q, page_r, page_file, seed_change, seed_recall, seed_audit) = found
    return {"tenant": tenant, "user": user, "staff": staff, "role": role, "document": doc, "version": version,
            "template": template, "logbook": logbook, "entry": entry, "draft_version": draft,
            "curriculum": curriculum, "training_assignment": training_assignment, "second_user": second,
            "qualification_type": qtype, "qualified_signature": qsig, "page_queued": page_q, "page_read": page_r,
            "page_file": page_file, "seed_change": seed_change, "seed_recall": seed_recall, "seed_audit": seed_audit}


QUERIES_DIR = Path(__file__).parents[1] / "app/db/queries"
QUALITY_RECORD_QUERIES = {name for f in ("quality_records.sql", "warehouse.sql", "production.sql", "production_lab.sql", "laboratory.sql", "serials.sql",
                                          "engineering.sql", "governance.sql", "reports.sql", "migration.sql", "validation.sql", "supply.sql", "supply_insight.sql", "intelligence.sql",
                                          "eng_records.sql", "eng_insight.sql", "training_records.sql", "training_insight.sql")
                          for name in re.findall(r"^-- name: (\w+)", (QUERIES_DIR / f).read_text(), re.M)}
# Inserts whose triggers need a chain of approved parent records: planned with
# EXPLAIN here (syntax, names and types), and run for real in tests/test_stream_c.py.
EXPLAIN_ONLY = {"add_movement", "create_lot", "create_batch", "copy_batch_steps", "add_dispatch_line", "add_count",
                "add_result", "open_oos", "create_sample", "create_dispatch", "create_study", "schedule_pulls", "open_oot",
                "add_serials", "create_method", "create_calibration", "create_eq_qualification", "create_work_order", "add_plan",
                "create_cleaning", "add_monitoring_result", "add_pest_check", "set_kpi_target", "save_kpi_snapshot",
                "add_system_review", "plan_at_review", "add_alcoa", "create_model", "add_monitoring", "create_import", "create_vmp_item",
                "create_report", "sync_module_roles", "create_migration_run", "migration_load", "log_api_access", "create_protocol", "add_script",
                "start_val_run", "record_run_step", "raise_test_deviation",
                # the second part of the warehouse: run for real in tests/test_supply_chain.py
                "propose_source", "set_price", "link_document", "create_receipt", "create_requisition", "add_requisition_line", "add_reservation",
                "create_purchase_request", "create_purchase_order", "add_purchase_line", "create_quotation", "add_quotation_line",
                "create_sales_order", "add_sales_line", "add_payment", "create_customer", "create_location",
                # orders, weighing, corrections, reagents: run for real in tests/test_production_lab.py
                "create_order", "add_dispensing", "add_reading", "request_step_correction", "add_reconciliation", "add_attachment", "link_production_document",
                "assign_test", "add_result_reagent", "request_result_correction", "create_reagent",
                # the third part of engineering: run for real in tests/test_engineering_management.py
                "add_requirement", "add_part", "add_cleaning_plan", "eng_link_document", "add_certificate", "add_test", "create_impact", "add_labour", "create_permit",
                "create_area",
                # training management: run for real in tests/test_training_management.py
                "create_enrolment", "start_course_attempt", "create_course_effectiveness", "create_training_session", "add_session_person", "create_practical", "add_practical_run",
                "create_authorisation", "create_waiver", "save_version_impact", "create_sourced_assignment", "create_course", "create_activity", "add_course_item", "add_course_question",
                "copy_course_items", "copy_course_questions", "copy_activity_needs", "add_activity_need", "add_curriculum_audience", "add_curriculum_course", "add_curriculum_activity",
                "save_training_profile", "create_training_need", "update_curriculum", "create_retraining_enrolment",
                "decide_set_aside",  # run for real in tests/test_logbook_formats.py
                # signed: run for real in tests/test_intelligence.py
                "agree_kpi_definition"}


# Engineering's third part: what may be empty, or is only planned with EXPLAIN.
ENG_OPTIONAL = set("""agent area_id assessment asset_id assigned_to blocks_use calibrated_on certificate_no certificate_ref check_days checklist cleaning_type commissioned_on
    contractor_id criterion critical criticality criticality_basis due_on event_on every_hours evidence_ref grade hazards hold_hours installed_on intended_use interval_days isolations
    kind method_ref next_due outside parent_id permit_needed person_id plan_note planned_hours precautions provider_id range_text remark replace_on report_ref requirement_id result role
    serial_no service_ref sop_ref specification standard_id starts_at task traceable_to uncertainty warranty_until work_order_id worked_on""".split())


# Company configuration, SOP management, forms, risk assessments, the console: planned here (names, types, privileges), and
# run for real in tests/test_configuration.py, test_logbook_formats.py, test_sop.py and test_console.py.
# The codes of identification.sql: run for real in tests/test_identification.py.
DOCUMENTATION_QUERIES = {name for f in ("identification.sql", "configuration.sql", "sop.sql", "sop_register.sql", "forms.sql", "risk.sql", "console.sql") for name in re.findall(r"^-- name: (\w+)", (QUERIES_DIR / f).read_text(encoding="utf-8"), re.M)}


TRAINING_QUERIES = {name for f in ("training_records.sql", "training_insight.sql") for name in re.findall(r"^-- name: (\w+)", (QUERIES_DIR / f).read_text(encoding="utf-8"), re.M)}
# Values for the training queries whose parameters mean something else here than in the older parts of the application.
TRAINING_VALUES = {"answers": "{}", "marks": "{}", "results": "[]", "checklist": "[]", "options": "[]", "questions": "{}", "prerequisites": "{}", "user_ids": "{}", "code": "GMP-1", "number": "TC-1",
                   "ref": "DEV-1", "count": "1", "score": "4", "row_version": "0", "words": "%gmp%", "tz": "Africa/Nairobi", "open_only": "true", "source": "deviation", "date_from": "2026-01-01",
                   "date_to": "2026-12-31", "due_date": "2027-03-01", "starts_at": "2027-03-01T08:00:00Z", "ends_at": "2027-03-01T10:00:00Z", "version_no": "1", "text": "Good", "search": None,
                   "job_document_id": None, "employee_no": None, "responsibilities": None, "started_on": None, "course_code": None, "document_id": None, "type_id": None, "file_id": None}
TRAINING_FLAGS = {"team_only", "everyone", "late_only", "active", "retrain", "reassess", "include_done"}


def value_for(name: str, query: str, ids: dict) -> str | None:
    if name == "departments":
        return None
    if name == "viewer_id":
        return ids["user"]
    if name == "retraining_enrolment_id":
        return None
    if query in TRAINING_QUERIES:
        if name in TRAINING_VALUES:
            return TRAINING_VALUES[name]
        if name in TRAINING_FLAGS:
            return "false"
        if name in ("user_id", "granted_by"):
            return ids["user"]
        if name == "status":
            return "cancelled"
        if name.endswith("_id") or name == "id":
            return str(uuid.uuid4())
        if query in EXPLAIN_ONLY or query.startswith("update_"):  # the rest is only read, and goes in as empty
            return None
    """SQL literal (or NULL) for a parameter; chosen so every query can run."""
    fixed = {
        "issuer": "https://login.example/t", "client_id": "ardva", "client_secret_enc": "sealed", "trust_mfa": "false",
        "protocol_id": str(uuid.uuid4()), "run_id": str(uuid.uuid4()), "script_id": str(uuid.uuid4()),
        "late_only": "false", "ref": "DEV-2026-0001", "measures": "Mass, 1 mg to 200 g", "on_hold": "true",
        "words": "%DEV%", "can_read": "true", "font": "system", "primary_colour": "#0057ff", "secondary_colour": "#0b0d12", "accent_colour": None, "logo_file_id": None, "icon_file_id": None,
        "user_id": ids["user"], "signer_user_id": ids["user"], "granted_by": ids["user"], "created_by": ids["user"],
        "staff_id": ids["staff"], "actor": "Ops Person", "target": "ALPHA", "tenant_id": ids["tenant"], "role_id": ids["role"],
        "token_hash": "a" * 64, "badge_hash": "b" * 64, "sha256": "c" * 64, "content_sha256": "d" * 64,
        "username": "new.person", "full_name": "New Person", "email": "new@alpha.test", "job_title": "Analyst",
        "password_hash": "scrypt$h", "hash": "scrypt$h", "pin_hash": "scrypt$p", "secret": "v1:abc",
        "admin_username": "admin.new", "admin_full_name": "New Admin", "admin_email": "admin@new.test",
        "admin_password_hash": "scrypt$h", "staff_name": "Test Staff",
        "name": "Name", "description": "Text", "address": "Plot 1",
        "clause_ref": "MSA 7.3", "reason": "Test reason", "status": "active", "search": "admin",
        "start": "2026-11-01T00:00:00+03", "end": "2026-12-01T00:00:00+03", "start12": "2025-12-01T00:00:00+03",
        "as_of": "2026-12-01T00:00:00+03", "tz": "Africa/Nairobi", "since": "2026-01-01T00:00:00+03", "kpi_id": "KPI-15", "start_date": "2026-11-01", "end_date": "2026-12-01",
        "start12_date": "2025-12-01", "as_of_date": "2026-12-01",
        "action": "SIGN_IN", "table_name": "core.app_user", "record_table": "core.tenant_module",
        "record_id": "quality", "details": '{"ip":"10.0.0.1"}', "meaning": "approved", "auth_method": "password",
        "ip": "10.0.0.1", "user_agent": "pytest", "content_type": "application/pdf", "original_name": "a.pdf",
        "storage_key": f"alpha/{uuid.uuid4()}", "retention_class": "gmp_record", "pattern": "DEV-{YYYY}-{SEQ:4}",
        "key": "quality.deviation", "permissions": "{users.read}", "days": "7", "hours": "12", "minutes": "30",
        "n": "5", "limit": "50", "offset": "0", "row_version": "1", "record_version": "2", "step": "100",
        "size_bytes": "10", "seq": "1", "valid_from": "2027-01-01", "valid_to": None, "department_id": None,
        "site_id": None, "date_from": None, "date_to": None, "before_id": None, "session_id": str(uuid.uuid4()),
        "assignment_id": str(uuid.uuid4()), "grant_id": str(uuid.uuid4()), "file_id": None,
        "signature_id": str(uuid.uuid4()), "enabled": "true", "active": "true", "mfa_verified": "false",
        "must_change": "true", "reset_yearly": "true", "is_demo": "true", "mfa_required": "true",
        "signature_second_factor": "false", "hosting": "cloud", "industry": "pharma", "time_zone": "UTC",
        "password_min_length": "12", "password_max_age_days": "90", "password_history": "5",
        "lockout_threshold": "5", "lockout_minutes": "30", "session_idle_minutes": "15",
        # documents and logbooks
        "document_id": ids.get("document"), "version_id": ids.get("version"), "template_id": ids.get("template"),
        "logbook_id": ids.get("logbook"), "entry_id": ids.get("entry"), "copy_id": str(uuid.uuid4()),
        "author_id": ids["user"], "opened_by": ids["user"], "closed_by": ids["user"], "entered_by": ids["user"],
        "verified_by": ids["user"], "issued_by": ids["user"], "retrieved_by": ids["user"],
        "group_code": None, "departments": None, "due_only": "false", "in_content": "true", "descending": "false", "doc_type": "sop", "number": "SOP-9999",
        "title": "A title", "body": "Body text", "change_summary": "Change summary", "effective_from": None,
        "review_period_months": "24", "version_no": "2", "seq_no": "2", "copy_no": "1", "holder": "Store",
        "columns": '[{"key":"temp","label":"Temperature","type":"number"}]', "verify_all": "false",
        "values": '{"temp": 20}', "comment": None, "corrects_id": None, "correction_reason": None,
        "needs_verification": "false",
        # library and training
        "header": "[]", "header_values": "{}", "library_id": "1.1", "category": None, "curriculum_id": ids.get("curriculum"),
        "link_id": str(uuid.uuid4()), "include_done": "true", "question_id": str(uuid.uuid4()), "sort": "1",
        "text": "Which step comes first?", "options": '["a", "b"]', "correct": "0", "answers": "{}", "score": "100",
        "pass_mark": "80", "passed": "true", "due_days": "14", "due_date": "2027-12-31", "source": "manual",
        # personnel
        "effectiveness_days": "30", "valid_months": "6", "type_id": str(uuid.uuid4()), "qualification_id": str(uuid.uuid4()),
        "evidence": "Observed gowning", "assessor_id": ids["user"], "valid_until": "2027-12-31", "current_only": "true",
        "visitor_name": "Visitor", "organisation": "Org", "purpose": "Audit", "host_id": ids["user"], "areas": "office",
        "badge_no": None, "health_answers": "{}", "health_ok": "true", "briefing_given": "false",
        "signed_in_by": ids["user"], "signed_out_by": ids["user"], "visit_id": str(uuid.uuid4()), "on_site": "true",
        "check_id": str(uuid.uuid4()), "pending_only": "true", "checked_by": ids["user"], "observation": "Seen",
        "retraining_id": None,
        # quality
        "deviation_id": None, "capa_id": str(uuid.uuid4()), "batches": "{B1}", "classification": "minor",
        "classification_reason": "Small", "investigator_id": ids["user"], "triaged_by": ids["user"],
        "occurred_at": "2026-01-01T08:00:00Z", "discovered_at": "2026-01-01T09:00:00Z",
        "immediate_action": "Stopped the line", "reported_by": ids["user"], "root_cause_method": "five_whys",
        "root_cause_category": "equipment", "root_cause": "Seal worn out", "product_impact": "None",
        "conclusion": "No impact", "no_capa_reason": None, "owner_id": ids["user"],
        "effectiveness_criteria": "No repeat for 3 months", "effectiveness_due": "2027-12-31",
        "implementation": "Seal replaced", "evidence_file_id": None,
        "effectiveness_result": "No repeat", "open_only": "false",
        "other_batches": "None",
        # quality records
        "child_id": str(uuid.uuid4()), "batch_record_reviewed": "true", "retained_sample_tested": "true",
        "finding": "confirmed", "pv_reference": None, "close_note": "Accepted", "completed_note": "Destroyed",
        "conducted_from": "2026-01-01", "conducted_to": "2026-01-02", "summary": "Summary of the audit",
        "customer": "Customer One", "decision_note": "Decision note", "authority_notified_at": None,
        "authority_reference": None, "disposition": "destroy", "held_on": "2026-01-01", "attendees": "QA, production",
        "conclusions": "Conclusions text", "decisions": "Decisions", "implemented_note": "Implemented as planned",
        "inputs": "{}", "justification": "Needed for the test", "change_type": "equipment", "temporary_until": None,
        "note": "Done as planned", "notified": "true", "quantity_returned": "1", "period_from": "2026-01-01",
        "period_to": "2026-06-30", "product": "Product A", "recall_class": "II", "recall_level": "pharmacy",
        "is_mock": "true", "complaint_id": None, "qualification_basis": "Audit and agreement",
        "quality_agreement_on": None, "conditions": None, "next_review": "2027-12-31", "quantity_distributed": "1",
        "quantity_recovered": "1", "effectiveness": "Effective recall", "received_at": "2026-01-01T08:00:00Z",
        "channel": "phone", "complainant": "Complainant One", "contact": None, "batch": "B1", "adverse_event": "false",
        "rejected_reason": None, "requirement": "Requirement", "response": "Response to the finding",
        "responded_on": "2026-01-01", "review_text": "Review after the change", "risk": "low",
        "impact_assessment": "No impact expected", "regulatory_impact": "false", "validation_needed": "false",
        "training_needed": "false", "documents_affected": None, "source_id": None, "quantity": "1",
        "unit": "packs", "packaging_intact": "true", "storage_assured": "true", "supplier_id": None,
        "auditor": "Auditor One", "lead_auditor_id": None, "planned_on": "2026-01-01", "materials": "API",
        "scope": "Scope of the audit", "prepared_by": ids["user"], "proposed_by": ids["user"], "recorded_by": ids["user"], "quantity_supplied": "2",
        # warehouse and production
        "batch_id": None, "clearance_note": "Line clear", "counted_qty": "1", "lot_id": str(uuid.uuid4()),
        "material_id": str(uuid.uuid4()), "mbr_id": str(uuid.uuid4()), "movement_id": str(uuid.uuid4()), "order_ref": "PO-1",
        "release_note": "Reviewed", "result_id": str(uuid.uuid4()), "review_note": None, "source_kind": "lot",
        "spec_id": str(uuid.uuid4()), "status_reason": None, "storage": "Below 25 C", "test_key": "assay", "value": "1",
        "version": "1", "yield_qty": "1", "shelf_life_months": "24", "controlled": "false", "location": "Q-01",
        "supplier_name": "Supplier", "supplier_lot": "S-1", "received_qty": "1", "received_by": ids["user"],
        "expiry_date": "2030-01-01", "by_id": ids["user"], "release_basis": None, "counted_by": ids["user"],
        "source_ref": "LOT-1", "sampled_by": ids["user"], "sampled_at": "2026-01-01T08:00:00Z", "text_value": None,
        "lot_number": None, "confirmed": None, "deviation_ref": None, "deviations": "{}",
        "steps": '[{"seq": 1, "instruction": "Mix", "kind": "check"}]', "tests": '[{"key": "assay", "name": "Assay", "min": 99}]',
        "reference": None, "subject": "Subject", "batch_size": "1", "phase1": None,
        "phase2": None, "assignable_cause": None, "outcome": None, "code": "QT-CODE", "planned_qty": "1",
        "notified_at": None,
        # production and laboratory, third part
        "planned_start": "2027-01-04", "planned_end": "2027-01-06", "line_id": None, "assigned_to": None, "asset_id": None, "yield_deviation": None, "material_code": None,
        "sample_type": "finished", "sampling_point": None, "priority": "normal", "due_on": "2027-01-31", "keep_until": "2028-01-31", "retained_qty": None, "replicates": None,
        "corrects": None, "require_production_review": "false", "require_sample_receipt": "false", "require_result_instrument": "false", "mbr_code": "QT-MBR", "gross": None,
        "tare": None, "units": "{1,2}", "old_value": "1", "new_value": "2", "item": "Tablets", "issued": "10", "used": "9", "sampled": "1", "returned": "0", "destroyed": "0",
        "receipt_note": "Intact", "reagent_id": str(uuid.uuid4()), "new_text": None, "new_replicates": None, "new_inputs": None, "source_lot": "L-1", "parent_id": None,
        "preparation": None, "received_on": "2026-12-01", "open_days": "30", "strength": None, "strength_unit": None, "opened_on": "2026-12-02",
        # paper pages
        "page_id": ids.get("page_read"), "book_ref": "Book 9", "page_no": "7", "transcribed_by": ids["user"],
        "read_engine": "tesseract 5", "read_text": "x", "read_confidence": "90", "read_error": None, "paper_line": "1",
        "written_on": None, "written_by": "JK", "line_no": "1", "raw_text": "x",
        "proposed": "{}", "confidence": "{}", "uploaded_by": ids["user"],
        # output, tasks
        "display_name": "Demo Company Alpha", "footer_text": "Form DOC-01", "can_review": "true", "can_approve": "true",
        "can_release": "true",
        # supply: buying, storing, selling
        "ids": "{}", "refs": "{B1}", "currency": "KES", "zone": "general", "storage_class": "ambient", "restricted": "false", "capacity": None, "point_id": None,
        "require_purchase_order": "false", "require_requisition": "false", "require_sales_order": "false", "over_receipt_pct": "5",
        "min_stock": "1", "reorder_level": "2", "max_stock": "9", "lead_time_days": "14", "manufacturer": "Maker", "unit_price": "1.5",
        "retest_date": "2029-01-01", "receipt_id": None, "purchase_line_id": None, "unit_cost": None, "containers": None, "manufactured_on": None,
        "parent_lot_id": None, "requisition_line_id": None, "return_id": None, "order_id": None, "request_id": None, "customer_id": None,
        "sales_line_id": None, "quotation_id": None, "dispatch_id": None, "delivery_note": "DN-1", "vehicle": None, "arrival_temp": None,
        "carrier": None, "transport_note": None, "labels_match": "true", "quantity_right": "true", "certificate_received": "true",
        "transport_right": "true", "inspection_note": None, "needed_on": "2027-01-31", "expected_on": "2027-01-31", "requested_on": "2027-01-31",
        "terms": "30 days", "licence_no": "L-1", "licence_expiry": None, "payment_days": "30", "approval_basis": "Licence seen", "batch_ref": "B-1", "customer_ref": "",
        "deliver_to": "Plot 1", "packages": "2", "pack_note": None, "delivered_on": "2026-01-02", "delivered_to": "Store keeper", "delivery_ok": "true",
        "tax_pct": "16", "amount": "10", "paid_on": "2026-01-02", "count_id": None, "gtin": "09506000134352",
        # formats, templates, approval chains and the move from paper to electronic
        "change_id": str(uuid.uuid4()), "content": None, "conversion_id": str(uuid.uuid4()), "counter_scope": "company", "edition": None, "first_page": "1", "last_page": "20", "replaces": None,
        "keeping": "both", "continues_id": None, "layout": "{}", "instructions": "", "format_no": None, "governing_document_id": None, "form_no": None, "change_reason": None, "quality_change_id": None, "origin": None,
        "moved_to_id": None, "paper_book_ref": "Book 1", "last_paper_page": "20", "last_paper_on": "2026-12-31", "review_id": str(uuid.uuid4()), "site_wide": "false", "step_round": "0",
        "verdict": "match", "match_score": "96", "match_detail": "{}", "match_engine": "layout 1", "template_version": None,
    }
    if name in ("date_from", "date_to") and query.startswith("report_"):
        return "2026-01-01" if name == "date_from" else "2026-12-31"
    if name == "status" and query == "set_tenant_status":
        return "suspended"
    overrides = {
        ("template_id", "create_version"): None, ("origin", "create_template"): "{}",
        ("id", "agree_kpi_definition"): str(uuid.uuid4()), ("id", "drop_view"): str(uuid.uuid4()),
        ("target", "save_view"): "KPI-19", ("kind", "save_view"): "kpi", ("label", "save_view"): "On-time closure", ("source", "record_data_source"): "quality",
        ("max_age_days", "record_data_source"): "7", ("tables", "ex_last_changes"): "{quality.deviation}", ("warning_value", "agree_kpi_definition"): "95",
        ("critical_value", "agree_kpi_definition"): "80", ("definition_hash", "agree_kpi_definition"): "a" * 64,
        ("state", "list_documents"): "effective", ("sort", "list_documents"): "changed", ("doc_type", "list_documents"): None,
        ("department_id", "list_documents"): None,
        ("status", "set_version_status"): "in_review", ("status", "set_template_status"): "draft",
        ("status", "retrieve_copy"): "retrieved", ("status", "list_templates"): None,
        ("status", "list_logbooks"): None, ("status", "add_entry"): "recorded",
        ("number", "open_logbook"): "LB-99999", ("key", "ensure_numbering"): "documents.sop",
        ("pattern", "ensure_numbering"): "SOP-{SEQ:4}", ("key", "next_number"): "quality.deviation", ("key", "create_numbering"): "quality.capa",
        ("version_no", "create_template"): "2", ("code", "add_module_roles"): "documents",
        ("code", "module_enabled"): "documents", ("code", "create_curriculum"): "NEW-CURR", ("code", "create_qualification_type"): "GOWN-X",
        ("status", "record_effectiveness"): "effective",
        ("user_id", "grant_qualification"): ids.get("second_user"), ("type_id", "grant_qualification"): ids.get("qualification_type"),
        ("signature_id", "grant_qualification"): ids.get("qualified_signature"),
        ("assignment_id", "create_effectiveness_check"): ids.get("training_assignment"),
        ("number", "create_deviation"): "DEV-T-0001", ("number", "create_capa"): "CAPA-T-0001",
        ("source", "create_capa"): "other", ("kind", "create_capa"): "corrective",
        ("action", "create_capa"): "Replace the seal", ("description", "create_deviation"): "Cold room too warm overnight",
        ("title", "create_deviation"): "Cold room high", ("status", "list_deviations"): None,
        ("status", "verify_capa"): "effective", ("search", "list_deviations"): None,
        ("category", "create_deviation"): "equipment",
        ("record_id", "add_change_action"): ids.get("seed_change"), ("record_id", "add_recall_contact"): ids.get("seed_recall"),
        ("record_id", "add_finding"): ids.get("seed_audit"), ("kind", "create_audit"): "inspection",
        ("kind", "create_supplier"): "service", ("category", "create_complaint"): "quality",
        ("description", "create_change"): "A change to the equipment", ("description", "create_complaint"): "The tablets are chipped",
        ("description", "add_finding"): "Records were incomplete", ("description", "add_change_action"): "Qualify the press",
        ("number", "create_supplier"): "SUP-T-0001", ("kind", "create_material"): "excipient",
        ("unit", "create_material"): "kg", ("kind", "add_movement"): "issue", ("quantity", "add_movement"): "-1",
        ("status", "decide_lot"): "released", ("status", "release_batch"): "released", ("status", "review_sample"): "approved",
        ("status", "oos_phase"): "phase2", ("status", "resolve_count"): "adjusted", ("source_kind", "create_sample"): "lot",
        ("code", "create_material"): "QT-MAT", ("code", "create_mbr"): "QT-MBR", ("code", "create_spec"): "QT-SPEC",
        ("product", "create_mbr"): "Product A", ("unit", "create_mbr"): "packs", ("name", "create_material"): "Material",
        ("page_id", "add_paper_line"): ids.get("page_queued"), ("page_id", "mark_page_read"): ids.get("page_queued"), ("status", "mark_page_read"): "read",
        ("file_id", "create_paper_page"): ids.get("page_file"), ("seq_no", "add_paper_entry"): "2",
        ("version_id", "add_question"): ids.get("draft_version"), ("version_id", "next_question_sort"): ids.get("draft_version"),
        ("assignment_id", "add_attempt"): ids.get("training_assignment"),
        ("assignment_id", "complete_assignment"): ids.get("training_assignment"), ("row_version", "complete_assignment"): "99",
        ("assignment_id", "get_training_assignment"): ids.get("training_assignment"),
        ("assignment_id", "cancel_assignment"): ids.get("training_assignment"), ("group_code", "create_document"): "sop_bmr",
        ("code", "create_method"): "QT-MTH", ("title", "create_method"): "Assay by HPLC", ("technique", "create_method"): "hplc",
        ("basis", "create_method"): "compendial", ("reference", "create_method"): "Ph. Eur. 2.2.29",
        ("validated_on", "create_method"): None, ("review_due", "create_method"): "2028-12-31", ("codes", "method_codes_known"): "{QT-MTH}",
        ("product", "create_study"): "Product A", ("batch_ref", "create_study"): "B-1", ("spec_id", "create_study"): None,
        ("study_type", "create_study"): "long_term", ("condition", "create_study"): "25C_60RH", ("condition_note", "create_study"): None,
        ("start_date", "create_study"): "2026-01-01", ("timepoints", "create_study"): "{0,3}", ("oot_limits", "create_study"): "{}",
        ("timepoints", "schedule_pulls"): "{0,3}", ("sample_id", "record_pull"): None, ("sample_id", "pull_of_sample"): None,
        ("study_id", "initial_result"): None, ("test_key", "initial_result"): "assay",
        ("source", "open_oot"): "process", ("study_id", "open_oot"): None, ("result_id", "open_oot"): None,
        ("batch_step_id", "open_oot"): None, ("subject", "open_oot"): "B-1 step 1", ("value", "open_oot"): "1",
        ("rule", "open_oot"): "nelson_1", ("detail", "open_oot"): "Beyond 3 sigma",
        ("assessment", "assess_oot"): "Assessed in full", ("action", "assess_oot"): "none", ("deviation_ref", "assess_oot"): None,
        ("gtin", "add_serials"): "09506000134352", ("serials", "add_serials"): "{ABCDEFGH2345}", ("gtin", "create_material"): None,
        ("gtin", "update_material"): None, ("gtin", "verify_serial"): "09506000134352", ("serial", "verify_serial"): "ABCDEFGH2345",
        ("serial", "decommission_serial"): "ABCDEFGH2345", ("lot_id", "ship_serials"): None,
        ("batches", "shipments_of_batches"): "{B-1}", ("conclusion", "complete_study"): "Stable for the period",
        ("number", "create_asset"): "QT-EQ-1", ("kind", "create_asset"): "equipment", ("location", "create_asset"): "Room 1",
        ("department_id", "create_asset"): None, ("manufacturer", "create_asset"): None, ("model", "create_asset"): None,
        ("serial_no", "create_asset"): None, ("gmp_critical", "create_asset"): "true", ("calibration_days", "create_asset"): "180",
        ("location", "update_asset"): "Room 2", ("manufacturer", "update_asset"): None, ("model", "update_asset"): None,
        ("serial_no", "update_asset"): None, ("calibration_days", "update_asset"): None, ("status", "set_asset_status"): "out_of_service",
        ("task", "add_plan"): "Lubricate the press", ("interval_days", "add_plan"): "30", ("next_due", "add_plan"): "2027-01-31",
        ("asset_id", "create_calibration"): None, ("points", "create_calibration"): '[{"nominal": 1, "as_found": 1, "tolerance": 0.1}]',
        ("standard_ref", "create_calibration"): "Weights W-1", ("performed_on", "create_calibration"): "2026-12-01",
        ("deviation_ref", "create_calibration"): None, ("status", "review_calibration"): "approved", ("review_note", "review_calibration"): None,
        ("asset_id", "create_eq_qualification"): None, ("stage", "create_eq_qualification"): "iq",
        ("protocol_ref", "create_eq_qualification"): "IQP-1", ("report_ref", "create_eq_qualification"): "IQR-1",
        ("executed_on", "create_eq_qualification"): "2026-12-01", ("outcome", "create_eq_qualification"): "pass",
        ("deviations", "create_eq_qualification"): "{}", ("valid_until", "create_eq_qualification"): None,
        ("summary", "create_eq_qualification"): "Installed as specified", ("status", "decide_eq_qualification"): "approved",
        ("approval_note", "decide_eq_qualification"): None,
        ("asset_id", "create_work_order"): None, ("kind", "create_work_order"): "corrective", ("pm_plan_id", "create_work_order"): None,
        ("description", "create_work_order"): "Replace the belt", ("priority", "create_work_order"): "normal",
        ("failed_at", "create_work_order"): None, ("change_ref", "create_work_order"): None,
        ("work_done", "complete_work"): "Belt replaced", ("parts_used", "complete_work"): None, ("failure_cause", "complete_work"): None,
        ("gmp_impact", "complete_work"): "false", ("verify_note", "verify_work"): None, ("verify_note", "return_work"): "Guard missing",
        ("since", "reliability_breakdowns"): "2026-01-01",
        ("number", "create_point"): "QT-EM-1", ("area", "create_point"): "Room 1", ("grade", "create_point"): "C",
        ("kind", "create_point"): "temperature", ("unit", "create_point"): "°C", ("direction", "create_point"): "upper",
        ("alert_low", "create_point"): None, ("alert_high", "create_point"): "24", ("action_low", "create_point"): None,
        ("action_high", "create_point"): "25", ("frequency_days", "create_point"): "1", ("asset_id", "create_point"): None,
        ("sampled_at", "add_monitoring_result"): "2026-12-01T08:00:00Z", ("value", "add_monitoring_result"): "21",
        ("comment", "add_monitoring_result"): None, ("assessment", "assess_excursion"): "Door left open", ("deviation_ref", "assess_excursion"): None,
        ("active", "set_point_active"): "false", ("active", "set_station_active"): "false", ("excursion", "excursions"): "open",
        ("asset_id", "create_cleaning"): None, ("cleaning_type", "create_cleaning"): "routine", ("previous_product", "create_cleaning"): None,
        ("sop_ref", "create_cleaning"): "SOP-1", ("agent", "create_cleaning"): None, ("hold_hours", "create_cleaning"): "72",
        ("status", "check_cleaning"): "checked", ("check_note", "check_cleaning"): None,
        ("number", "create_station"): "QT-PC-1", ("location", "create_station"): "Loading bay", ("kind", "create_station"): "rodent_trap",
        ("zone", "create_station"): "external", ("activity", "add_pest_check"): "none", ("count", "add_pest_check"): None,
        ("action", "add_pest_check"): None,
        ("category", "create_waste"): "general", ("description", "create_waste"): "Cardboard", ("quantity", "create_waste"): "5",
        ("unit", "create_waste"): "kg", ("source_ref", "create_waste"): None, ("location", "create_waste"): "Yard",
        ("contractor", "hand_over_waste"): "Waste One", ("consignment_note", "hand_over_waste"): None,
        ("certificate_ref", "close_waste"): None,
        ("days", "kpi_repeat_failures"): "90", ("since", "kpi_snapshots"): "2026-01-01",
        ("month", "kpi_snapshot_exists"): "2026-11-01", ("month", "save_kpi_snapshot"): "2026-11-01", ("value", "save_kpi_snapshot"): "50",
        ("numerator", "save_kpi_snapshot"): "1", ("denominator", "save_kpi_snapshot"): "2", ("state_note", "save_kpi_snapshot"): None,
        ("records", "save_kpi_snapshot"): "[]", ("saved_by", "save_kpi_snapshot"): "test", ("id", "set_kpi_target"): "00000000-0000-0000-0000-000000000001",
        ("number", "create_system"): "QT-SYS", ("gamp_category", "create_system"): "4", ("gxp", "create_system"): "true",
        ("owner_id", "create_system"): ids["user"], ("validated_on", "create_system"): "2026-01-01", ("review_months", "create_system"): "12",
        ("at_review_months", "create_system"): "3", ("reviewed_on", "add_system_review"): "2026-12-01",
        ("outcome", "add_system_review"): "remains_validated", ("summary", "add_system_review"): "All reviewed and in order",
        ("change_ref", "add_system_review"): None, ("period_from", "plan_at_review"): "2026-09-01", ("period_to", "plan_at_review"): "2026-11-30",
        ("due_date", "plan_at_review"): "2026-12-31", ("outcome", "record_at_review"): "no_issues", ("findings", "record_at_review"): "All entries attributable",
        ("deviation_ref", "record_at_review"): None, ("assessed_on", "add_alcoa"): "2026-12-01", ("scores", "add_alcoa"): "{}",
        ("actions", "add_alcoa"): None, ("next_due", "add_alcoa"): "2027-12-01",
        ("number", "create_vmp_item"): "QT-VMP", ("title", "create_vmp_item"): "Press qualification", ("kind", "create_vmp_item"): "equipment",
        ("subject_ref", "create_vmp_item"): None, ("planned_by_date", "create_vmp_item"): None, ("revalidation_months", "create_vmp_item"): None,
        ("status", "set_vmp_status"): "in_progress", ("validated_on", "set_vmp_status"): None, ("report_ref", "set_vmp_status"): None,
        ("code", "create_model"): "QT-AI", ("version", "create_model"): "1", ("intended_use", "create_model"): "Reads pages for transcription",
        ("gmp_use", "create_model"): "false", ("learning", "create_model"): "false", ("human_review", "create_model"): "true",
        ("generative", "create_model"): "false", ("hosting", "create_model"): "Ardva servers", ("metric", "create_model"): "accuracy",
        ("threshold", "create_model"): "0.9", ("higher_is_better", "create_model"): "true", ("code", "model_exists"): "QT-AI",
        ("version", "model_exists"): "1", ("validation_ref", "set_model_validation"): "VR-1", ("validated_on", "set_model_validation"): "2026-12-01",
        ("period", "add_monitoring"): "2026-12-01", ("value", "add_monitoring"): "0.95", ("sample_size", "add_monitoring"): "100",
        ("note", "close_alert"): "Assessed and closed", ("source", "import_exists"): "bms_alarms", ("source", "create_import"): "bms_alarms",
        ("file_name", "create_import"): "a.csv", ("rows_total", "create_import"): "1", ("rows_imported", "create_import"): "1",
        ("rows_rejected", "create_import"): "0", ("rejected", "create_import"): "[]", ("point_id", "reading_exists"): None,
        ("sampled_at", "reading_exists"): "2026-12-01T08:00:00Z",
        ("kind", "create_migration_run"): "deviations", ("source_system", "create_migration_run"): "Legacy QMS",
        ("file_name", "create_migration_run"): "d.csv", ("file_sha256", "create_migration_run"): "a" * 64,
        ("rows", "create_migration_run"): "[{}]", ("rejected", "create_migration_run"): "[]", ("demo", "create_migration_run"): "false",
        ("kind", "migration_columns"): "deviations", ("kind", "migration_loaded_already"): "deviations",
        ("file_sha256", "migration_loaded_already"): "a" * 64, ("live", "migration_load"): "false",
        ("next_value", "advance_numbering"): "1", ("key", "advance_numbering"): "quality.deviation", ("value", "migration_user"): "admin.alpha",
        ("value", "migration_department"): "QA", ("value", "migration_deviation"): "DEV-2026-0001", ("value", "migration_mbr"): "MBR-1",
        ("value", "migration_asset"): "TP-01",
        ("module", "module_role_gaps"): "documents",
        ("kind", "create_protocol"): "PQ", ("title", "create_protocol"): "Test protocol", ("purpose", "create_protocol"): "Purpose text",
        ("scope", "create_protocol"): "Scope text", ("acceptance", "create_protocol"): "Acceptance text", ("template_code", "create_protocol"): None,
        ("template_version", "create_protocol"): None, ("seq", "add_script"): "1", ("title", "add_script"): "Script",
        ("objective", "add_script"): "Objective", ("requirement_refs", "add_script"): "{URS-001}", ("risk", "add_script"): "H",
        ("prerequisites", "add_script"): None, ("steps", "add_script"): '[{"seq": 1, "action": "Do", "expected": "Done"}]',
        ("title", "update_script"): "Script", ("objective", "update_script"): "Objective", ("requirement_refs", "update_script"): "{URS-001}",
        ("risk", "update_script"): "H", ("prerequisites", "update_script"): None, ("steps", "update_script"): '[{"seq": 1, "action": "Do", "expected": "Done"}]',
        ("environment", "start_val_run"): "Validation", ("step_seq", "record_run_step"): "1", ("actual", "record_run_step"): "Seen",
        ("result", "record_run_step"): "pass", ("evidence_file", "record_run_step"): None, ("status", "complete_run"): "passed",
        ("result", "close_protocol"): "accepted", ("conclusion", "close_protocol"): "All passed", ("step_seq", "raise_test_deviation"): "1",
        ("description", "raise_test_deviation"): "Failed step", ("classification", "raise_test_deviation"): "minor",
        ("impact", "close_test_deviation"): "None at all", ("root_cause", "close_test_deviation"): "Set-up",
        ("resolution", "close_test_deviation"): "Corrected", ("retest_required", "close_test_deviation"): "false",
        ("quality_deviation", "close_test_deviation"): None,
        ("prefix", "key_for_prefix"): "abcdefghij", ("prefix", "create_api_key"): "abcdefghij", ("name", "create_api_key"): "Client BI",
        ("key_sha256", "create_api_key"): "b" * 64, ("scopes", "create_api_key"): "{kpis.read}", ("expires_on", "create_api_key"): "2027-03-01",
        ("key_id", "revoke_api_key"): str(uuid.uuid4()), ("key_id", "log_api_access"): str(uuid.uuid4()),
        ("method", "log_api_access"): "GET", ("path", "log_api_access"): "/api/ext/v1/kpis", ("status", "log_api_access"): "200",
        ("rows", "log_api_access"): "1", ("id", "create_webhook"): str(uuid.uuid4()), ("url", "create_webhook"): "https://erp.example/hook",
        ("events", "create_webhook"): "{deviation.closed}", ("secret_enc", "create_webhook"): "sealed",
        ("webhook_id", "set_webhook_active"): str(uuid.uuid4()), ("active", "set_webhook_active"): "false",
        ("webhook_id", "test_webhook"): str(uuid.uuid4()), ("webhook_id", "webhook_exists"): str(uuid.uuid4()),
        ("event", "create_notify_rule"): "deviation.closed", ("channel", "create_notify_rule"): "email", ("role_code", "create_notify_rule"): "qa_officer",
        ("rule_id", "set_notify_rule_active"): str(uuid.uuid4()), ("active", "set_notify_rule_active"): "false",
        ("rule_id", "notify_rule_exists"): str(uuid.uuid4()), ("outbox_id", "outbox_sent"): str(uuid.uuid4()),
        ("outbox_id", "outbox_failed"): str(uuid.uuid4()), ("error", "outbox_failed"): "refused", ("dead", "outbox_failed"): "false",
        ("wait_minutes", "outbox_failed"): "5", ("mobile", "set_user_mobile"): "+254700000001", ("module", "sync_module_roles"): "documents",
        ("code", "create_report"): "RPT-512", ("title", "create_report"): "Monthly QMS performance report",
        ("period_start", "create_report"): "2026-11-01", ("period_end", "create_report"): "2026-11-30", ("content", "create_report"): "{}",
        ("note", "review_report"): None, ("reason", "withdraw_report"): "Wrong month",
        ("status", "decide_source"): "withdrawn", ("status", "mark_purchase_request"): "ordered", ("since", "sample_approved_since"): "2026-01-01T00:00:00Z",
        ("kind", "update_customer"): "pharmacy", ("kind", "create_customer"): "pharmacy", ("location", "fill_stocktake"): None,
        ("kind", "create_mbr"): "manufacturing", ("yield_min_pct", "create_mbr"): "95", ("yield_max_pct", "create_mbr"): "101", ("spec_code", "create_mbr"): None, ("reconcile", "create_mbr"): "[]",
        ("source_batch_id", "create_batch"): None, ("kind", "create_reagent"): "reagent", ("status", "step_order"): "approved", ("status", "decide_reagent"): "approved",
        ("status", "decide_step_correction"): "approved", ("status", "decide_result_correction"): "approved", ("subject", "add_attachment"): "batch", ("subject", "attachments"): "batch",
        ("subject", "link_production_document"): "mbr",
        ("kind", "set_kpi_target"): "min", ("value", "set_kpi_target"): "95", ("signature_id", "set_kpi_target"): None,
    }
    if (name, query) in overrides:
        return overrides[(name, query)]
    if name == "record_id" and query in QUALITY_RECORD_QUERIES:
        return None
    if name == "code" and query in ("create_template", "template_max_version", "effective_template"):
        return "TEMP-HUM"
    if name == "code":
        if query == "tenant_for_code":
            return "ALPHA"
        if query in ("create_role",):
            return "qc_analyst"
        if query in ("create_site", "create_department", "provision_tenant"):
            return "NEWCO"
        return "quality"
    if name == "email" and query == "staff_for_sign_in":
        return "ops@ardva.test"
    if name == "username" and query == "user_for_sign_in":
        return "admin.alpha"
    if name not in fixed and name in ENG_OPTIONAL:
        return None
    if name not in fixed:
        raise KeyError(f"no test value for parameter :{name} of {query}")
    return fixed[name]


def to_psql(sql: str, names: list[str]) -> str:
    return BIND.sub(lambda m: f"${names.index(m.group(1)) + 1}", sql)


@pytest.mark.parametrize("query", sorted(SQL))
def test_query_runs(query, ids):
    role = "ardva_platform" if query in PLATFORM_QUERIES else "ardva_worker" if query == "worker_tenants" else "ardva_app"
    run_as(query, ids, role)


# What the dashboards, KPI pages and reports read: all of it works through the read-only reporting store role.
REPORTING_QUERIES = sorted(n for n in SQL if n.startswith(("kpi_", "ex_", "na_")) and n != "save_kpi_snapshot" and "set_" not in n) + \
    ["enabled_modules", "module_enabled", "list_departments", "list_reports", "get_report", "report_signatures"]


@pytest.mark.parametrize("query", REPORTING_QUERIES)
def test_reporting_store_reads(query, ids):
    run_as(query, ids, "ardva_reporting")


def run_as(query: str, ids: dict, role: str) -> None:
    sql = SQL[query]
    names = params_of(sql)
    plan_only = query in EXPLAIN_ONLY or query in DOCUMENTATION_QUERIES
    values = [None if query in DOCUMENTATION_QUERIES else value_for(n, query, ids) for n in names]
    # psql's \bind cannot send NULL, so NULL parameters are written into the statement instead.
    numbered = to_psql(sql, names)
    for i, v in enumerate(values, start=1):
        if v is None:
            numbered = re.sub(rf"\${i}(?!\d)", "NULL", numbered)
    kept = [v for v in values if v is not None]
    renumber = {}
    counter = 0
    for i, v in enumerate(values, start=1):
        if v is not None:
            counter += 1
            renumber[i] = counter
    numbered = re.sub(r"\$(\d+)", lambda m: f"${renumber[int(m.group(1))]}", numbered)
    bind = " ".join(quote(v) for v in kept)
    script = f"""
BEGIN;
SET LOCAL ROLE {role};
SELECT set_config('app.tenant_id', {quote(ids['tenant'])}, true);
SELECT set_config('app.user_id', {quote(ids['user'])}, true);
SELECT set_config('app.reason', 'query test', true);
{"EXPLAIN " if plan_only else ""}{numbered} \\bind {bind} \\g
ROLLBACK;
"""
    psql(DB, script)
