-- Training overview, calendar and reports. Nothing here changes a record. :departments and :viewer_id as in training_records.sql.

-- name: training_counts
WITH seen AS (SELECT u.id FROM core.app_user u LEFT JOIN training.profile pr ON pr.user_id = u.id WHERE u.status <> 'disabled'
  AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id))
SELECT (SELECT count(*) FROM seen) AS people,
       (SELECT count(*) FROM training.session s WHERE s.status = 'planned' AND s.starts_at BETWEEN now() AND now() + interval '14 days') AS sessions_ahead,
       (SELECT count(*) FROM training.session s WHERE s.status = 'planned' AND s.ends_at < now()) AS sessions_unsigned,
       (SELECT count(*) FROM training.course_attempt a WHERE a.status = 'to_mark' AND a.user_id IN (SELECT id FROM seen)) AS to_mark,
       (SELECT count(*) FROM training.practical p WHERE p.status = 'open' AND p.user_id IN (SELECT id FROM seen)) AS practical_open,
       (SELECT count(*) FROM training.practical p WHERE p.status = 'ready' AND p.user_id IN (SELECT id FROM seen)) AS practical_ready,
       (SELECT count(*) FROM training.effectiveness_check e WHERE e.status = 'pending' AND e.due_date <= current_date AND e.user_id IN (SELECT id FROM seen)) AS effectiveness_due,
       (SELECT count(*) FROM training.effectiveness_check e WHERE e.status = 'effective' AND e.checked_at > now() - interval '1 year' AND e.user_id IN (SELECT id FROM seen)) AS effective,
       (SELECT count(*) FROM training.effectiveness_check e WHERE e.status <> 'pending' AND e.checked_at > now() - interval '1 year' AND e.user_id IN (SELECT id FROM seen)) AS effectiveness_checked,
       (SELECT count(*) FROM training.need n WHERE n.status = 'open') AS needs_open, (SELECT count(*) FROM training.waiver w WHERE w.status = 'proposed' AND w.user_id IN (SELECT id FROM seen)) AS waivers_open,
       (SELECT count(*) FROM training.qualification q WHERE q.status = 'active' AND q.valid_until < current_date AND q.user_id IN (SELECT id FROM seen)) AS qualifications_expired,
       (SELECT count(*) FROM training.qualification q WHERE q.status = 'active' AND q.valid_until BETWEEN current_date AND current_date + 30 AND q.user_id IN (SELECT id FROM seen)) AS qualifications_ending,
       (SELECT count(*) FROM training.course_attempt a WHERE a.status = 'marked' AND a.attempt_no = 1 AND a.marked_at > now() - interval '1 year' AND a.user_id IN (SELECT id FROM seen))
         + (SELECT count(DISTINCT t.assignment_id) FROM training.attempt t WHERE t.attempted_at > now() - interval '1 year' AND t.user_id IN (SELECT id FROM seen)) AS first_attempts,
       (SELECT count(*) FROM training.course_attempt a WHERE a.status = 'marked' AND a.attempt_no = 1 AND a.passed AND a.marked_at > now() - interval '1 year' AND a.user_id IN (SELECT id FROM seen))
         + (SELECT count(*) FROM (SELECT DISTINCT ON (t.assignment_id) t.passed FROM training.attempt t WHERE t.attempted_at > now() - interval '1 year' AND t.user_id IN (SELECT id FROM seen) ORDER BY t.assignment_id, t.attempted_at) f WHERE f.passed) AS first_passed
-- name: training_months
SELECT to_char(m, 'YYYY-MM') AS month, coalesce(c.completed, 0) AS completed, coalesce(c.on_time, 0) AS on_time
  FROM generate_series(date_trunc('month', now() AT TIME ZONE :tz) - interval '11 months', date_trunc('month', now() AT TIME ZONE :tz), interval '1 month') m
  LEFT JOIN (SELECT date_trunc('month', x.completed_at AT TIME ZONE :tz) AS month, count(*) AS completed, count(*) FILTER (WHERE (x.completed_at AT TIME ZONE :tz)::date <= x.due_date) AS on_time
               FROM (SELECT user_id, completed_at, due_date FROM training.assignment WHERE status = 'completed' UNION ALL SELECT user_id, completed_at, due_date FROM training.enrolment WHERE status = 'completed') x
               JOIN core.app_user u ON u.id = x.user_id LEFT JOIN training.profile pr ON pr.user_id = u.id
              WHERE CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id
              GROUP BY 1) c ON c.month = m ORDER BY m
