-- Production and QC laboratory, third part (0034): settings, orders, planning, batch additions, samples, reagents, overview, schedule, reports.

-- name: ensure_production_setting
INSERT INTO prod.setting DEFAULT VALUES ON CONFLICT DO NOTHING

-- name: production_setting
SELECT require_production_review, require_sample_receipt, require_result_instrument, row_version FROM prod.setting

-- name: update_production_setting
UPDATE prod.setting SET require_production_review = :require_production_review, require_sample_receipt = :require_sample_receipt, require_result_instrument = :require_result_instrument
 WHERE row_version = :row_version RETURNING row_version

-- ---- production orders ----------------------------------------------------------------------------------
-- name: create_order
INSERT INTO prod.production_order (number, mbr_code, product, quantity, unit, due_on, priority, reference, created_by)
VALUES (:number, :mbr_code, :product, :quantity, :unit, :due_on, :priority, :reference, :user_id) RETURNING id, number

-- name: list_orders
SELECT o.id, o.number, o.mbr_code, o.product, o.quantity, o.unit, o.due_on, o.priority, o.reference, o.status, o.created_by, u.full_name AS created_by_name,
       coalesce(x.batches, 0) AS batches, coalesce(x.planned, 0) AS planned, coalesce(x.released, 0) AS released,
       o.status IN ('draft', 'approved') AND o.due_on < current_date AS overdue
  FROM prod.production_order o JOIN core.app_user u ON u.id = o.created_by
  LEFT JOIN LATERAL (SELECT count(*) AS batches, sum(b.planned_qty) FILTER (WHERE b.status <> 'rejected') AS planned, sum(b.yield_qty) FILTER (WHERE b.status = 'released') AS released
                       FROM prod.batch b WHERE b.order_id = o.id) x ON true
 WHERE (NOT CAST(:open_only AS boolean) OR o.status IN ('draft', 'approved'))
   AND (CAST(:search AS text) IS NULL OR o.number ILIKE '%' || CAST(:search AS text) || '%' OR o.product ILIKE '%' || CAST(:search AS text) || '%'
        OR o.reference ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY o.due_on, o.number LIMIT 500

-- name: get_order
SELECT o.*, u.full_name AS created_by_name, ua.full_name AS approved_by_name, coalesce(x.planned, 0) AS planned, coalesce(x.released, 0) AS released,
       o.status IN ('draft', 'approved') AND o.due_on < current_date AS overdue
  FROM prod.production_order o JOIN core.app_user u ON u.id = o.created_by LEFT JOIN core.app_user ua ON ua.id = o.approved_by
  LEFT JOIN LATERAL (SELECT sum(b.planned_qty) FILTER (WHERE b.status <> 'rejected') AS planned, sum(b.yield_qty) FILTER (WHERE b.status = 'released') AS released
                       FROM prod.batch b WHERE b.order_id = o.id) x ON true
 WHERE o.id = :record_id

-- name: order_batches
SELECT b.id, b.number, b.planned_qty, b.yield_qty, b.status, b.planned_start, b.planned_end FROM prod.batch b WHERE b.order_id = :record_id ORDER BY b.number

-- name: step_order
UPDATE prod.production_order SET status = :status, approved_by = CASE WHEN :status = 'approved' THEN CAST(:user_id AS uuid) ELSE approved_by END, note = coalesce(CAST(:note AS text), note)
 WHERE id = :record_id AND row_version = :row_version RETURNING row_version

-- name: change_order
UPDATE prod.production_order SET due_on = :due_on, priority = :priority, reference = :reference WHERE id = :record_id AND row_version = :row_version AND status IN ('draft', 'approved') RETURNING row_version

-- ---- batches: plan, hold, review --------------------------------------------------------------------------
-- name: plan_batch
UPDATE prod.batch SET planned_start = :planned_start, planned_end = :planned_end, line_id = :line_id, assigned_to = :assigned_to, plan_reason = :reason
 WHERE id = :record_id AND row_version = :row_version RETURNING row_version

-- name: hold_batch
UPDATE prod.batch SET hold_reason = :reason, held_by = :user_id WHERE id = :record_id AND row_version = :row_version AND hold_reason IS NULL RETURNING row_version

-- name: lift_hold
UPDATE prod.batch SET hold_reason = NULL WHERE id = :record_id AND row_version = :row_version AND hold_reason IS NOT NULL RETURNING row_version

-- name: review_batch
UPDATE prod.batch SET reviewed_by = :user_id, review_note = :review_note, review_signature = :signature_id
 WHERE id = :record_id AND status = 'completed' AND reviewed_by IS NULL AND row_version = :row_version RETURNING row_version

-- name: line_conflicts
SELECT b.id, b.number, b.planned_start, b.planned_end FROM prod.batch b
 WHERE b.line_id = :line_id AND b.id <> :record_id AND b.status IN ('planned', 'in_progress') AND b.planned_start <= CAST(:planned_end AS date) AND b.planned_end >= CAST(:planned_start AS date)
 ORDER BY b.planned_start

-- name: line_state
SELECT a.id, a.number, a.name, a.status, eng.fit_for_use(a.id) AS fit, c.status AS cleaning_status, c.done_at AS cleaned_at, c.clean_until,
       (SELECT m.product FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id WHERE b.line_id = a.id AND b.id <> :record_id AND b.started_at IS NOT NULL ORDER BY b.started_at DESC LIMIT 1) AS previous_product
  FROM eng.asset a LEFT JOIN LATERAL (SELECT x.status, x.done_at, x.clean_until FROM eng.cleaning x WHERE x.asset_id = a.id ORDER BY x.done_at DESC LIMIT 1) c ON true
 WHERE a.id = :line_id

-- name: usable_asset
SELECT id, number, name, kind, eng.fit_for_use(id) AS fit FROM eng.asset WHERE id = :asset_id

-- What the batch needs against what may be issued today, material by material.
-- name: batch_materials
SELECT x.material_code, max(m.name) AS name, max(x.unit) AS unit, sum(x.target_qty) AS needed, sum(CASE WHEN x.status = 'pending' THEN coalesce(d.taken, 0) ELSE x.value END) AS dispensed,
       max(m.id::text) AS material_id, coalesce(max(p.available), 0) AS available, coalesce(max(r.reserved), 0) AS reserved, min(p.next_expiry) AS next_expiry
  FROM prod.batch_step x JOIN prod.batch b ON b.id = x.batch_id
  LEFT JOIN LATERAL (SELECT sum(q.quantity) AS taken FROM prod.dispensing q WHERE q.step_id = x.id) d ON true
  LEFT JOIN stock.material m ON m.code = x.material_code
  LEFT JOIN LATERAL (SELECT sum(v.available) AS available, min(l.expiry_date) FILTER (WHERE v.available > 0) AS next_expiry FROM stock.position v JOIN stock.lot l ON l.id = v.lot_id WHERE v.material_id = m.id) p ON true
  LEFT JOIN LATERAL (SELECT sum(s.quantity - s.issued) AS reserved FROM stock.reservation s JOIN stock.requisition_line y ON y.id = s.line_id JOIN stock.requisition z ON z.id = y.requisition_id
                      WHERE z.batch_ref = b.number AND z.status = 'approved' AND NOT s.released AND y.material_id = m.id) r ON true
 WHERE x.batch_id = :record_id AND x.kind = 'material' GROUP BY x.material_code ORDER BY min(x.seq)

-- name: batch_open_investigations
SELECT 'oos' AS kind, o.id, o.number, o.status FROM lab.oos o JOIN lab.sample s ON s.id = o.sample_id WHERE s.source_kind = 'batch' AND s.source_ref = :number AND o.status <> 'closed'
UNION ALL SELECT 'oot', t.id, t.number, t.status FROM lab.oot t JOIN prod.batch_step p ON p.id = t.batch_step_id JOIN prod.batch b ON b.id = p.batch_id WHERE b.number = :number AND t.status <> 'closed'

-- name: batches_from_bulk
SELECT id, number, status FROM prod.batch WHERE source_batch_id = :record_id ORDER BY number

-- ---- weighing, readings, corrections, reconciliation ----------------------------------------------------------
-- name: add_dispensing
INSERT INTO prod.dispensing (batch_id, step_id, lot_number, gross, tare, quantity, asset_id, by_id)
VALUES (:record_id, :child_id, :lot_number, :gross, :tare, :quantity, :asset_id, :user_id) RETURNING id, quantity

-- name: batch_dispensings
SELECT d.id, d.step_id, s.seq, s.material_code, s.unit, d.lot_number, l.id AS lot_id, d.gross, d.tare, d.quantity, a.number AS asset_number, u.full_name AS by_name, d.at
  FROM prod.dispensing d JOIN prod.batch_step s ON s.id = d.step_id JOIN core.app_user u ON u.id = d.by_id LEFT JOIN eng.asset a ON a.id = d.asset_id LEFT JOIN stock.lot l ON l.number = d.lot_number
 WHERE d.batch_id = :record_id ORDER BY d.at

-- name: add_reading
INSERT INTO prod.ipc_reading (batch_id, step_id, seq, units, mean, within_limits, action, asset_id, by_id)
VALUES (:record_id, :child_id, 1, CAST(:units AS numeric[]), 0, true, :action, :asset_id, :user_id) RETURNING id, seq, mean, within_limits

-- name: batch_readings
SELECT r.id, r.step_id, s.seq AS step_seq, s.instruction, s.unit, s.min_value, s.max_value, r.seq, r.units, r.mean, r.within_limits, r.action, a.number AS asset_number, u.full_name AS by_name, r.at
  FROM prod.ipc_reading r JOIN prod.batch_step s ON s.id = r.step_id JOIN core.app_user u ON u.id = r.by_id LEFT JOIN eng.asset a ON a.id = r.asset_id
 WHERE r.batch_id = :record_id ORDER BY s.seq, r.seq

-- name: request_step_correction
INSERT INTO prod.step_correction (batch_id, step_id, old_value, new_value, reason, deviation_ref, requested_by)
VALUES (:record_id, :child_id, :old_value, :new_value, :reason, :deviation_ref, :user_id) RETURNING id

-- name: get_step_correction
SELECT * FROM prod.step_correction WHERE id = :child_id AND batch_id = :record_id

-- name: decide_step_correction
UPDATE prod.step_correction SET status = :status, decided_by = :user_id, signature_id = :signature_id WHERE id = :child_id AND status = 'requested' AND row_version = :row_version RETURNING row_version

-- name: batch_corrections
SELECT c.id, s.seq, s.instruction, s.unit, c.old_value, c.new_value, c.reason, c.deviation_ref, c.status, c.requested_by, u.full_name AS requested_by_name, c.requested_at, d.full_name AS decided_by_name, c.decided_at
  FROM prod.step_correction c JOIN prod.batch_step s ON s.id = c.step_id JOIN core.app_user u ON u.id = c.requested_by LEFT JOIN core.app_user d ON d.id = c.decided_by
 WHERE c.batch_id = :record_id ORDER BY c.requested_at

-- name: replace_reconciliation
UPDATE prod.reconciliation SET status = 'replaced' WHERE batch_id = :record_id AND lower(item) = lower(:item) AND status <> 'replaced' RETURNING id

-- name: add_reconciliation
INSERT INTO prod.reconciliation (batch_id, item, unit, issued, used, sampled, returned, destroyed, deviation_ref, recorded_by)
VALUES (:record_id, :item, :unit, :issued, :used, :sampled, :returned, :destroyed, :deviation_ref, :user_id) RETURNING id, difference, difference_pct, within_limit

-- name: get_reconciliation
SELECT * FROM prod.reconciliation WHERE id = :child_id AND batch_id = :record_id

-- name: verify_reconciliation
UPDATE prod.reconciliation SET status = 'verified', verified_by = :user_id, signature_id = :signature_id WHERE id = :child_id AND status = 'recorded' AND row_version = :row_version RETURNING row_version

-- name: batch_reconciliations
SELECT r.id, r.item, r.unit, r.issued, r.used, r.sampled, r.returned, r.destroyed, r.difference, r.difference_pct, r.limit_pct, r.within_limit, r.deviation_ref, r.status, r.recorded_by, r.row_version,
       u.full_name AS recorded_by_name, r.recorded_at, v.full_name AS verified_by_name, r.verified_at
  FROM prod.reconciliation r JOIN core.app_user u ON u.id = r.recorded_by LEFT JOIN core.app_user v ON v.id = r.verified_by
 WHERE r.batch_id = :record_id ORDER BY r.item, r.recorded_at

-- ---- files and documents -----------------------------------------------------------------------------------------
-- name: add_attachment
INSERT INTO prod.attachment (subject, subject_id, file_id, title, added_by) VALUES (:subject, :record_id, :file_id, :title, :user_id) RETURNING id

-- name: attachments
SELECT x.id, x.title, x.file_id, f.original_name, f.size_bytes, u.full_name AS added_by_name, x.added_at
  FROM prod.attachment x JOIN core.file_object f ON f.id = x.file_id JOIN core.app_user u ON u.id = x.added_by WHERE x.subject = :subject AND x.subject_id = :record_id ORDER BY x.added_at

-- name: production_documents
SELECT k.id, k.document_id, k.subject, d.number, d.title, d.status, d.department_id, v.version_no, v.effective_at, d.review_due
  FROM prod.document_link k JOIN docs.document d ON d.id = k.document_id AND docs.may_read(d.id, core.current_user_id(), NULL) LEFT JOIN docs.document_version v ON v.document_id = d.id AND v.status = 'effective'
 WHERE k.active AND (CAST(:record_id AS uuid) IS NULL AND k.subject_id IS NULL OR k.subject_id = :record_id) ORDER BY k.subject, d.number

-- name: link_production_document
INSERT INTO prod.document_link (subject, subject_id, document_id, linked_by) VALUES (:subject, :record_id, :document_id, :user_id) RETURNING id

-- name: end_production_link
UPDATE prod.document_link SET active = false WHERE id = :child_id AND active RETURNING id

-- ---- samples -------------------------------------------------------------------------------------------------------
-- name: receive_sample
UPDATE lab.sample SET received_by = :user_id, receipt_note = :receipt_note, storage = coalesce(CAST(:storage AS text), storage) WHERE id = :record_id AND row_version = :row_version AND received_by IS NULL RETURNING row_version

-- name: retain_sample
UPDATE lab.sample SET keep_until = :keep_until, retained_qty = :retained_qty, storage = coalesce(CAST(:storage AS text), storage) WHERE id = :record_id AND row_version = :row_version RETURNING row_version

-- name: dispose_sample
UPDATE lab.sample SET disposed_by = :user_id, disposal_note = :note WHERE id = :record_id AND row_version = :row_version AND disposed_by IS NULL RETURNING row_version

-- name: end_test_assignment
UPDATE lab.assignment SET active = false WHERE sample_id = :record_id AND test_key = :test_key AND active RETURNING id

-- name: assign_test
INSERT INTO lab.assignment (sample_id, test_key, assigned_to, due_on, assigned_by) VALUES (:record_id, :test_key, :assigned_to, :due_on, :user_id) RETURNING id

-- name: sample_assignments
SELECT g.test_key, g.assigned_to, u.full_name AS assigned_to_name, g.due_on FROM lab.assignment g JOIN core.app_user u ON u.id = g.assigned_to WHERE g.sample_id = :record_id AND g.active

-- name: add_result_reagent
INSERT INTO lab.result_reagent (result_id, reagent_id) VALUES (:result_id, :reagent_id) RETURNING id

-- name: get_lab_result
SELECT * FROM lab.result WHERE id = :child_id AND sample_id = :record_id

-- name: request_result_correction
INSERT INTO lab.result_correction (sample_id, result_id, new_value, new_text, new_replicates, new_inputs, reason, requested_by)
VALUES (:record_id, :child_id, :new_value, :new_text, CAST(:new_replicates AS numeric[]), CAST(:new_inputs AS jsonb), :reason, :user_id) RETURNING id

-- name: get_result_correction
SELECT c.*, r.test_key, r.value AS old_value, r.text_value AS old_text, r.asset_id, r.comment FROM lab.result_correction c JOIN lab.result r ON r.id = c.result_id WHERE c.id = :child_id AND c.sample_id = :record_id

-- name: decide_result_correction
UPDATE lab.result_correction SET status = :status, decided_by = :user_id, signature_id = :signature_id WHERE id = :child_id AND status = 'requested' AND row_version = :row_version RETURNING row_version

-- name: sample_corrections
SELECT c.id, r.test_key, r.value AS old_value, r.text_value AS old_text, c.new_value, c.new_text, c.new_replicates, c.new_inputs, c.reason, c.status, c.requested_by, c.row_version,
       u.full_name AS requested_by_name, c.requested_at, d.full_name AS decided_by_name, c.decided_at
  FROM lab.result_correction c JOIN lab.result r ON r.id = c.result_id JOIN core.app_user u ON u.id = c.requested_by LEFT JOIN core.app_user d ON d.id = c.decided_by
 WHERE c.sample_id = :record_id ORDER BY c.requested_at

-- ---- reagents, standards and solutions ---------------------------------------------------------------------------------
-- name: create_reagent
INSERT INTO lab.reagent (number, name, kind, source, source_lot, lot_number, parent_id, preparation, received_on, expiry_date, open_days, strength, strength_unit, storage, registered_by)
VALUES (:number, :name, :kind, :source, :source_lot, :lot_number, :parent_id, :preparation, :received_on, :expiry_date, :open_days, :strength, :strength_unit, :storage, :user_id) RETURNING id, number

-- name: list_reagents
SELECT g.id, g.number, g.name, g.kind, g.source, g.source_lot, g.expiry_date, g.opened_on, g.use_by, g.strength, g.strength_unit, g.storage, g.status, g.registered_by, u.full_name AS registered_by_name,
       g.status = 'approved' AND g.use_by < current_date AS expired, g.status = 'approved' AND g.use_by BETWEEN current_date AND current_date + 30 AS expiring,
       (SELECT count(*) FROM lab.result_reagent x WHERE x.reagent_id = g.id) AS uses
  FROM lab.reagent g JOIN core.app_user u ON u.id = g.registered_by
 WHERE (NOT CAST(:open_only AS boolean) OR g.status IN ('waiting', 'approved'))
   AND (CAST(:search AS text) IS NULL OR g.number ILIKE '%' || CAST(:search AS text) || '%' OR g.name ILIKE '%' || CAST(:search AS text) || '%' OR g.source_lot ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY g.use_by, g.number LIMIT 500

-- name: get_reagent
SELECT g.*, u.full_name AS registered_by_name, a.full_name AS approved_by_name, p.number AS parent_number, p.name AS parent_name, l.id AS lot_id,
       g.status = 'approved' AND g.use_by < current_date AS expired, g.status = 'approved' AND g.use_by BETWEEN current_date AND current_date + 30 AS expiring
  FROM lab.reagent g JOIN core.app_user u ON u.id = g.registered_by LEFT JOIN core.app_user a ON a.id = g.approved_by LEFT JOIN lab.reagent p ON p.id = g.parent_id
  LEFT JOIN stock.lot l ON l.number = g.lot_number
 WHERE g.id = :record_id

-- name: decide_reagent
UPDATE lab.reagent SET status = :status, approved_by = :user_id, signature_id = :signature_id, note = CAST(:note AS text) WHERE id = :record_id AND status = 'waiting' AND row_version = :row_version RETURNING row_version

-- name: open_reagent
UPDATE lab.reagent SET opened_on = :opened_on WHERE id = :record_id AND status = 'approved' AND opened_on IS NULL AND row_version = :row_version RETURNING row_version

-- name: finish_reagent
UPDATE lab.reagent SET status = 'finished', note = :note WHERE id = :record_id AND status IN ('waiting', 'approved') AND row_version = :row_version RETURNING row_version

-- name: reagent_results
SELECT s.id, s.number, r.test_key, s.source_ref, s.status, r.value, r.text_value, r.within_spec, r.entered_at, u.full_name AS entered_by_name
  FROM lab.result_reagent x JOIN lab.result r ON r.id = x.result_id JOIN lab.sample s ON s.id = r.sample_id JOIN core.app_user u ON u.id = r.entered_by
 WHERE x.reagent_id = :record_id ORDER BY r.entered_at DESC LIMIT 200

-- name: reagent_children
SELECT id, number, name, status, use_by FROM lab.reagent WHERE parent_id = :record_id ORDER BY number

-- ---- choices for the forms ------------------------------------------------------------------------------------------------
-- name: choose_mbrs
SELECT id, code AS value, code || ' ' || product || ' (' || batch_size::float8 || ' ' || unit || ')' AS label FROM prod.mbr WHERE status = 'approved' ORDER BY code

-- name: choose_specs
SELECT id, code AS value, code || ' ' || subject AS label FROM lab.spec WHERE status = 'approved' ORDER BY code

-- name: choose_orders
SELECT id, id::text AS value, number || ' ' || product || ' (' || quantity::float8 || ' ' || unit || ')' AS label FROM prod.production_order WHERE status = 'approved' ORDER BY due_on

-- name: choose_bulk
SELECT b.id, b.id::text AS value, b.number || ' ' || m.product || ' (' || replace(b.status, '_', ' ') || ')' AS label FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE m.kind = 'manufacturing' AND b.status IN ('completed', 'released') AND b.hold_reason IS NULL ORDER BY b.number DESC LIMIT 200

-- name: choose_open_batches
SELECT b.id, b.number AS value, b.number || ' ' || m.product AS label FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id WHERE b.status NOT IN ('released', 'rejected') ORDER BY b.number DESC LIMIT 300

-- name: choose_prod_assets
SELECT id, id::text AS value, number || ' ' || name || CASE WHEN eng.fit_for_use(id) THEN '' ELSE ' (not fit for use)' END AS label, kind FROM eng.asset WHERE status <> 'retired' ORDER BY number

-- name: choose_reagents
SELECT id, id::text AS value, number || ' ' || name || coalesce(' (' || strength::float8 || ' ' || strength_unit || ')', '') AS label FROM lab.reagent WHERE status = 'approved' AND use_by >= current_date ORDER BY name, number

-- name: choose_methods
SELECT id, code AS value, code || ' ' || title AS label FROM lab.method WHERE status = 'approved' ORDER BY code

-- ---- overview ---------------------------------------------------------------------------------------------------------------------
-- name: production_counts
SELECT b.*, o.*, s.*, q.*, g.*, p.*, m.*, i.*
  FROM (SELECT count(*) FILTER (WHERE status = 'planned') AS batches_planned, count(*) FILTER (WHERE status = 'in_progress') AS batches_running,
               count(*) FILTER (WHERE status = 'completed') AS batches_completed, count(*) FILTER (WHERE status = 'completed' AND reviewed_by IS NULL) AS batches_to_review,
               count(*) FILTER (WHERE hold_reason IS NOT NULL AND status NOT IN ('released', 'rejected')) AS batches_held,
               count(*) FILTER (WHERE status IN ('planned', 'in_progress') AND (planned_end < current_date OR (status = 'planned' AND planned_start < current_date))) AS batches_late,
               count(*) FILTER (WHERE status = 'planned' AND planned_start IS NULL) AS batches_unplanned,
               count(*) FILTER (WHERE status = 'planned' AND planned_start BETWEEN current_date AND current_date + 7) AS batches_next_week FROM prod.batch) b,
       (SELECT count(*) FILTER (WHERE status = 'draft') AS orders_to_approve, count(*) FILTER (WHERE status = 'approved') AS orders_open,
               count(*) FILTER (WHERE status IN ('draft', 'approved') AND due_on < current_date) AS orders_late FROM prod.production_order) o,
       (SELECT count(*) FILTER (WHERE status = 'testing') AS samples_testing, count(*) FILTER (WHERE status = 'testing' AND received_at IS NULL AND source_kind <> 'stability') AS samples_to_receive,
               count(*) FILTER (WHERE status = 'review') AS samples_to_review, count(*) FILTER (WHERE status IN ('testing', 'review') AND due_on < current_date) AS samples_late,
               count(*) FILTER (WHERE status IN ('approved', 'rejected') AND disposed_at IS NULL AND keep_until < current_date) AS samples_to_dispose FROM lab.sample) s,
       (SELECT (SELECT count(*) FROM lab.oos WHERE status <> 'closed') AS oos_open, (SELECT count(*) FROM lab.oot WHERE status <> 'closed') AS oot_open,
               (SELECT count(*) FROM prod.step_correction WHERE status = 'requested') + (SELECT count(*) FROM lab.result_correction WHERE status = 'requested') AS corrections_open) q,
       (SELECT count(*) FILTER (WHERE status = 'waiting') AS reagents_waiting, count(*) FILTER (WHERE status = 'approved' AND use_by < current_date) AS reagents_expired,
               count(*) FILTER (WHERE status = 'approved' AND use_by BETWEEN current_date AND current_date + 30) AS reagents_expiring FROM lab.reagent) g,
       (SELECT count(*) FILTER (WHERE x.due_date < current_date) AS pulls_overdue, count(*) FILTER (WHERE x.due_date BETWEEN current_date AND current_date + 14) AS pulls_due
          FROM lab.stability_pull x JOIN lab.stability_study st ON st.id = x.study_id WHERE x.sample_id IS NULL AND st.status = 'active') p,
       (SELECT count(*) AS methods_overdue FROM lab.method WHERE status = 'approved' AND review_due < current_date) m,
       (SELECT count(*) AS instruments, count(*) FILTER (WHERE NOT eng.fit_for_use(id)) AS instruments_unfit FROM eng.asset WHERE kind = 'instrument' AND status <> 'retired') i

-- name: production_months
SELECT to_char(g.m, 'YYYY-MM') AS month,
       (SELECT count(*) FROM prod.batch b WHERE b.status = 'released' AND date_trunc('month', b.released_at AT TIME ZONE :tz) = g.m) AS released,
       (SELECT count(*) FROM prod.batch b WHERE b.status = 'rejected' AND date_trunc('month', b.released_at AT TIME ZONE :tz) = g.m) AS rejected,
       (SELECT count(*) FROM lab.sample s WHERE s.status = 'approved' AND date_trunc('month', s.reviewed_at AT TIME ZONE :tz) = g.m) AS samples_approved,
       (SELECT count(*) FROM lab.sample s WHERE s.status = 'rejected' AND date_trunc('month', s.reviewed_at AT TIME ZONE :tz) = g.m) AS samples_rejected
  FROM generate_series(date_trunc('month', now() AT TIME ZONE :tz) - interval '11 months', date_trunc('month', now() AT TIME ZONE :tz), interval '1 month') AS g(m) ORDER BY g.m

-- name: running_batches
SELECT b.id, b.number, m.product, a.number AS line, b.planned_end, b.hold_reason IS NOT NULL AS on_hold, (SELECT count(*) FROM prod.batch_step s WHERE s.batch_id = b.id) AS steps_total,
       (SELECT count(*) FROM prod.batch_step s WHERE s.batch_id = b.id AND s.status <> 'pending') AS steps_done,
       (SELECT coalesce(s.stage || ': ', '') || s.instruction FROM prod.batch_step s WHERE s.batch_id = b.id AND s.status = 'pending' ORDER BY s.seq LIMIT 1) AS next_step
  FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id LEFT JOIN eng.asset a ON a.id = b.line_id WHERE b.status = 'in_progress' ORDER BY b.planned_end NULLS LAST, b.started_at LIMIT 8

-- name: samples_in_work
SELECT s.id, s.number, s.source_kind, s.source_ref, s.priority, s.due_on, s.status, coalesce(s.due_on < current_date, false) AS overdue, jsonb_array_length(p.tests) AS tests_total,
       (SELECT count(*) FROM lab.result r WHERE r.sample_id = s.id AND r.status = 'valid') AS tests_done
  FROM lab.sample s JOIN lab.spec p ON p.id = s.spec_id WHERE s.status IN ('testing', 'review') ORDER BY array_position(ARRAY['urgent', 'high', 'normal', 'low'], s.priority), s.due_on NULLS LAST, s.sampled_at LIMIT 8

-- ---- schedule -----------------------------------------------------------------------------------------------------------------------
-- name: schedule_batches
SELECT b.id, b.number, m.product, m.kind, b.status, b.planned_qty, m.unit, b.planned_start, b.planned_end, b.first_start, b.first_end, b.moved, b.line_id, b.assigned_to, u.full_name AS assigned_to_name,
       o.number AS order_number, o.priority, b.hold_reason IS NOT NULL AS on_hold, (b.started_at AT TIME ZONE :tz)::date AS started_on, (b.completed_at AT TIME ZONE :tz)::date AS completed_on, b.row_version,
       b.status IN ('planned', 'in_progress') AND (b.planned_end < current_date OR (b.status = 'planned' AND b.planned_start < current_date)) AS late
  FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id LEFT JOIN prod.production_order o ON o.id = b.order_id LEFT JOIN core.app_user u ON u.id = b.assigned_to
 WHERE (b.planned_start <= CAST(:date_to AS date) AND greatest(b.planned_end, (b.completed_at AT TIME ZONE :tz)::date) >= CAST(:date_from AS date))
    OR (b.planned_start IS NULL AND b.status IN ('planned', 'in_progress'))
 ORDER BY b.planned_start NULLS LAST, b.number LIMIT 500

-- name: schedule_lines
SELECT a.id, a.number, a.name, eng.fit_for_use(a.id) AS fit, (SELECT count(*) FROM eng.work_order w WHERE w.asset_id = a.id AND w.status IN ('open', 'in_progress')) AS work_open
  FROM eng.asset a WHERE a.id IN (SELECT b.line_id FROM prod.batch b WHERE b.line_id IS NOT NULL) AND a.status <> 'retired' ORDER BY a.number

-- name: stability_schedule
SELECT x.id, x.month, x.due_date, x.sample_id, s.number AS sample_number, s.status AS sample_status, t.id AS study_id, t.number AS study_number, t.product, t.batch_ref, t.condition, t.study_type,
       x.sample_id IS NULL AND x.due_date < current_date AS overdue, (x.pulled_at AT TIME ZONE :tz)::date AS pulled_on
  FROM lab.stability_pull x JOIN lab.stability_study t ON t.id = x.study_id LEFT JOIN lab.sample s ON s.id = x.sample_id
 WHERE t.status = 'active' AND ((x.sample_id IS NULL AND x.due_date <= CAST(:date_to AS date)) OR x.due_date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date)) ORDER BY x.due_date, t.number LIMIT 1000

-- name: lab_instruments
SELECT a.id, a.number, a.name, a.location, a.status, a.manufacturer, a.model, eng.fit_for_use(a.id) AS fit, eng.calibration_due(a.id) AS calibration_due, eng.qualification_state(a.id) AS qualification,
       (SELECT count(*) FROM lab.result r WHERE r.asset_id = a.id AND r.entered_at >= now() - interval '30 days') AS results_30, (SELECT max(r.entered_at) FROM lab.result r WHERE r.asset_id = a.id) AS last_used
  FROM eng.asset a WHERE a.kind = 'instrument' AND a.status <> 'retired' ORDER BY a.number

-- ---- tasks ----------------------------------------------------------------------------------------------------------------------------
-- name: steps_to_verify
SELECT DISTINCT b.id, b.number, m.product, count(*) OVER (PARTITION BY b.id) AS steps FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id JOIN prod.batch_step s ON s.batch_id = b.id
 WHERE b.status = 'in_progress' AND b.hold_reason IS NULL AND s.status = 'done' AND s.critical AND s.performed_by <> :user_id ORDER BY b.number

-- name: clearances_to_verify
SELECT b.id, b.number, m.product FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id WHERE b.status = 'planned' AND b.clearance_by IS NOT NULL AND b.clearance_by <> :user_id AND b.hold_reason IS NULL ORDER BY b.number

-- name: my_batches
SELECT b.id, b.number, m.product, b.status, b.planned_start FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE b.assigned_to = :user_id AND (b.status = 'in_progress' OR (b.status = 'planned' AND b.planned_start <= current_date + 7)) ORDER BY b.planned_start

-- name: step_corrections_open
SELECT b.id, b.number, s.seq FROM prod.step_correction c JOIN prod.batch b ON b.id = c.batch_id JOIN prod.batch_step s ON s.id = c.step_id WHERE c.status = 'requested' AND c.requested_by <> :user_id ORDER BY c.requested_at

-- name: reconciliations_to_verify
SELECT b.id, b.number, r.item FROM prod.reconciliation r JOIN prod.batch b ON b.id = r.batch_id WHERE r.status = 'recorded' AND b.status = 'in_progress' AND r.recorded_by <> :user_id ORDER BY r.recorded_at

-- name: result_corrections_open
SELECT s.id, s.number, r.test_key FROM lab.result_correction c JOIN lab.sample s ON s.id = c.sample_id JOIN lab.result r ON r.id = c.result_id WHERE c.status = 'requested' AND c.requested_by <> :user_id ORDER BY c.requested_at

-- name: my_tests
SELECT s.id, s.number, s.source_ref, count(*) AS tests, min(g.due_on) AS due_on FROM lab.assignment g JOIN lab.sample s ON s.id = g.sample_id
 WHERE g.active AND g.assigned_to = :user_id AND s.status = 'testing' AND NOT EXISTS (SELECT 1 FROM lab.result r WHERE r.sample_id = s.id AND r.test_key = g.test_key AND r.status = 'valid')
 GROUP BY s.id, s.number, s.source_ref ORDER BY min(g.due_on) NULLS LAST, s.number

-- ---- reports: the first column opens the record named by _kind and _id ----------------------------------------------------------------------
-- name: report_prod_batches
SELECT 'batches' AS _kind, b.id AS _id, b.number AS batch, m.product, m.number AS master_record, b.status, b.planned_qty AS planned, b.yield_qty AS yield, m.unit, b.yield_pct AS yield_percent, a.number AS line,
       b.started_at AS started, b.completed_at AS completed, b.released_at AS decided, cardinality(b.deviations) AS deviations
  FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id LEFT JOIN eng.asset a ON a.id = b.line_id
 WHERE (b.created_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) ORDER BY b.number

-- name: report_prod_plan
SELECT 'batches' AS _kind, b.id AS _id, b.number AS batch, m.product, a.number AS line, b.first_start AS first_planned_start, b.planned_start, (b.started_at AT TIME ZONE :tz)::date AS started_on,
       (b.started_at AT TIME ZONE :tz)::date - b.first_start AS start_days_late, b.first_end AS first_planned_end, b.planned_end, (b.completed_at AT TIME ZONE :tz)::date AS completed_on,
       (b.completed_at AT TIME ZONE :tz)::date - b.first_end AS end_days_late, b.moved AS times_moved, b.plan_reason AS last_reason
  FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id LEFT JOIN eng.asset a ON a.id = b.line_id
 WHERE b.first_start BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) ORDER BY b.first_start, b.number

