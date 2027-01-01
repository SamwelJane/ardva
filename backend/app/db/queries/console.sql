-- The Ardva console and the logbook requests between a company and Ardva. Row level security decides which companies.

-- name: set_staff
SELECT set_config('app.staff_id', CAST(:staff_id AS text), true) AS v

-- name: console_counts
SELECT (SELECT count(*) FROM platform.logbook_request WHERE status = 'submitted') AS requests_new,
       (SELECT count(*) FROM platform.logbook_request WHERE status IN ('submitted', 'received', 'under_review', 'accepted', 'in_development')) AS requests_waiting,
       (SELECT count(*) FROM platform.logbook_request WHERE status IN ('submitted', 'received', 'under_review', 'accepted', 'in_development') AND due_on < current_date) AS requests_late,
       (SELECT count(*) FROM platform.adaptation WHERE status = 'draft') AS adaptations_draft,
       (SELECT count(*) FROM platform.adaptation WHERE status IN ('submitted', 'taken_over')) AS adaptations_with_company,
       (SELECT count(*) FROM platform.agreement WHERE status = 'active') AS agreements_active,
       (SELECT count(*) FROM platform.library_version WHERE status = 'in_review') AS library_in_review

-- name: company_figures
SELECT * FROM platform.company_figures()

-- name: console_agreements_ending
SELECT a.id, a.number, a.title, a.ends_on, t.id AS tenant_id, t.name AS company FROM platform.agreement a JOIN platform.tenant t ON t.id = a.tenant_id
 WHERE a.status = 'active' AND a.ends_on <= current_date + 60 ORDER BY a.ends_on

-- name: console_events
SELECT e.id, e.occurred_at, e.actor, e.action, e.target, e.details, e.tenant_id, t.name AS company
  FROM platform.platform_event e LEFT JOIN platform.tenant t ON t.id = e.tenant_id
 WHERE (CAST(:tenant_id AS uuid) IS NULL OR e.tenant_id = :tenant_id) AND (CAST(:before_id AS bigint) IS NULL OR e.id < :before_id)
 ORDER BY e.id DESC LIMIT :n

-- name: console_company
SELECT id, code, name, status, hosting, industry, time_zone, is_demo, created_at, row_version FROM platform.tenant WHERE id = :tenant_id

-- name: company_setup
SELECT platform.company_setup(:tenant_id) AS setup

-- name: company_activity
SELECT * FROM platform.company_activity(:tenant_id)

-- name: company_template
SELECT platform.company_template(:tenant_id, :code) AS format

-- name: company_identity
SELECT platform.company_identity(:tenant_id, CAST(:site_id AS uuid), CAST(:department_id AS uuid)) AS identity

-- name: shared_file
SELECT * FROM platform.shared_file(:tenant_id, :file_id)

-- name: agreements
SELECT a.*, t.name AS company, s.full_name AS created_by_name, a.status = 'active' AND a.ends_on < current_date AS past_end
  FROM platform.agreement a JOIN platform.tenant t ON t.id = a.tenant_id JOIN platform.staff s ON s.id = a.created_by
 WHERE (CAST(:tenant_id AS uuid) IS NULL OR a.tenant_id = :tenant_id) ORDER BY a.starts_on DESC

-- name: add_agreement
INSERT INTO platform.agreement (tenant_id, number, title, kind, starts_on, ends_on, signed_by_company, kept_at, notes, status, created_by)
VALUES (:tenant_id, :number, :title, :kind, :starts_on, :ends_on, :signed_by_company, :kept_at, :notes, :status, :staff_id) RETURNING id

-- name: update_agreement
UPDATE platform.agreement SET number = :number, title = :title, kind = :kind, starts_on = :starts_on, ends_on = :ends_on, signed_by_company = :signed_by_company, kept_at = :kept_at, notes = :notes, status = :status
 WHERE id = :agreement_id AND tenant_id = :tenant_id AND row_version = :row_version RETURNING row_version

-- name: entitlements
SELECT e.tenant_id, e.module_code, e.allowed, e.until, e.reason, e.updated_at, e.agreement_id, a.number AS agreement, s.full_name AS changed_by_name
  FROM platform.entitlement e JOIN platform.staff s ON s.id = e.changed_by LEFT JOIN platform.agreement a ON a.id = e.agreement_id
 WHERE (CAST(:tenant_id AS uuid) IS NULL OR e.tenant_id = :tenant_id)

-- name: set_entitlement
INSERT INTO platform.entitlement (tenant_id, module_code, allowed, until, agreement_id, reason, changed_by)
VALUES (:tenant_id, :module_code, :allowed, :until, :agreement_id, :reason, :staff_id)
ON CONFLICT (tenant_id, module_code) DO UPDATE SET allowed = excluded.allowed, until = excluded.until, agreement_id = excluded.agreement_id, reason = excluded.reason, changed_by = excluded.changed_by
RETURNING module_code

