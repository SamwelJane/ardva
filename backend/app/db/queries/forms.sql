-- The logs behind the standard forms: one row per record of the period, oldest first.

-- name: log_changes
SELECT c.proposed_at AS at, c.number, c.title, c.risk, c.change_type, up.full_name AS proposed_by_name, dep.name AS department_name, c.status, c.closed_at,
       (SELECT string_agg(DISTINCT u.full_name, ', ') FROM quality.change_action a JOIN core.app_user u ON u.id = a.owner_id WHERE a.change_id = c.id AND a.status <> 'cancelled') AS owners, c.rejected_reason
  FROM quality.change_request c JOIN core.app_user up ON up.id = c.proposed_by LEFT JOIN core.department dep ON dep.id = c.department_id
 WHERE c.proposed_at >= CAST(:date_from AS date) AND c.proposed_at < CAST(:date_to AS date) ORDER BY c.proposed_at

-- name: log_complaints
SELECT c.received_at AS at, c.number, c.product, c.batch, c.description, c.classification, c.complainant, d.number AS deviation_number, c.response, c.closed_at, u.full_name AS closed_by_name,
       (SELECT string_agg(k.number, ', ') FROM quality.capa k WHERE k.source_id = c.id AND k.status <> 'cancelled') AS capas
  FROM quality.complaint c LEFT JOIN quality.deviation d ON d.id = c.deviation_id LEFT JOIN core.app_user u ON u.id = c.closed_by
 WHERE c.received_at >= CAST(:date_from AS date) AND c.received_at < CAST(:date_to AS date) ORDER BY c.received_at

-- name: log_recalls
SELECT r.proposed_at AS at, r.number, r.product, r.batches, r.recall_class, r.recall_level, r.is_mock, r.reason, c.number AS complaint_number, r.closed_at, u.full_name AS closed_by_name
  FROM quality.recall r LEFT JOIN quality.complaint c ON c.id = r.complaint_id LEFT JOIN core.app_user u ON u.id = r.closed_by
 WHERE r.proposed_at >= CAST(:date_from AS date) AND r.proposed_at < CAST(:date_to AS date) ORDER BY r.proposed_at

-- name: log_returns
SELECT r.received_at AS at, r.number, r.product, r.batch, r.customer, r.reason, r.packaging_intact, r.storage_assured, r.disposition, r.completed_at,
       (SELECT string_agg(k.number, ', ') FROM quality.capa k WHERE k.source_id = r.id AND k.status <> 'cancelled') AS capas
  FROM quality.product_return r WHERE r.received_at >= CAST(:date_from AS date) AND r.received_at < CAST(:date_to AS date) ORDER BY r.received_at

-- name: log_deviations
SELECT d.reported_at AS at, d.number, dep.name AS department_name, d.classification, d.title, d.due_date, u.full_name AS closed_by_name, d.closed_at, i.full_name AS investigator_name,
       (SELECT string_agg(k.number, ', ') FROM quality.capa k WHERE k.deviation_id = d.id AND k.status <> 'cancelled') AS capas
  FROM quality.deviation d LEFT JOIN core.department dep ON dep.id = d.department_id LEFT JOIN core.app_user u ON u.id = d.closed_by LEFT JOIN core.app_user i ON i.id = d.investigator_id
 WHERE d.reported_at >= CAST(:date_from AS date) AND d.reported_at < CAST(:date_to AS date) ORDER BY d.reported_at

-- name: log_capas
SELECT c.created_at AS at, c.number, c.action, c.kind, c.source, coalesce(d.number, c.source_ref) AS source_ref, o.full_name AS owner_name, dep.name AS department_name, c.status, c.verified_at
  FROM quality.capa c JOIN core.app_user o ON o.id = c.owner_id LEFT JOIN quality.deviation d ON d.id = c.deviation_id LEFT JOIN core.department dep ON dep.id = coalesce(d.department_id, o.department_id)
 WHERE c.created_at >= CAST(:date_from AS date) AND c.created_at < CAST(:date_to AS date) ORDER BY c.created_at

-- name: log_risks
SELECT r.created_at AS at, r.number, r.source, r.source_ref, r.title, r.submitted_at, r.closed_at, r.status
  FROM quality.risk_assessment r WHERE r.created_at >= CAST(:date_from AS date) AND r.created_at < CAST(:date_to AS date) ORDER BY r.created_at