-- What waits for somebody, longest first. kind and id lead to the record.
-- name: training_attention
SELECT * FROM (
  SELECT 'sessions' AS kind, s.id, s.number AS ref, c.title, 'The session is over and attendance is not signed' AS why, s.ends_at::date AS since FROM training.session s JOIN training.course c ON c.id = s.course_id WHERE s.status = 'planned' AND s.ends_at < now()
  UNION ALL SELECT 'needs', n.id, n.number, n.title, 'No decision yet', n.raised_at::date FROM training.need n WHERE n.status = 'open'
  UNION ALL SELECT 'courses', c.id, c.number, c.title, 'Waits for approval', c.updated_at::date FROM training.course c WHERE c.status = 'submitted'
  UNION ALL SELECT 'activities', a.id, a.number, a.title, 'Waits for approval', a.updated_at::date FROM training.activity a WHERE a.status = 'submitted'
  UNION ALL SELECT 'waivers', w.id, w.number, u.full_name, 'Exception waits for a decision', w.requested_at::date FROM training.waiver w JOIN core.app_user u ON u.id = w.user_id LEFT JOIN training.profile pr ON pr.user_id = u.id
     WHERE w.status = 'proposed' AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id)
  UNION ALL SELECT 'practicals', p.id, p.number, u.full_name || ': ' || a.title, 'Waits for an assessor', p.ready_at::date FROM training.practical p JOIN training.activity a ON a.id = p.activity_id JOIN core.app_user u ON u.id = p.user_id LEFT JOIN training.profile pr ON pr.user_id = u.id
     WHERE p.status = 'ready' AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id)
  UNION ALL SELECT 'people', u.id, u.full_name, c.title, 'Every attempt at the assessment is used', max(t.marked_at)::date FROM training.enrolment e JOIN training.course c ON c.id = e.course_id JOIN core.app_user u ON u.id = e.user_id LEFT JOIN training.profile pr ON pr.user_id = u.id
      JOIN training.course_attempt t ON t.enrolment_id = e.id AND t.status = 'marked' AND NOT t.passed
     WHERE e.status = 'assigned' AND c.max_attempts IS NOT NULL AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id)
     GROUP BY u.id, u.full_name, c.title, c.max_attempts, e.extra_attempts, e.id HAVING count(*) >= c.max_attempts + e.extra_attempts) x
 ORDER BY since LIMIT 25
-- name: training_calendar
SELECT * FROM (
  SELECT 'session' AS kind, 'sessions' AS record, s.id, s.number AS ref, c.title || ', ' || s.place AS title, (s.starts_at AT TIME ZONE :tz)::date AS on_date, to_char(s.starts_at AT TIME ZONE :tz, 'HH24:MI') AS at_time, false AS late
    FROM training.session s JOIN training.course c ON c.id = s.course_id WHERE s.status <> 'cancelled' AND (CAST(:everyone AS boolean) OR s.trainer_id = :viewer_id OR EXISTS (SELECT 1 FROM training.session_person sp WHERE sp.session_id = s.id AND sp.user_id = :viewer_id AND sp.status <> 'withdrawn'))
  UNION ALL SELECT 'due', 'people', u.id, u.full_name, 'Training due: ' || left(string_agg(x.ref, ', ' ORDER BY x.ref), 80), x.due_date, NULL, x.due_date < current_date
    FROM (SELECT a.user_id, a.due_date, d.number AS ref FROM training.assignment a JOIN docs.document d ON d.id = a.document_id WHERE a.status = 'assigned' UNION ALL SELECT e.user_id, e.due_date, c.code FROM training.enrolment e JOIN training.course c ON c.id = e.course_id WHERE e.status = 'assigned') x
    JOIN core.app_user u ON u.id = x.user_id AND u.status <> 'disabled' LEFT JOIN training.profile pr ON pr.user_id = u.id
   WHERE CASE WHEN CAST(:everyone AS boolean) THEN CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id ELSE u.id = :viewer_id OR pr.supervisor_id = :viewer_id END
   GROUP BY u.id, u.full_name, x.due_date
  UNION ALL SELECT 'authorisation', 'authorisations', z.id, z.number, u.full_name || ': ' || a.title || ' ends', z.valid_until, NULL, z.valid_until < current_date
    FROM training.authorisation z JOIN training.activity a ON a.id = z.activity_id JOIN core.app_user u ON u.id = z.user_id AND u.status <> 'disabled' LEFT JOIN training.profile pr ON pr.user_id = u.id
   WHERE z.status = 'active' AND CASE WHEN CAST(:everyone AS boolean) THEN CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id ELSE u.id = :viewer_id OR pr.supervisor_id = :viewer_id END
  UNION ALL SELECT 'qualification', 'people', u.id, t.code, u.full_name || ': ' || t.name || ' ends', q.valid_until, NULL, q.valid_until < current_date
    FROM training.qualification q JOIN training.qualification_type t ON t.id = q.type_id JOIN core.app_user u ON u.id = q.user_id AND u.status <> 'disabled' LEFT JOIN training.profile pr ON pr.user_id = u.id
   WHERE q.status = 'active' AND CASE WHEN CAST(:everyone AS boolean) THEN CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id ELSE u.id = :viewer_id OR pr.supervisor_id = :viewer_id END
  UNION ALL SELECT 'effectiveness', 'effectiveness', e.id, u.full_name, 'Check that the training worked', e.due_date, NULL, e.due_date < current_date
    FROM training.effectiveness_check e JOIN core.app_user u ON u.id = e.user_id LEFT JOIN training.profile pr ON pr.user_id = u.id
   WHERE e.status = 'pending' AND CAST(:everyone AS boolean) AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id)
) x WHERE CASE WHEN CAST(:late_only AS boolean) THEN late ELSE on_date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) END ORDER BY on_date, at_time NULLS LAST, ref LIMIT 1000

