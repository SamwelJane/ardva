-- Training management: courses, sessions, enrolments, practical training, authorisations, exceptions, needs.
-- Lists about people take :departments (null: all) and :viewer_id: people of these departments, own reports, oneself.

-- ---- choices ----------------------------------------------------------------------------------------------------------
-- name: choose_courses
SELECT id, code AS value, code || ' ' || title || ' (v' || version_no || ')' AS label FROM training.course WHERE status = 'approved' ORDER BY code
-- name: choose_activities
SELECT id, code AS value, code || ' ' || title AS label FROM training.activity WHERE status = 'approved' ORDER BY code
-- name: choose_curricula
SELECT id, id::text AS value, code || ' ' || name AS label FROM training.curriculum WHERE active ORDER BY code
-- name: choose_training_people
SELECT u.id, u.id::text AS value, u.full_name || coalesce(', ' || u.job_title, '') || coalesce(' (' || d.name || ')', '') AS label
  FROM core.app_user u LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN training.profile pr ON pr.user_id = u.id
 WHERE u.status = 'active' AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id)
 ORDER BY u.full_name
-- name: choose_trainers
SELECT DISTINCT u.id, u.id::text AS value, u.full_name AS label FROM core.app_user u JOIN core.role_assignment ra ON ra.user_id = u.id AND ra.active
   AND ra.valid_from <= current_date AND coalesce(ra.valid_to >= current_date, true) JOIN core.role r ON r.id = ra.role_id AND r.active
 WHERE u.status = 'active' AND 'training.deliver' = ANY (r.permissions) ORDER BY 3
-- name: choose_training_documents
SELECT d.id, d.id::text AS value, d.number || ' ' || d.title AS label, d.department_id FROM docs.document d WHERE d.status = 'effective' AND docs.may_read(d.id, core.current_user_id(), NULL) ORDER BY d.number
-- name: choose_qualification_types
SELECT id, id::text AS value, code || ' ' || name AS label FROM training.qualification_type WHERE active ORDER BY code
-- name: choose_departments
SELECT id, id::text AS value, name AS label FROM core.department WHERE active ORDER BY name
-- name: choose_roles
SELECT id, id::text AS value, name AS label FROM core.role WHERE active ORDER BY name
-- name: choose_job_titles
SELECT DISTINCT lower(btrim(job_title)) AS id, min(btrim(job_title)) AS value, min(btrim(job_title)) AS label FROM core.app_user WHERE status <> 'disabled' AND btrim(coalesce(job_title, '')) <> '' GROUP BY lower(btrim(job_title)) ORDER BY 3

-- ---- the person --------------------------------------------------------------------------------------------------------
-- name: training_person
SELECT u.id, u.full_name, u.username, u.job_title, u.status, u.department_id, d.name AS department_name, si.name AS site_name, pr.id AS profile_id, pr.employee_no, pr.supervisor_id,
       s.full_name AS supervisor_name, pr.job_document_id, jd.number AS job_document_number, jd.title AS job_document_title, pr.responsibilities, pr.started_on, coalesce(pr.row_version, 0) AS row_version,
       coalesce((SELECT string_agg(DISTINCT r.name, ', ') FROM core.role_assignment ra JOIN core.role r ON r.id = ra.role_id WHERE ra.user_id = u.id AND ra.active
                   AND ra.valid_from <= current_date AND coalesce(ra.valid_to >= current_date, true) AND r.code <> 'staff'), '') AS roles
  FROM core.app_user u LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN core.site si ON si.id = d.site_id LEFT JOIN training.profile pr ON pr.user_id = u.id
  LEFT JOIN core.app_user s ON s.id = pr.supervisor_id LEFT JOIN docs.document jd ON jd.id = pr.job_document_id
 WHERE u.id = :user_id
-- name: training_reports_of
SELECT count(*) FROM training.profile pr JOIN core.app_user u ON u.id = pr.user_id WHERE pr.supervisor_id = :user_id AND u.status <> 'disabled'
-- name: save_training_profile
INSERT INTO training.profile (user_id, employee_no, supervisor_id, job_document_id, responsibilities, started_on)
VALUES (:user_id, :employee_no, :supervisor_id, :job_document_id, :responsibilities, :started_on)
ON CONFLICT (user_id) DO UPDATE SET employee_no = excluded.employee_no, supervisor_id = excluded.supervisor_id, job_document_id = excluded.job_document_id,
  responsibilities = excluded.responsibilities, started_on = excluded.started_on WHERE training.profile.row_version = :row_version
RETURNING row_version

-- What everybody in view must hold, and where they stand. The overview, people, matrix and reports all read this.
-- name: training_requirements
SELECT r.user_id, u.full_name, u.job_title, u.department_id, d.name AS department_name, si.name AS site_name, r.kind, r.document_id, r.course_code, r.ref, r.title, r.programmes, CAST(r.curricula AS text[]) AS curricula,
       coalesce(dc.doc_type, co.category) AS category, s.state, s.done_at, s.valid_until, s.due_date, s.open_id
  FROM training.requirement r JOIN core.app_user u ON u.id = r.user_id LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN core.site si ON si.id = d.site_id
  LEFT JOIN training.profile pr ON pr.user_id = u.id LEFT JOIN docs.document dc ON dc.id = r.document_id LEFT JOIN training.course co ON co.code = r.course_code AND co.status = 'approved'
 CROSS JOIN LATERAL training.requirement_state(r.user_id, r.document_id, r.course_code) s
 WHERE s.state <> 'none' AND (CAST(:user_id AS uuid) IS NULL OR r.user_id = CAST(:user_id AS uuid)) AND (NOT CAST(:team_only AS boolean) OR pr.supervisor_id = :viewer_id)
   AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id)
 ORDER BY u.full_name, r.kind DESC, r.ref
-- name: training_people
SELECT u.id, u.full_name, u.job_title, d.name AS department_name, s.full_name AS supervisor_name, pr.employee_no
  FROM core.app_user u LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN training.profile pr ON pr.user_id = u.id LEFT JOIN core.app_user s ON s.id = pr.supervisor_id
 WHERE u.status <> 'disabled' AND (NOT CAST(:team_only AS boolean) OR pr.supervisor_id = :viewer_id)
   AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id)
 ORDER BY u.full_name
