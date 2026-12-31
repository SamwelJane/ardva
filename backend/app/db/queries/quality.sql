-- Quality management: deviations and CAPA.

-- name: create_deviation
INSERT INTO quality.deviation (number, title, description, category, department_id, location, batches, occurred_at,
                               discovered_at, immediate_action, reported_by)
VALUES (:number, :title, :description, :category, :department_id, :location, CAST(:batches AS text[]), :occurred_at,
        :discovered_at, :immediate_action, :reported_by)
RETURNING id, number

-- name: list_deviations
SELECT d.id, d.number, d.title, d.category, d.status, d.classification, d.batches, d.reported_at, d.discovered_at,
       d.due_date, ur.full_name AS reported_by_name, ui.full_name AS investigator_name, dep.name AS department_name,
       d.department_id, d.investigator_id, d.reported_by,
       d.reported_at - d.discovered_at > interval '1 day' AS reported_late,
       d.status IN ('reported', 'investigation', 'approval') AND d.due_date < current_date AS overdue,
       (SELECT count(*) FROM quality.capa c WHERE c.deviation_id = d.id AND c.status <> 'cancelled') AS capas
  FROM quality.deviation d
  JOIN core.app_user ur ON ur.id = d.reported_by
  LEFT JOIN core.app_user ui ON ui.id = d.investigator_id
  LEFT JOIN core.department dep ON dep.id = d.department_id
 WHERE (CAST(:status AS text) IS NULL OR d.status = CAST(:status AS text))
   AND (NOT CAST(:open_only AS boolean) OR d.status IN ('reported', 'investigation', 'approval'))
   AND (CAST(:search AS text) IS NULL OR d.number ILIKE '%' || CAST(:search AS text) || '%'
        OR d.title ILIKE '%' || CAST(:search AS text) || '%'
        OR CAST(:search AS text) = ANY (d.batches))
 ORDER BY d.reported_at DESC
 LIMIT 500

-- name: get_deviation
SELECT d.*, ur.full_name AS reported_by_name, ui.full_name AS investigator_name, ut.full_name AS triaged_by_name,
       uc.full_name AS closed_by_name, dep.name AS department_name,
       d.reported_at - d.discovered_at > interval '1 day' AS reported_late,
       d.status IN ('reported', 'investigation', 'approval') AND d.due_date < current_date AS overdue
  FROM quality.deviation d
  JOIN core.app_user ur ON ur.id = d.reported_by
  LEFT JOIN core.app_user ui ON ui.id = d.investigator_id
  LEFT JOIN core.app_user ut ON ut.id = d.triaged_by
  LEFT JOIN core.app_user uc ON uc.id = d.closed_by
  LEFT JOIN core.department dep ON dep.id = d.department_id
 WHERE d.id = :deviation_id

-- name: triage_deviation
UPDATE quality.deviation
   SET status = 'investigation', classification = :classification, classification_reason = :classification_reason,
       investigator_id = :investigator_id, due_date = :due_date, triaged_by = :triaged_by
 WHERE id = :deviation_id AND status = 'reported' AND row_version = :row_version
RETURNING row_version

-- name: reassign_deviation
UPDATE quality.deviation
   SET classification = :classification, investigator_id = :investigator_id, due_date = :due_date
 WHERE id = :deviation_id AND status = 'investigation' AND row_version = :row_version
RETURNING row_version

-- name: cancel_deviation
UPDATE quality.deviation SET status = 'cancelled', cancel_reason = :reason, signature_id = :signature_id
 WHERE id = :deviation_id AND status IN ('reported', 'investigation') AND row_version = :row_version
RETURNING row_version

-- name: save_investigation
UPDATE quality.deviation
   SET root_cause_method = :root_cause_method, root_cause_category = :root_cause_category, root_cause = :root_cause,
       product_impact = :product_impact, other_batches = :other_batches, conclusion = :conclusion,
       no_capa_reason = :no_capa_reason
 WHERE id = :deviation_id AND status = 'investigation' AND row_version = :row_version
RETURNING row_version

-- name: submit_investigation
UPDATE quality.deviation SET status = 'approval'
 WHERE id = :deviation_id AND status = 'investigation' AND row_version = :row_version
RETURNING row_version

