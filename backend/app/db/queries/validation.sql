-- Validation testing: protocols, scripts, runs, steps, test deviations (db/sql/0029_validation.sql).

-- name: create_protocol
INSERT INTO val.protocol (kind, title, purpose, scope, acceptance, template_code, template_version, author_id)
VALUES (:kind, :title, :purpose, :scope, :acceptance, :template_code, :template_version, :user_id)
RETURNING id, number

-- name: add_script
INSERT INTO val.script (protocol_id, seq, title, objective, requirement_refs, risk, prerequisites, steps)
VALUES (:protocol_id, :seq, :title, :objective, CAST(:requirement_refs AS text[]), :risk, :prerequisites, CAST(:steps AS jsonb))
RETURNING id

-- name: update_script
UPDATE val.script SET title = :title, objective = :objective, requirement_refs = CAST(:requirement_refs AS text[]), risk = :risk,
       prerequisites = :prerequisites, steps = CAST(:steps AS jsonb)
 WHERE id = :script_id AND protocol_id = :protocol_id
RETURNING row_version

-- name: list_protocols
SELECT p.id, p.number, p.kind, p.title, p.status, p.result, p.template_code, p.created_at, p.approved_at, p.closed_at, u.full_name AS author_name,
       (SELECT count(*) FROM val.script s WHERE s.protocol_id = p.id) AS scripts,
       (SELECT count(*) FROM val.test_deviation d WHERE d.protocol_id = p.id AND d.status = 'open') AS open_deviations
  FROM val.protocol p JOIN core.app_user u ON u.id = p.author_id
 WHERE (NOT CAST(:open_only AS boolean) OR p.status IN ('draft', 'approved'))
   AND (CAST(:search AS text) IS NULL OR p.number ILIKE '%' || CAST(:search AS text) || '%' OR p.title ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY p.created_at DESC LIMIT 500

-- name: get_protocol
SELECT p.*, u.full_name AS author_name, au.full_name AS approved_by_name, cu.full_name AS closed_by_name
  FROM val.protocol p JOIN core.app_user u ON u.id = p.author_id
  LEFT JOIN core.app_user au ON au.id = p.approved_by LEFT JOIN core.app_user cu ON cu.id = p.closed_by
 WHERE p.id = :record_id

-- name: protocol_scripts
SELECT s.id, s.seq, s.title, s.objective, s.requirement_refs, s.risk, s.prerequisites, s.steps, s.row_version,
       (SELECT r.status FROM val.run r WHERE r.script_id = s.id AND r.status <> 'invalidated' ORDER BY r.run_no DESC LIMIT 1) AS last_status,
       (SELECT count(*) FROM val.run r WHERE r.script_id = s.id) AS runs
  FROM val.script s WHERE s.protocol_id = :protocol_id ORDER BY s.seq

-- name: protocol_runs
SELECT r.id, r.script_id, s.seq AS script_seq, s.title AS script_title, r.run_no, r.status, r.environment, r.started_at, r.completed_at,
       u.full_name AS tester_name, r.invalidate_reason
  FROM val.run r JOIN val.script s ON s.id = r.script_id JOIN core.app_user u ON u.id = r.tester_id
 WHERE s.protocol_id = :protocol_id ORDER BY s.seq, r.run_no

-- name: protocol_deviations
SELECT d.id, d.number, d.run_id, r.run_no, s.seq AS script_seq, d.step_seq, d.description, d.classification, d.status, d.retest_required,
       d.resolution, d.quality_deviation, d.raised_at, d.closed_at
  FROM val.test_deviation d JOIN val.run r ON r.id = d.run_id JOIN val.script s ON s.id = r.script_id
 WHERE d.protocol_id = :protocol_id ORDER BY d.number

-- name: approve_protocol
UPDATE val.protocol SET status = 'approved', approved_by = :user_id, approve_signature = :signature_id
 WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: close_protocol
UPDATE val.protocol SET status = 'closed', result = :result, conclusion = :conclusion, closed_by = :user_id, close_signature = :signature_id
 WHERE id = :record_id AND status = 'approved' AND row_version = :row_version
RETURNING row_version

-- name: cancel_protocol
UPDATE val.protocol SET status = 'cancelled', cancel_reason = :reason
 WHERE id = :record_id AND status IN ('draft', 'approved') AND row_version = :row_version
RETURNING row_version

-- name: start_val_run
INSERT INTO val.run (script_id, tester_id, environment) SELECT s.id, :user_id, :environment FROM val.script s
 WHERE s.id = :script_id AND s.protocol_id = :protocol_id
RETURNING id, run_no

-- name: list_runs
SELECT r.id, p.number || ' script ' || s.seq || ' run ' || r.run_no AS number, s.title, r.status, r.started_at, u.full_name AS tester_name
  FROM val.run r JOIN val.script s ON s.id = r.script_id JOIN val.protocol p ON p.id = s.protocol_id JOIN core.app_user u ON u.id = r.tester_id
 WHERE (NOT CAST(:open_only AS boolean) OR r.status = 'in_progress')
   AND (CAST(:search AS text) IS NULL OR p.number ILIKE '%' || CAST(:search AS text) || '%' OR s.title ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY r.started_at DESC LIMIT 500

-- name: get_run
SELECT r.*, s.protocol_id, s.seq AS script_seq, s.title AS script_title, s.objective, s.prerequisites, s.requirement_refs, s.risk, s.steps,
       p.number AS protocol_number, p.title AS protocol_title, p.status AS protocol_status, u.full_name AS tester_name,
       p.number || ' script ' || s.seq || ' run ' || r.run_no AS number
  FROM val.run r JOIN val.script s ON s.id = r.script_id JOIN val.protocol p ON p.id = s.protocol_id JOIN core.app_user u ON u.id = r.tester_id
 WHERE r.id = :record_id

-- name: run_steps
SELECT rs.step_seq, rs.actual, rs.result, rs.evidence_file, rs.recorded_at, u.full_name AS recorded_by_name
  FROM val.run_step rs JOIN core.app_user u ON u.id = rs.recorded_by WHERE rs.run_id = :run_id ORDER BY rs.step_seq

-- name: record_run_step
INSERT INTO val.run_step (run_id, step_seq, actual, result, evidence_file, recorded_by)
VALUES (:run_id, :step_seq, :actual, :result, :evidence_file, :user_id)
RETURNING id

-- name: complete_run
UPDATE val.run SET status = :status, execute_signature = :signature_id
 WHERE id = :record_id AND status = 'in_progress' AND row_version = :row_version
RETURNING row_version

-- name: invalidate_run
UPDATE val.run SET status = 'invalidated', invalidate_reason = :reason
 WHERE id = :record_id AND status = 'in_progress' AND row_version = :row_version
RETURNING row_version

-- name: raise_test_deviation
INSERT INTO val.test_deviation (protocol_id, run_id, step_seq, description, classification, raised_by)
VALUES (:protocol_id, :run_id, :step_seq, :description, :classification, :user_id)
RETURNING id, number

-- name: list_test_deviations
SELECT d.id, d.number, d.description, d.classification, d.status, p.number AS protocol_number, d.raised_at, d.raised_by
  FROM val.test_deviation d JOIN val.protocol p ON p.id = d.protocol_id
 WHERE (NOT CAST(:open_only AS boolean) OR d.status = 'open')
   AND (CAST(:search AS text) IS NULL OR d.number ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY d.raised_at DESC LIMIT 500

-- name: get_test_deviation
SELECT d.*, p.number AS protocol_number, p.title AS protocol_title, s.seq AS script_seq, s.title AS script_title, r.run_no,
       (s.steps -> (d.step_seq - 1)) AS step, rs.actual, u.full_name AS raised_by_name, cu.full_name AS closed_by_name
  FROM val.test_deviation d JOIN val.protocol p ON p.id = d.protocol_id JOIN val.run r ON r.id = d.run_id JOIN val.script s ON s.id = r.script_id
  LEFT JOIN val.run_step rs ON rs.run_id = d.run_id AND rs.step_seq = d.step_seq
  JOIN core.app_user u ON u.id = d.raised_by LEFT JOIN core.app_user cu ON cu.id = d.closed_by
 WHERE d.id = :record_id

-- name: close_test_deviation
UPDATE val.test_deviation SET status = 'closed', impact = :impact, root_cause = :root_cause, resolution = :resolution,
       retest_required = CAST(:retest_required AS boolean), quality_deviation = :quality_deviation, closed_by = :user_id, close_signature = :signature_id
 WHERE id = :record_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: protocols_to_approve
SELECT id, number, title, author_id FROM val.protocol WHERE status = 'draft' AND EXISTS (SELECT 1 FROM val.script s WHERE s.protocol_id = val.protocol.id)
 ORDER BY created_at

-- name: my_open_runs
SELECT r.id, p.number || ' script ' || s.seq || ' run ' || r.run_no AS number, s.title
  FROM val.run r JOIN val.script s ON s.id = r.script_id JOIN val.protocol p ON p.id = s.protocol_id
 WHERE r.status = 'in_progress' AND r.tester_id = :user_id ORDER BY r.started_at

-- name: test_deviations_to_close
SELECT id, number, description, raised_by FROM val.test_deviation WHERE status = 'open' ORDER BY raised_at