-- People against activities: what a programme asks for, and whatever else somebody holds or is working on.
-- name: training_competence
SELECT u.id AS user_id, u.full_name, d.name AS department_name, a.id AS activity_id, a.code, a.title, a.risk, a.operation, n.required, s.state, s.valid_until, s.why, s.authorisation_id
  FROM core.app_user u CROSS JOIN training.activity a LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN training.profile pr ON pr.user_id = u.id
 CROSS JOIN LATERAL (SELECT EXISTS (SELECT 1 FROM training.curriculum_activity ca JOIN training.curriculum_person cp ON cp.curriculum_id = ca.curriculum_id AND cp.user_id = u.id
                                     WHERE ca.active AND ca.activity_code = a.code) AS required) n
 CROSS JOIN LATERAL training.activity_state(u.id, a.code) s
 WHERE a.status = 'approved' AND u.status <> 'disabled' AND (n.required OR s.state <> 'not_authorised') AND (CAST(:user_id AS uuid) IS NULL OR u.id = CAST(:user_id AS uuid))
   AND (NOT CAST(:team_only AS boolean) OR pr.supervisor_id = :viewer_id)
   AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id)
 ORDER BY u.full_name, a.code
-- name: training_history
SELECT * FROM (
  SELECT 'document' AS kind, a.id, d.number AS ref, d.title, v.version_no, a.status, a.source, a.source_ref, a.assigned_at, a.due_date, a.completed_at, a.score, NULL::text AS certificate_no, a.cancelled_reason
    FROM training.assignment a JOIN docs.document d ON d.id = a.document_id JOIN docs.document_version v ON v.id = a.version_id WHERE a.user_id = :user_id
  UNION ALL
  SELECT 'course', e.id, c.code, c.title, c.version_no, e.status, e.source, e.source_ref, e.assigned_at, e.due_date, e.completed_at, e.score, e.certificate_no, e.cancelled_reason
    FROM training.enrolment e JOIN training.course c ON c.id = e.course_id WHERE e.user_id = :user_id) h
 ORDER BY coalesce(completed_at, assigned_at) DESC LIMIT 1000

-- ---- courses -------------------------------------------------------------------------------------------------------------
-- name: list_courses
SELECT c.id, c.number, c.code, c.version_no, c.title, c.category, c.format, c.status, c.refresher_months, a.full_name AS author_name,
       (SELECT count(*) FROM training.enrolment e WHERE e.course_id = c.id AND e.status = 'assigned') AS open_people, (SELECT count(*) FROM training.enrolment e WHERE e.course_id = c.id AND e.status = 'completed') AS completed_people
  FROM training.course c JOIN core.app_user a ON a.id = c.author_id
 WHERE (NOT CAST(:open_only AS boolean) OR c.status IN ('draft', 'submitted')) AND (CAST(:search AS text) IS NULL OR c.code ILIKE '%' || CAST(:search AS text) || '%' OR c.title ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY c.code, c.version_no DESC LIMIT 500
-- name: get_course
SELECT c.*, a.full_name AS author_name, p.full_name AS approved_by_name, array_to_string(c.prerequisites, ', ') AS prerequisites_text,
       (SELECT count(*) FROM training.enrolment e WHERE e.course_id = c.id AND e.status = 'assigned') AS open_people, (SELECT count(*) FROM training.enrolment e WHERE e.course_id = c.id AND e.status = 'completed') AS completed_people,
       (SELECT count(*) FROM training.course_attempt t JOIN training.enrolment e ON e.id = t.enrolment_id WHERE e.course_id = c.id AND t.status = 'marked' AND t.attempt_no = 1) AS first_attempts,
       (SELECT count(*) FROM training.course_attempt t JOIN training.enrolment e ON e.id = t.enrolment_id WHERE e.course_id = c.id AND t.status = 'marked' AND t.attempt_no = 1 AND t.passed) AS first_passed,
       (SELECT round(avg(sp.feedback_score), 1) FROM training.session_person sp JOIN training.session s ON s.id = sp.session_id WHERE s.course_id = c.id) AS feedback
  FROM training.course c JOIN core.app_user a ON a.id = c.author_id LEFT JOIN core.app_user p ON p.id = c.approved_by WHERE c.id = :record_id
-- name: course_by_code
SELECT * FROM training.course WHERE code = :code AND status = 'approved'
-- name: course_code_taken
SELECT EXISTS (SELECT 1 FROM training.course WHERE code = :code)
-- name: course_draft_open
SELECT EXISTS (SELECT 1 FROM training.course WHERE code = :code AND status IN ('draft', 'submitted'))
-- name: create_course
INSERT INTO training.course (code, version_no, title, category, format, objectives, duration_minutes, pass_mark, questions_drawn, max_attempts, due_days, refresher_months, effectiveness_days,
                             effectiveness_criteria, prerequisites, retrain, change_note, author_id)
VALUES (:code, :version_no, :title, :category, :format, :objectives, :duration_minutes, :pass_mark, :questions_drawn, :max_attempts, :due_days, :refresher_months, :effectiveness_days,
        :effectiveness_criteria, CAST(:prerequisites AS text[]), :retrain, :change_note, :author_id)
RETURNING id, number, row_version
-- name: next_course_version
SELECT max(version_no) + 1 FROM training.course WHERE code = :code
-- name: update_course
UPDATE training.course SET title = :title, category = :category, format = :format, objectives = :objectives, duration_minutes = :duration_minutes, pass_mark = :pass_mark, questions_drawn = :questions_drawn,
       max_attempts = :max_attempts, due_days = :due_days, refresher_months = :refresher_months, effectiveness_days = :effectiveness_days, effectiveness_criteria = :effectiveness_criteria,
       prerequisites = CAST(:prerequisites AS text[])
 WHERE id = :record_id AND row_version = :row_version RETURNING row_version
-- name: set_course_status
UPDATE training.course SET status = :status, status_reason = :reason WHERE id = :record_id AND row_version = :row_version RETURNING row_version
-- name: approve_course
UPDATE training.course SET status = 'approved', approved_by = :user_id, signature_id = :signature_id WHERE id = :record_id AND row_version = :row_version AND status = 'submitted' RETURNING row_version
-- name: supersede_course
UPDATE training.course SET status = 'superseded' WHERE code = :code AND status = 'approved' RETURNING id
-- name: course_items
SELECT i.id, i.sort, i.kind, i.title, i.body, i.url, i.document_id, i.file_id, d.number AS document_number, d.title AS document_title, v.id AS version_id, v.version_no, v.file_id AS version_file_id, vf.original_name AS version_file_name,
       f.original_name AS file_name, f.content_type AS file_type
  FROM training.course_item i LEFT JOIN docs.document d ON d.id = i.document_id LEFT JOIN docs.document_version v ON v.document_id = d.id AND v.status = 'effective'
  LEFT JOIN core.file_object vf ON vf.id = v.file_id LEFT JOIN core.file_object f ON f.id = i.file_id
 WHERE i.course_id = :record_id AND i.active ORDER BY i.sort
-- name: course_item_text
SELECT v.body, v.title, v.version_no, d.number FROM training.course_item i JOIN docs.document d ON d.id = i.document_id JOIN docs.document_version v ON v.document_id = d.id AND v.status = 'effective' WHERE i.id = :child_id
-- name: add_course_item
INSERT INTO training.course_item (course_id, sort, kind, title, body, url, document_id, file_id)
SELECT :record_id, coalesce(max(sort), 0) + 1, :kind, :title, :body, :url, :document_id, :file_id FROM training.course_item WHERE course_id = :record_id RETURNING id
-- name: remove_course_item
UPDATE training.course_item SET active = false WHERE id = :child_id AND course_id = :record_id AND active RETURNING id
-- name: course_questions
SELECT id, sort, kind, text, options, correct, guidance, points FROM training.course_question WHERE course_id = :record_id AND active ORDER BY sort
-- name: add_course_question
INSERT INTO training.course_question (course_id, sort, kind, text, options, correct, guidance, points)
SELECT :record_id, coalesce(max(sort), 0) + 1, :kind, :text, CAST(:options AS jsonb), :correct, :guidance, :points FROM training.course_question WHERE course_id = :record_id RETURNING id
-- name: remove_course_question
UPDATE training.course_question SET active = false WHERE id = :child_id AND course_id = :record_id AND active RETURNING id
-- name: copy_course_items
INSERT INTO training.course_item (course_id, sort, kind, title, body, url, document_id, file_id) SELECT :new_id, sort, kind, title, body, url, document_id, file_id FROM training.course_item WHERE course_id = :record_id AND active RETURNING id
-- name: copy_course_questions
INSERT INTO training.course_question (course_id, sort, kind, text, options, correct, guidance, points) SELECT :new_id, sort, kind, text, options, correct, guidance, points FROM training.course_question WHERE course_id = :record_id AND active RETURNING id
-- name: course_used_in
SELECT c.id, c.code, c.name FROM training.curriculum_course cc JOIN training.curriculum c ON c.id = cc.curriculum_id AND c.active WHERE cc.course_code = :code AND cc.active ORDER BY c.code
-- name: course_people
SELECT e.id, e.user_id, u.full_name, e.source, e.due_date, e.status, e.completed_at, e.score, e.certificate_no, e.status = 'assigned' AND e.due_date < current_date AS overdue
  FROM training.enrolment e JOIN core.app_user u ON u.id = e.user_id LEFT JOIN training.profile pr ON pr.user_id = u.id WHERE e.course_id = :record_id AND e.status <> 'cancelled'
   AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id)
 ORDER BY e.status, e.due_date DESC, u.full_name LIMIT 500