-- name: return_investigation
UPDATE quality.deviation SET status = 'investigation', returned_reason = :reason
 WHERE id = :deviation_id AND status = 'approval' AND row_version = :row_version
RETURNING row_version

-- name: close_deviation
UPDATE quality.deviation SET status = 'closed', closed_by = :closed_by, signature_id = :signature_id
 WHERE id = :deviation_id AND status = 'approval' AND row_version = :row_version
RETURNING row_version

-- name: create_capa
INSERT INTO quality.capa (number, source, deviation_id, source_id, source_ref, kind, action, owner_id, due_date,
                          effectiveness_criteria, effectiveness_due, created_by)
VALUES (:number, :source, :deviation_id, :source_id, :source_ref, :kind, :action, :owner_id, :due_date,
        :effectiveness_criteria, :effectiveness_due, :created_by)
RETURNING id, number

-- name: list_capas
SELECT c.id, c.number, c.source, c.deviation_id, d.number AS deviation_number, c.source_id, c.source_ref, c.kind, c.action, c.owner_id,
       uo.full_name AS owner_name, c.due_date, c.effectiveness_due, c.status, c.row_version, c.implemented_at,
       c.verified_at, uv.full_name AS verified_by_name, c.effectiveness_criteria, c.implementation,
       c.effectiveness_result, c.cancel_reason,
       c.status = 'open' AND c.due_date < current_date AS overdue,
       c.status = 'implemented' AND c.effectiveness_due <= current_date AS check_due
  FROM quality.capa c
  JOIN core.app_user uo ON uo.id = c.owner_id
  LEFT JOIN core.app_user uv ON uv.id = c.verified_by
  LEFT JOIN quality.deviation d ON d.id = c.deviation_id
 WHERE (CAST(:deviation_id AS uuid) IS NULL OR c.deviation_id = CAST(:deviation_id AS uuid))
   AND (CAST(:owner_id AS uuid) IS NULL OR c.owner_id = CAST(:owner_id AS uuid))
   AND (NOT CAST(:open_only AS boolean) OR c.status IN ('open', 'implemented'))
 ORDER BY c.due_date, c.number
 LIMIT 500

-- name: get_capa
SELECT c.*, d.number AS deviation_number, uo.full_name AS owner_name
  FROM quality.capa c
  JOIN core.app_user uo ON uo.id = c.owner_id
  LEFT JOIN quality.deviation d ON d.id = c.deviation_id
 WHERE c.id = :capa_id

-- name: capa_detail
SELECT c.*, d.number AS deviation_number, d.title AS deviation_title, d.root_cause AS deviation_root_cause,
       uo.full_name AS owner_name, uc.full_name AS created_by_name, uv.full_name AS verified_by_name,
       ef.original_name AS evidence_name,
       c.status = 'open' AND c.due_date < current_date AS overdue,
       c.status = 'implemented' AND c.effectiveness_due <= current_date AS check_due
  FROM quality.capa c
  JOIN core.app_user uo ON uo.id = c.owner_id
  LEFT JOIN core.file_object ef ON ef.id = c.evidence_file_id
  JOIN core.app_user uc ON uc.id = c.created_by
  LEFT JOIN core.app_user uv ON uv.id = c.verified_by
  LEFT JOIN quality.deviation d ON d.id = c.deviation_id
 WHERE c.id = :capa_id

-- name: implement_capa
UPDATE quality.capa SET status = 'implemented', implementation = :implementation, evidence_file_id = :evidence_file_id
 WHERE id = :capa_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: replan_capa
UPDATE quality.capa SET owner_id = :owner_id, due_date = :due_date, effectiveness_due = :effectiveness_due
 WHERE id = :capa_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: cancel_capa
UPDATE quality.capa SET status = 'cancelled', cancel_reason = :reason
 WHERE id = :capa_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: verify_capa
UPDATE quality.capa
   SET status = :status, verified_by = :verified_by, effectiveness_result = :effectiveness_result,
       signature_id = :signature_id
 WHERE id = :capa_id AND status = 'implemented' AND row_version = :row_version
RETURNING row_version

-- name: active_user
SELECT id, full_name FROM core.app_user WHERE id = :user_id AND status = 'active'