-- name: report_prod_yield
SELECT 'batches' AS _kind, b.id AS _id, b.number AS batch, m.product, b.planned_qty AS planned, b.yield_qty AS yield, m.unit, b.yield_pct AS yield_percent, m.yield_min_pct AS lower_limit_percent, m.yield_max_pct AS upper_limit_percent,
       CASE WHEN m.yield_min_pct IS NULL AND m.yield_max_pct IS NULL THEN 'no limits' WHEN b.yield_pct BETWEEN coalesce(m.yield_min_pct, 0) AND coalesce(m.yield_max_pct, 1e9) THEN 'within' ELSE 'outside' END AS verdict,
       b.yield_deviation AS deviation, b.completed_at AS completed
  FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id WHERE (b.completed_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) ORDER BY b.completed_at

-- name: report_prod_materials
SELECT 'batches' AS _kind, b.id AS _id, b.number AS batch, m.product, s.seq AS step, s.material_code AS material, s.target_qty AS target, s.value AS dispensed, s.unit, s.value - s.target_qty AS difference, s.lot_number AS lots,
       s.within_limits, s.deviation_ref AS deviation, u.full_name AS dispensed_by, v.full_name AS verified_by, s.performed_at AS at
  FROM prod.batch_step s JOIN prod.batch b ON b.id = s.batch_id JOIN prod.mbr m ON m.id = b.mbr_id JOIN core.app_user u ON u.id = s.performed_by LEFT JOIN core.app_user v ON v.id = s.verified_by
 WHERE s.kind = 'material' AND (s.performed_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) ORDER BY s.performed_at

