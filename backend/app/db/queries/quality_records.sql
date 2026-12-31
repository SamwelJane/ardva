-- Quality management, second part: change control, complaints, returns,
-- recalls, suppliers, audits and management review.

-- ---- change control ---------------------------------------------------------------------------

-- name: create_change
INSERT INTO quality.change_request (number, title, description, justification, change_type, temporary_until, department_id,
                                    proposed_by)
VALUES (:number, :title, :description, :justification, :change_type, :temporary_until, :department_id, :proposed_by)
RETURNING id, number

-- name: list_changes
SELECT c.id, c.number, c.title, c.change_type, c.status, c.risk, c.proposed_at, u.full_name AS proposed_by_name,
       c.proposed_by, c.assessed_by,
       (SELECT count(*) FROM quality.change_action a WHERE a.change_id = c.id AND a.status = 'open') AS open_actions
  FROM quality.change_request c JOIN core.app_user u ON u.id = c.proposed_by
 WHERE (NOT CAST(:open_only AS boolean) OR c.status NOT IN ('closed', 'rejected'))
   AND (CAST(:search AS text) IS NULL OR c.number ILIKE '%' || CAST(:search AS text) || '%'
        OR c.title ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY c.proposed_at DESC LIMIT 500

-- name: get_change
SELECT c.*, up.full_name AS proposed_by_name, ua.full_name AS assessed_by_name, uap.full_name AS approved_by_name,
       uc.full_name AS closed_by_name, dep.name AS department_name
  FROM quality.change_request c
  JOIN core.app_user up ON up.id = c.proposed_by
  LEFT JOIN core.app_user ua ON ua.id = c.assessed_by
  LEFT JOIN core.app_user uap ON uap.id = c.approved_by
  LEFT JOIN core.app_user uc ON uc.id = c.closed_by
  LEFT JOIN core.department dep ON dep.id = c.department_id
 WHERE c.id = :record_id

-- name: change_actions
SELECT a.id, a.seq, a.description, a.owner_id, u.full_name AS owner_name, a.due_date, a.status, a.note, a.done_at,
       a.row_version, a.status = 'open' AND a.due_date < current_date AS overdue
  FROM quality.change_action a JOIN core.app_user u ON u.id = a.owner_id
 WHERE a.change_id = :record_id ORDER BY a.seq

-- name: assess_change
UPDATE quality.change_request
   SET status = 'approval', risk = :risk, impact_assessment = :impact_assessment, regulatory_impact = :regulatory_impact,
       validation_needed = :validation_needed, training_needed = :training_needed, documents_affected = :documents_affected,
       assessed_by = :user_id
 WHERE id = :record_id AND status = 'proposed' AND row_version = :row_version
RETURNING row_version

-- name: return_change
UPDATE quality.change_request SET status = 'proposed', returned_reason = :reason
 WHERE id = :record_id AND status = 'approval' AND row_version = :row_version
RETURNING row_version

-- name: decide_change
UPDATE quality.change_request
   SET status = :status, approved_by = :user_id, approval_signature = :signature_id, rejected_reason = :rejected_reason
 WHERE id = :record_id AND status = 'approval' AND row_version = :row_version
RETURNING row_version

-- name: add_change_action
INSERT INTO quality.change_action (change_id, seq, description, owner_id, due_date)
VALUES (:record_id, (SELECT coalesce(max(seq), 0) + 1 FROM quality.change_action WHERE change_id = :record_id),
        :description, :owner_id, :due_date)
RETURNING id, seq

-- name: get_change_action
SELECT a.*, c.status AS change_status FROM quality.change_action a JOIN quality.change_request c ON c.id = a.change_id
 WHERE a.id = :child_id AND a.change_id = :record_id

-- name: finish_change_action
UPDATE quality.change_action SET status = :status, note = :note
 WHERE id = :child_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: change_implemented
UPDATE quality.change_request SET status = 'review', implemented_note = :implemented_note
 WHERE id = :record_id AND status = 'implementation' AND row_version = :row_version
RETURNING row_version

-- name: close_change
UPDATE quality.change_request SET status = 'closed', closed_by = :user_id, review_text = :review_text,
       close_signature = :signature_id
 WHERE id = :record_id AND status = 'review' AND row_version = :row_version
RETURNING row_version

-- ---- complaints ---------------------------------------------------------------------------------

-- name: create_complaint
INSERT INTO quality.complaint (number, received_at, channel, complainant, contact, product, batch, description, category,
                               adverse_event, recorded_by)
VALUES (:number, :received_at, :channel, :complainant, :contact, :product, :batch, :description, :category, :adverse_event,
        :recorded_by)
RETURNING id, number

-- name: list_complaints
SELECT c.id, c.number, c.product, c.batch, c.category, c.adverse_event, c.status, c.classification, c.received_at,
       c.due_date, c.investigator_id, ui.full_name AS investigator_name, c.complainant,
       c.status IN ('received', 'investigation', 'approval') AND c.due_date < current_date AS overdue
  FROM quality.complaint c LEFT JOIN core.app_user ui ON ui.id = c.investigator_id
 WHERE (NOT CAST(:open_only AS boolean) OR c.status <> 'closed')
   AND (CAST(:search AS text) IS NULL OR c.number ILIKE '%' || CAST(:search AS text) || '%'
        OR c.product ILIKE '%' || CAST(:search AS text) || '%' OR c.batch = CAST(:search AS text))
 ORDER BY c.received_at DESC LIMIT 500

-- name: get_complaint
SELECT c.*, ur.full_name AS recorded_by_name, ui.full_name AS investigator_name, ut.full_name AS triaged_by_name,
       uc.full_name AS closed_by_name, d.number AS deviation_number
  FROM quality.complaint c
  JOIN core.app_user ur ON ur.id = c.recorded_by
  LEFT JOIN core.app_user ui ON ui.id = c.investigator_id
  LEFT JOIN core.app_user ut ON ut.id = c.triaged_by
  LEFT JOIN core.app_user uc ON uc.id = c.closed_by
  LEFT JOIN quality.deviation d ON d.id = c.deviation_id
 WHERE c.id = :record_id

-- name: triage_complaint
UPDATE quality.complaint SET status = 'investigation', classification = :classification, investigator_id = :investigator_id,
       due_date = :due_date, triaged_by = :user_id
 WHERE id = :record_id AND status = 'received' AND row_version = :row_version
RETURNING row_version

-- name: save_complaint_investigation
UPDATE quality.complaint
   SET batch_record_reviewed = :batch_record_reviewed, retained_sample_tested = :retained_sample_tested, finding = :finding,
       root_cause = :root_cause, conclusion = :conclusion, pv_reference = :pv_reference, deviation_id = :deviation_id
 WHERE id = :record_id AND status = 'investigation' AND row_version = :row_version
RETURNING row_version

-- name: submit_complaint
UPDATE quality.complaint SET status = 'approval'
 WHERE id = :record_id AND status = 'investigation' AND row_version = :row_version
RETURNING row_version

-- name: return_complaint
UPDATE quality.complaint SET status = 'investigation', returned_reason = :reason
 WHERE id = :record_id AND status = 'approval' AND row_version = :row_version
RETURNING row_version

-- name: close_complaint
UPDATE quality.complaint SET status = 'closed', closed_by = :user_id, response = :response, responded_on = :responded_on,
       signature_id = :signature_id
 WHERE id = :record_id AND status = 'approval' AND row_version = :row_version
RETURNING row_version

-- name: deviation_by_number
SELECT id FROM quality.deviation WHERE number = :number

-- ---- returns ---------------------------------------------------------------------------------------

-- name: create_return
INSERT INTO quality.product_return (number, customer, product, batch, quantity, unit, reason, complaint_id, packaging_intact,
                                    storage_assured, received_at, recorded_by)
VALUES (:number, :customer, :product, :batch, :quantity, :unit, :reason, :complaint_id, :packaging_intact, :storage_assured,
        :received_at, :recorded_by)
RETURNING id, number

-- name: list_returns
SELECT r.id, r.number, r.customer, r.product, r.batch, r.quantity, r.unit, r.status, r.disposition, r.received_at,
       r.packaging_intact, r.storage_assured
  FROM quality.product_return r
 WHERE (NOT CAST(:open_only AS boolean) OR r.status <> 'completed')
   AND (CAST(:search AS text) IS NULL OR r.number ILIKE '%' || CAST(:search AS text) || '%'
        OR r.product ILIKE '%' || CAST(:search AS text) || '%' OR r.batch = CAST(:search AS text))
 ORDER BY r.received_at DESC LIMIT 500

-- name: get_return
SELECT r.*, ur.full_name AS recorded_by_name, ud.full_name AS decided_by_name, uc.full_name AS completed_by_name,
       c.number AS complaint_number
  FROM quality.product_return r
  JOIN core.app_user ur ON ur.id = r.recorded_by
  LEFT JOIN core.app_user ud ON ud.id = r.decided_by
  LEFT JOIN core.app_user uc ON uc.id = r.completed_by
  LEFT JOIN quality.complaint c ON c.id = r.complaint_id
 WHERE r.id = :record_id

-- name: decide_return
UPDATE quality.product_return SET status = 'decided', disposition = :disposition, justification = :justification,
       decided_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND status = 'quarantine' AND row_version = :row_version
RETURNING row_version

-- name: complete_return
UPDATE quality.product_return SET status = 'completed', completed_by = :user_id, completed_note = :completed_note
 WHERE id = :record_id AND status = 'decided' AND row_version = :row_version
RETURNING row_version

-- name: complaint_by_number
SELECT id FROM quality.complaint WHERE number = :number

-- ---- recalls -----------------------------------------------------------------------------------------

-- name: create_recall
INSERT INTO quality.recall (number, product, batches, reason, recall_class, recall_level, is_mock, complaint_id, deviation_id,
                            proposed_by)
VALUES (:number, :product, CAST(:batches AS text[]), :reason, :recall_class, :recall_level, :is_mock, :complaint_id,
        :deviation_id, :proposed_by)
RETURNING id, number

-- name: list_recalls
SELECT r.id, r.number, r.product, r.batches, r.recall_class, r.recall_level, r.is_mock, r.status, r.proposed_at,
       r.proposed_by, (SELECT count(*) FROM quality.recall_contact c WHERE c.recall_id = r.id) AS contacts,
       (SELECT count(*) FROM quality.recall_contact c WHERE c.recall_id = r.id AND c.notified_at IS NULL) AS not_notified
  FROM quality.recall r
 WHERE (NOT CAST(:open_only AS boolean) OR r.status IN ('proposed', 'in_progress'))
   AND (CAST(:search AS text) IS NULL OR r.number ILIKE '%' || CAST(:search AS text) || '%'
        OR r.product ILIKE '%' || CAST(:search AS text) || '%' OR CAST(:search AS text) = ANY (r.batches))
 ORDER BY r.proposed_at DESC LIMIT 500

-- name: get_recall
SELECT r.*, up.full_name AS proposed_by_name, ud.full_name AS decided_by_name, uc.full_name AS closed_by_name,
       c.number AS complaint_number, d.number AS deviation_number,
       (SELECT coalesce(sum(quantity_supplied), 0) FROM quality.recall_contact x WHERE x.recall_id = r.id) AS listed_supplied,
       (SELECT coalesce(sum(quantity_returned), 0) FROM quality.recall_contact x WHERE x.recall_id = r.id) AS listed_returned
  FROM quality.recall r
  JOIN core.app_user up ON up.id = r.proposed_by
  LEFT JOIN core.app_user ud ON ud.id = r.decided_by
  LEFT JOIN core.app_user uc ON uc.id = r.closed_by
  LEFT JOIN quality.complaint c ON c.id = r.complaint_id
  LEFT JOIN quality.deviation d ON d.id = r.deviation_id
 WHERE r.id = :record_id

-- name: recall_contacts
SELECT id, customer, batch, quantity_supplied, notified_at, quantity_returned, note, row_version
  FROM quality.recall_contact WHERE recall_id = :record_id ORDER BY customer, batch

-- name: decide_recall
UPDATE quality.recall SET status = :status, decided_by = :user_id, decision_signature = :signature_id,
       decision_note = :decision_note, authority_notified_at = :authority_notified_at,
       authority_reference = :authority_reference
 WHERE id = :record_id AND status = 'proposed' AND row_version = :row_version
RETURNING row_version

-- name: add_recall_contact
INSERT INTO quality.recall_contact (recall_id, customer, batch, quantity_supplied)
VALUES (:record_id, :customer, :batch, :quantity_supplied)
RETURNING id

-- name: update_recall_contact
UPDATE quality.recall_contact
   SET notified_at = coalesce(notified_at, CASE WHEN CAST(:notified AS boolean) THEN clock_timestamp() END),
       quantity_returned = :quantity_returned, note = :note
 WHERE id = :child_id AND recall_id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: close_recall
UPDATE quality.recall SET status = 'closed', closed_by = :user_id, quantity_distributed = :quantity_distributed,
       quantity_recovered = :quantity_recovered, effectiveness = :effectiveness, close_signature = :signature_id
 WHERE id = :record_id AND status = 'in_progress' AND row_version = :row_version
RETURNING row_version

-- ---- suppliers ---------------------------------------------------------------------------------------

-- name: create_supplier
INSERT INTO quality.supplier (code, name, kind, address, materials, risk, proposed_by)
VALUES (:number, :name, :kind, :address, :materials, :risk, :proposed_by)
RETURNING id, code AS number

-- name: list_suppliers
SELECT s.id, s.code AS number, s.name, s.kind, s.materials, s.risk, s.status, s.next_review, s.proposed_by,
       s.status IN ('approved', 'conditional') AND s.next_review <= current_date + 30 AS review_due
  FROM quality.supplier s
 WHERE (NOT CAST(:open_only AS boolean) OR s.status <> 'disqualified')
   AND (CAST(:search AS text) IS NULL OR s.code ILIKE '%' || CAST(:search AS text) || '%'
        OR s.name ILIKE '%' || CAST(:search AS text) || '%' OR s.materials ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY s.name LIMIT 500

-- name: get_supplier
SELECT s.*, s.code AS number, up.full_name AS proposed_by_name, ua.full_name AS approved_by_name,
       (SELECT max(a.conducted_to) FROM quality.audit a WHERE a.supplier_id = s.id AND a.status = 'closed') AS last_audit
  FROM quality.supplier s
  JOIN core.app_user up ON up.id = s.proposed_by
  LEFT JOIN core.app_user ua ON ua.id = s.approved_by
 WHERE s.id = :record_id

-- name: supplier_audits
SELECT id, number, title, status, planned_on, conducted_to FROM quality.audit WHERE supplier_id = :record_id ORDER BY planned_on DESC

-- name: approve_supplier
UPDATE quality.supplier SET status = :status, approved_by = :user_id, qualification_basis = :qualification_basis,
       quality_agreement_on = :quality_agreement_on, conditions = :conditions, next_review = :next_review,
       signature_id = :signature_id
 WHERE id = :record_id AND status <> 'disqualified' AND row_version = :row_version
RETURNING row_version

-- name: disqualify_supplier
UPDATE quality.supplier SET status = 'disqualified', disqualified_reason = :reason, signature_id = :signature_id
 WHERE id = :record_id AND status <> 'disqualified' AND row_version = :row_version
RETURNING row_version

-- ---- audits ------------------------------------------------------------------------------------------

-- name: create_audit
INSERT INTO quality.audit (number, kind, title, scope, department_id, supplier_id, auditor, lead_auditor_id, planned_on,
                           created_by)
VALUES (:number, :kind, :title, :scope, :department_id, :supplier_id, :auditor, :lead_auditor_id, :planned_on, :created_by)
RETURNING id, number

-- name: list_audits
SELECT a.id, a.number, a.kind, a.title, a.status, a.planned_on, a.auditor, s.name AS supplier_name, dep.name AS department_name,
       (SELECT count(*) FROM quality.audit_finding f WHERE f.audit_id = a.id AND f.status <> 'closed') AS open_findings
  FROM quality.audit a
  LEFT JOIN quality.supplier s ON s.id = a.supplier_id
  LEFT JOIN core.department dep ON dep.id = a.department_id
 WHERE (NOT CAST(:open_only AS boolean) OR a.status IN ('planned', 'reported'))
   AND (CAST(:search AS text) IS NULL OR a.number ILIKE '%' || CAST(:search AS text) || '%'
        OR a.title ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY a.planned_on DESC LIMIT 500

-- name: get_audit
SELECT a.*, s.name AS supplier_name, dep.name AS department_name, ul.full_name AS lead_auditor_name,
       uc.full_name AS closed_by_name
  FROM quality.audit a
  LEFT JOIN quality.supplier s ON s.id = a.supplier_id
  LEFT JOIN core.department dep ON dep.id = a.department_id
  LEFT JOIN core.app_user ul ON ul.id = a.lead_auditor_id
  LEFT JOIN core.app_user uc ON uc.id = a.closed_by
 WHERE a.id = :record_id

-- name: audit_findings
SELECT f.id, f.seq, f.classification, f.requirement, f.description, f.owner_id, u.full_name AS owner_name, f.due_date,
       f.status, f.response, f.close_note, f.row_version, f.status <> 'closed' AND f.due_date < current_date AS overdue,
       (SELECT string_agg(c.number, ', ') FROM quality.capa c WHERE c.source = 'audit' AND c.source_id = f.id
          AND c.status <> 'cancelled') AS capas
  FROM quality.audit_finding f JOIN core.app_user u ON u.id = f.owner_id
 WHERE f.audit_id = :record_id ORDER BY f.seq

-- name: report_audit
UPDATE quality.audit SET status = 'reported', reported_by = :user_id, conducted_from = :conducted_from,
       conducted_to = :conducted_to, summary = :summary
 WHERE id = :record_id AND status = 'planned' AND row_version = :row_version
RETURNING row_version

-- name: cancel_audit
UPDATE quality.audit SET status = 'cancelled', cancel_reason = :reason
 WHERE id = :record_id AND status = 'planned' AND row_version = :row_version
RETURNING row_version

-- name: add_finding
INSERT INTO quality.audit_finding (audit_id, seq, classification, requirement, description, owner_id, due_date)
VALUES (:record_id, (SELECT coalesce(max(seq), 0) + 1 FROM quality.audit_finding WHERE audit_id = :record_id),
        :classification, :requirement, :description, :owner_id, :due_date)
RETURNING id, seq

-- name: get_finding
SELECT f.*, a.number AS audit_number FROM quality.audit_finding f JOIN quality.audit a ON a.id = f.audit_id
 WHERE f.id = :child_id AND f.audit_id = :record_id

-- name: respond_finding
UPDATE quality.audit_finding SET status = 'responded', response = :response
 WHERE id = :child_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: judge_finding
UPDATE quality.audit_finding SET status = :status, close_note = :close_note
 WHERE id = :child_id AND status = 'responded' AND row_version = :row_version
RETURNING row_version

-- name: close_audit
UPDATE quality.audit SET status = 'closed', closed_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND status = 'reported' AND row_version = :row_version
RETURNING row_version

-- name: findings_of_owner
SELECT f.id, f.seq, f.description, f.due_date, a.id AS audit_id, a.number AS audit_number,
       f.due_date < current_date AS overdue
  FROM quality.audit_finding f JOIN quality.audit a ON a.id = f.audit_id
 WHERE f.owner_id = :user_id AND f.status = 'open' ORDER BY f.due_date

-- ---- management review ----------------------------------------------------------------------------

-- name: review_inputs
SELECT jsonb_build_object(
  'deviations', (SELECT jsonb_build_object(
      'reported', count(*), 'critical', count(*) FILTER (WHERE classification = 'critical'),
      'major', count(*) FILTER (WHERE classification = 'major'), 'minor', count(*) FILTER (WHERE classification = 'minor'),
      'open', count(*) FILTER (WHERE status IN ('reported', 'investigation', 'approval')),
      'overdue', count(*) FILTER (WHERE status IN ('reported', 'investigation', 'approval') AND due_date < current_date))
    FROM quality.deviation WHERE reported_at::date BETWEEN :period_from AND :period_to),
  'capas', (SELECT jsonb_build_object(
      'planned', count(*) FILTER (WHERE created_at::date BETWEEN :period_from AND :period_to),
      'overdue', count(*) FILTER (WHERE status = 'open' AND due_date < current_date),
      'effective', count(*) FILTER (WHERE status = 'effective' AND verified_at::date BETWEEN :period_from AND :period_to),
      'not_effective', count(*) FILTER (WHERE status = 'not_effective' AND verified_at::date BETWEEN :period_from AND :period_to))
    FROM quality.capa),
  'changes', (SELECT jsonb_build_object(
      'proposed', count(*) FILTER (WHERE proposed_at::date BETWEEN :period_from AND :period_to),
      'closed', count(*) FILTER (WHERE closed_at::date BETWEEN :period_from AND :period_to),
      'open', count(*) FILTER (WHERE status NOT IN ('closed', 'rejected')))
    FROM quality.change_request),
  'complaints', (SELECT jsonb_build_object(
      'received', count(*), 'confirmed', count(*) FILTER (WHERE finding = 'confirmed'),
      'adverse_events', count(*) FILTER (WHERE adverse_event), 'open', count(*) FILTER (WHERE status <> 'closed'))
    FROM quality.complaint WHERE received_at::date BETWEEN :period_from AND :period_to),
  'recalls', (SELECT jsonb_build_object('real', count(*) FILTER (WHERE NOT is_mock), 'mock', count(*) FILTER (WHERE is_mock))
    FROM quality.recall WHERE proposed_at::date BETWEEN :period_from AND :period_to AND status <> 'not_recalled'),
  'returns', (SELECT count(*) FROM quality.product_return WHERE received_at::date BETWEEN :period_from AND :period_to),
  'audits', (SELECT jsonb_build_object(
      'held', count(DISTINCT a.id), 'critical_findings', count(f.id) FILTER (WHERE f.classification = 'critical'),
      'major_findings', count(f.id) FILTER (WHERE f.classification = 'major'),
      'open_findings', count(f.id) FILTER (WHERE f.status <> 'closed'))
    FROM quality.audit a LEFT JOIN quality.audit_finding f ON f.audit_id = a.id
    WHERE a.conducted_to BETWEEN :period_from AND :period_to),
  'suppliers', (SELECT jsonb_build_object(
      'approved', count(*) FILTER (WHERE status IN ('approved', 'conditional')),
      'review_overdue', count(*) FILTER (WHERE status IN ('approved', 'conditional') AND next_review < current_date),
      'disqualified', count(*) FILTER (WHERE status = 'disqualified'))
    FROM quality.supplier),
  'calculated_at', to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"')) AS inputs

-- name: create_review
INSERT INTO quality.management_review (number, period_from, period_to, inputs, prepared_by)
VALUES (:number, :period_from, :period_to, CAST(:inputs AS jsonb), :prepared_by)
RETURNING id, number

-- name: list_reviews
SELECT r.id, r.number, r.period_from, r.period_to, r.status, r.held_on, u.full_name AS prepared_by_name, r.prepared_by
  FROM quality.management_review r JOIN core.app_user u ON u.id = r.prepared_by
 WHERE (NOT CAST(:open_only AS boolean) OR r.status <> 'approved')
   AND (CAST(:search AS text) IS NULL OR r.number ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY r.period_to DESC LIMIT 200

-- name: get_review
SELECT r.*, up.full_name AS prepared_by_name, ua.full_name AS approved_by_name
  FROM quality.management_review r
  JOIN core.app_user up ON up.id = r.prepared_by
  LEFT JOIN core.app_user ua ON ua.id = r.approved_by
 WHERE r.id = :record_id

-- name: refresh_review
UPDATE quality.management_review SET inputs = CAST(:inputs AS jsonb)
 WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: hold_review
UPDATE quality.management_review SET status = 'held', held_on = :held_on, attendees = :attendees,
       conclusions = :conclusions, decisions = :decisions
 WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: approve_review
UPDATE quality.management_review SET status = 'approved', approved_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND status = 'held' AND row_version = :row_version
RETURNING row_version

-- name: capas_from_source
SELECT c.id, c.number, c.kind, c.action, c.owner_id, u.full_name AS owner_name, c.due_date, c.effectiveness_due, c.status,
       c.effectiveness_criteria, c.row_version
  FROM quality.capa c JOIN core.app_user u ON u.id = c.owner_id
 WHERE c.source_id = :record_id OR c.source_id IN (SELECT id FROM quality.audit_finding WHERE audit_id = :record_id)
 ORDER BY c.number