-- ---- enrolments and attempts ---------------------------------------------------------------------------------------------
-- name: create_enrolment
INSERT INTO training.enrolment (user_id, course_id, curriculum_id, source, source_ref, due_date) VALUES (:user_id, :course_id, :curriculum_id, :source, :source_ref, :due_date)
ON CONFLICT (user_id, course_id) WHERE status = 'assigned' DO NOTHING RETURNING id
-- name: get_enrolment
SELECT e.*, c.code, c.version_no, c.title, c.category, c.format, c.objectives, c.duration_minutes, c.pass_mark, c.questions_drawn, c.max_attempts, c.prerequisites, c.refresher_months, c.effectiveness_days, c.effectiveness_criteria,
       u.full_name, u.department_id, pr.supervisor_id, cu.name AS programme, training.needs_session(c.format) AS needs_session, training.attended(e.id) AS attended
  FROM training.enrolment e JOIN training.course c ON c.id = e.course_id JOIN core.app_user u ON u.id = e.user_id LEFT JOIN training.profile pr ON pr.user_id = u.id LEFT JOIN training.curriculum cu ON cu.id = e.curriculum_id
 WHERE e.id = :enrolment_id
-- name: my_enrolments
SELECT e.id, e.due_date, e.source, e.source_ref, e.status, e.row_version, e.certificate_no, e.completed_at, e.score, c.code, c.title, c.format, c.duration_minutes, c.version_no, cu.name AS programme, e.status = 'assigned' AND e.due_date < current_date AS overdue,
       training.needs_session(c.format) AS needs_session, training.attended(e.id) AS attended,
       (SELECT count(*) FROM training.course_question q WHERE q.course_id = c.id AND q.active) AS questions, EXISTS (SELECT 1 FROM training.course_attempt a WHERE a.enrolment_id = e.id AND a.status = 'to_mark') AS to_mark,
       EXISTS (SELECT 1 FROM training.course_attempt a WHERE a.enrolment_id = e.id AND a.status = 'marked' AND a.passed) AS passed,
       (SELECT min(s.starts_at) FROM training.session s JOIN training.session_person sp ON sp.session_id = s.id AND sp.user_id = e.user_id AND sp.status = 'invited' WHERE s.course_id = c.id AND s.status = 'planned') AS session_at
  FROM training.enrolment e JOIN training.course c ON c.id = e.course_id LEFT JOIN training.curriculum cu ON cu.id = e.curriculum_id
 WHERE e.user_id = :user_id AND (CAST(:include_done AS boolean) OR e.status = 'assigned') AND e.status <> 'cancelled' ORDER BY e.status, e.due_date
-- name: enrolment_attempts
SELECT a.*, m.full_name AS marked_by_name FROM training.course_attempt a LEFT JOIN core.app_user m ON m.id = a.marked_by WHERE a.enrolment_id = :enrolment_id ORDER BY a.attempt_no
-- name: enrolment_sessions
SELECT s.id, s.number, s.place, s.starts_at, s.ends_at, s.status, t.full_name AS trainer_name, sp.status AS attendance, sp.id AS person_id, sp.feedback_score
  FROM training.session s JOIN core.app_user t ON t.id = s.trainer_id LEFT JOIN training.session_person sp ON sp.session_id = s.id AND sp.user_id = :user_id
 WHERE s.course_id = :course_id AND (sp.id IS NOT NULL OR (s.status = 'planned' AND s.starts_at > now())) ORDER BY s.starts_at DESC LIMIT 20
-- name: start_course_attempt
INSERT INTO training.course_attempt (enrolment_id, user_id, attempt_no, questions, pass_mark) VALUES (:enrolment_id, :user_id, 1, CAST(:questions AS uuid[]), 1) RETURNING id
-- name: get_course_attempt
SELECT a.*, e.course_id, u.full_name, u.department_id, pr.supervisor_id, c.code, c.title FROM training.course_attempt a JOIN training.enrolment e ON e.id = a.enrolment_id JOIN training.course c ON c.id = e.course_id
  JOIN core.app_user u ON u.id = a.user_id LEFT JOIN training.profile pr ON pr.user_id = u.id WHERE a.id = :attempt_id