-- name: report_prod_limits
SELECT 'batches' AS _kind, b.id AS _id, b.number AS batch, m.product, s.seq AS step, s.instruction, 'step' AS what, s.value, s.min_value AS lower_limit, s.max_value AS upper_limit, s.unit, s.deviation_ref AS deviation, NULL AS action, s.performed_at AS at
  FROM prod.batch_step s JOIN prod.batch b ON b.id = s.batch_id JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE NOT s.within_limits AND (s.performed_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date)
UNION ALL
SELECT 'batches', b.id, b.number, m.product, s.seq, s.instruction, 'reading ' || r.seq, r.mean, s.min_value, s.max_value, s.unit, s.deviation_ref, r.action, r.at
  FROM prod.ipc_reading r JOIN prod.batch_step s ON s.id = r.step_id JOIN prod.batch b ON b.id = r.batch_id JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE NOT r.within_limits AND (r.at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) ORDER BY at

-- name: report_prod_reconciliation
SELECT 'batches' AS _kind, b.id AS _id, b.number AS batch, m.product, r.item, r.unit, r.issued, r.used, r.sampled, r.returned, r.destroyed, r.difference, r.difference_pct AS difference_percent, r.limit_pct AS limit_percent, r.within_limit,
       r.deviation_ref AS deviation, r.status, r.recorded_at AS at
  FROM prod.reconciliation r JOIN prod.batch b ON b.id = r.batch_id JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE r.status <> 'replaced' AND (r.recorded_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) ORDER BY b.number, r.item