-- ---- reports -----------------------------------------------------------------------------------------------------------------
-- name: training_report_completed
SELECT x.id AS _id, u.full_name AS person, d.name AS department, x.kind, x.ref, x.title, x.version, x.source, x.due_date, x.completed_at::date AS completed_on, x.completed_at::date <= x.due_date AS on_time, x.score, x.certificate_no
  FROM (SELECT a.id, a.user_id, 'document' AS kind, dc.number AS ref, dc.title, v.version_no AS version, a.source, a.due_date, a.completed_at, a.score, NULL::text AS certificate_no FROM training.assignment a JOIN docs.document dc ON dc.id = a.document_id JOIN docs.document_version v ON v.id = a.version_id WHERE a.status = 'completed'
        UNION ALL SELECT e.id, e.user_id, 'course', c.code, c.title, c.version_no, e.source, e.due_date, e.completed_at, e.score, e.certificate_no FROM training.enrolment e JOIN training.course c ON c.id = e.course_id WHERE e.status = 'completed') x
  JOIN core.app_user u ON u.id = x.user_id LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN training.profile pr ON pr.user_id = u.id
 WHERE x.completed_at::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id) ORDER BY x.completed_at DESC LIMIT 5000
-- name: training_report_attendance
SELECT s.id AS _id, 'sessions' AS _kind, s.number, c.code AS course, c.title, s.starts_at::date AS held_on, t.full_name AS trainer, u.full_name AS person, sp.status AS attendance, sp.note
  FROM training.session s JOIN training.course c ON c.id = s.course_id JOIN core.app_user t ON t.id = s.trainer_id JOIN training.session_person sp ON sp.session_id = s.id AND sp.status <> 'withdrawn' JOIN core.app_user u ON u.id = sp.user_id LEFT JOIN training.profile pr ON pr.user_id = u.id
 WHERE s.status = 'held' AND s.starts_at::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id) ORDER BY s.starts_at DESC, u.full_name LIMIT 5000
-- Questions that many people get wrong: the question or the training may be the cause. Only questions with five answers or more.
-- name: training_report_questions
SELECT c.id AS _id, 'courses' AS _kind, c.number AS course, q.text AS question, q.kind AS question_kind, count(*) AS answered, round(100.0 * avg((a.marks ->> q.id::text)::numeric / q.points)) AS average_pct
  FROM training.course_attempt a JOIN training.course_question q ON q.id = ANY (a.questions) JOIN training.course c ON c.id = q.course_id
 WHERE a.status = 'marked' AND a.marked_at::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) GROUP BY c.id, c.number, q.id, q.text, q.kind HAVING count(*) >= 5 ORDER BY average_pct, answered DESC LIMIT 500