-- name: staff_list
SELECT s.id, s.email, s.full_name, s.role, s.status, s.mfa_enabled, s.must_change_password, s.created_at, s.row_version,
       (SELECT max(x.created_at) FROM platform.staff_session x WHERE x.staff_id = s.id) AS last_sign_in,
       (SELECT count(*) FROM platform.staff_company c WHERE c.staff_id = s.id AND c.active AND current_date BETWEEN c.starts_on AND c.ends_on) AS companies
  FROM platform.staff s ORDER BY s.full_name

-- name: staff_names
SELECT id, full_name, role FROM platform.staff WHERE status <> 'disabled' ORDER BY full_name

-- name: add_staff
INSERT INTO platform.staff (email, full_name, password_hash, role, must_change_password, created_by) VALUES (lower(:email), :full_name, :password_hash, :role, true, :staff_id) RETURNING id

-- name: staff_set_secret
UPDATE platform.staff SET mfa_secret_enc = :secret, mfa_enabled = true, mfa_last_step = NULL WHERE id = :staff_id

-- name: staff_set_password
UPDATE platform.staff SET password_hash = :password_hash, must_change_password = :must_change, failed_attempts = 0, locked_until = NULL,
       status = CASE WHEN status = 'locked' THEN 'active' ELSE status END WHERE id = :staff_id

-- name: staff_revoke_all
UPDATE platform.staff_session SET revoked_at = clock_timestamp() WHERE staff_id = :staff_id AND revoked_at IS NULL AND (CAST(:keep AS uuid) IS NULL OR id <> :keep)

-- name: update_staff
UPDATE platform.staff SET role = :role, status = :status, full_name = :full_name WHERE id = :staff_id AND row_version = :row_version RETURNING email, row_version

-- name: get_staff
SELECT id, email, full_name, role, status, password_hash, row_version FROM platform.staff WHERE id = :staff_id

-- name: staff_companies
SELECT c.id, c.staff_id, c.tenant_id, c.purpose, c.starts_on, c.ends_on, c.active, c.row_version, s.full_name, s.email, s.role, t.name AS company,
       c.active AND current_date BETWEEN c.starts_on AND c.ends_on AS in_force
  FROM platform.staff_company c JOIN platform.staff s ON s.id = c.staff_id JOIN platform.tenant t ON t.id = c.tenant_id
 WHERE (CAST(:tenant_id AS uuid) IS NULL OR c.tenant_id = :tenant_id) ORDER BY c.active DESC, c.ends_on DESC

-- name: assign_company
INSERT INTO platform.staff_company (staff_id, tenant_id, purpose, starts_on, ends_on, created_by) VALUES (:staff_id, :tenant_id, :purpose, :starts_on, :ends_on, :by) RETURNING id

-- name: end_staff_company
UPDATE platform.staff_company SET active = false WHERE id = :assignment_id AND active RETURNING tenant_id, staff_id

-- name: module_use
SELECT m.code, m.name, m.description, m.sort FROM platform.module m ORDER BY m.sort

-- name: console_library
SELECT l.id, l.category, c.name AS category_name, l.name, l.purpose, l.department, l.governing_sop, l.version_no, l.available, jsonb_array_length(l.columns) AS columns,
       v.id AS open_version_id, v.status AS open_status, v.version_no AS open_version, u.companies, u.formats
  FROM platform.logbook_library l JOIN platform.logbook_category c ON c.code = l.category
  LEFT JOIN platform.library_version v ON v.library_id = l.id AND v.status IN ('draft', 'in_review')
  LEFT JOIN platform.library_use() u ON u.library_id = l.id
UNION ALL
SELECT v.library_id, v.category, c.name, v.name, v.purpose, v.department, v.governing_sop, 0, false, jsonb_array_length(v.columns), v.id, v.status, v.version_no, 0, 0
  FROM platform.library_version v JOIN platform.logbook_category c ON c.code = v.category
 WHERE v.status IN ('draft', 'in_review') AND NOT EXISTS (SELECT 1 FROM platform.logbook_library l WHERE l.id = v.library_id)

-- name: console_categories
SELECT code, name, sort FROM platform.logbook_category ORDER BY sort

-- name: library_versions
SELECT v.*, a.full_name AS created_by_name, r.full_name AS reviewed_by_name FROM platform.library_version v LEFT JOIN platform.staff a ON a.id = v.created_by LEFT JOIN platform.staff r ON r.id = v.reviewed_by
 WHERE v.library_id = :library_id ORDER BY v.version_no DESC

-- name: library_version
SELECT * FROM platform.library_version WHERE id = :version_id

-- name: next_library_id
SELECT :category || '.' || (coalesce(max(split_part(v.library_id, '.', 2)::int), 0) + 1) AS id FROM platform.library_version v WHERE split_part(v.library_id, '.', 1) = :category