-- name: report_prod_corrections
SELECT 'batches' AS _kind, b.id AS _id, b.number AS record, 'step ' || s.seq AS what, c.old_value::text AS original, c.new_value::text AS corrected, c.reason, c.status, u.full_name AS requested_by, c.requested_at AS at, d.full_name AS decided_by, c.decided_at AS decided
  FROM prod.step_correction c JOIN prod.batch b ON b.id = c.batch_id JOIN prod.batch_step s ON s.id = c.step_id JOIN core.app_user u ON u.id = c.requested_by LEFT JOIN core.app_user d ON d.id = c.decided_by
 WHERE (c.requested_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date)
UNION ALL
SELECT 'samples', s.id, s.number, r.test_key, coalesce(r.value::text, r.text_value), coalesce(n.value::text, n.text_value, c.new_value::text, c.new_text, c.new_replicates::text, c.new_inputs::text), c.reason, c.status, u.full_name, c.requested_at, d.full_name, c.decided_at
  FROM lab.result_correction c JOIN lab.sample s ON s.id = c.sample_id JOIN lab.result r ON r.id = c.result_id LEFT JOIN lab.result n ON n.corrects = r.id JOIN core.app_user u ON u.id = c.requested_by LEFT JOIN core.app_user d ON d.id = c.decided_by
 WHERE (c.requested_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) ORDER BY at

