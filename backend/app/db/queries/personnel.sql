-- Qualifications, visitors, effectiveness of training.

-- name: list_qualification_types
SELECT q.id, q.code, q.name, q.description, q.valid_months, q.document_id, d.number AS document_number, q.active, q.row_version
  FROM training.qualification_type q LEFT JOIN docs.document d ON d.id = q.document_id
 ORDER BY q.code

-- name: create_qualification_type
INSERT INTO training.qualification_type (code, name, description, valid_months, document_id)
VALUES (:code, :name, :description, :valid_months, :document_id)
RETURNING id

-- name: get_qualification_type
SELECT id, code, name, valid_months, active FROM training.qualification_type WHERE id = :type_id

-- name: supersede_qualification
UPDATE training.qualification SET status = 'superseded'
 WHERE user_id = :user_id AND type_id = :type_id AND status = 'active'
RETURNING id

-- name: grant_qualification
INSERT INTO training.qualification (id, user_id, type_id, valid_until, assessor_id, signature_id, evidence)
VALUES (:qualification_id, :user_id, :type_id, :valid_until, :assessor_id, :signature_id, :evidence)
RETURNING id, valid_until

-- name: revoke_qualification
UPDATE training.qualification SET status = 'revoked', revoked_reason = :reason
 WHERE id = :qualification_id AND status = 'active' AND row_version = :row_version
RETURNING id

-- name: list_qualifications
SELECT q.id, q.user_id, u.full_name, t.code, t.name AS type_name, q.status, q.granted_at, q.valid_until,
       a.full_name AS assessor_name, q.evidence, q.revoked_reason, q.row_version,
       q.status = 'active' AND q.valid_until < current_date AS expired,
       q.status = 'active' AND q.valid_until >= current_date AND q.valid_until <= current_date + 30 AS expiring
  FROM training.qualification q
  JOIN core.app_user u ON u.id = q.user_id
  JOIN core.app_user a ON a.id = q.assessor_id
  JOIN training.qualification_type t ON t.id = q.type_id
 WHERE (CAST(:user_id AS uuid) IS NULL OR q.user_id = CAST(:user_id AS uuid))
   AND (NOT CAST(:current_only AS boolean) OR q.status = 'active')
   AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR u.id = :viewer_id
        OR EXISTS (SELECT 1 FROM training.profile pr WHERE pr.user_id = u.id AND pr.supervisor_id = :viewer_id))
 ORDER BY u.full_name, t.code, q.granted_at DESC

-- name: start_visit
INSERT INTO training.visit (visitor_name, organisation, purpose, host_id, areas, badge_no, health_answers, health_ok,
                            briefing_given, signed_in_by)
VALUES (:visitor_name, :organisation, :purpose, :host_id, :areas, :badge_no, CAST(:health_answers AS jsonb), :health_ok,
        :briefing_given, :signed_in_by)
RETURNING id, arrived_at

-- name: end_visit
UPDATE training.visit SET departed_at = clock_timestamp(), signed_out_by = :signed_out_by
 WHERE id = :visit_id AND departed_at IS NULL
RETURNING departed_at

-- name: list_visits
SELECT v.id, v.visitor_name, v.organisation, v.purpose, h.full_name AS host_name, v.areas, v.badge_no, v.health_ok,
       v.briefing_given, v.arrived_at, v.departed_at, si.full_name AS signed_in_by_name, so.full_name AS signed_out_by_name
  FROM training.visit v
  JOIN core.app_user h ON h.id = v.host_id
  JOIN core.app_user si ON si.id = v.signed_in_by
  LEFT JOIN core.app_user so ON so.id = v.signed_out_by
 WHERE (CAST(:on_site AS boolean) AND v.departed_at IS NULL)
    OR (NOT CAST(:on_site AS boolean) AND v.arrived_at >= CAST(:date_from AS date)
        AND v.arrived_at < CAST(:date_to AS date) + 1)
 ORDER BY v.arrived_at DESC
 LIMIT 500

-- name: curriculum_effectiveness
SELECT c.effectiveness_days FROM training.curriculum c WHERE c.id = :curriculum_id

-- name: create_effectiveness_check
INSERT INTO training.effectiveness_check (assignment_id, user_id, due_date)
VALUES (:assignment_id, :user_id, :due_date)
ON CONFLICT (assignment_id) DO NOTHING
RETURNING id

-- After training on a document (assignment_id) or on a course (enrolment_id): the same record, one of the two filled.
-- name: list_effectiveness_checks
SELECT e.id, e.assignment_id, e.enrolment_id, e.user_id, u.full_name, coalesce(d.number, co.code) AS number, coalesce(d.title, co.title) AS title,
       coalesce(v.version_no, co.version_no) AS version_no, e.criteria, e.due_date, e.status,
       e.observation, e.checked_at, c.full_name AS checked_by_name, e.retraining_id, e.retraining_enrolment_id, e.row_version,
       e.status = 'pending' AND e.due_date <= current_date AS due
  FROM training.effectiveness_check e
  JOIN core.app_user u ON u.id = e.user_id
  LEFT JOIN training.assignment a ON a.id = e.assignment_id
  LEFT JOIN docs.document d ON d.id = a.document_id
  LEFT JOIN docs.document_version v ON v.id = a.version_id
  LEFT JOIN training.enrolment en ON en.id = e.enrolment_id
  LEFT JOIN training.course co ON co.id = en.course_id
  LEFT JOIN core.app_user c ON c.id = e.checked_by
 WHERE (CAST(:pending_only AS boolean) = false OR e.status = 'pending')
   AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[]))
        OR EXISTS (SELECT 1 FROM training.profile pr WHERE pr.user_id = u.id AND pr.supervisor_id = :viewer_id))
 ORDER BY e.due_date

-- name: get_effectiveness_check
SELECT e.*, a.version_id, a.document_id, co.code AS course_code, coalesce(d.number, co.code) AS number, coalesce(v.version_no, co.version_no) AS version_no, u.department_id
  FROM training.effectiveness_check e
  JOIN core.app_user u ON u.id = e.user_id
  LEFT JOIN training.assignment a ON a.id = e.assignment_id
  LEFT JOIN docs.document d ON d.id = a.document_id
  LEFT JOIN docs.document_version v ON v.id = a.version_id
  LEFT JOIN training.enrolment en ON en.id = e.enrolment_id
  LEFT JOIN training.course co ON co.id = en.course_id
 WHERE e.id = :check_id

-- name: create_retraining
INSERT INTO training.assignment (user_id, document_id, version_id, curriculum_id, source, due_date)
VALUES (:user_id, :document_id, :version_id, NULL, 'retraining', :due_date)
RETURNING id

-- name: record_effectiveness
UPDATE training.effectiveness_check
   SET status = :status, checked_by = :checked_by, observation = :observation, signature_id = :signature_id,
       retraining_id = :retraining_id, retraining_enrolment_id = :retraining_enrolment_id
 WHERE id = :check_id AND status = 'pending' AND row_version = :row_version
RETURNING id

-- name: people_directory
SELECT u.id, u.full_name, u.job_title, d.name AS department_name
  FROM core.app_user u LEFT JOIN core.department d ON d.id = u.department_id
 WHERE u.status = 'active'
 ORDER BY u.full_name
