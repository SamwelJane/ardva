-- Training and personnel.

-- name: list_curricula
SELECT c.id, c.code, c.name, c.description, c.due_days, c.effectiveness_days, c.active, c.row_version,
       coalesce((SELECT json_agg(json_build_object('link_id', cr.id, 'role_id', r.id, 'role_name', r.name) ORDER BY r.name)
                   FROM training.curriculum_role cr JOIN core.role r ON r.id = cr.role_id
                  WHERE cr.curriculum_id = c.id AND cr.active), '[]'::json) AS roles,
       coalesce((SELECT json_agg(json_build_object('link_id', cd.id, 'document_id', d.id, 'number', d.number,
                                                   'title', d.title) ORDER BY d.number)
                   FROM training.curriculum_document cd JOIN docs.document d ON d.id = cd.document_id
                  WHERE cd.curriculum_id = c.id AND cd.active), '[]'::json) AS documents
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

-- name: holders_for_document
SELECT ra.user_id, min(c.due_days) AS due_days, (array_agg(c.id ORDER BY c.due_days))[1] AS curriculum_id
  FROM training.curriculum_document cd
  JOIN training.curriculum c ON c.id = cd.curriculum_id AND c.active
  JOIN training.curriculum_role cr ON cr.curriculum_id = c.id AND cr.active
  JOIN core.role_assignment ra ON ra.role_id = cr.role_id AND ra.active AND ra.valid_from <= current_date
       AND (ra.valid_to IS NULL OR ra.valid_to >= current_date)
  JOIN core.app_user u ON u.id = ra.user_id AND u.status <> 'disabled'
 WHERE cd.document_id = :document_id AND cd.active
 GROUP BY ra.user_id

-- name: effective_versions_for_user
SELECT v.id AS version_id, v.document_id, min(c.due_days) AS due_days,
       (array_agg(c.id ORDER BY c.due_days))[1] AS curriculum_id
  FROM core.role_assignment ra
  JOIN training.curriculum_role cr ON cr.role_id = ra.role_id AND cr.active
  JOIN training.curriculum c ON c.id = cr.curriculum_id AND c.active
  JOIN training.curriculum_document cd ON cd.curriculum_id = c.id AND cd.active
  JOIN docs.document_version v ON v.document_id = cd.document_id AND v.status = 'effective'
 WHERE ra.user_id = :user_id AND ra.active AND ra.valid_from <= current_date
   AND (ra.valid_to IS NULL OR ra.valid_to >= current_date)
 GROUP BY v.id, v.document_id

-- name: effective_version_of
SELECT id, document_id, version_no FROM docs.document_version WHERE document_id = :document_id AND status = 'effective'

-- name: create_assignment
INSERT INTO training.assignment (user_id, document_id, version_id, curriculum_id, source, due_date)
VALUES (:user_id, :document_id, :version_id, :curriculum_id, :source, :due_date)
ON CONFLICT (user_id, version_id) WHERE status <> 'cancelled' AND source <> 'retraining' DO NOTHING
RETURNING id

-- name: cancel_older_assignments
UPDATE training.assignment SET status = 'cancelled', cancelled_reason = :reason
 WHERE document_id = :document_id AND version_id <> :version_id AND status = 'assigned'
RETURNING id

-- name: cancel_assignment
UPDATE training.assignment SET status = 'cancelled', cancelled_reason = :reason
 WHERE id = :assignment_id AND status = 'assigned' AND row_version = :row_version
RETURNING id

-- name: my_assignments
SELECT a.id, a.status, a.due_date, a.assigned_at, a.completed_at, a.score, a.row_version, a.source,
       d.number, d.title, v.version_no, a.version_id, a.document_id,
       a.status = 'assigned' AND a.due_date < current_date AS overdue,
       (SELECT count(*) FROM training.question q WHERE q.version_id = a.version_id AND q.active) AS questions
  FROM training.assignment a
  JOIN docs.document d ON d.id = a.document_id
  JOIN docs.document_version v ON v.id = a.version_id
 WHERE a.user_id = :user_id AND (CAST(:include_done AS boolean) OR a.status = 'assigned')
 ORDER BY a.status, a.due_date

-- name: get_training_assignment
SELECT a.*, d.number, d.title AS document_title, v.version_no, v.title, v.body, v.change_summary,
       f.sha256 AS file_sha256
  FROM training.assignment a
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
 WHERE a.status <> 'cancelled' AND v.status = 'effective'
 ORDER BY u.full_name, d.number