-- name: report_lab_samples
SELECT 'samples' AS _kind, s.id AS _id, s.number AS sample, s.sample_type AS type, s.source_kind || ' ' || s.source_ref AS sample_of, p.number AS specification, s.status, s.sampled_at AS sampled, s.received_at AS received, s.due_on, s.submitted_at AS submitted,
       s.reviewed_at AS reviewed, round(extract(epoch FROM s.reviewed_at - coalesce(s.received_at, s.sampled_at)) / 86400, 1) AS days_to_result
  FROM lab.sample s JOIN lab.spec p ON p.id = s.spec_id WHERE (s.sampled_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) ORDER BY s.sampled_at

-- name: report_lab_results
SELECT 'samples' AS _kind, s.id AS _id, s.number AS sample, s.source_ref AS sample_of, r.test_key AS test, r.method_number AS method, coalesce(r.value::text, r.text_value) AS result, r.rsd AS rsd_percent, r.within_spec AS within_specification, r.status,
       a.number AS instrument, u.full_name AS analyst, r.entered_at AS at, r.invalidated_reason AS why_invalid
  FROM lab.result r JOIN lab.sample s ON s.id = r.sample_id JOIN core.app_user u ON u.id = r.entered_by LEFT JOIN eng.asset a ON a.id = r.asset_id
 WHERE (r.entered_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) ORDER BY r.entered_at LIMIT 5000

