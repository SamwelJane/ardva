-- Methods register, stability studies and out-of-trend records (0018).

-- ---- methods -------------------------------------------------------------------------------------

-- name: next_method_version
SELECT coalesce(max(version), 0) + 1 FROM lab.method WHERE code = :code

-- name: create_method
INSERT INTO lab.method (code, version, title, technique, basis, reference, validated_on, review_due, author_id)
VALUES (:code, :version, :title, :technique, :basis, :reference, :validated_on, :review_due, :author_id)
RETURNING id, number

-- name: list_methods
SELECT m.id, m.number, m.code, m.version, m.title, m.technique, m.basis, m.reference, m.review_due, m.status, m.author_id,
       u.full_name AS author_name, m.status = 'approved' AND m.review_due < current_date AS review_overdue
  FROM lab.method m JOIN core.app_user u ON u.id = m.author_id
 WHERE (NOT CAST(:open_only AS boolean) OR m.status <> 'retired')
   AND (CAST(:search AS text) IS NULL OR m.code ILIKE '%' || CAST(:search AS text) || '%' OR m.title ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY m.code, m.version DESC
 LIMIT 500

-- name: get_method
SELECT m.*, ua.full_name AS author_name, up.full_name AS approved_by_name,
       m.status = 'approved' AND m.review_due < current_date AS review_overdue
  FROM lab.method m JOIN core.app_user ua ON ua.id = m.author_id LEFT JOIN core.app_user up ON up.id = m.approved_by
 WHERE m.id = :record_id

-- name: method_codes_known
SELECT code, bool_or(status = 'approved') AS approved FROM lab.method WHERE code = ANY (CAST(:codes AS text[])) GROUP BY code

-- name: specs_using_method
SELECT id, number, subject, status FROM lab.spec s
 WHERE status <> 'retired' AND EXISTS (SELECT 1 FROM jsonb_array_elements(s.tests) t WHERE t ->> 'method' = :code)
 ORDER BY number

-- name: retire_method
UPDATE lab.method SET status = 'retired' WHERE code = :code AND status = 'approved' AND id <> :record_id RETURNING id

-- name: approve_method
UPDATE lab.method SET status = 'approved', approved_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- ---- stability -----------------------------------------------------------------------------------

-- name: create_study
INSERT INTO lab.stability_study (number, product, batch_ref, spec_id, study_type, condition, condition_note, start_date, timepoints,
                                 oot_limits, author_id)
VALUES (:number, :product, :batch_ref, :spec_id, :study_type, :condition, :condition_note, :start_date, CAST(:timepoints AS smallint[]),
        CAST(:oot_limits AS jsonb), :author_id)
RETURNING id, number

-- name: list_studies
SELECT st.id, st.number, st.product, st.batch_ref, st.study_type, st.condition, st.start_date, st.status, st.author_id,
       sp.number AS spec_number,
       (SELECT count(*) FROM lab.stability_pull p WHERE p.study_id = st.id) AS points,
       (SELECT count(*) FROM lab.stability_pull p WHERE p.study_id = st.id AND p.sample_id IS NOT NULL) AS pulled,
       (SELECT min(p.due_date) FROM lab.stability_pull p WHERE p.study_id = st.id AND p.sample_id IS NULL) AS next_due,
       (SELECT count(*) FROM lab.oot o WHERE o.study_id = st.id AND o.status <> 'closed') AS open_oot
  FROM lab.stability_study st JOIN lab.spec sp ON sp.id = st.spec_id
 WHERE (NOT CAST(:open_only AS boolean) OR st.status IN ('draft', 'active'))
   AND (CAST(:search AS text) IS NULL OR st.number ILIKE '%' || CAST(:search AS text) || '%'
        OR st.product ILIKE '%' || CAST(:search AS text) || '%' OR st.batch_ref ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY st.number DESC
 LIMIT 500

-- name: get_study
SELECT st.*, sp.number AS spec_number, sp.code AS spec_code, sp.tests, ua.full_name AS author_name, up.full_name AS approved_by_name,
       uc.full_name AS completed_by_name
  FROM lab.stability_study st JOIN lab.spec sp ON sp.id = st.spec_id JOIN core.app_user ua ON ua.id = st.author_id
  LEFT JOIN core.app_user up ON up.id = st.approved_by LEFT JOIN core.app_user uc ON uc.id = st.completed_by
 WHERE st.id = :record_id

-- name: study_by_number
SELECT * FROM lab.stability_study WHERE number = :number

-- name: approve_study
UPDATE lab.stability_study SET status = 'active', approved_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: schedule_pulls
INSERT INTO lab.stability_pull (study_id, month, due_date)
SELECT :record_id, m, current_date FROM unnest(CAST(:timepoints AS smallint[])) m
RETURNING id

-- name: study_pulls
SELECT p.id, p.month, p.due_date, p.sample_id, s.number AS sample_number, s.status AS sample_status, p.pulled_at,
       u.full_name AS pulled_by_name, p.row_version, p.sample_id IS NULL AND p.due_date < current_date AS overdue
  FROM lab.stability_pull p LEFT JOIN lab.sample s ON s.id = p.sample_id LEFT JOIN core.app_user u ON u.id = p.pulled_by
 WHERE p.study_id = :record_id
 ORDER BY p.month

-- name: get_pull
SELECT * FROM lab.stability_pull WHERE id = :child_id AND study_id = :record_id

-- name: record_pull
UPDATE lab.stability_pull SET sample_id = :sample_id, pulled_by = :user_id
 WHERE id = :child_id AND sample_id IS NULL AND row_version = :row_version
RETURNING row_version

-- name: study_results
SELECT p.month, r.test_key, r.value, r.text_value, r.within_spec, r.status, s.number AS sample_number
  FROM lab.stability_pull p JOIN lab.sample s ON s.id = p.sample_id JOIN lab.result r ON r.sample_id = s.id
 WHERE p.study_id = :record_id AND r.status = 'valid'
 ORDER BY r.test_key, p.month

-- name: pull_of_sample
SELECT p.month, st.id AS study_id, st.number AS study_number, st.oot_limits, st.status AS study_status
  FROM lab.stability_pull p JOIN lab.stability_study st ON st.id = p.study_id
 WHERE p.sample_id = :sample_id

-- name: initial_result
SELECT r.value FROM lab.stability_pull p JOIN lab.result r ON r.sample_id = p.sample_id
 WHERE p.study_id = :study_id AND p.month = 0 AND r.test_key = :test_key AND r.status = 'valid'

-- name: complete_study
UPDATE lab.stability_study SET status = 'completed', completed_by = :user_id, conclusion = :conclusion
 WHERE id = :record_id AND status = 'active' AND row_version = :row_version
RETURNING row_version

-- name: cancel_study
UPDATE lab.stability_study SET status = 'cancelled', cancel_reason = :reason
 WHERE id = :record_id AND status IN ('draft', 'active') AND row_version = :row_version
RETURNING row_version

-- name: pulls_due
SELECT p.id, p.month, p.due_date, st.id AS study_id, st.number AS study_number, st.product, p.due_date < current_date AS overdue
  FROM lab.stability_pull p JOIN lab.stability_study st ON st.id = p.study_id
 WHERE p.sample_id IS NULL AND st.status = 'active' AND p.due_date <= current_date + 14
 ORDER BY p.due_date

-- ---- out-of-trend ----------------------------------------------------------------------------------

-- name: open_oot
INSERT INTO lab.oot (number, source, study_id, result_id, batch_step_id, subject, value, rule, detail)
VALUES (:number, :source, :study_id, :result_id, :batch_step_id, :subject, :value, :rule, :detail)
RETURNING id, number

-- name: list_oot
SELECT o.id, o.number, o.source, o.subject, o.value, o.rule, o.status, o.opened_at, o.action, o.assessed_by,
       st.number AS study_number
  FROM lab.oot o LEFT JOIN lab.stability_study st ON st.id = o.study_id
 WHERE (NOT CAST(:open_only AS boolean) OR o.status <> 'closed')
   AND (CAST(:search AS text) IS NULL OR o.number ILIKE '%' || CAST(:search AS text) || '%' OR o.subject ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY o.opened_at DESC
 LIMIT 500

-- name: get_oot
SELECT o.*, st.number AS study_number, sa.number AS sample_number, sa.id AS sample_id, b.number AS batch_number, b.id AS batch_id,
       ua.full_name AS assessed_by_name, uc.full_name AS closed_by_name
  FROM lab.oot o LEFT JOIN lab.stability_study st ON st.id = o.study_id
  LEFT JOIN lab.result r ON r.id = o.result_id LEFT JOIN lab.sample sa ON sa.id = r.sample_id
  LEFT JOIN prod.batch_step bs ON bs.id = o.batch_step_id LEFT JOIN prod.batch b ON b.id = bs.batch_id
  LEFT JOIN core.app_user ua ON ua.id = o.assessed_by LEFT JOIN core.app_user uc ON uc.id = o.closed_by
 WHERE o.id = :record_id

-- name: assess_oot
UPDATE lab.oot SET status = 'assessed', assessed_by = :user_id, assessment = :assessment, action = :action, deviation_ref = :deviation_ref
 WHERE id = :record_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: close_oot
UPDATE lab.oot SET status = 'closed', closed_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND status = 'assessed' AND row_version = :row_version
RETURNING row_version

-- name: return_oot
UPDATE lab.oot SET status = 'open'
 WHERE id = :record_id AND status = 'assessed' AND row_version = :row_version
RETURNING row_version

-- name: oot_of_study
SELECT id, number, subject, value, status FROM lab.oot WHERE study_id = :record_id ORDER BY opened_at

-- name: prior_step_values
SELECT s.value FROM prod.batch_step s JOIN prod.batch b ON b.id = s.batch_id JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE m.code = :code AND s.seq = :seq AND s.value IS NOT NULL AND s.batch_id <> :batch_id AND b.status <> 'rejected'
 ORDER BY s.performed_at DESC
 LIMIT 30

-- name: trend_steps
SELECT m.code, m.product, (s ->> 'seq')::int AS seq, s ->> 'instruction' AS instruction, s ->> 'unit' AS unit,
       (s ->> 'min')::numeric AS min, (s ->> 'max')::numeric AS max
  FROM prod.mbr m, jsonb_array_elements(m.steps) s
 WHERE m.status = 'approved' AND s ->> 'kind' = 'value'
 ORDER BY m.code, (s ->> 'seq')::int