-- name: training_report_authorisations
SELECT z.id AS _id, 'authorisations' AS _kind, z.number, u.full_name AS person, d.name AS department, a.code AS activity, a.title, a.risk, z.status, z.granted_at::date AS granted_on, g.full_name AS granted_by, z.valid_until, z.status_reason
  FROM training.authorisation z JOIN training.activity a ON a.id = z.activity_id JOIN core.app_user u ON u.id = z.user_id JOIN core.app_user g ON g.id = z.granted_by LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN training.profile pr ON pr.user_id = u.id
 WHERE CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id ORDER BY z.status, z.valid_until LIMIT 5000
-- name: training_report_effectiveness
SELECT u.full_name AS person, coalesce(d.number, c.code) AS ref, coalesce(d.title, c.title) AS title, e.status, e.due_date, e.checked_at::date AS checked_on, k.full_name AS checked_by, e.observation
  FROM training.effectiveness_check e JOIN core.app_user u ON u.id = e.user_id LEFT JOIN core.app_user k ON k.id = e.checked_by LEFT JOIN training.assignment a ON a.id = e.assignment_id LEFT JOIN docs.document d ON d.id = a.document_id
  LEFT JOIN training.enrolment n ON n.id = e.enrolment_id LEFT JOIN training.course c ON c.id = n.course_id LEFT JOIN training.profile pr ON pr.user_id = u.id
 WHERE e.due_date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id) ORDER BY e.due_date DESC LIMIT 5000
-- name: training_report_exceptions
SELECT w.id AS _id, 'waivers' AS _kind, w.number, w.kind, u.full_name AS person, coalesce(d.number, w.course_code) AS ref, w.reason, w.status, w.valid_until, x.full_name AS decided_by
  FROM training.waiver w JOIN core.app_user u ON u.id = w.user_id LEFT JOIN docs.document d ON d.id = w.document_id LEFT JOIN core.app_user x ON x.id = w.decided_by LEFT JOIN training.profile pr ON pr.user_id = u.id
 WHERE w.requested_at::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id) ORDER BY w.requested_at DESC LIMIT 5000
-- Refreshers and ends of validity in the next 180 days, if nothing changes.
-- name: training_report_ahead
SELECT * FROM (
  SELECT r.user_id AS _id, 'people' AS _kind, u.full_name AS person, d.name AS department, 'refresher' AS what, r.ref, r.title, s.valid_until AS on_date FROM training.requirement r JOIN core.app_user u ON u.id = r.user_id LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN training.profile pr ON pr.user_id = u.id
   CROSS JOIN LATERAL training.requirement_state(r.user_id, r.document_id, r.course_code) s WHERE s.valid_until BETWEEN current_date AND current_date + 180 AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id)
  UNION ALL SELECT u.id, 'people', u.full_name, d.name, 'authorisation', a.code, a.title, z.valid_until FROM training.authorisation z JOIN training.activity a ON a.id = z.activity_id JOIN core.app_user u ON u.id = z.user_id AND u.status <> 'disabled' LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN training.profile pr ON pr.user_id = u.id
   WHERE z.status = 'active' AND z.valid_until BETWEEN current_date AND current_date + 180 AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id)
  UNION ALL SELECT u.id, 'people', u.full_name, d.name, 'qualification', t.code, t.name, q.valid_until FROM training.qualification q JOIN training.qualification_type t ON t.id = q.type_id JOIN core.app_user u ON u.id = q.user_id AND u.status <> 'disabled' LEFT JOIN core.department d ON d.id = u.department_id LEFT JOIN training.profile pr ON pr.user_id = u.id
   WHERE q.status = 'active' AND q.valid_until BETWEEN current_date AND current_date + 180 AND (CAST(:departments AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:departments AS uuid[])) OR pr.supervisor_id = :viewer_id OR u.id = :viewer_id)
) x ORDER BY on_date, person LIMIT 5000

-- ---- what waits for the signed-in person ----------------------------------------------------------------------------------------
-- name: task_practicals
SELECT p.id, p.number, a.title, u.full_name, p.due_date, p.status, p.user_id, p.trainer_id, p.assessor_id, (SELECT count(*) FROM training.practical_run r WHERE r.practical_id = p.id) AS runs, a.min_runs, a.risk,
       p.status = 'competent' AND a.status = 'approved' AND NOT EXISTS (SELECT 1 FROM training.authorisation z WHERE z.practical_id = p.id) AS to_authorise
  FROM training.practical p JOIN training.activity a ON a.id = p.activity_id JOIN core.app_user u ON u.id = p.user_id AND u.status <> 'disabled'
 WHERE p.status IN ('open', 'ready') OR (p.status = 'competent' AND a.status = 'approved' AND NOT EXISTS (SELECT 1 FROM training.authorisation z WHERE z.practical_id = p.id)
   AND NOT EXISTS (SELECT 1 FROM training.practical n WHERE n.user_id = p.user_id AND n.activity_id = p.activity_id AND n.opened_at > p.opened_at AND n.status <> 'cancelled')) ORDER BY p.due_date
