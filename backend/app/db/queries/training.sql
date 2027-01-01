-- Training and personnel.

-- name: list_curricula
SELECT c.id, c.code, c.name, c.description, c.due_days, c.effectiveness_days, c.active, c.row_version, c.kind, c.objectives, c.refresher_months,
       (SELECT count(DISTINCT cp.user_id) FROM training.curriculum_person cp WHERE cp.curriculum_id = c.id) AS people,
       coalesce((SELECT json_agg(json_build_object('link_id', cr.id, 'role_id', r.id, 'role_name', r.name) ORDER BY r.name)
                   FROM training.curriculum_role cr JOIN core.role r ON r.id = cr.role_id
                  WHERE cr.curriculum_id = c.id AND cr.active), '[]'::json) AS roles,
       coalesce((SELECT json_agg(json_build_object('link_id', cd.id, 'document_id', d.id, 'number', d.number,
                                                   'title', d.title) ORDER BY d.number)
                   FROM training.curriculum_document cd JOIN docs.document d ON d.id = cd.document_id
                  WHERE cd.curriculum_id = c.id AND cd.active), '[]'::json) AS documents,
       coalesce((SELECT json_agg(json_build_object('link_id', ca.id, 'department_name', dep.name, 'job_title', ca.job_title) ORDER BY dep.name, ca.job_title)
                   FROM training.curriculum_audience ca LEFT JOIN core.department dep ON dep.id = ca.department_id
                  WHERE ca.curriculum_id = c.id AND ca.active), '[]'::json) AS audience,
       coalesce((SELECT json_agg(json_build_object('link_id', cc.id, 'code', cc.course_code, 'title', co.title, 'course_id', co.id) ORDER BY cc.course_code)
                   FROM training.curriculum_course cc LEFT JOIN training.course co ON co.code = cc.course_code AND co.status = 'approved'
                  WHERE cc.curriculum_id = c.id AND cc.active), '[]'::json) AS courses,
       coalesce((SELECT json_agg(json_build_object('link_id', ca.id, 'code', ca.activity_code, 'title', a.title, 'activity_id', a.id) ORDER BY ca.activity_code)
                   FROM training.curriculum_activity ca LEFT JOIN training.activity a ON a.code = ca.activity_code AND a.status = 'approved'
                  WHERE ca.curriculum_id = c.id AND ca.active), '[]'::json) AS activities
  FROM training.curriculum c ORDER BY c.code

-- name: create_curriculum
INSERT INTO training.curriculum (code, name, description, due_days, effectiveness_days)
VALUES (:code, :name, :description, :due_days, :effectiveness_days)
RETURNING id, row_version

-- name: add_curriculum_role
INSERT INTO training.curriculum_role (curriculum_id, role_id) VALUES (:curriculum_id, :role_id) RETURNING id

-- name: add_curriculum_document
INSERT INTO training.curriculum_document (curriculum_id, document_id) VALUES (:curriculum_id, :document_id) RETURNING id

-- name: end_curriculum_role
UPDATE training.curriculum_role SET active = false WHERE id = :link_id AND active RETURNING curriculum_id

-- name: end_curriculum_document
UPDATE training.curriculum_document SET active = false WHERE id = :link_id AND active RETURNING curriculum_id

-- Who follows a programme with this document and has not been trained on this version, or on an older one that needed no retraining since.
-- name: holders_for_document
SELECT cp.user_id, min(c.due_days) AS due_days, (array_agg(c.id ORDER BY c.due_days))[1] AS curriculum_id
  FROM training.curriculum_document cd
  JOIN training.curriculum c ON c.id = cd.curriculum_id AND c.active
  JOIN training.curriculum_person cp ON cp.curriculum_id = c.id
 WHERE cd.document_id = :document_id AND cd.active AND training.document_trained_at(cp.user_id, CAST(:version_id AS uuid)) IS NULL
 GROUP BY cp.user_id

-- name: effective_versions_for_user
SELECT v.id AS version_id, v.document_id, min(c.due_days) AS due_days,
       (array_agg(c.id ORDER BY c.due_days))[1] AS curriculum_id
  FROM training.curriculum_person cp
  JOIN training.curriculum c ON c.id = cp.curriculum_id
  JOIN training.curriculum_document cd ON cd.curriculum_id = c.id AND cd.active
  JOIN docs.document_version v ON v.document_id = cd.document_id AND v.status = 'effective'
 WHERE cp.user_id = :user_id AND training.document_trained_at(cp.user_id, v.id) IS NULL
 GROUP BY v.id, v.document_id

