-- Company configuration under control (0036): versions, changes, steps, people.

-- name: config_current
SELECT v.id, v.kind, v.subject, v.version_no, v.content, v.basis, v.change_id, v.effective_at, c.number AS change_number
  FROM core.config_version v LEFT JOIN core.config_change c ON c.id = v.change_id
 WHERE v.kind = :kind AND v.subject = :subject AND v.status = 'effective'

-- name: config_all_current
SELECT v.id, v.kind, v.subject, v.version_no, v.content, v.effective_at
  FROM core.config_version v WHERE v.kind = :kind AND v.status = 'effective' ORDER BY v.content ->> 'name', v.subject

-- name: config_versions
SELECT v.id, v.version_no, v.content, v.status, v.basis, v.effective_at, v.ended_at, c.id AS change_id, c.number AS change_number,
       c.reason, u.full_name AS proposed_by_name
  FROM core.config_version v LEFT JOIN core.config_change c ON c.id = v.change_id LEFT JOIN core.app_user u ON u.id = c.created_by
 WHERE v.kind = :kind AND v.subject = :subject ORDER BY v.version_no DESC

-- name: config_version_no
SELECT v.content, v.version_no, v.status, v.effective_at FROM core.config_version v
 WHERE v.kind = :kind AND v.subject = :subject AND v.version_no = :version_no

-- name: config_changes
SELECT c.id, c.number, c.kind, c.subject, c.title, c.base_version, c.reason, c.effective_on, c.status, c.created_by, u.full_name AS created_by_name,
       c.created_at, c.submitted_at, c.implemented_at, c.row_version,
       (SELECT s.label FROM core.config_step s WHERE s.change_id = c.id AND s.status = 'waiting' ORDER BY s.step_no LIMIT 1) AS waiting_for,
       (SELECT s.due_on FROM core.config_step s WHERE s.change_id = c.id AND s.status = 'waiting' ORDER BY s.step_no LIMIT 1) AS due_on
  FROM core.config_change c JOIN core.app_user u ON u.id = c.created_by
 WHERE (CAST(:kind AS text) IS NULL OR c.kind = :kind) AND (CAST(:subject AS text) IS NULL OR c.subject = :subject)
   AND (NOT CAST(:open_only AS boolean) OR c.status IN ('draft', 'in_approval', 'approved'))
 ORDER BY c.created_at DESC LIMIT 500

-- name: config_change
SELECT c.*, u.full_name AS created_by_name, i.full_name AS implemented_by_name, q.number AS quality_change_number, q.status AS quality_change_status
  FROM core.config_change c JOIN core.app_user u ON u.id = c.created_by LEFT JOIN core.app_user i ON i.id = c.implemented_by
  LEFT JOIN quality.change_request q ON q.id = c.quality_change_id
 WHERE c.id = :change_id

-- name: config_steps
SELECT s.id, s.step_no, s.label, s.meaning, s.role_code, s.user_id, p.full_name AS person_name, s.due_on, s.status, s.signed_by,
       u.full_name AS signed_by_name, s.signed_at, s.note, s.row_version,
       core.may_sign_step(core.current_user_id(), s.meaning, s.role_code, s.user_id, 'config.review', 'config.approve') AS mine
  FROM core.config_step s LEFT JOIN core.app_user p ON p.id = s.user_id LEFT JOIN core.app_user u ON u.id = s.signed_by
 WHERE s.change_id = :change_id ORDER BY s.step_no

-- name: create_config_change
INSERT INTO core.config_change (number, kind, subject, title, base_version, before, after, reason, impact, affected, effective_on, quality_change_id)
VALUES (:number, :kind, :subject, :title, :base_version, CAST(:before AS jsonb), CAST(:after AS jsonb), :reason, :impact, CAST(:affected AS jsonb), :effective_on, :quality_change_id)
RETURNING id, number, row_version

-- name: update_config_change
UPDATE core.config_change SET title = :title, base_version = :base_version, before = CAST(:before AS jsonb), after = CAST(:after AS jsonb), reason = :reason,
       impact = :impact, affected = CAST(:affected AS jsonb), effective_on = :effective_on, quality_change_id = :quality_change_id
 WHERE id = :change_id AND row_version = :row_version AND status = 'draft' AND created_by = core.current_user_id() RETURNING row_version

-- name: add_config_step
INSERT INTO core.config_step (change_id, step_no, label, meaning, role_code, user_id, due_on)
VALUES (:change_id, :step_no, :label, :meaning, :role_code, :user_id, :due_on) RETURNING id

