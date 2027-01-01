-- Production and QC laboratory.

-- name: next_mbr_version
SELECT coalesce(max(version), 0) + 1 FROM prod.mbr WHERE code = :code

-- name: create_mbr
INSERT INTO prod.mbr (code, version, product, batch_size, unit, steps, author_id, kind, yield_min_pct, yield_max_pct, spec_code, reconcile)
VALUES (:code, :version, :product, :batch_size, :unit, CAST(:steps AS jsonb), :author_id, :kind, :yield_min_pct, :yield_max_pct, :spec_code, CAST(:reconcile AS jsonb))
RETURNING id, number

-- name: list_mbrs
SELECT m.id, m.number, m.code, m.version, m.product, m.batch_size, m.unit, m.status, m.kind, u.full_name AS author_name, m.author_id,
       jsonb_array_length(m.steps) AS steps_count
  FROM prod.mbr m JOIN core.app_user u ON u.id = m.author_id
 WHERE (NOT CAST(:open_only AS boolean) OR m.status <> 'retired')
   AND (CAST(:search AS text) IS NULL OR m.code ILIKE '%' || CAST(:search AS text) || '%'
        OR m.product ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY m.code, m.version DESC LIMIT 500

-- name: get_mbr
SELECT m.*, ua.full_name AS author_name, up.full_name AS approved_by_name
  FROM prod.mbr m JOIN core.app_user ua ON ua.id = m.author_id LEFT JOIN core.app_user up ON up.id = m.approved_by
 WHERE m.id = :record_id

-- name: approved_mbr
SELECT * FROM prod.mbr WHERE code = :code AND status = 'approved'

-- name: retire_mbr
UPDATE prod.mbr SET status = 'retired' WHERE code = :code AND status = 'approved' AND id <> :record_id RETURNING id

-- name: approve_mbr
UPDATE prod.mbr SET status = 'approved', approved_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: create_batch
INSERT INTO prod.batch (number, mbr_id, planned_qty, created_by, order_id, source_batch_id, planned_start, planned_end, line_id, assigned_to)
VALUES (:number, :mbr_id, :planned_qty, :created_by, :order_id, :source_batch_id, :planned_start, :planned_end, :line_id, :assigned_to)
RETURNING id, number

-- name: copy_batch_steps
-- Material quantities follow the size of the batch: target x planned quantity / batch size of the master record. The tolerance gives the limits.
INSERT INTO prod.batch_step (batch_id, seq, instruction, kind, unit, min_value, max_value, material_code, target_qty, critical, stage, equipment, readings, every_minutes)
SELECT b.id, (s ->> 'seq')::int, s ->> 'instruction', s ->> 'kind', s ->> 'unit',
       CASE WHEN s ? 'tolerance' THEN round(q.target * (1 - (s ->> 'tolerance')::numeric / 100), 4) WHEN s ->> 'kind' = 'material' THEN (s ->> 'min')::numeric * q.scale ELSE (s ->> 'min')::numeric END,
       CASE WHEN s ? 'tolerance' THEN round(q.target * (1 + (s ->> 'tolerance')::numeric / 100), 4) WHEN s ->> 'kind' = 'material' THEN (s ->> 'max')::numeric * q.scale ELSE (s ->> 'max')::numeric END,
       s ->> 'material_code', q.target, coalesce((s ->> 'critical')::boolean, false), s ->> 'stage', s ->> 'equipment', (s ->> 'readings')::smallint, (s ->> 'every_minutes')::smallint
  FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id, jsonb_array_elements(m.steps) s
       CROSS JOIN LATERAL (SELECT b.planned_qty / m.batch_size AS scale, round((s ->> 'qty')::numeric * b.planned_qty / m.batch_size, 3) AS target) q
 WHERE b.id = :batch_id
RETURNING id

-- name: list_batches
SELECT b.id, b.number, m.number AS mbr_number, m.product, m.kind, b.planned_qty, m.unit, b.status, b.created_by, b.completed_by, b.planned_start, b.planned_end, a.number AS line,
       o.number AS order_number, b.hold_reason IS NOT NULL AS on_hold, b.reviewed_by, b.yield_pct,
       b.status IN ('planned', 'in_progress') AND coalesce(b.planned_end < current_date OR (b.status = 'planned' AND b.planned_start < current_date), false) AS overdue,
       (SELECT count(*) FROM prod.batch_step s WHERE s.batch_id = b.id AND s.status <> 'pending') AS steps_done,
       (SELECT count(*) FROM prod.batch_step s WHERE s.batch_id = b.id) AS steps_total
  FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id LEFT JOIN eng.asset a ON a.id = b.line_id LEFT JOIN prod.production_order o ON o.id = b.order_id
 WHERE (NOT CAST(:open_only AS boolean) OR b.status NOT IN ('released', 'rejected'))
   AND (CAST(:search AS text) IS NULL OR b.number ILIKE '%' || CAST(:search AS text) || '%'
        OR m.product ILIKE '%' || CAST(:search AS text) || '%' OR o.number ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY b.number DESC LIMIT 500

-- name: get_batch
SELECT b.*, m.number AS mbr_number, m.product, m.unit, m.batch_size, m.kind, m.yield_min_pct, m.yield_max_pct, m.spec_code, m.reconcile, m.status AS mbr_status,
       o.number AS order_number, a.number AS line, a.name AS line_name, src.number AS source_number, src.status AS source_status, uas.full_name AS assigned_to_name,
       uh.full_name AS held_by_name, urv.full_name AS reviewed_by_name, b.hold_reason IS NOT NULL AS on_hold,
       b.status IN ('planned', 'in_progress') AND coalesce(b.planned_end < current_date OR (b.status = 'planned' AND b.planned_start < current_date), false) AS overdue, uc.full_name AS created_by_name,
       ucl.full_name AS clearance_by_name, ucv.full_name AS clearance_verified_by_name, ucp.full_name AS completed_by_name,
       ur.full_name AS released_by_name
  FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id
  JOIN core.app_user uc ON uc.id = b.created_by
  LEFT JOIN core.app_user ucl ON ucl.id = b.clearance_by
  LEFT JOIN core.app_user ucv ON ucv.id = b.clearance_verified_by
  LEFT JOIN core.app_user ucp ON ucp.id = b.completed_by
  LEFT JOIN core.app_user ur ON ur.id = b.released_by
  LEFT JOIN prod.production_order o ON o.id = b.order_id LEFT JOIN eng.asset a ON a.id = b.line_id LEFT JOIN prod.batch src ON src.id = b.source_batch_id
  LEFT JOIN core.app_user uas ON uas.id = b.assigned_to LEFT JOIN core.app_user uh ON uh.id = b.held_by LEFT JOIN core.app_user urv ON urv.id = b.reviewed_by
 WHERE b.id = :record_id

-- name: batch_steps
SELECT s.id, s.seq, s.instruction, s.kind, s.unit, s.min_value, s.max_value, s.material_code, s.target_qty, s.critical,
       s.status, s.value, s.lot_number, s.confirmed, s.within_limits, s.deviation_ref, s.comment, s.performed_by,
       up.full_name AS performed_by_name, s.performed_at, s.verified_by, uv.full_name AS verified_by_name, s.verified_at,
       s.row_version, s.stage, s.equipment, s.readings, s.every_minutes, a.number AS asset_number, a.name AS asset_name,
       (SELECT count(*) FROM prod.ipc_reading r WHERE r.step_id = s.id) AS readings_taken,
       (SELECT max(r.at) FROM prod.ipc_reading r WHERE r.step_id = s.id) + make_interval(mins => s.every_minutes) AS next_reading,
       (SELECT sum(d.quantity) FROM prod.dispensing d WHERE d.step_id = s.id) AS dispensed,
       (SELECT c.old_value FROM prod.step_correction c WHERE c.step_id = s.id AND c.status = 'approved' ORDER BY c.decided_at LIMIT 1) AS original_value,
       EXISTS (SELECT 1 FROM prod.step_correction c WHERE c.step_id = s.id AND c.status = 'requested') AS correction_open
  FROM prod.batch_step s LEFT JOIN core.app_user up ON up.id = s.performed_by LEFT JOIN core.app_user uv ON uv.id = s.verified_by LEFT JOIN eng.asset a ON a.id = s.asset_id
 WHERE s.batch_id = :record_id ORDER BY s.seq

-- name: get_batch_step
SELECT * FROM prod.batch_step WHERE id = :child_id AND batch_id = :record_id

-- name: record_clearance
UPDATE prod.batch SET clearance_by = :user_id, clearance_note = :clearance_note
 WHERE id = :record_id AND status = 'planned' AND row_version = :row_version
RETURNING row_version

-- name: verify_clearance
UPDATE prod.batch SET status = 'in_progress', clearance_verified_by = :user_id, clearance_signature = :signature_id
 WHERE id = :record_id AND status = 'planned' AND row_version = :row_version
RETURNING row_version

-- name: record_step
UPDATE prod.batch_step SET status = 'done', performed_by = :user_id, value = :value, lot_number = :lot_number,
       confirmed = :confirmed, deviation_ref = :deviation_ref, comment = :comment, asset_id = :asset_id
 WHERE id = :child_id AND status = 'pending' AND row_version = :row_version
RETURNING row_version

-- name: verify_step
UPDATE prod.batch_step SET status = 'verified', verified_by = :user_id, signature_id = :signature_id
 WHERE id = :child_id AND status = 'done' AND row_version = :row_version
RETURNING row_version

-- name: complete_batch
UPDATE prod.batch SET status = 'completed', completed_by = :user_id, yield_qty = :yield_qty, deviations = CAST(:deviations AS text[]), yield_deviation = :yield_deviation
 WHERE id = :record_id AND status = 'in_progress' AND row_version = :row_version
RETURNING row_version

-- name: release_batch
UPDATE prod.batch SET status = :status, released_by = :user_id, release_note = :release_note, release_signature = :signature_id
 WHERE id = :record_id AND status = 'completed' AND row_version = :row_version
RETURNING row_version

-- name: deviation_status
SELECT status FROM quality.deviation WHERE number = :number

-- name: batch_trend
SELECT b.number, s.value, s.within_limits, s.performed_at
  FROM prod.batch_step s JOIN prod.batch b ON b.id = s.batch_id JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE m.code = :code AND s.seq = :seq AND s.value IS NOT NULL
 ORDER BY s.performed_at
 LIMIT 200

-- ---- laboratory ------------------------------------------------------------------------------------

-- name: next_spec_version
SELECT coalesce(max(version), 0) + 1 FROM lab.spec WHERE code = :code

-- name: create_spec
INSERT INTO lab.spec (code, version, subject, tests, author_id, material_code) VALUES (:code, :version, :subject, CAST(:tests AS jsonb), :author_id, :material_code)
RETURNING id, number

-- name: list_specs
SELECT s.id, s.number, s.code, s.version, s.subject, s.status, s.author_id, jsonb_array_length(s.tests) AS tests_count
  FROM lab.spec s
 WHERE (NOT CAST(:open_only AS boolean) OR s.status <> 'retired')
   AND (CAST(:search AS text) IS NULL OR s.code ILIKE '%' || CAST(:search AS text) || '%'
        OR s.subject ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY s.code, s.version DESC LIMIT 500

-- name: get_spec
SELECT s.*, ua.full_name AS author_name, up.full_name AS approved_by_name
  FROM lab.spec s JOIN core.app_user ua ON ua.id = s.author_id LEFT JOIN core.app_user up ON up.id = s.approved_by
 WHERE s.id = :record_id

-- name: approved_spec
SELECT * FROM lab.spec WHERE code = :code AND status = 'approved'

-- name: retire_spec
UPDATE lab.spec SET status = 'retired' WHERE code = :code AND status = 'approved' AND id <> :record_id RETURNING id

-- name: approve_spec
UPDATE lab.spec SET status = 'approved', approved_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: create_sample
INSERT INTO lab.sample (number, spec_id, source_kind, source_ref, sampled_by, sampled_at, sample_type, sampling_point, quantity, unit, priority, due_on, storage, keep_until, retained_qty)
VALUES (:number, :spec_id, :source_kind, :source_ref, :sampled_by, :sampled_at, :sample_type, :sampling_point, :quantity, :unit, :priority, :due_on, :storage, :keep_until, :retained_qty)
RETURNING id, number

-- name: list_samples
SELECT sa.id, sa.number, sp.number AS spec_number, sp.subject, sa.source_kind, sa.source_ref, sa.status, sa.sampled_at, sa.sample_type, sa.priority, sa.due_on, sa.received_at,
       sa.keep_until, sa.disposed_at, sa.status IN ('testing', 'review') AND coalesce(sa.due_on < current_date, false) AS overdue,
       jsonb_array_length(sp.tests) AS tests_total, (SELECT count(*) FROM lab.result r WHERE r.sample_id = sa.id AND r.status = 'valid') AS tests_done,
       (SELECT string_agg(DISTINCT u.full_name, ', ') FROM lab.assignment g JOIN core.app_user u ON u.id = g.assigned_to WHERE g.sample_id = sa.id AND g.active) AS analysts,
       (SELECT count(*) FROM lab.result r WHERE r.sample_id = sa.id AND r.status = 'valid' AND NOT r.within_spec) AS out_of_spec,
       (SELECT count(*) FROM lab.oos o WHERE o.sample_id = sa.id AND o.status <> 'closed') AS open_oos
  FROM lab.sample sa JOIN lab.spec sp ON sp.id = sa.spec_id
 WHERE (NOT CAST(:open_only AS boolean) OR sa.status IN ('testing', 'review'))
   AND (CAST(:search AS text) IS NULL OR sa.number ILIKE '%' || CAST(:search AS text) || '%'
        OR sa.source_ref ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY sa.sampled_at DESC LIMIT 500

-- name: get_sample
SELECT sa.*, sp.number AS spec_number, sp.code AS spec_code, sp.subject, sp.tests, sp.status AS spec_status, us.full_name AS sampled_by_name, ur.full_name AS reviewed_by_name,
       uc.full_name AS received_by_name, ub.full_name AS submitted_by_name, ud.full_name AS disposed_by_name,
       sa.status IN ('testing', 'review') AND coalesce(sa.due_on < current_date, false) AS overdue,
       (SELECT b.id FROM prod.batch b WHERE sa.source_kind = 'batch' AND b.number = sa.source_ref) AS batch_id,
       (SELECT p.study_id FROM lab.stability_pull p WHERE p.sample_id = sa.id) AS study_id
  FROM lab.sample sa JOIN lab.spec sp ON sp.id = sa.spec_id
  JOIN core.app_user us ON us.id = sa.sampled_by LEFT JOIN core.app_user ur ON ur.id = sa.reviewed_by LEFT JOIN core.app_user uc ON uc.id = sa.received_by
  LEFT JOIN core.app_user ub ON ub.id = sa.submitted_by LEFT JOIN core.app_user ud ON ud.id = sa.disposed_by
 WHERE sa.id = :record_id

-- name: samples_of_source
SELECT s.id, s.number, s.status, s.sample_type, p.number AS spec_number, p.code AS spec_code, s.due_on, s.reviewed_at,
       (SELECT count(*) FROM lab.oos o WHERE o.sample_id = s.id AND o.status <> 'closed') AS open_oos
  FROM lab.sample s JOIN lab.spec p ON p.id = s.spec_id WHERE s.source_kind = :source_kind AND s.source_ref = :source_ref ORDER BY s.sampled_at

-- name: sample_results
SELECT r.id, r.test_key, r.value, r.text_value, r.within_spec, r.status, r.invalidated_reason, r.entered_at,
       u.full_name AS entered_by_name, r.entered_by, o.number AS oos_number, o.id AS oos_id, r.replicates, r.calculation, r.inputs, r.raw_value, r.rsd, r.method_number,
       r.comment, r.corrects, a.number AS asset_number, a.name AS asset_name,
       (SELECT string_agg(g.number || ' ' || g.name, ', ' ORDER BY g.number) FROM lab.result_reagent x JOIN lab.reagent g ON g.id = x.reagent_id WHERE x.result_id = r.id) AS reagents,
       EXISTS (SELECT 1 FROM lab.result_correction c WHERE c.result_id = r.id AND c.status = 'requested') AS correction_open
  FROM lab.result r JOIN core.app_user u ON u.id = r.entered_by LEFT JOIN lab.oos o ON o.result_id = r.id LEFT JOIN eng.asset a ON a.id = r.asset_id
 WHERE r.sample_id = :record_id ORDER BY r.test_key, r.entered_at

-- name: add_result
INSERT INTO lab.result (sample_id, test_key, value, text_value, within_spec, entered_by, replicates, inputs, asset_id, comment, corrects)
VALUES (:record_id, :test_key, :value, :text_value, true, :entered_by, CAST(:replicates AS numeric[]), CAST(:inputs AS jsonb), :asset_id, :comment, :corrects)
RETURNING id, within_spec, value

-- name: open_oos
INSERT INTO lab.oos (number, sample_id, result_id) VALUES (:number, :record_id, :result_id) RETURNING id, number

-- name: submit_sample
UPDATE lab.sample SET status = 'review', submitted_by = :user_id
 WHERE id = :record_id AND status = 'testing' AND row_version = :row_version
RETURNING row_version

-- name: return_sample
UPDATE lab.sample SET status = 'testing', review_note = :reason
 WHERE id = :record_id AND status = 'review' AND row_version = :row_version
RETURNING row_version

-- name: review_sample
UPDATE lab.sample SET status = :status, reviewed_by = :user_id, review_note = :review_note, signature_id = :signature_id
 WHERE id = :record_id AND status = 'review' AND row_version = :row_version
RETURNING row_version

-- name: list_oos
SELECT o.id, o.number, sa.number AS sample_number, sa.source_ref, r.test_key, r.value, o.status, o.outcome, o.opened_at,
       o.investigator_id
  FROM lab.oos o JOIN lab.sample sa ON sa.id = o.sample_id JOIN lab.result r ON r.id = o.result_id
 WHERE (NOT CAST(:open_only AS boolean) OR o.status <> 'closed')
   AND (CAST(:search AS text) IS NULL OR o.number ILIKE '%' || CAST(:search AS text) || '%'
        OR sa.number ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY o.opened_at DESC LIMIT 500

-- name: get_oos
SELECT o.*, sa.number AS sample_number, sa.source_kind, sa.source_ref, sp.number AS spec_number, sp.tests, r.test_key, r.value,
       r.text_value, r.entered_by AS analyst_id, ua.full_name AS analyst_name, ui.full_name AS investigator_name,
       up.full_name AS approved_by_name
  FROM lab.oos o JOIN lab.sample sa ON sa.id = o.sample_id JOIN lab.spec sp ON sp.id = sa.spec_id
  JOIN lab.result r ON r.id = o.result_id JOIN core.app_user ua ON ua.id = r.entered_by
  LEFT JOIN core.app_user ui ON ui.id = o.investigator_id LEFT JOIN core.app_user up ON up.id = o.approved_by
 WHERE o.id = :record_id

-- name: oos_phase
UPDATE lab.oos SET status = :status, investigator_id = :user_id, phase1 = coalesce(:phase1, phase1),
       assignable_cause = coalesce(:assignable_cause, assignable_cause), phase2 = coalesce(:phase2, phase2),
       outcome = :outcome, conclusion = :conclusion, deviation_ref = :deviation_ref
 WHERE id = :record_id AND status IN ('phase1', 'phase2') AND row_version = :row_version
RETURNING row_version

-- name: approve_oos
UPDATE lab.oos SET status = 'closed', approved_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND status = 'approval' AND row_version = :row_version
RETURNING row_version

-- name: return_oos
UPDATE lab.oos SET status = 'phase2', conclusion = :reason
 WHERE id = :record_id AND status = 'approval' AND row_version = :row_version
RETURNING row_version

-- name: invalidate_result
UPDATE lab.result SET status = 'invalidated', invalidated_reason = :reason WHERE id = :result_id AND status = 'valid' RETURNING id

-- name: batch_status_by_number
SELECT status FROM prod.batch WHERE number = :number
