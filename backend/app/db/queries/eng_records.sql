-- Facility and engineering, third part (0033): areas, standards, requirements and tests, impact assessments, planning, labour, checklists, permits,
-- spare parts, cleaning plans and linked documents.

-- name: deviation_known
SELECT eng.deviation_ok(:ref)
-- name: change_known
SELECT eng.change_ok(:ref, false)

-- name: choose_assets
SELECT id, number || ' ' || name || ' (' || location || ')' AS label, number AS value, kind, calibration_days, gmp_critical FROM eng.asset WHERE status <> 'retired' ORDER BY number
-- name: choose_areas
SELECT id, code || ' ' || eng.area_path(id) AS label, id::text AS value FROM eng.area WHERE active ORDER BY eng.area_path(id)
-- name: choose_standards
SELECT s.id, s.number || ' ' || s.name || coalesce(', valid to ' || eng.standard_valid_until(s.id), ', no certificate') AS label, s.id::text AS value
  FROM eng.standard s WHERE s.status = 'active' ORDER BY s.number
-- name: choose_contractors
SELECT s.id, s.code || ' ' || s.name AS label, s.id::text AS value FROM quality.supplier s WHERE stock.supplier_ok(s.id) ORDER BY s.name
-- name: choose_open_work
SELECT w.id, w.number || ' ' || a.number || ': ' || left(w.description, 60) AS label, w.number AS value
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id WHERE w.status IN ('open', 'in_progress') ORDER BY w.number DESC LIMIT 500
-- name: choose_technicians
SELECT DISTINCT u.id, u.full_name AS label, u.id::text AS value FROM core.app_user u JOIN core.role_assignment ra ON ra.user_id = u.id AND ra.active
   AND ra.valid_from <= current_date AND coalesce(ra.valid_to >= current_date, true) JOIN core.role r ON r.id = ra.role_id AND r.active
 WHERE u.status = 'active' AND 'maintenance.perform' = ANY (r.permissions) ORDER BY 2