-- name: add_library_version
INSERT INTO platform.library_version (library_id, version_no, category, name, purpose, department, governing_sop, header, columns, layout, instructions, change_note, created_by)
VALUES (:library_id, (SELECT coalesce(max(version_no), 0) + 1 FROM platform.library_version WHERE library_id = :library_id), :category, :name, :purpose, :department, :governing_sop, CAST(:header AS jsonb), CAST(:columns AS jsonb),
        CAST(:layout AS jsonb), :instructions, :change_note, :staff_id) RETURNING id, version_no, library_id

-- name: save_library_version
UPDATE platform.library_version SET category = :category, name = :name, purpose = :purpose, department = :department, governing_sop = :governing_sop, header = CAST(:header AS jsonb), columns = CAST(:columns AS jsonb),
       layout = CAST(:layout AS jsonb), instructions = :instructions, change_note = :change_note
 WHERE id = :version_id AND status = 'draft' AND row_version = :row_version RETURNING row_version

-- name: retire_library_version
UPDATE platform.library_version SET status = 'superseded' WHERE library_id = :library_id AND status = 'published'

-- name: move_library_version
UPDATE platform.library_version SET status = :status, review_note = :note WHERE id = :version_id AND row_version = :row_version RETURNING row_version

-- name: console_requests
SELECT r.id, r.number, r.kind, r.title, r.status, r.priority, r.site, r.department, r.template_code, r.library_id, r.needed_by, r.due_on, r.submitted_at, r.updated_at, r.requested_by_name, r.row_version,
       t.id AS tenant_id, t.name AS company, s.full_name AS assigned_to_name, r.assigned_to,
       (SELECT max(e.at) FROM platform.request_event e WHERE e.request_id = r.id AND e.side = 'company' AND e.message IS NOT NULL) AS company_wrote_at
  FROM platform.logbook_request r JOIN platform.tenant t ON t.id = r.tenant_id LEFT JOIN platform.staff s ON s.id = r.assigned_to
 WHERE (CAST(:tenant_id AS uuid) IS NULL OR r.tenant_id = :tenant_id) AND (NOT :open_only OR r.status NOT IN ('approved', 'rejected', 'completed'))
 ORDER BY array_position(ARRAY['urgent', 'high', 'normal', 'low'], r.priority), r.submitted_at

-- name: console_request
SELECT r.*, t.name AS company, s.full_name AS assigned_to_name FROM platform.logbook_request r JOIN platform.tenant t ON t.id = r.tenant_id LEFT JOIN platform.staff s ON s.id = r.assigned_to WHERE r.id = :request_id

-- name: request_events
SELECT at, side, actor, action, from_status, to_status, message, internal FROM platform.request_event WHERE request_id = :request_id ORDER BY at

-- name: add_request_event
INSERT INTO platform.request_event (tenant_id, request_id, side, actor, staff_id, user_id, action, from_status, to_status, message, internal)
VALUES (:tenant_id, :request_id, :side, :actor, CAST(:staff_id AS uuid), CAST(:user_id AS uuid), :action, CAST(:from_status AS text), CAST(:to_status AS text), CAST(:message AS text), :internal)

-- name: move_request
UPDATE platform.logbook_request SET status = :status, decided_reason = coalesce(CAST(:reason AS text), decided_reason), template_id = coalesce(CAST(:template_id AS uuid), template_id)
 WHERE id = :request_id AND row_version = :row_version RETURNING row_version

-- name: plan_request
UPDATE platform.logbook_request SET assigned_to = CAST(:assigned_to AS uuid), due_on = CAST(:due_on AS date) WHERE id = :request_id AND row_version = :row_version RETURNING row_version

-- name: adaptations
SELECT a.id, a.tenant_id, t.name AS company, a.request_id, r.number AS request_number, a.library_id, a.library_version, a.template_code, a.round, a.name, a.status, a.created_by_name, a.created_at, a.submitted_by_name, a.submitted_at,
       a.decided_by_name, a.decided_at, a.decided_reason, a.template_id, a.approved_version, a.note, a.row_version
  FROM platform.adaptation a JOIN platform.tenant t ON t.id = a.tenant_id LEFT JOIN platform.logbook_request r ON r.id = a.request_id
 WHERE (CAST(:tenant_id AS uuid) IS NULL OR a.tenant_id = :tenant_id) AND (CAST(:request_id AS uuid) IS NULL OR a.request_id = :request_id) ORDER BY a.created_at DESC

-- name: adaptation
SELECT a.*, t.name AS company, r.number AS request_number, r.status AS request_status, r.row_version AS request_version
  FROM platform.adaptation a JOIN platform.tenant t ON t.id = a.tenant_id LEFT JOIN platform.logbook_request r ON r.id = a.request_id WHERE a.id = :adaptation_id