-- name: submit_config_change
UPDATE core.config_change SET status = 'in_approval', submit_signature = :signature_id
 WHERE id = :change_id AND row_version = :row_version AND status = 'draft' RETURNING row_version

-- name: sign_config_step
UPDATE core.config_step SET status = :status, signed_by = core.current_user_id(), signature_id = :signature_id, note = :note
 WHERE id = :step_id AND status = 'waiting' RETURNING row_version

-- name: set_config_status
UPDATE core.config_change SET status = :status, decided_reason = :decided_reason
 WHERE id = :change_id AND status = ANY (CAST(:from_status AS text[])) RETURNING row_version

-- name: activate_config
SELECT core.config_activate(:change_id, :note) AS version_no

-- name: config_tasks
SELECT c.id, c.number, c.title, c.kind, s.label, s.due_on, s.due_on < current_date AS overdue
  FROM core.config_change c JOIN core.config_step s ON s.change_id = c.id AND s.status = 'waiting'
 WHERE c.status = 'in_approval' AND c.created_by <> core.current_user_id()
   AND s.step_no = (SELECT min(x.step_no) FROM core.config_step x WHERE x.change_id = c.id AND x.status = 'waiting')
   AND NOT EXISTS (SELECT 1 FROM core.config_step x WHERE x.change_id = c.id AND x.signed_by = core.current_user_id())
   AND core.may_sign_step(core.current_user_id(), s.meaning, s.role_code, s.user_id, 'config.review', 'config.approve')
 ORDER BY s.due_on NULLS LAST, c.number

-- name: config_affected
-- What carries the old identity today: the effective documents and the open logbooks of the site or department.
SELECT (SELECT count(*) FROM docs.document d LEFT JOIN core.department x ON x.id = d.department_id
         WHERE d.status = 'effective' AND (CAST(:department_id AS uuid) IS NULL OR d.department_id = :department_id) AND (CAST(:site_id AS uuid) IS NULL OR x.site_id = :site_id)) AS documents,
       (SELECT coalesce(jsonb_agg(z.number ORDER BY z.number), '[]') FROM (SELECT d.number FROM docs.document d LEFT JOIN core.department x ON x.id = d.department_id
         WHERE d.status = 'effective' AND (CAST(:department_id AS uuid) IS NULL OR d.department_id = :department_id) AND (CAST(:site_id AS uuid) IS NULL OR x.site_id = :site_id)
         ORDER BY d.number LIMIT 200) z) AS document_numbers,
       (SELECT count(*) FROM logbook.logbook l LEFT JOIN core.department x ON x.id = l.department_id
         WHERE l.status = 'open' AND (CAST(:department_id AS uuid) IS NULL OR l.department_id = :department_id) AND (CAST(:site_id AS uuid) IS NULL OR x.site_id = :site_id)) AS logbooks,
       (SELECT coalesce(jsonb_agg(z.number ORDER BY z.number), '[]') FROM (SELECT l.number FROM logbook.logbook l LEFT JOIN core.department x ON x.id = l.department_id
         WHERE l.status = 'open' AND (CAST(:department_id AS uuid) IS NULL OR l.department_id = :department_id) AND (CAST(:site_id AS uuid) IS NULL OR x.site_id = :site_id)
         ORDER BY l.number LIMIT 200) z) AS logbook_numbers

-- name: identity_now
SELECT core.identity_now(CAST(:site_id AS uuid), CAST(:department_id AS uuid)) AS identity

-- name: record_context
SELECT company_version, settings_version, recorded_at FROM core.record_context WHERE record_table = :record_table AND record_id = :record_id

-- name: issue_number
SELECT core.issue_number(:key, CAST(:department_id AS uuid), CAST(:site_id AS uuid)) AS number

-- name: numbering_rows
SELECT key, pattern, next_value, reset_yearly, counter_scope AS scope FROM core.number_sequence ORDER BY key

-- name: tenant_facts
SELECT t.code, t.name, t.time_zone, (clock_timestamp() AT TIME ZONE t.time_zone)::date AS today FROM platform.tenant t WHERE t.id = core.current_tenant()

-- name: site_row
SELECT id, code, name, address, postal_address, phone, email, licences, active FROM core.site WHERE id = :site_id

-- name: org_sites
SELECT s.id, s.code, s.name, s.address, s.postal_address, s.phone, s.email, s.licences, s.active, s.row_version,
       (SELECT count(*) FROM core.department d WHERE d.site_id = s.id AND d.active) AS departments,
       (SELECT v.version_no FROM core.config_version v WHERE v.kind = 'site' AND v.subject = s.id::text AND v.status = 'effective') AS version_no
  FROM core.site s ORDER BY s.code