-- name: effective_version_of
SELECT id, document_id, version_no FROM docs.document_version WHERE document_id = :document_id AND status = 'effective'

-- name: create_assignment
INSERT INTO training.assignment (user_id, document_id, version_id, curriculum_id, source, due_date)
VALUES (:user_id, :document_id, :version_id, :curriculum_id, :source, :due_date)
ON CONFLICT (user_id, version_id) WHERE status <> 'cancelled' AND source IN ('curriculum', 'manual') DO NOTHING
RETURNING id

-- name: cancel_older_assignments
UPDATE training.assignment SET status = 'cancelled', cancelled_reason = :reason
 WHERE document_id = :document_id AND version_id <> :version_id AND status = 'assigned'
RETURNING id, user_id, source, source_ref, due_date

-- name: cancel_assignment
UPDATE training.assignment SET status = 'cancelled', cancelled_reason = :reason
 WHERE id = :assignment_id AND status = 'assigned' AND row_version = :row_version
RETURNING id

-- name: my_assignments
SELECT a.id, a.status, a.due_date, a.assigned_at, a.completed_at, a.score, a.row_version, a.source, a.source_ref,
       d.number, d.title, v.version_no, v.status AS version_status, v.effective_from, (SELECT string_agg(DISTINCT c.name, ', ') FROM training.curriculum c WHERE c.id = a.curriculum_id) AS programme, a.version_id, a.document_id,
       a.status = 'assigned' AND a.due_date < current_date AS overdue,
       (SELECT count(*) FROM training.question q WHERE q.version_id = a.version_id AND q.active) AS questions
  FROM training.assignment a
  JOIN docs.document d ON d.id = a.document_id
  JOIN docs.document_version v ON v.id = a.version_id
 WHERE a.user_id = :user_id AND (CAST(:include_done AS boolean) OR a.status = 'assigned')
 ORDER BY a.status, a.due_date

-- name: get_training_assignment
SELECT a.*, d.number, d.title AS document_title, v.version_no, v.title, v.body, v.change_summary,
       v.file_id, f.original_name AS file_name, f.content_type AS file_type, v.status AS version_status, v.effective_from, c.name AS programme,
       f.sha256 AS file_sha256
  FROM training.assignment a
  LEFT JOIN training.curriculum c ON c.id = a.curriculum_id
  JOIN docs.document d ON d.id = a.document_id
  JOIN docs.document_version v ON v.id = a.version_id
  LEFT JOIN core.file_object f ON f.id = v.file_id
 WHERE a.id = :assignment_id

-- name: questions_for_version
SELECT id, sort, text, options, correct FROM training.question
 WHERE version_id = :version_id AND active ORDER BY sort

-- name: add_question
INSERT INTO training.question (version_id, sort, text, options, correct)
VALUES (:version_id, :sort, :text, CAST(:options AS jsonb), :correct)
RETURNING id

-- name: retire_question
UPDATE training.question SET active = false WHERE id = :question_id AND active RETURNING id

-- name: next_question_sort
SELECT coalesce(max(sort), 0) + 1 AS n FROM training.question WHERE version_id = :version_id

-- name: add_attempt
INSERT INTO training.attempt (assignment_id, user_id, answers, score, pass_mark, passed)
VALUES (:assignment_id, :user_id, CAST(:answers AS jsonb), :score, :pass_mark, :passed)
RETURNING id

-- name: complete_assignment
UPDATE training.assignment SET status = 'completed', signature_id = :signature_id, score = :score
 WHERE id = :assignment_id AND status = 'assigned' AND row_version = :row_version
RETURNING completed_at

-- name: training_matrix
SELECT u.id AS user_id, u.full_name, d.id AS document_id, d.number, d.title, v.version_no, a.status, a.due_date,
       a.completed_at, a.status = 'assigned' AND a.due_date < current_date AS overdue
  FROM training.assignment a
  JOIN core.app_user u ON u.id = a.user_id
  JOIN docs.document d ON d.id = a.document_id
  JOIN docs.document_version v ON v.id = a.version_id
  LEFT JOIN training.profile pr ON pr.user_id = u.id
 WHERE a.status <> 'cancelled' AND v.status = 'effective' AND u.status <> 'disabled'
   AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id)
 ORDER BY u.full_name, d.number