-- name: report_lab_investigations
SELECT 'oos' AS _kind, o.id AS _id, o.number AS record, 'out of specification' AS kind, s.number AS sample, s.source_ref AS sample_of, r.test_key AS test, coalesce(r.value::text, r.text_value) AS result, o.status, o.outcome, o.deviation_ref AS deviation, o.opened_at AS opened, o.approved_at AS closed
  FROM lab.oos o JOIN lab.sample s ON s.id = o.sample_id JOIN lab.result r ON r.id = o.result_id WHERE (o.opened_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date)
UNION ALL
SELECT 'oot', o.id, o.number, 'out of trend', NULL, o.subject, NULL, o.value::text, o.status, o.action, o.deviation_ref, o.opened_at, o.closed_at
  FROM lab.oot o WHERE (o.opened_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) ORDER BY opened

-- name: report_lab_workload
SELECT u.full_name AS analyst, count(*) FILTER (WHERE x.done) AS results_entered, count(*) FILTER (WHERE NOT x.done) AS tests_waiting, count(*) FILTER (WHERE NOT x.done AND x.due_on < current_date) AS tests_overdue
  FROM (SELECT r.entered_by AS who, true AS done, NULL::date AS due_on FROM lab.result r WHERE (r.entered_at AT TIME ZONE :tz)::date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date)
        UNION ALL
        SELECT g.assigned_to, false, g.due_on FROM lab.assignment g JOIN lab.sample s ON s.id = g.sample_id AND s.status = 'testing'
         WHERE g.active AND NOT EXISTS (SELECT 1 FROM lab.result r WHERE r.sample_id = g.sample_id AND r.test_key = g.test_key AND r.status = 'valid')) x JOIN core.app_user u ON u.id = x.who
 GROUP BY u.id, u.full_name ORDER BY u.full_name