-- name: submit_course_attempt
UPDATE training.course_attempt SET status = 'to_mark', answers = CAST(:answers AS jsonb) WHERE id = :attempt_id AND status = 'started' AND user_id = :user_id RETURNING status, score, passed
-- name: mark_course_attempt
UPDATE training.course_attempt SET status = 'marked', marks = marks || CAST(:marks AS jsonb), marked_by = :user_id, mark_note = :note WHERE id = :attempt_id AND status = 'to_mark' AND row_version = :row_version RETURNING score, passed
-- name: void_course_attempt
UPDATE training.course_attempt SET status = 'void', voided_by = :user_id, void_reason = :reason WHERE id = :attempt_id AND status <> 'void' AND row_version = :row_version RETURNING id
-- name: attempts_to_mark
SELECT a.id, a.enrolment_id, a.attempt_no, a.submitted_at, a.row_version, u.full_name, c.code, c.title FROM training.course_attempt a JOIN training.enrolment e ON e.id = a.enrolment_id JOIN training.course c ON c.id = e.course_id
  JOIN core.app_user u ON u.id = a.user_id WHERE a.status = 'to_mark' AND a.user_id <> :user_id ORDER BY a.submitted_at
-- name: complete_enrolment
UPDATE training.enrolment SET status = 'completed', signature_id = :signature_id, certificate_no = :certificate_no WHERE id = :enrolment_id AND status = 'assigned' AND row_version = :row_version RETURNING completed_at
-- name: cancel_enrolment
UPDATE training.enrolment SET status = 'cancelled', cancelled_reason = :reason WHERE id = :enrolment_id AND status = 'assigned' AND row_version = :row_version RETURNING row_version
-- name: extra_attempt
UPDATE training.enrolment SET extra_attempts = extra_attempts + 1 WHERE id = :enrolment_id AND status = 'assigned' AND row_version = :row_version RETURNING row_version
-- name: cancel_course_enrolments
UPDATE training.enrolment e SET status = 'cancelled', cancelled_reason = :reason FROM training.course c WHERE c.id = e.course_id AND c.code = :code AND e.status = 'assigned' RETURNING e.user_id, e.curriculum_id, e.source, e.source_ref, e.due_date
-- name: course_holders
SELECT cp.user_id, (array_agg(c.id ORDER BY c.code))[1] AS curriculum_id FROM training.curriculum_course cc JOIN training.curriculum c ON c.id = cc.curriculum_id AND c.active JOIN training.curriculum_person cp ON cp.curriculum_id = c.id
 WHERE cc.course_code = :code AND cc.active AND training.course_trained_at(cp.user_id, CAST(:code AS text)) IS NULL GROUP BY cp.user_id
-- name: course_state_of
SELECT state FROM training.course_state(CAST(:user_id AS uuid), CAST(:code AS text))
-- name: certificate_by_no
SELECT e.certificate_no, u.full_name, c.code, c.title, c.version_no, e.completed_at, e.score, c.refresher_months, (e.completed_at::date + make_interval(months => c.refresher_months))::date AS valid_until,
       (SELECT s.valid_until IS NULL OR s.valid_until >= current_date FROM training.course_state(e.user_id, c.code) s) AS current
  FROM training.enrolment e JOIN training.course c ON c.id = e.course_id JOIN core.app_user u ON u.id = e.user_id WHERE e.certificate_no = :number