-- name: add_adaptation
INSERT INTO platform.adaptation (tenant_id, request_id, library_id, library_version, template_code, round, name, purpose, header, columns, layout, instructions, original, identity, created_by, created_by_name)
VALUES (:tenant_id, CAST(:request_id AS uuid), CAST(:library_id AS text), CAST(:library_version AS integer), CAST(:template_code AS text), :round, :name, :purpose, CAST(:header AS jsonb), CAST(:columns AS jsonb), CAST(:layout AS jsonb), :instructions,
        CAST(:original AS jsonb), CAST(:identity AS jsonb), :staff_id, :staff_name) RETURNING id

-- name: save_adaptation
UPDATE platform.adaptation SET name = :name, purpose = :purpose, header = CAST(:header AS jsonb), columns = CAST(:columns AS jsonb), layout = CAST(:layout AS jsonb), instructions = :instructions, note = :note
 WHERE id = :adaptation_id AND status = 'draft' AND row_version = :row_version RETURNING row_version

-- name: send_adaptation
UPDATE platform.adaptation SET status = :status, submitted_by_name = :staff_name WHERE id = :adaptation_id AND row_version = :row_version RETURNING row_version

-- name: decide_adaptation
UPDATE platform.adaptation SET status = :status, decided_by_name = :by_name, decided_reason = CAST(:reason AS text), template_id = coalesce(CAST(:template_id AS uuid), template_id) WHERE id = :adaptation_id AND row_version = :row_version
RETURNING row_version

-- name: my_requests
SELECT id, number, kind, title, status, priority, site, department, template_code, library_id, needed_by, due_on, submitted_at, created_at, updated_at, requested_by, requested_by_name, row_version,
       (SELECT max(e.at) FROM platform.request_event e WHERE e.request_id = r.id AND e.side = 'ardva' AND e.message IS NOT NULL) AS ardva_wrote_at
  FROM platform.logbook_request r ORDER BY (status IN ('approved', 'rejected', 'completed')), updated_at DESC

-- name: my_request
SELECT r.* FROM platform.logbook_request r WHERE r.id = :request_id

-- name: add_request
INSERT INTO platform.logbook_request (tenant_id, kind, title, description, reason, proposed, justification, site_id, department_id, site, department, procedure, keeping, priority, needed_by, library_id, template_code, attachments, requested_by, requested_by_name)
VALUES (core.current_tenant(), :kind, :title, :description, :reason, :proposed, :justification, CAST(:site_id AS uuid), CAST(:department_id AS uuid), :site, :department, :procedure, :keeping, :priority, CAST(:needed_by AS date),
        CAST(:library_id AS text), CAST(:template_code AS text), CAST(:attachments AS uuid[]), :user_id, :user_name) RETURNING id, number

-- name: save_request
UPDATE platform.logbook_request SET kind = :kind, title = :title, description = :description, reason = :reason, proposed = :proposed, justification = :justification, site_id = CAST(:site_id AS uuid), department_id = CAST(:department_id AS uuid),
       site = :site, department = :department, procedure = :procedure, keeping = :keeping, priority = :priority, needed_by = CAST(:needed_by AS date), library_id = CAST(:library_id AS text), template_code = CAST(:template_code AS text),
       attachments = CAST(:attachments AS uuid[])
 WHERE id = :request_id AND row_version = :row_version RETURNING row_version

-- name: request_files
SELECT f.id, f.original_name, f.content_type, f.size_bytes FROM core.file_object f WHERE f.id = ANY (CAST(:ids AS uuid[]))

-- name: my_adaptations
SELECT a.id, a.request_id, r.number AS request_number, a.library_id, a.library_version, a.template_code, a.round, a.name, a.status, a.created_by_name, a.submitted_by_name, a.submitted_at, a.decided_by_name, a.decided_at, a.decided_reason,
       a.template_id, a.approved_version, a.note, a.row_version FROM platform.adaptation a LEFT JOIN platform.logbook_request r ON r.id = a.request_id ORDER BY a.submitted_at DESC

-- name: my_agreements
SELECT number, title, kind, starts_on, ends_on, status FROM platform.agreement ORDER BY starts_on DESC

-- name: my_entitlements
SELECT module_code, allowed, until FROM platform.entitlement

-- name: ardva_activity
SELECT occurred_at, actor, action, target FROM platform.platform_event WHERE tenant_id = core.current_tenant() ORDER BY id DESC LIMIT 200

-- name: last_template
SELECT id, code, version_no, status, origin, row_version FROM logbook.template WHERE code = :code ORDER BY version_no DESC LIMIT 1

-- name: set_template_origin
UPDATE logbook.template SET origin = CAST(:origin AS jsonb) WHERE id = :template_id AND status = 'draft'