-- ---- areas --------------------------------------------------------------------------------------------------
-- name: list_areas
SELECT a.id, a.code AS number, a.name, a.kind, a.grade, a.purpose, eng.area_path(a.id) AS path, a.parent_id, a.active, CASE WHEN a.active THEN 'active' ELSE 'inactive' END AS status,
       d.name AS department_name, (SELECT count(*) FROM eng.asset x WHERE x.area_id = a.id AND x.status <> 'retired') AS assets,
       (SELECT count(*) FROM eng.asset x WHERE x.area_id = a.id AND x.status <> 'retired' AND NOT eng.fit_for_use(x.id)) AS assets_not_fit
  FROM eng.area a LEFT JOIN core.department d ON d.id = a.department_id
 WHERE (NOT CAST(:open_only AS boolean) OR a.active)
   AND (CAST(:search AS text) IS NULL OR a.code ILIKE '%' || CAST(:search AS text) || '%' OR a.name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY eng.area_path(a.id) LIMIT 2000
-- name: get_area
SELECT a.*, a.code AS number, eng.area_path(a.id) AS path, CASE WHEN a.active THEN 'active' ELSE 'inactive' END AS status, d.name AS department_name, p.code AS parent_code,
       p.name AS parent_name, u.full_name AS created_by_name
  FROM eng.area a LEFT JOIN core.department d ON d.id = a.department_id LEFT JOIN eng.area p ON p.id = a.parent_id JOIN core.app_user u ON u.id = a.created_by WHERE a.id = :record_id
-- name: area_by_code
SELECT id, kind FROM eng.area WHERE code = :code
-- name: create_area
INSERT INTO eng.area (code, name, kind, parent_id, grade, purpose, department_id, created_by)
VALUES (:number, :name, :kind, :parent_id, :grade, :purpose, :department_id, :user_id) RETURNING id, code AS number
-- name: update_area
UPDATE eng.area SET name = :name, parent_id = :parent_id, grade = :grade, purpose = :purpose, department_id = :department_id WHERE id = :record_id AND row_version = :row_version RETURNING row_version
-- name: set_area_active
UPDATE eng.area SET active = :active WHERE id = :record_id AND row_version = :row_version RETURNING row_version
-- name: area_inside
SELECT a.id, a.code AS number, a.name, a.kind, a.grade, (SELECT count(*) FROM eng.asset x WHERE x.area_id = a.id AND x.status <> 'retired') AS assets
  FROM eng.area a WHERE a.parent_id = :record_id AND a.active ORDER BY a.code
-- name: area_assets
WITH RECURSIVE t AS (SELECT id, code FROM eng.area WHERE id = :record_id UNION ALL SELECT a.id, a.code FROM eng.area a JOIN t ON a.parent_id = t.id)
SELECT x.id, x.number, x.name, x.kind, x.gmp_critical, t.code AS area_code, s.blocks, eng.condition(s.blocks, s.warnings) AS condition
  FROM t JOIN eng.asset x ON x.area_id = t.id CROSS JOIN LATERAL (SELECT eng.blocks(x.id) AS blocks, eng.warnings(x.id) AS warnings) s WHERE x.status <> 'retired' ORDER BY x.number LIMIT 500
-- name: area_points
SELECT p.id, p.code AS number, p.name, p.kind, p.unit, r.value, r.level, r.sampled_at FROM eng.monitoring_point p
  LEFT JOIN LATERAL (SELECT value, level, sampled_at FROM eng.monitoring_result r WHERE r.point_id = p.id ORDER BY r.sampled_at DESC LIMIT 1) r ON true
 WHERE p.area_id = :record_id AND p.active ORDER BY p.code

-- ---- assets: more about them -------------------------------------------------------------------------------------
-- name: set_asset_details
UPDATE eng.asset SET area_id = :area_id, location = :location, parent_id = :parent_id, owner_id = :owner_id, supplier_id = :supplier_id, department_id = :department_id,
       intended_use = :intended_use, specification = :specification, installed_on = :installed_on, commissioned_on = :commissioned_on, warranty_until = :warranty_until, replace_on = :replace_on
 WHERE id = :record_id AND row_version = :row_version RETURNING row_version
-- name: rate_asset
UPDATE eng.asset SET criticality = :criticality, criticality_basis = :criticality_basis WHERE id = :record_id AND row_version = :row_version RETURNING row_version
-- name: asset_components
SELECT x.id, x.number, x.name, x.kind, s.blocks, eng.condition(s.blocks, s.warnings) AS condition FROM eng.asset x
 CROSS JOIN LATERAL (SELECT eng.blocks(x.id) AS blocks, eng.warnings(x.id) AS warnings) s WHERE x.parent_id = :record_id ORDER BY x.number
-- name: asset_points
SELECT p.id, p.code AS number, p.name, p.unit, r.value, r.level, r.source, r.sampled_at, r.excursion FROM eng.monitoring_point p
  LEFT JOIN LATERAL (SELECT value, level, source, sampled_at, excursion FROM eng.monitoring_result r WHERE r.point_id = p.id ORDER BY r.sampled_at DESC LIMIT 1) r ON true
 WHERE p.asset_id = :record_id AND p.active ORDER BY p.code
-- name: asset_impacts
SELECT i.id, i.number, i.source, i.source_ref, i.event_on, i.status, i.conclusion FROM eng.impact i WHERE i.asset_id = :record_id ORDER BY i.raised_at DESC
-- name: asset_quality
SELECT 'deviations' AS kind, d.id, d.number, d.title, d.status, d.reported_at AS at FROM quality.deviation d
 WHERE d.number IN (SELECT upper(c.deviation_ref) FROM eng.calibration c WHERE c.asset_id = :record_id UNION SELECT unnest(q.deviations) FROM eng.qualification q WHERE q.asset_id = :record_id
                    UNION SELECT upper(i.deviation_ref) FROM eng.impact i WHERE i.asset_id = :record_id
                    UNION SELECT upper(r.deviation_ref) FROM eng.monitoring_result r JOIN eng.monitoring_point p ON p.id = r.point_id WHERE p.asset_id = :record_id)
    OR concat_ws(' ', d.title, d.description, d.location) ~* ('\m' || CAST(:number AS text) || '\M')
UNION ALL
SELECT 'changes', c.id, c.number, c.title, c.status, c.proposed_at FROM quality.change_request c
 WHERE c.number IN (SELECT upper(w.change_ref) FROM eng.work_order w WHERE w.asset_id = :record_id) OR concat_ws(' ', c.title, c.description) ~* ('\m' || CAST(:number AS text) || '\M')
 ORDER BY 6 DESC LIMIT 100
-- name: asset_requirements
SELECT r.id, r.ref, r.text, r.critical, r.active, t.outcome, t.title AS test_title, q.id AS qualification_id, q.number AS qualification_number, q.stage, q.status AS qualification_status,
       (SELECT count(*) FROM eng.qualification_test x WHERE x.requirement_id = r.id) AS tests
  FROM eng.requirement r
  LEFT JOIN LATERAL (SELECT x.outcome, x.title, x.qualification_id FROM eng.qualification_test x JOIN eng.qualification y ON y.id = x.qualification_id AND y.status <> 'rejected'
                      WHERE x.requirement_id = r.id ORDER BY x.executed_at DESC LIMIT 1) t ON true
  LEFT JOIN eng.qualification q ON q.id = t.qualification_id WHERE r.asset_id = :record_id AND r.active ORDER BY r.ref
-- name: add_requirement
INSERT INTO eng.requirement (asset_id, ref, text, critical, created_by) VALUES (:record_id, :ref, :text, :critical, :user_id) RETURNING id
-- name: requirement_exists
SELECT id FROM eng.requirement WHERE asset_id = :record_id AND ref = :ref
-- name: end_requirement
UPDATE eng.requirement SET active = false WHERE id = :child_id AND asset_id = :record_id AND active RETURNING id
-- name: asset_parts
SELECT x.id, x.material_id, m.code, m.name, m.unit, x.quantity, x.note, m.min_stock,
       (SELECT coalesce(sum(p.available), 0) FROM stock.position p WHERE p.material_id = x.material_id) AS available
  FROM eng.asset_part x JOIN stock.material m ON m.id = x.material_id WHERE x.asset_id = :record_id AND x.active ORDER BY m.code
-- name: add_part
INSERT INTO eng.asset_part (asset_id, material_id, quantity, note, created_by) VALUES (:record_id, :material_id, :quantity, :note, :user_id) ON CONFLICT DO NOTHING RETURNING id
-- name: end_part
UPDATE eng.asset_part SET active = false WHERE id = :child_id AND asset_id = :record_id AND active RETURNING id
-- name: asset_cleaning_plans
SELECT p.id, p.cleaning_type, p.every_hours, p.sop_ref, p.agent, p.hold_hours, eng.cleaning_due(p) AS due, eng.cleaning_due(p) < now() AS overdue
  FROM eng.cleaning_plan p WHERE p.asset_id = :record_id AND p.active ORDER BY p.cleaning_type DESC
-- name: add_cleaning_plan
INSERT INTO eng.cleaning_plan (asset_id, cleaning_type, every_hours, starts_at, sop_ref, agent, hold_hours, created_by)
VALUES (:record_id, :cleaning_type, :every_hours, :starts_at, :sop_ref, :agent, :hold_hours, :user_id) ON CONFLICT DO NOTHING RETURNING id
-- name: end_cleaning_plan
UPDATE eng.cleaning_plan SET active = false WHERE id = :child_id AND asset_id = :record_id AND active RETURNING id
-- name: change_plan
UPDATE eng.pm_plan SET task = :task, interval_days = :interval_days, next_due = :next_due, kind = :kind, checklist = CAST(:checklist AS text[]), planned_hours = :planned_hours,
       permit_needed = :permit_needed, document_id = :document_id
 WHERE id = :child_id AND asset_id = :record_id AND active AND row_version = :row_version RETURNING row_version

-- ---- linked documents ----------------------------------------------------------------------------------------------
-- name: eng_documents
SELECT k.id, k.document_id, k.subject, k.role, d.number, d.title, d.department_id, v.version_no, v.effective_at FROM eng.document_link k JOIN docs.document d ON d.id = k.document_id AND docs.may_read(d.id, core.current_user_id(), NULL)
  LEFT JOIN docs.document_version v ON v.document_id = d.id AND v.status = 'effective'
 WHERE k.active AND (CAST(:record_id AS uuid) IS NULL AND k.subject_id IS NULL OR k.subject_id = CAST(:record_id AS uuid)) ORDER BY k.subject, d.number
-- name: eng_link_document
INSERT INTO eng.document_link (subject, subject_id, role, document_id, linked_by) VALUES (:subject, :record_id, :role, :document_id, :user_id) ON CONFLICT DO NOTHING RETURNING id
-- name: eng_unlink_document
UPDATE eng.document_link SET active = false WHERE id = :child_id AND active RETURNING id

-- ---- reference standards ----------------------------------------------------------------------------------------------
-- name: list_standards
SELECT s.id, s.number, s.name, s.measures, s.serial_no, eng.standard_valid_until(s.id) AS valid_until,
       s.status = 'active' AND coalesce(eng.standard_valid_until(s.id) < current_date, true) AS overdue,
       CASE WHEN s.status = 'active' AND coalesce(eng.standard_valid_until(s.id) < current_date, true) THEN 'expired' ELSE s.status END AS status
  FROM eng.standard s WHERE (NOT CAST(:open_only AS boolean) OR s.status = 'active')
   AND (CAST(:search AS text) IS NULL OR s.number ILIKE '%' || CAST(:search AS text) || '%' OR s.name ILIKE '%' || CAST(:search AS text) || '%') ORDER BY s.number LIMIT 500
-- name: get_standard
SELECT s.*, s.status AS stored_status, u.full_name AS created_by_name, eng.standard_valid_until(s.id) AS valid_until,
       CASE WHEN s.status = 'active' AND coalesce(eng.standard_valid_until(s.id) < current_date, true) THEN 'expired' ELSE s.status END AS status
  FROM eng.standard s JOIN core.app_user u ON u.id = s.created_by WHERE s.id = :record_id
-- name: create_standard
INSERT INTO eng.standard (number, name, measures, serial_no, range_text, created_by) VALUES (:number, :name, :measures, :serial_no, :range_text, :user_id) RETURNING id, number
-- name: set_standard_status
UPDATE eng.standard SET status = :status, status_reason = :reason WHERE id = :record_id AND row_version = :row_version RETURNING row_version
-- name: add_certificate
INSERT INTO eng.standard_certificate (standard_id, certificate_no, issued_by, traceable_to, uncertainty, calibrated_on, valid_until, recorded_by)
VALUES (:record_id, :certificate_no, :issued_by, :traceable_to, :uncertainty, :calibrated_on, :valid_until, :user_id) RETURNING id
-- name: standard_certificates
SELECT c.id, c.certificate_no, c.issued_by, c.traceable_to, c.uncertainty, c.calibrated_on, c.valid_until, u.full_name AS recorded_by_name
  FROM eng.standard_certificate c JOIN core.app_user u ON u.id = c.recorded_by WHERE c.standard_id = :record_id ORDER BY c.valid_until DESC
-- name: standard_used
SELECT c.id, c.number, a.id AS asset_id, a.number AS asset_number, a.name AS asset_name, c.performed_on, c.result, c.status
  FROM eng.calibration c JOIN eng.asset a ON a.id = c.asset_id WHERE c.standard_id = :record_id ORDER BY c.performed_on DESC LIMIT 200

-- ---- qualification tests --------------------------------------------------------------------------------------------------
-- name: qualification_tests
SELECT t.id, t.title, t.criterion, t.result, t.outcome, t.evidence_ref, t.deviation_ref, t.executed_at, t.executed_by, t.row_version, u.full_name AS executed_by_name, r.ref AS requirement_ref, r.text AS requirement_text
  FROM eng.qualification_test t JOIN core.app_user u ON u.id = t.executed_by LEFT JOIN eng.requirement r ON r.id = t.requirement_id WHERE t.qualification_id = :record_id ORDER BY t.executed_at
-- name: requirement_by_ref
SELECT id FROM eng.requirement WHERE asset_id = :asset_id AND ref = :ref AND active
-- name: add_test
INSERT INTO eng.qualification_test (qualification_id, requirement_id, title, criterion, result, outcome, evidence_ref, deviation_ref, executed_by)
VALUES (:record_id, :requirement_id, :title, :criterion, :result, :outcome, :evidence_ref, :deviation_ref, :user_id) RETURNING id
-- name: correct_test
UPDATE eng.qualification_test SET result = :result, outcome = :outcome, evidence_ref = :evidence_ref, deviation_ref = :deviation_ref, executed_by = :user_id
 WHERE id = :child_id AND qualification_id = :record_id AND row_version = :row_version RETURNING row_version

-- ---- impact assessments ------------------------------------------------------------------------------------------------------
-- name: list_impacts
SELECT i.id, i.number, a.number AS asset_number, a.name AS asset_name, a.id AS asset_id, i.source, i.source_ref, i.description, i.event_on, i.status, i.conclusion, i.blocks_use, i.raised_at,
       i.assessed_by, i.status = 'open' AND i.raised_at < now() - interval '5 days' AS overdue
  FROM eng.impact i JOIN eng.asset a ON a.id = i.asset_id
 WHERE (NOT CAST(:open_only AS boolean) OR i.status <> 'closed')
   AND (CAST(:search AS text) IS NULL OR i.number ILIKE '%' || CAST(:search AS text) || '%' OR a.number ILIKE '%' || CAST(:search AS text) || '%') ORDER BY i.raised_at DESC LIMIT 500
-- name: get_impact
SELECT i.*, a.number AS asset_number, a.name AS asset_name, a.calibration_days, ur.full_name AS raised_by_name, ua.full_name AS assessed_by_name, uc.full_name AS closed_by_name,
       CASE WHEN i.status = 'closed' AND i.blocks_use THEN 'recalibration_needed' = ANY (b.blocks) END AS recalibration_open,
       CASE WHEN i.status = 'closed' AND i.blocks_use THEN 'requalification_needed' = ANY (b.blocks) END AS requalification_open
  FROM eng.impact i JOIN eng.asset a ON a.id = i.asset_id CROSS JOIN LATERAL (SELECT eng.blocks(a.id) AS blocks) b JOIN core.app_user ur ON ur.id = i.raised_by
  LEFT JOIN core.app_user ua ON ua.id = i.assessed_by LEFT JOIN core.app_user uc ON uc.id = i.closed_by WHERE i.id = :record_id
-- name: create_impact
INSERT INTO eng.impact (number, asset_id, source, description, event_on, blocks_use, raised_by) VALUES (:number, :asset_id, 'other', :description, :event_on, :blocks_use, :user_id) RETURNING id, number
-- name: assess_impact
UPDATE eng.impact SET status = 'assessed', assessment = :assessment, conclusion = :conclusion, batches = CAST(:batches AS text[]), deviation_ref = :deviation_ref, assessed_by = :user_id
 WHERE id = :record_id AND status = 'open' AND row_version = :row_version RETURNING row_version
-- name: return_impact
UPDATE eng.impact SET status = 'open', return_reason = :reason WHERE id = :record_id AND status = 'assessed' AND row_version = :row_version RETURNING row_version
-- name: close_impact
UPDATE eng.impact SET status = 'closed', closed_by = :user_id, signature_id = :signature_id WHERE id = :record_id AND status = 'assessed' AND row_version = :row_version RETURNING row_version
-- The batch record does not name equipment, so these are every batch made in the time, for the assessor to sort out.
-- name: batches_between
SELECT b.id, b.number, m.product, b.status, b.started_at, b.completed_at FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE b.started_at < CAST(:date_to AS date) + 1 AND coalesce(b.completed_at, now()) >= coalesce(CAST(:date_from AS date), CAST(:date_to AS date) - 365) ORDER BY b.started_at DESC LIMIT 500

-- ---- work orders: planning, hold, labour, checklist, material --------------------------------------------------------------------
-- name: plan_work
UPDATE eng.work_order SET assigned_to = :assigned_to, planned_on = :planned_on, due_on = :due_on, planned_hours = :planned_hours, permit_needed = :permit_needed, contractor_id = :contractor_id,
       plan_note = :plan_note, planned_by = :user_id
 WHERE id = :record_id AND status IN ('open', 'in_progress') AND row_version = :row_version RETURNING row_version
-- name: hold_work
UPDATE eng.work_order SET on_hold = :on_hold, hold_reason = :reason WHERE id = :record_id AND status IN ('open', 'in_progress') AND on_hold <> :on_hold AND row_version = :row_version RETURNING row_version
-- name: add_labour
INSERT INTO eng.labour (work_order_id, person_id, outside, worked_on, hours, note, recorded_by) VALUES (:record_id, :person_id, :outside, :worked_on, :hours, :note, :user_id) RETURNING id
-- name: work_labour
SELECT l.id, coalesce(u.full_name, l.outside) AS who, l.person_id IS NULL AS outside, l.worked_on, l.hours, l.note, r.full_name AS recorded_by_name
  FROM eng.labour l LEFT JOIN core.app_user u ON u.id = l.person_id JOIN core.app_user r ON r.id = l.recorded_by WHERE l.work_order_id = :record_id ORDER BY l.worked_on, l.recorded_at
-- name: work_checks
SELECT c.id, c.seq, c.item, c.result, c.remark, u.full_name AS done_by_name, c.done_at FROM eng.work_check c LEFT JOIN core.app_user u ON u.id = c.done_by WHERE c.work_order_id = :record_id ORDER BY c.seq
-- name: answer_check
UPDATE eng.work_check SET result = :result, remark = :remark, done_by = :user_id WHERE id = :child_id AND work_order_id = :record_id RETURNING id
-- name: answer_rest
WITH done AS (UPDATE eng.work_check SET result = 'ok', done_by = :user_id WHERE work_order_id = :record_id AND result IS NULL RETURNING 1) SELECT count(*) FROM done
-- name: work_permits
SELECT p.id, p.number, p.kind, p.status, p.valid_from, p.valid_to, u.full_name AS issued_by_name FROM eng.permit p LEFT JOIN core.app_user u ON u.id = p.issued_by WHERE p.work_order_id = :record_id ORDER BY p.number
-- name: work_material
SELECT q.id, q.number, q.status, m.code, m.name, m.unit, x.quantity, (SELECT coalesce(-sum(v.quantity), 0) FROM stock.movement v WHERE v.requisition_line_id = x.id AND v.kind = 'issue') AS issued
  FROM stock.requisition q JOIN stock.requisition_line x ON x.requisition_id = q.id JOIN stock.material m ON m.id = x.material_id
 WHERE q.purpose = 'maintenance' AND upper(q.batch_ref) = :number ORDER BY q.number, m.code

-- ---- permits ----------------------------------------------------------------------------------------------------------------------
-- name: list_permits
SELECT p.id, p.number, p.kind, w.number AS work_number, w.id AS work_order_id, a.number AS asset_number, a.name AS asset_name, a.location, p.valid_from, p.valid_to, p.status, p.requested_by,
       u.full_name AS requested_by_name, p.status = 'issued' AND p.valid_to < now() AS overdue
  FROM eng.permit p JOIN eng.work_order w ON w.id = p.work_order_id JOIN eng.asset a ON a.id = w.asset_id JOIN core.app_user u ON u.id = p.requested_by
 WHERE (NOT CAST(:open_only AS boolean) OR p.status IN ('requested', 'issued'))
   AND (CAST(:search AS text) IS NULL OR p.number ILIKE '%' || CAST(:search AS text) || '%' OR w.number ILIKE '%' || CAST(:search AS text) || '%' OR a.number ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY p.requested_at DESC LIMIT 500
-- name: get_permit
SELECT p.*, w.number AS work_number, w.description AS work_description, a.id AS asset_id, a.number AS asset_number, a.name AS asset_name, a.location, ur.full_name AS requested_by_name,
       ui.full_name AS issued_by_name, uc.full_name AS closed_by_name, p.status = 'issued' AND p.valid_to < now() AS overdue
  FROM eng.permit p JOIN eng.work_order w ON w.id = p.work_order_id JOIN eng.asset a ON a.id = w.asset_id JOIN core.app_user ur ON ur.id = p.requested_by
  LEFT JOIN core.app_user ui ON ui.id = p.issued_by LEFT JOIN core.app_user uc ON uc.id = p.closed_by WHERE p.id = :record_id
-- name: work_by_number
SELECT id, status FROM eng.work_order WHERE number = :number
-- name: create_permit
INSERT INTO eng.permit (number, work_order_id, kind, hazards, precautions, isolations, valid_from, valid_to, requested_by)
VALUES (:number, :work_order_id, :kind, :hazards, :precautions, CAST(:isolations AS jsonb), :valid_from, :valid_to, :user_id) RETURNING id, number
-- name: issue_permit
UPDATE eng.permit SET status = 'issued', issued_by = :user_id, signature_id = :signature_id WHERE id = :record_id AND status = 'requested' AND row_version = :row_version RETURNING row_version
-- name: refuse_permit
UPDATE eng.permit SET status = 'refused', issued_by = :user_id, refuse_reason = :reason WHERE id = :record_id AND status = 'requested' AND row_version = :row_version RETURNING row_version
-- name: close_permit
UPDATE eng.permit SET status = 'closed', closed_by = :user_id, close_note = :note WHERE id = :record_id AND status = 'issued' AND row_version = :row_version RETURNING row_version

-- name: set_station_plan
UPDATE eng.pest_station SET check_days = :check_days, area_id = :area_id WHERE id = :record_id AND row_version = :row_version RETURNING row_version
-- name: set_point_place
UPDATE eng.monitoring_point SET asset_id = :asset_id, area_id = :area_id WHERE id = :record_id AND row_version = :row_version RETURNING row_version

-- ---- Waiting for you ---------------------------------------------------------------------------------------------------------------
-- name: cleanings_due
SELECT a.id, a.number, a.name, p.cleaning_type, eng.cleaning_due(p) AS due, eng.cleaning_due(p) < now() AS overdue FROM eng.cleaning_plan p JOIN eng.asset a ON a.id = p.asset_id
 WHERE p.active AND a.status = 'active' AND eng.cleaning_due(p) < now() + interval '1 day' ORDER BY 5
-- name: pest_checks_due
SELECT s.id, s.code AS number, s.location, x.at AS last_checked FROM eng.pest_station s LEFT JOIN LATERAL (SELECT max(c.checked_at) AS at FROM eng.pest_check c WHERE c.station_id = s.id) x ON true
 WHERE s.active AND s.check_days IS NOT NULL AND coalesce(x.at + make_interval(days => s.check_days) <= now(), true) ORDER BY x.at NULLS FIRST, s.code
-- name: standards_expiring
SELECT s.id, s.number, s.name, eng.standard_valid_until(s.id) AS valid_until FROM eng.standard s
 WHERE s.status = 'active' AND coalesce(eng.standard_valid_until(s.id) <= current_date + 30, true) ORDER BY 4 NULLS FIRST