-- ---- sessions ----------------------------------------------------------------------------------------------------------------
-- name: list_sessions
SELECT s.id, s.number, c.code AS course_code, c.title AS course_title, s.starts_at, s.place, t.full_name AS trainer_name, s.capacity, s.status, (SELECT count(*) FROM training.session_person p WHERE p.session_id = s.id AND p.status <> 'withdrawn') AS people
  FROM training.session s JOIN training.course c ON c.id = s.course_id JOIN core.app_user t ON t.id = s.trainer_id
 WHERE (NOT CAST(:open_only AS boolean) OR s.status = 'planned') AND (CAST(:search AS text) IS NULL OR s.number ILIKE '%' || CAST(:search AS text) || '%' OR c.title ILIKE '%' || CAST(:search AS text) || '%' OR c.code ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY s.starts_at DESC LIMIT 500
-- name: get_session_record
SELECT s.*, c.code AS course_code, c.version_no AS course_version, c.title AS course_title, c.format, t.full_name AS trainer_name, b.full_name AS created_by_name, s.starts_at <= now() AS started,
       (SELECT count(*) FROM training.session_person p WHERE p.session_id = s.id AND p.status <> 'withdrawn') AS people, (SELECT count(*) FROM training.session_person p WHERE p.session_id = s.id AND p.status = 'attended') AS present,
       (SELECT round(avg(p.feedback_score), 1) FROM training.session_person p WHERE p.session_id = s.id) AS feedback
  FROM training.session s JOIN training.course c ON c.id = s.course_id JOIN core.app_user t ON t.id = s.trainer_id JOIN core.app_user b ON b.id = s.created_by WHERE s.id = :record_id
-- name: session_people
SELECT sp.id, sp.user_id, u.full_name, d.name AS department_name, sp.status, sp.note, sp.feedback_score, sp.feedback_text, e.id AS enrolment_id, e.status AS enrolment_status
  FROM training.session_person sp JOIN core.app_user u ON u.id = sp.user_id LEFT JOIN core.department d ON d.id = u.department_id JOIN training.session s ON s.id = sp.session_id
  LEFT JOIN LATERAL (SELECT x.id, x.status FROM training.enrolment x WHERE x.user_id = sp.user_id AND x.course_id = s.course_id AND x.status <> 'cancelled' ORDER BY x.assigned_at DESC LIMIT 1) e ON true
 WHERE sp.session_id = :record_id ORDER BY sp.status = 'withdrawn', u.full_name
-- name: create_training_session
INSERT INTO training.session (number, course_id, place, starts_at, ends_at, trainer_id, capacity, notes, created_by) VALUES (:number, :course_id, :place, :starts_at, :ends_at, :trainer_id, :capacity, :notes, :user_id) RETURNING id, number, row_version
-- name: update_training_session
UPDATE training.session SET place = :place, starts_at = :starts_at, ends_at = :ends_at, trainer_id = :trainer_id, capacity = :capacity, status_reason = :reason WHERE id = :record_id AND row_version = :row_version AND status = 'planned' RETURNING row_version
-- name: add_session_person
INSERT INTO training.session_person (session_id, user_id) VALUES (:record_id, :user_id)
ON CONFLICT (session_id, user_id) DO UPDATE SET status = 'invited', note = NULL WHERE training.session_person.status = 'withdrawn' RETURNING id
-- name: set_session_person
UPDATE training.session_person SET status = :status, note = :note WHERE id = :child_id AND session_id = :record_id RETURNING id
-- name: hold_training_session
UPDATE training.session SET status = 'held', held_by = :user_id, signature_id = :signature_id WHERE id = :record_id AND row_version = :row_version AND status = 'planned' RETURNING row_version
-- name: cancel_training_session
UPDATE training.session SET status = 'cancelled', status_reason = :reason WHERE id = :record_id AND row_version = :row_version AND status = 'planned' RETURNING row_version
-- name: session_feedback
UPDATE training.session_person SET feedback_score = :score, feedback_text = :text WHERE session_id = :record_id AND user_id = :user_id AND feedback_score IS NULL RETURNING id

-- ---- activities ----------------------------------------------------------------------------------------------------------------
-- name: list_activities
SELECT a.id, a.number, a.code, a.version_no, a.title, a.category, a.risk, d.name AS department_name, a.status, a.operation, a.scope_ref,
       (SELECT count(*) FROM training.authorisation z JOIN training.activity x ON x.id = z.activity_id WHERE x.code = a.code AND z.status = 'active' AND z.valid_until >= current_date) AS authorised
  FROM training.activity a LEFT JOIN core.department d ON d.id = a.department_id
 WHERE (NOT CAST(:open_only AS boolean) OR a.status IN ('draft', 'submitted')) AND (CAST(:search AS text) IS NULL OR a.code ILIKE '%' || CAST(:search AS text) || '%' OR a.title ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY a.code, a.version_no DESC LIMIT 500
-- name: get_activity
SELECT a.*, d.name AS department_name, w.full_name AS author_name, p.full_name AS approved_by_name,
       (SELECT count(*) FROM training.authorisation z JOIN training.activity x ON x.id = z.activity_id WHERE x.code = a.code AND z.status = 'active' AND z.valid_until >= current_date) AS authorised
  FROM training.activity a LEFT JOIN core.department d ON d.id = a.department_id JOIN core.app_user w ON w.id = a.author_id LEFT JOIN core.app_user p ON p.id = a.approved_by WHERE a.id = :record_id
-- name: activity_by_code
SELECT * FROM training.activity WHERE code = :code AND status = 'approved'
-- name: activity_code_taken
SELECT EXISTS (SELECT 1 FROM training.activity WHERE code = :code)
-- name: activity_draft_open
SELECT EXISTS (SELECT 1 FROM training.activity WHERE code = :code AND status IN ('draft', 'submitted'))
-- name: next_activity_version
SELECT max(version_no) + 1 FROM training.activity WHERE code = :code
-- name: create_activity
INSERT INTO training.activity (code, version_no, title, category, department_id, risk, description, checklist, criteria, min_runs, valid_months, operation, scope_ref, reassess, change_note, author_id)
VALUES (:code, :version_no, :title, :category, :department_id, :risk, :description, CAST(:checklist AS jsonb), :criteria, :min_runs, :valid_months, :operation, :scope_ref, :reassess, :change_note, :author_id) RETURNING id, number, row_version
-- name: update_activity
UPDATE training.activity SET title = :title, category = :category, department_id = :department_id, risk = :risk, description = :description, checklist = CAST(:checklist AS jsonb), criteria = :criteria, min_runs = :min_runs,
       valid_months = :valid_months, operation = :operation, scope_ref = :scope_ref WHERE id = :record_id AND row_version = :row_version RETURNING row_version
-- name: set_activity_status
UPDATE training.activity SET status = :status, status_reason = :reason WHERE id = :record_id AND row_version = :row_version RETURNING row_version
-- name: approve_activity
UPDATE training.activity SET status = 'approved', approved_by = :user_id, signature_id = :signature_id WHERE id = :record_id AND row_version = :row_version AND status = 'submitted' RETURNING row_version
-- name: supersede_activity
UPDATE training.activity SET status = 'superseded' WHERE code = :code AND status = 'approved' RETURNING id
-- name: activity_need_list
SELECT n.id, CASE WHEN n.document_id IS NOT NULL THEN 'document' WHEN n.course_code IS NOT NULL THEN 'course' ELSE 'qualification' END AS kind, coalesce(d.number, n.course_code, t.code) AS ref, coalesce(d.title, c.title, t.name) AS title, n.document_id, c.id AS course_id
  FROM training.activity_need n LEFT JOIN docs.document d ON d.id = n.document_id LEFT JOIN training.course c ON c.code = n.course_code AND c.status = 'approved' LEFT JOIN training.qualification_type t ON t.id = n.type_id
 WHERE n.activity_id = :record_id AND n.active ORDER BY 2, 3
-- name: add_activity_need
INSERT INTO training.activity_need (activity_id, document_id, course_code, type_id) VALUES (:record_id, :document_id, :course_code, :type_id) RETURNING id
-- name: remove_activity_need
UPDATE training.activity_need SET active = false WHERE id = :child_id AND activity_id = :record_id AND active RETURNING id
-- name: copy_activity_needs
INSERT INTO training.activity_need (activity_id, document_id, course_code, type_id) SELECT :new_id, document_id, course_code, type_id FROM training.activity_need WHERE activity_id = :record_id AND active RETURNING id
-- name: activity_people
SELECT u.id AS user_id, u.full_name, d.name AS department_name, s.state, s.valid_until, s.why, s.authorisation_id
  FROM core.app_user u LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN training.profile pr ON pr.user_id = u.id CROSS JOIN LATERAL training.activity_state(u.id, CAST(:code AS text)) s
 WHERE u.status <> 'disabled' AND s.state <> 'not_authorised' AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id) ORDER BY u.full_name
-- name: activity_needs_of
SELECT * FROM training.activity_needs(CAST(:user_id AS uuid), CAST(:activity_id AS uuid)) ORDER BY kind, ref

-- ---- practical training ------------------------------------------------------------------------------------------------------------
-- name: list_practicals
SELECT p.id, p.number, a.code AS activity_code, a.title AS activity_title, a.risk, u.full_name AS person_name, t.full_name AS trainer_name, p.due_date, p.status, (SELECT count(*) FROM training.practical_run r WHERE r.practical_id = p.id) AS runs, a.min_runs,
       p.status IN ('open', 'ready') AND p.due_date < current_date AS overdue
  FROM training.practical p JOIN training.activity a ON a.id = p.activity_id JOIN core.app_user u ON u.id = p.user_id JOIN core.app_user t ON t.id = p.trainer_id LEFT JOIN training.profile pr ON pr.user_id = u.id
 WHERE (NOT CAST(:open_only AS boolean) OR p.status IN ('open', 'ready')) AND (CAST(:search AS text) IS NULL OR p.number ILIKE '%' || CAST(:search AS text) || '%' OR a.code ILIKE '%' || CAST(:search AS text) || '%' OR a.title ILIKE '%' || CAST(:search AS text) || '%' OR u.full_name ILIKE '%' || CAST(:search AS text) || '%')
   AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id OR p.trainer_id = :viewer_id) ORDER BY p.opened_at DESC LIMIT 500
