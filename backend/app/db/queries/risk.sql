-- Quality risk assessments (0038).

-- name: list_risks
SELECT r.id, r.number, r.title, r.source, r.source_ref, r.status, r.department_id, d.name AS department_name, r.created_by, u.full_name AS created_by_name, r.created_at, r.submitted_at, r.approved_at, r.closed_at,
       r.team, r.row_version, l.lines, l.highest, quality.risk_band(r.scales, l.highest) ->> 'name' AS highest_band, quality.risk_band(r.scales, l.highest) ->> 'tone' AS highest_tone, l.open_actions
  FROM quality.risk_assessment r JOIN core.app_user u ON u.id = r.created_by LEFT JOIN core.department d ON d.id = r.department_id
  LEFT JOIN LATERAL (SELECT count(*) AS lines, max(coalesce(x.after_score, x.score)) AS highest, count(*) FILTER (WHERE length(x.action) > 2 AND x.after_score IS NULL) AS open_actions
                       FROM quality.risk_line x WHERE x.assessment_id = r.id AND NOT x.removed) l ON true
 WHERE (NOT CAST(:open_only AS boolean) OR r.status IN ('draft', 'in_review', 'approved'))
   AND (CAST(:search AS text) IS NULL OR r.number ILIKE '%' || :search || '%' OR r.title ILIKE '%' || :search || '%') ORDER BY r.created_at DESC LIMIT 500

-- name: get_risk
SELECT r.*, d.name AS department_name, u.full_name AS created_by_name, a.full_name AS approved_by_name, c.full_name AS closed_by_name
  FROM quality.risk_assessment r JOIN core.app_user u ON u.id = r.created_by LEFT JOIN core.department d ON d.id = r.department_id
  LEFT JOIN core.app_user a ON a.id = r.approved_by LEFT JOIN core.app_user c ON c.id = r.closed_by WHERE r.id = :record_id

-- name: risk_lines
SELECT l.id, l.seq, l.step, l.failure_mode, l.effect, l.cause, l.controls, l.severity, l.occurrence, l.detectability, l.score, l.action, l.capa_id, c.number AS capa_number, c.status AS capa_status,
       l.after_severity, l.after_occurrence, l.after_detectability, l.after_score, l.row_version
  FROM quality.risk_line l LEFT JOIN quality.capa c ON c.id = l.capa_id WHERE l.assessment_id = :record_id AND NOT l.removed ORDER BY l.seq

-- name: people_named
SELECT id, full_name, job_title FROM core.app_user WHERE id = ANY (CAST(:ids AS uuid[])) ORDER BY full_name

-- name: create_risk
INSERT INTO quality.risk_assessment (number, title, source, source_ref, purpose, scope, references_used, department_id, team, scales, created_by)
VALUES (:number, :title, :source, :source_ref, :purpose, :scope, :references_used, :department_id, CAST(:team AS uuid[]), CAST(:scales AS jsonb), :created_by) RETURNING id, number

-- name: save_risk
UPDATE quality.risk_assessment SET title = :title, source = :source, source_ref = :source_ref, purpose = :purpose, scope = :scope, references_used = :references_used, department_id = :department_id,
       team = CAST(:team AS uuid[]), conclusion = :conclusion, communication = :communication WHERE id = :record_id AND status = 'draft' AND row_version = :row_version RETURNING row_version

-- name: add_risk_line
INSERT INTO quality.risk_line (assessment_id, seq, step, failure_mode, effect, cause, controls, severity, occurrence, detectability, action, capa_id)
SELECT CAST(:record_id AS uuid), coalesce(max(x.seq), 0) + 1, :step, :failure_mode, :effect, :cause, :controls, CAST(:severity AS smallint), CAST(:occurrence AS smallint), CAST(:detectability AS smallint), :action, CAST(:capa_id AS uuid)
  FROM quality.risk_line x WHERE x.assessment_id = :record_id RETURNING id, seq, score, row_version

-- name: save_risk_line
UPDATE quality.risk_line SET step = :step, failure_mode = :failure_mode, effect = :effect, cause = :cause, controls = :controls, severity = :severity, occurrence = :occurrence, detectability = :detectability,
       action = :action, capa_id = :capa_id WHERE id = :child_id AND row_version = :row_version AND NOT removed RETURNING row_version

-- name: remove_risk_line
UPDATE quality.risk_line SET removed = true WHERE id = :child_id AND row_version = :row_version AND NOT removed RETURNING row_version

-- name: score_risk_after
UPDATE quality.risk_line SET after_severity = :severity, after_occurrence = :occurrence, after_detectability = :detectability, capa_id = coalesce(CAST(:capa_id AS uuid), capa_id)
 WHERE id = :child_id AND row_version = :row_version AND NOT removed RETURNING row_version

-- name: submit_risk
UPDATE quality.risk_assessment SET status = 'in_review', submit_signature = :signature_id WHERE id = :record_id AND status = 'draft' AND row_version = :row_version RETURNING row_version

-- name: return_risk
UPDATE quality.risk_assessment SET status = 'draft' WHERE id = :record_id AND status = 'in_review' AND row_version = :row_version RETURNING row_version

-- name: approve_risk
UPDATE quality.risk_assessment SET status = 'approved', approve_signature = :signature_id WHERE id = :record_id AND status = 'in_review' AND row_version = :row_version RETURNING row_version

-- name: close_risk
UPDATE quality.risk_assessment SET status = 'closed', close_signature = :signature_id WHERE id = :record_id AND status = 'approved' AND row_version = :row_version RETURNING row_version

-- name: cancel_risk
UPDATE quality.risk_assessment SET status = 'cancelled' WHERE id = :record_id AND status = 'draft' AND row_version = :row_version RETURNING row_version