-- name: report_lab_reagents
SELECT 'reagents' AS _kind, g.id AS _id, g.number, g.name, g.kind, g.source, g.source_lot, g.status, g.received_on, g.opened_on, g.expiry_date, g.use_by, g.use_by - current_date AS days_left,
       (SELECT count(*) FROM lab.result_reagent x WHERE x.reagent_id = g.id) AS results FROM lab.reagent g WHERE g.status IN ('waiting', 'approved') ORDER BY g.use_by

-- name: report_lab_retained
SELECT 'samples' AS _kind, s.id AS _id, s.number AS sample, s.source_kind || ' ' || s.source_ref AS sample_of, s.status, s.storage, s.retained_qty AS retained, s.unit, s.keep_until, s.keep_until < current_date AS may_be_disposed_of
  FROM lab.sample s WHERE s.disposed_at IS NULL AND (s.keep_until IS NOT NULL OR s.retained_qty > 0) ORDER BY s.keep_until NULLS LAST LIMIT 2000

-- ---- signatures of a record with those on its parts --------------------------------------------------------------------------------
-- name: batch_signatures
SELECT g.id, g.record_version, g.meaning, g.signer_user_id, g.signer_username, g.signer_name, g.signed_at, g.content_sha256, g.auth_method, g.reason, x.about
  FROM (SELECT 'prod.batch' AS t, CAST(:record_id AS uuid) AS id, NULL AS about
        UNION ALL SELECT 'prod.batch_step', s.id, 'step ' || s.seq FROM prod.batch_step s WHERE s.batch_id = :record_id
        UNION ALL SELECT 'prod.step_correction', c.id, 'correction of step ' || s.seq FROM prod.step_correction c JOIN prod.batch_step s ON s.id = c.step_id WHERE s.batch_id = :record_id
        UNION ALL SELECT 'prod.reconciliation', r.id, 'reconciliation of ' || r.item FROM prod.reconciliation r WHERE r.batch_id = :record_id) x
  JOIN core.e_signature g ON g.record_table = x.t AND g.record_id = x.id::text ORDER BY g.signed_at

-- name: sample_signatures
SELECT g.id, g.record_version, g.meaning, g.signer_user_id, g.signer_username, g.signer_name, g.signed_at, g.content_sha256, g.auth_method, g.reason, x.about
  FROM (SELECT 'lab.sample' AS t, CAST(:record_id AS uuid) AS id, NULL AS about
        UNION ALL SELECT 'lab.result_correction', c.id, 'correction of ' || replace(r.test_key, '_', ' ') FROM lab.result_correction c JOIN lab.result r ON r.id = c.result_id WHERE r.sample_id = :record_id) x
  JOIN core.e_signature g ON g.record_table = x.t AND g.record_id = x.id::text ORDER BY g.signed_at