-- name: get_practical
SELECT p.*, a.code AS activity_code, a.number AS activity_number, a.title AS activity_title, a.risk, a.checklist, a.criteria, a.min_runs, a.valid_months, u.full_name AS person_name, u.department_id, pr.supervisor_id, t.full_name AS trainer_name, s.full_name AS assessor_name,
       (SELECT count(*) FROM training.practical_run r WHERE r.practical_id = p.id) AS runs, (p.assessed_at::date + make_interval(months => a.valid_months))::date AS latest_end,
       (SELECT z.id FROM training.authorisation z WHERE z.practical_id = p.id ORDER BY z.granted_at DESC LIMIT 1) AS authorisation_id, (SELECT z.number FROM training.authorisation z WHERE z.practical_id = p.id ORDER BY z.granted_at DESC LIMIT 1) AS authorisation_number
  FROM training.practical p JOIN training.activity a ON a.id = p.activity_id JOIN core.app_user u ON u.id = p.user_id JOIN core.app_user t ON t.id = p.trainer_id LEFT JOIN core.app_user s ON s.id = p.assessor_id LEFT JOIN training.profile pr ON pr.user_id = u.id
 WHERE p.id = :record_id
-- name: practical_runs
SELECT r.id, r.done_on, r.reference, r.note, r.trainer_authorised, r.recorded_at, r.recorded_by, u.full_name AS recorded_by_name FROM training.practical_run r JOIN core.app_user u ON u.id = r.recorded_by WHERE r.practical_id = :record_id ORDER BY r.done_on, r.recorded_at
-- name: create_practical
INSERT INTO training.practical (number, activity_id, user_id, trainer_id, due_date, opened_by) VALUES (:number, :activity_id, :user_id, :trainer_id, :due_date, :opened_by) RETURNING id, number, row_version
-- name: add_practical_run
INSERT INTO training.practical_run (practical_id, done_on, reference, note, recorded_by) VALUES (:record_id, :done_on, :reference, :note, :user_id) RETURNING id
-- name: practical_ready
UPDATE training.practical SET status = 'ready', trainee_signature = :signature_id WHERE id = :record_id AND row_version = :row_version AND status = 'open' RETURNING row_version
-- name: practical_back
UPDATE training.practical SET status = 'open', status_reason = :reason WHERE id = :record_id AND row_version = :row_version AND status = 'ready' RETURNING row_version
-- name: practical_trainer
UPDATE training.practical SET trainer_id = :trainer_id, due_date = :due_date WHERE id = :record_id AND row_version = :row_version AND status IN ('open', 'ready') RETURNING row_version
-- name: practical_cancel
UPDATE training.practical SET status = 'cancelled', status_reason = :reason WHERE id = :record_id AND row_version = :row_version AND status IN ('open', 'ready') RETURNING row_version
-- name: practical_assess
UPDATE training.practical SET status = :status, assessor_id = :user_id, results = CAST(:results AS jsonb), outcome_note = :note, signature_id = :signature_id WHERE id = :record_id AND row_version = :row_version AND status = 'ready' RETURNING row_version

-- ---- authorisations ------------------------------------------------------------------------------------------------------------------
-- name: list_authorisations
SELECT z.id, z.number, a.code AS activity_code, a.title AS activity_title, a.risk, u.full_name AS person_name, d.name AS department_name, z.valid_until, z.status, z.status = 'active' AND z.valid_until < current_date AS expired,
       z.status = 'active' AND z.valid_until BETWEEN current_date AND current_date + 30 AS expiring
  FROM training.authorisation z JOIN training.activity a ON a.id = z.activity_id JOIN core.app_user u ON u.id = z.user_id LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN training.profile pr ON pr.user_id = u.id
 WHERE (NOT CAST(:open_only AS boolean) OR z.status IN ('active', 'suspended')) AND (CAST(:search AS text) IS NULL OR z.number ILIKE '%' || CAST(:search AS text) || '%' OR a.code ILIKE '%' || CAST(:search AS text) || '%' OR a.title ILIKE '%' || CAST(:search AS text) || '%' OR u.full_name ILIKE '%' || CAST(:search AS text) || '%')
   AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id) ORDER BY z.granted_at DESC LIMIT 500
-- name: get_authorisation
SELECT z.*, a.code AS activity_code, a.number AS activity_number, a.title AS activity_title, a.risk, a.operation, a.scope_ref, u.full_name AS person_name, u.department_id, pr.supervisor_id, g.full_name AS granted_by_name, c.full_name AS status_by_name,
       p.number AS practical_number, p.assessed_at, s.full_name AS assessor_name, (SELECT x.state FROM training.activity_state(z.user_id, a.code) x) AS state_now, (SELECT x.why FROM training.activity_state(z.user_id, a.code) x) AS why
  FROM training.authorisation z JOIN training.activity a ON a.id = z.activity_id JOIN core.app_user u ON u.id = z.user_id JOIN core.app_user g ON g.id = z.granted_by JOIN training.practical p ON p.id = z.practical_id LEFT JOIN core.app_user s ON s.id = p.assessor_id
  LEFT JOIN core.app_user c ON c.id = z.status_by LEFT JOIN training.profile pr ON pr.user_id = u.id WHERE z.id = :record_id
-- name: supersede_authorisation
UPDATE training.authorisation z SET status = 'superseded', status_reason = 'Authorised again', status_by = :granted_by FROM training.activity a WHERE a.id = z.activity_id AND a.code = :code AND z.user_id = :user_id AND z.status IN ('active', 'suspended') RETURNING z.id
-- name: create_authorisation
INSERT INTO training.authorisation (id, number, user_id, activity_id, practical_id, conditions, valid_until, granted_by, signature_id) VALUES (:id, :number, :user_id, :activity_id, :practical_id, :conditions, :valid_until, :granted_by, :signature_id) RETURNING id, number
-- name: set_authorisation_status
UPDATE training.authorisation SET status = :status, status_reason = :reason, status_by = :user_id, restored_signature = coalesce(:signature_id, restored_signature) WHERE id = :record_id AND row_version = :row_version RETURNING row_version
-- name: suspended_authorisation
SELECT z.number FROM training.authorisation z JOIN training.activity a ON a.id = z.activity_id WHERE z.user_id = :user_id AND a.code = :code AND z.status = 'suspended' LIMIT 1

-- ---- exceptions -------------------------------------------------------------------------------------------------------------------------
-- name: list_waivers
SELECT w.id, w.number, w.kind, u.full_name AS person_name, coalesce(d.number, w.course_code) AS ref, coalesce(d.title, c.title) AS title, w.valid_until, w.status, r.full_name AS requested_by_name
  FROM training.waiver w JOIN core.app_user u ON u.id = w.user_id JOIN core.app_user r ON r.id = w.requested_by LEFT JOIN docs.document d ON d.id = w.document_id LEFT JOIN training.course c ON c.code = w.course_code AND c.status = 'approved' LEFT JOIN training.profile pr ON pr.user_id = u.id
 WHERE (NOT CAST(:open_only AS boolean) OR w.status = 'proposed') AND (CAST(:search AS text) IS NULL OR w.number ILIKE '%' || CAST(:search AS text) || '%' OR u.full_name ILIKE '%' || CAST(:search AS text) || '%')
   AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id) ORDER BY w.requested_at DESC LIMIT 500