-- name: org_departments
SELECT d.id, d.code, d.name, d.site_id, s.name AS site_name, d.parent_id, p.name AS parent_name, d.head_id, h.full_name AS head_name, d.active, d.row_version,
       (SELECT count(*) FROM core.app_user u WHERE u.status = 'active' AND core.in_department(u.id, d.id)) AS people,
       (SELECT v.version_no FROM core.config_version v WHERE v.kind = 'department' AND v.subject = d.id::text AND v.status = 'effective') AS version_no
  FROM core.department d LEFT JOIN core.site s ON s.id = d.site_id LEFT JOIN core.department p ON p.id = d.parent_id LEFT JOIN core.app_user h ON h.id = d.head_id
 ORDER BY d.code

-- name: org_areas
SELECT a.id, a.code, a.name, a.kind, a.parent_id, a.site_id, a.department_id, d.name AS department_name, a.active
  FROM eng.area a LEFT JOIN core.department d ON d.id = a.department_id ORDER BY a.code

-- name: set_area_site
UPDATE eng.area SET site_id = :site_id WHERE id = :area_id AND kind = 'site' RETURNING row_version

-- name: set_department_place
UPDATE core.department SET parent_id = :parent_id, head_id = :head_id, site_id = :site_id, active = :active
 WHERE id = :department_id AND row_version = :row_version RETURNING row_version

-- name: person_departments
SELECT x.id, x.user_id, x.department_id, d.code, d.name, x.active FROM core.user_department x JOIN core.department d ON d.id = x.department_id
 WHERE x.user_id = :user_id AND x.active ORDER BY d.code

-- name: set_person_department
INSERT INTO core.user_department AS x (user_id, department_id, active) VALUES (:user_id, :department_id, :active)
ON CONFLICT (user_id, department_id) DO UPDATE SET active = EXCLUDED.active WHERE x.active <> EXCLUDED.active RETURNING id

-- name: set_person_cadre
UPDATE core.app_user SET cadre = :cadre WHERE id = :user_id RETURNING id

-- name: delegations
SELECT d.id, d.principal_id, p.full_name AS principal_name, d.deputy_id, q.full_name AS deputy_name, d.permissions, d.starts_on, d.ends_on, d.reason,
       d.status, d.created_at, d.accepted_at, d.revoked_reason, d.row_version,
       d.status = 'accepted' AND current_date BETWEEN d.starts_on AND d.ends_on AS in_force
  FROM core.delegation d JOIN core.app_user p ON p.id = d.principal_id JOIN core.app_user q ON q.id = d.deputy_id
 WHERE CAST(:everyone AS boolean) OR core.current_user_id() IN (d.principal_id, d.deputy_id)
 ORDER BY d.starts_on DESC, d.created_at DESC LIMIT 500

-- name: delegable
SELECT DISTINCT o.permission, p.description, p.module_code FROM core.own_permissions(:user_id) o JOIN platform.permission p ON p.code = o.permission
 WHERE core.may_delegate(o.permission) ORDER BY p.module_code NULLS FIRST, o.permission

-- name: create_delegation
INSERT INTO core.delegation (principal_id, deputy_id, permissions, starts_on, ends_on, reason)
VALUES (:principal_id, :deputy_id, CAST(:permissions AS text[]), :starts_on, :ends_on, :reason) RETURNING id, row_version

-- name: set_delegation
UPDATE core.delegation SET status = :status, revoked_by = CASE WHEN CAST(:status AS text) = 'revoked' THEN core.current_user_id() END, revoked_reason = :reason
 WHERE id = :delegation_id AND row_version = :row_version RETURNING row_version

-- name: delegation_acting_for
SELECT p.full_name, d.ends_on, d.permissions FROM core.delegation d JOIN core.app_user p ON p.id = d.principal_id
 WHERE d.deputy_id = core.current_user_id() AND d.status = 'accepted' AND current_date BETWEEN d.starts_on AND d.ends_on

-- name: quality_changes_open
SELECT id, number, title, status FROM quality.change_request WHERE status IN ('proposed', 'approval', 'implementation', 'review', 'closed') ORDER BY number DESC LIMIT 200

-- name: access_denials
SELECT e.at, e.user_id, u.full_name, e.details FROM (
  SELECT occurred_at AS at, user_id, changes AS details FROM audit.audit_event WHERE action = 'ACCESS_DENIED'
   ORDER BY occurred_at DESC LIMIT 500) e LEFT JOIN core.app_user u ON u.id = e.user_id ORDER BY e.at DESC