-- name: task_sessions
SELECT s.id, s.number, c.title, s.starts_at FROM training.session s JOIN training.course c ON c.id = s.course_id WHERE s.trainer_id = :user_id AND s.status = 'planned' AND s.starts_at <= now() ORDER BY s.starts_at
-- name: my_sessions
SELECT s.id, s.number, c.title, s.starts_at, s.ends_at, s.place, t.full_name AS trainer_name, sp.status, s.trainer_id = :user_id AS training, sp.status = 'attended' AND sp.feedback_score IS NULL AND s.status = 'held' AS feedback_open
  FROM training.session s JOIN training.course c ON c.id = s.course_id JOIN core.app_user t ON t.id = s.trainer_id LEFT JOIN training.session_person sp ON sp.session_id = s.id AND sp.user_id = :user_id AND sp.status <> 'withdrawn'
 WHERE (sp.id IS NOT NULL OR s.trainer_id = :user_id) AND ((s.status = 'planned' AND s.ends_at > now()) OR (s.status = 'held' AND sp.status = 'attended' AND sp.feedback_score IS NULL AND s.held_at > now() - interval '30 days')) ORDER BY s.starts_at
-- name: task_versions
SELECT 'courses' AS kind, id, number, title FROM training.course WHERE status = 'submitted' AND author_id <> :user_id UNION ALL SELECT 'activities', id, number, title FROM training.activity WHERE status = 'submitted' AND author_id <> :user_id ORDER BY 3
-- name: task_waivers
SELECT w.id, w.number, w.kind, u.full_name AS title FROM training.waiver w JOIN core.app_user u ON u.id = w.user_id WHERE w.status = 'proposed' AND w.requested_by <> :user_id AND w.user_id <> :user_id ORDER BY w.requested_at
-- name: task_needs
SELECT id, number, title, source_ref FROM training.need WHERE status = 'open' ORDER BY raised_at
-- name: find_training_records
SELECT * FROM (
  (SELECT 'courses' AS kind, c.id, c.number, c.title, c.status FROM training.course c WHERE c.status <> 'superseded' AND (c.number ILIKE :words OR c.title ILIKE :words) ORDER BY c.code LIMIT 4)
  UNION ALL (SELECT 'activities', a.id, a.number, a.title, a.status FROM training.activity a WHERE a.status <> 'superseded' AND (a.number ILIKE :words OR a.title ILIKE :words) ORDER BY a.code LIMIT 4)
  UNION ALL (SELECT 'sessions', s.id, s.number, c.title, s.status FROM training.session s JOIN training.course c ON c.id = s.course_id WHERE s.number ILIKE :words OR c.title ILIKE :words ORDER BY s.starts_at DESC LIMIT 3)
  UNION ALL (SELECT 'practicals', p.id, p.number, u.full_name || ': ' || a.title, p.status FROM training.practical p JOIN training.activity a ON a.id = p.activity_id JOIN core.app_user u ON u.id = p.user_id WHERE p.number ILIKE :words OR u.full_name ILIKE :words ORDER BY p.opened_at DESC LIMIT 3)
  UNION ALL (SELECT 'authorisations', z.id, z.number, u.full_name || ': ' || a.title, z.status FROM training.authorisation z JOIN training.activity a ON a.id = z.activity_id JOIN core.app_user u ON u.id = z.user_id WHERE z.number ILIKE :words OR u.full_name ILIKE :words ORDER BY z.granted_at DESC LIMIT 3)
  UNION ALL (SELECT 'waivers', w.id, w.number, u.full_name, w.status FROM training.waiver w JOIN core.app_user u ON u.id = w.user_id WHERE w.number ILIKE :words ORDER BY w.requested_at DESC LIMIT 3)
  UNION ALL (SELECT 'needs', n.id, n.number, n.title, n.status FROM training.need n WHERE n.number ILIKE :words OR n.title ILIKE :words ORDER BY n.raised_at DESC LIMIT 3)
) found