-- name: get_waiver
SELECT w.*, u.full_name AS person_name, u.department_id, pr.supervisor_id, coalesce(d.number, w.course_code) AS ref, coalesce(d.title, c.title) AS title, r.full_name AS requested_by_name, x.full_name AS decided_by_name, f.original_name AS file_name,
       (SELECT s.due_date FROM training.requirement_state(w.user_id, w.document_id, w.course_code) s) AS due_date
  FROM training.waiver w JOIN core.app_user u ON u.id = w.user_id JOIN core.app_user r ON r.id = w.requested_by LEFT JOIN core.app_user x ON x.id = w.decided_by LEFT JOIN docs.document d ON d.id = w.document_id
  LEFT JOIN training.course c ON c.code = w.course_code AND c.status = 'approved' LEFT JOIN core.file_object f ON f.id = w.file_id LEFT JOIN training.profile pr ON pr.user_id = u.id WHERE w.id = :record_id
-- name: create_waiver
INSERT INTO training.waiver (number, kind, user_id, document_id, course_code, reason, evidence, file_id, valid_until, requested_by) VALUES (:number, :kind, :user_id, :document_id, :course_code, :reason, :evidence, :file_id, :valid_until, :requested_by) RETURNING id, number, row_version
-- name: decide_waiver
UPDATE training.waiver SET status = :status, decided_by = :user_id, decide_note = :note, signature_id = :signature_id WHERE id = :record_id AND row_version = :row_version AND status = 'proposed' RETURNING row_version
-- name: end_waiver
UPDATE training.waiver SET status = 'ended', end_reason = :reason WHERE id = :record_id AND row_version = :row_version AND status = 'approved' RETURNING row_version
-- name: extend_document_training
UPDATE training.assignment SET due_date = :due_date WHERE id = :open_id AND status = 'assigned' RETURNING id
-- name: extend_course_training
UPDATE training.enrolment SET due_date = :due_date WHERE id = :open_id AND status = 'assigned' RETURNING id
-- name: requirement_state_of
SELECT * FROM training.requirement_state(CAST(:user_id AS uuid), CAST(:document_id AS uuid), CAST(:course_code AS text))

-- ---- needs ---------------------------------------------------------------------------------------------------------------------------------
-- name: list_needs
SELECT n.id, n.number, n.source, n.source_ref, n.title, n.status, n.raised_at, r.full_name AS raised_by_name, n.due_date FROM training.need n JOIN core.app_user r ON r.id = n.raised_by
 WHERE (NOT CAST(:open_only AS boolean) OR n.status IN ('open', 'training')) AND (CAST(:search AS text) IS NULL OR n.number ILIKE '%' || CAST(:search AS text) || '%' OR n.title ILIKE '%' || CAST(:search AS text) || '%' OR n.source_ref ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY n.raised_at DESC LIMIT 500
-- name: get_training_need
SELECT n.*, r.full_name AS raised_by_name, x.full_name AS decided_by_name, k.full_name AS closed_by_name, coalesce(d.number, n.course_code) AS ref, coalesce(d.title, c.title) AS training_title
  FROM training.need n JOIN core.app_user r ON r.id = n.raised_by LEFT JOIN core.app_user x ON x.id = n.decided_by LEFT JOIN core.app_user k ON k.id = n.closed_by LEFT JOIN docs.document d ON d.id = n.document_id LEFT JOIN training.course c ON c.code = n.course_code AND c.status = 'approved' WHERE n.id = :record_id
-- name: create_training_need
INSERT INTO training.need (number, source, source_ref, title, detail, raised_by) VALUES (:number, :source, :source_ref, :title, :detail, :raised_by) RETURNING id, number, row_version
-- name: decide_training_need
UPDATE training.need SET status = :status, decided_by = :user_id, decide_note = :note, document_id = :document_id, course_code = :course_code, due_date = :due_date WHERE id = :record_id AND row_version = :row_version AND status = 'open' RETURNING row_version
-- name: close_training_need
UPDATE training.need SET status = 'closed', close_note = :note, closed_by = :user_id WHERE id = :record_id AND row_version = :row_version AND status = 'training' RETURNING row_version
-- name: need_people
SELECT * FROM (SELECT a.id, 'document' AS kind, u.id AS user_id, u.full_name, a.status, a.due_date, a.completed_at FROM training.assignment a JOIN core.app_user u ON u.id = a.user_id WHERE a.source = 'need' AND a.source_ref = :number
  UNION ALL SELECT e.id, 'course', u.id, u.full_name, e.status, e.due_date, e.completed_at FROM training.enrolment e JOIN core.app_user u ON u.id = e.user_id WHERE e.source = 'need' AND e.source_ref = :number) x ORDER BY full_name
-- name: need_source_exists
SELECT CASE :source WHEN 'deviation' THEN EXISTS (SELECT 1 FROM quality.deviation WHERE number = :ref) WHEN 'capa' THEN EXISTS (SELECT 1 FROM quality.capa WHERE number = :ref) WHEN 'audit' THEN EXISTS (SELECT 1 FROM quality.audit WHERE number = :ref)
       WHEN 'change' THEN EXISTS (SELECT 1 FROM quality.change_request WHERE number = :ref) WHEN 'complaint' THEN EXISTS (SELECT 1 FROM quality.complaint WHERE number = :ref) ELSE true END
-- name: create_sourced_assignment
INSERT INTO training.assignment (user_id, document_id, version_id, curriculum_id, source, source_ref, due_date) VALUES (:user_id, :document_id, :version_id, :curriculum_id, :source, :source_ref, :due_date)
ON CONFLICT (user_id, version_id) WHERE status = 'assigned' AND source IN ('retraining', 'refresher', 'need') DO NOTHING RETURNING id

-- ---- programmes ------------------------------------------------------------------------------------------------------------------------------
-- name: update_curriculum
UPDATE training.curriculum SET name = :name, description = :description, kind = :kind, objectives = :objectives, due_days = :due_days, refresher_months = :refresher_months, effectiveness_days = :effectiveness_days, active = :active
 WHERE id = :curriculum_id AND row_version = :row_version RETURNING row_version
-- name: add_curriculum_audience
INSERT INTO training.curriculum_audience (curriculum_id, department_id, job_title) VALUES (:curriculum_id, :department_id, :job_title) RETURNING id
-- name: add_curriculum_course
INSERT INTO training.curriculum_course (curriculum_id, course_code) VALUES (:curriculum_id, :code) RETURNING id
-- name: add_curriculum_activity
INSERT INTO training.curriculum_activity (curriculum_id, activity_code) VALUES (:curriculum_id, :code) RETURNING id
-- name: end_curriculum_audience
UPDATE training.curriculum_audience SET active = false WHERE id = :link_id AND active RETURNING curriculum_id
-- name: end_curriculum_course
UPDATE training.curriculum_course SET active = false WHERE id = :link_id AND active RETURNING curriculum_id
-- name: end_curriculum_activity
UPDATE training.curriculum_activity SET active = false WHERE id = :link_id AND active RETURNING curriculum_id
-- name: people_in
SELECT DISTINCT u.id FROM core.app_user u LEFT JOIN core.role_assignment ra ON ra.user_id = u.id AND ra.active AND ra.valid_from <= current_date AND coalesce(ra.valid_to >= current_date, true)
 WHERE u.status = 'active' AND (u.id = ANY (CAST(:user_ids AS uuid[])) OR u.department_id = CAST(:department_id AS uuid) OR ra.role_id = CAST(:role_id AS uuid))

-- ---- the training impact of a new document version -------------------------------------------------------------------------------------------
-- name: training_documents
SELECT d.id AS document_id, d.number, d.title, d.doc_type, d.department_id, e.id AS version_id, e.version_no, e.effective_at, n.id AS next_version_id, n.version_no AS next_version_no, n.status AS next_status, n.effective_from AS next_effective_from, n.change_summary AS next_change,
       n.author_id AS next_author_id, i.decision, i.reason AS impact_reason, x.full_name AS decided_by_name, i.decided_at, (SELECT count(*) FROM training.question q WHERE q.version_id = e.id AND q.active) AS questions, r.required, r.trained, r.overdue
  FROM docs.document d LEFT JOIN docs.document_version e ON e.document_id = d.id AND e.status = 'effective'
  LEFT JOIN docs.document_version n ON n.document_id = d.id AND n.status IN ('draft', 'in_review', 'in_approval', 'approved', 'released') AND n.version_no > 1
  LEFT JOIN training.version_impact i ON i.version_id = coalesce(n.id, e.id) LEFT JOIN core.app_user x ON x.id = i.decided_by
 CROSS JOIN LATERAL (SELECT count(*) AS required, count(*) FILTER (WHERE s.state IN ('done', 'waived', 'updating')) AS trained, count(*) FILTER (WHERE s.state = 'overdue') AS overdue
                       FROM training.requirement q JOIN core.app_user u ON u.id = q.user_id CROSS JOIN LATERAL training.document_state(q.user_id, d.id) s
                      WHERE q.document_id = d.id AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])))) r
 WHERE d.status <> 'retired' AND (r.required > 0 OR EXISTS (SELECT 1 FROM training.assignment a WHERE a.document_id = d.id AND a.status <> 'cancelled')) ORDER BY d.number
-- name: get_version_impact
SELECT * FROM training.version_impact WHERE version_id = :version_id
-- name: save_version_impact
INSERT INTO training.version_impact (id, version_id, decision, reason, decided_by, signature_id) VALUES (:id, :version_id, :decision, :reason, :user_id, :signature_id)
ON CONFLICT (version_id) DO UPDATE SET decision = excluded.decision, reason = excluded.reason, decided_by = excluded.decided_by, signature_id = excluded.signature_id RETURNING id
-- name: impacts_to_decide
SELECT v.id, d.id AS document_id, d.number, d.title, v.version_no, v.change_summary FROM docs.document_version v JOIN docs.document d ON d.id = v.document_id
 WHERE v.status IN ('in_approval', 'approved', 'released') AND v.version_no > 1 AND v.author_id <> :user_id AND NOT EXISTS (SELECT 1 FROM training.version_impact i WHERE i.version_id = v.id)
   AND EXISTS (SELECT 1 FROM training.assignment a WHERE a.document_id = d.id AND a.status <> 'cancelled') ORDER BY d.number

-- ---- effectiveness -----------------------------------------------------------------------------------------------------------------------------
-- name: create_course_effectiveness
INSERT INTO training.effectiveness_check (enrolment_id, user_id, due_date, criteria) VALUES (:enrolment_id, :user_id, :due_date, :criteria) ON CONFLICT (enrolment_id) DO NOTHING RETURNING id

-- ---- the worker --------------------------------------------------------------------------------------------------------------------------------
-- name: training_sync_due
INSERT INTO training.sync_state (synced_at) VALUES (clock_timestamp()) ON CONFLICT (tenant_id) DO UPDATE SET synced_at = clock_timestamp() WHERE training.sync_state.synced_at < clock_timestamp() - interval '55 minutes' RETURNING tenant_id
-- What is missing, except training that somebody cancelled by hand: that decision stands, and the matrix shows the gap.
-- name: training_to_assign
SELECT r.user_id, r.kind, r.document_id, r.course_code, r.curriculum_id, r.due_days, s.state, s.valid_until, v.id AS version_id, co.id AS course_id
  FROM training.requirement r CROSS JOIN LATERAL training.requirement_state(r.user_id, r.document_id, r.course_code) s
  LEFT JOIN docs.document_version v ON v.document_id = r.document_id AND v.status = 'effective' LEFT JOIN training.course co ON co.code = r.course_code AND co.status = 'approved'
 WHERE (s.state IN ('missing', 'due_again') OR (s.state = 'done' AND s.valid_until <= current_date + 30))
   AND NOT EXISTS (SELECT 1 FROM training.assignment a WHERE a.user_id = r.user_id AND a.version_id = v.id AND a.status = 'cancelled' AND a.cancelled_reason NOT LIKE 'Superseded by version%')
   AND NOT EXISTS (SELECT 1 FROM training.enrolment e WHERE e.user_id = r.user_id AND e.course_id = co.id AND e.status = 'cancelled') ORDER BY r.user_id LIMIT 5000
-- name: released_ahead
SELECT v.id, v.document_id, v.effective_from FROM docs.document_version v WHERE v.status = 'released' AND v.effective_from > current_date
-- name: cancel_retired_training
UPDATE training.assignment a SET status = 'cancelled', cancelled_reason = 'The document was retired' FROM docs.document d WHERE d.id = a.document_id AND d.status = 'retired' AND a.status = 'assigned' RETURNING a.id
-- name: training_overdue_count
SELECT (SELECT count(*) FROM training.assignment a JOIN core.app_user u ON u.id = a.user_id AND u.status <> 'disabled' WHERE a.status = 'assigned' AND a.due_date < current_date)
     + (SELECT count(*) FROM training.enrolment e JOIN core.app_user u ON u.id = e.user_id AND u.status <> 'disabled' WHERE e.status = 'assigned' AND e.due_date < current_date)
-- name: report_training_overdue
SELECT training.report_overdue(CAST(:count AS integer))
