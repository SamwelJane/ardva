-- The SOP coverage register (0041): lines and decisions, the regulations behind them, impact assessments, the SOPs of a
-- department, and what the page of an SOP shows about training and quality events.
-- may_read: a person sees that a line is covered; the number and title of a document only when they may read it.

-- name: coverage_lines
SELECT c.id, c.code, c.title, c.area, c.basis, c.catalogue_code, c.topic_code, c.reference_codes, c.site_id, s.name AS site_name, c.department_id, d.name AS department_name, d.code AS department_code,
       o.code AS library_department_code, o.name AS library_department, c.site_wide, c.shared_with,
       ARRAY(SELECT x.name FROM core.department x WHERE x.id = ANY (c.shared_with) ORDER BY x.name) AS shared_names,
       c.owner_id, u.full_name AS owner_name, c.target_date, c.state, c.stage, c.decision_id, c.decision_kind, c.decision_basis, c.decision_reason, c.decided_at, c.decision_row_version, w.full_name AS decided_by_name,
       c.document_id, c.document_number, c.document_title, c.document_status, c.effective_edition, c.effective_version, c.effective_at, c.open_version, c.open_status, c.planned_from, c.review_due,
       c.document_id IS NOT NULL AND docs.may_read(c.document_id, core.current_user_id(), CAST(:departments AS uuid[])) AS may_read,
       coalesce(c.target_date < current_date, false) AND c.state IN ('none', 'being_written') AS late,
       c.state = 'covered' AND coalesce(c.review_due < current_date, false) AS review_overdue,
       (SELECT count(*) FROM docs.regulation_impact_item i JOIN docs.regulation_impact m ON m.id = i.impact_id WHERE i.requirement_id = c.id AND m.status = 'open' AND i.decision IS NULL) AS impacts_open,
       greatest(c.updated_at, c.decided_at, (SELECT max(h.updated_at) FROM docs.sop_decision h WHERE h.requirement_id = c.id)) AS changed_at, c.row_version
  FROM docs.sop_coverage c LEFT JOIN core.site s ON s.id = c.site_id LEFT JOIN core.department d ON d.id = c.department_id LEFT JOIN core.app_user u ON u.id = c.owner_id
  LEFT JOIN core.app_user w ON w.id = c.decided_by LEFT JOIN platform.sop_title t ON t.code = c.catalogue_code LEFT JOIN platform.sop_department o ON o.code = t.owner_code
 WHERE CAST(:requirement_id AS uuid) IS NULL OR c.id = CAST(:requirement_id AS uuid)
 ORDER BY c.code, s.name NULLS FIRST

-- name: coverage_references
SELECT r.requirement_id, r.reference_code, string_agg(DISTINCT nullif(r.clause, ''), ', ') AS clause
  FROM docs.sop_reference r WHERE CAST(:requirement_id AS uuid) IS NULL OR r.requirement_id = CAST(:requirement_id AS uuid) GROUP BY 1, 2

-- name: sop_topics
SELECT r.code, r.title, r.area, r.basis, r.applies_when FROM platform.sop_requirement r ORDER BY r.code

-- name: sop_departments
SELECT code, name FROM platform.sop_department ORDER BY name

-- name: coverage_decisions
SELECT x.id, x.requirement_id, r.code, r.title, x.kind, CASE WHEN m.ok THEN x.document_id END AS document_id, CASE WHEN m.ok THEN d.number END AS document_number,
       CASE WHEN m.ok THEN x.reason END AS reason, x.basis, u.full_name AS decided_by_name, x.decided_at, x.status, x.end_reason, e.full_name AS ended_by_name, x.ended_at, x.row_version, greatest(x.decided_at, x.ended_at) AS at
  FROM docs.sop_decision x JOIN docs.sop_requirement r ON r.id = x.requirement_id LEFT JOIN docs.document d ON d.id = x.document_id
  LEFT JOIN core.app_user u ON u.id = x.decided_by LEFT JOIN core.app_user e ON e.id = x.ended_by
  CROSS JOIN LATERAL (SELECT x.document_id IS NULL OR docs.may_read(x.document_id, core.current_user_id(), CAST(:departments AS uuid[])) AS ok) m
 WHERE CAST(:requirement_id AS uuid) IS NULL OR x.requirement_id = CAST(:requirement_id AS uuid)
 ORDER BY greatest(x.decided_at, x.ended_at) DESC LIMIT :limit

-- name: coverage_line_lock
SELECT r.id, r.code, r.title, r.row_version, c.state, c.stage, c.decision_id FROM docs.sop_requirement r JOIN docs.sop_coverage c ON c.id = r.id WHERE r.id = :requirement_id FOR UPDATE OF r

-- name: add_sop_decision
INSERT INTO docs.sop_decision (id, requirement_id, kind, document_id, reason, decided_by, signature_id)
VALUES (:decision_id, :requirement_id, :kind, :document_id, :reason, core.current_user_id(), :signature_id) RETURNING id, row_version

-- name: sop_decision
SELECT x.*, r.code, r.title FROM docs.sop_decision x JOIN docs.sop_requirement r ON r.id = x.requirement_id WHERE x.id = :decision_id

-- name: end_sop_decision
UPDATE docs.sop_decision SET status = 'ended', end_reason = :reason, ended_by = core.current_user_id(), ended_at = clock_timestamp(), end_signature = :signature_id
 WHERE id = :decision_id AND status = 'open' AND row_version = :row_version RETURNING row_version

-- name: catalogue
SELECT t.code, t.title, t.basis, t.requirement_code, q.title AS requirement_title, coalesce(q.area, 'Company additions') AS area, coalesce(q.applies_when, '') AS applies_when, t.owner_code, o.name AS owner_name, t.shared_codes, t.site_wide,
       EXISTS (SELECT 1 FROM docs.sop_requirement r WHERE r.catalogue_code = t.code) AS adopted
  FROM platform.sop_title t LEFT JOIN platform.sop_requirement q ON q.code = t.requirement_code JOIN platform.sop_department o ON o.code = t.owner_code ORDER BY t.code

-- name: adopt_catalogue
INSERT INTO docs.sop_requirement (code, title, area, basis, catalogue_code, site_id, department_id, shared_with, site_wide, created_by)
SELECT t.code, t.title, coalesce(q.area, 'Company additions'), t.basis, t.code, CAST(:site_id AS uuid), (SELECT d.id FROM core.department d WHERE d.code = t.owner_code AND d.active LIMIT 1),
       ARRAY(SELECT d.id FROM core.department d WHERE d.code = ANY (t.shared_codes) AND d.active), t.site_wide, core.current_user_id()
  FROM platform.sop_title t LEFT JOIN platform.sop_requirement q ON q.code = t.requirement_code
 WHERE (CAST(:codes AS text[]) IS NULL OR t.code = ANY (CAST(:codes AS text[])))
ON CONFLICT DO NOTHING RETURNING id, code, catalogue_code

-- name: add_sop_requirement
INSERT INTO docs.sop_requirement (code, title, area, basis, site_id, department_id, site_wide, owner_id, target_date, reference_codes, created_by)
VALUES (:code, :title, :area, :basis, :site_id, :department_id, :site_wide, :owner_id, :target_date, CAST(:reference_codes AS text[]), core.current_user_id()) RETURNING id

-- name: update_sop_requirement
UPDATE docs.sop_requirement SET title = :title, department_id = :department_id, site_wide = :site_wide, owner_id = :owner_id, target_date = :target_date, reference_codes = CAST(:reference_codes AS text[])
 WHERE id = :requirement_id AND row_version = :row_version RETURNING row_version

-- name: link_sop_requirement
-- The document written for a line, named when its draft is made. It covers the line only after a signed decision.
UPDATE docs.sop_requirement r SET document_id = :document_id WHERE r.id = :requirement_id
   AND (r.document_id IS NULL OR EXISTS (SELECT 1 FROM docs.document d WHERE d.id = r.document_id AND d.status = 'retired'))
   AND NOT EXISTS (SELECT 1 FROM docs.sop_decision x WHERE x.requirement_id = r.id AND x.status = 'open') RETURNING r.id

-- ---- regulations ---------------------------------------------------------------------------------------------
-- name: regulations
SELECT g.code, g.title, g.authority, g.reference_no, g.kind, g.issuer_url, c.status, c.version_label, c.published_on, c.effective_on, c.source_url, c.checked_at, u.full_name AS checked_by_name,
       f.version_label AS in_force_version, m.id AS impact_id, m.number AS impact_number,
       (SELECT count(*) FROM platform.sop_citation x WHERE x.reference_code = g.code AND x.source = 'topic') AS topics,
       (SELECT count(DISTINCT x.source_code) FROM platform.sop_citation x WHERE x.reference_code = g.code AND x.source = 'sop') AS library_sops,
       (SELECT count(DISTINCT x.requirement_id) FROM docs.sop_reference x JOIN docs.sop_coverage y ON y.id = x.requirement_id WHERE x.reference_code = g.code AND y.state <> 'not_applicable') AS register_lines
  FROM platform.regulation g
  LEFT JOIN LATERAL (SELECT * FROM docs.regulation_check k WHERE k.reference_code = g.code ORDER BY k.checked_at DESC LIMIT 1) c ON true
  LEFT JOIN LATERAL (SELECT * FROM docs.regulation_check k WHERE k.reference_code = g.code AND k.status = 'in_force' ORDER BY k.checked_at DESC LIMIT 1) f ON true
  LEFT JOIN core.app_user u ON u.id = c.checked_by
  LEFT JOIN LATERAL (SELECT * FROM docs.regulation_impact i WHERE i.reference_code = g.code AND i.status = 'open' ORDER BY i.opened_at DESC LIMIT 1) m ON true
 WHERE CAST(:code AS text) IS NULL OR g.code = :code
 ORDER BY g.sort

-- name: regulation_checks
SELECT k.id, k.status, k.version_label, k.published_on, k.effective_on, k.source_url, k.note, k.checked_at, u.full_name AS checked_by_name, m.id AS impact_id, m.number AS impact_number
  FROM docs.regulation_check k JOIN core.app_user u ON u.id = k.checked_by LEFT JOIN docs.regulation_impact m ON m.check_id = k.id WHERE k.reference_code = :code ORDER BY k.checked_at DESC

-- name: regulation_lines
SELECT c.id, c.code, c.title, c.topic_code, c.department_id, coalesce(d.name, o.name) AS department_name, c.state, c.stage, r.clause, CASE WHEN x.ok THEN c.document_id END AS document_id,
       CASE WHEN x.ok THEN c.document_number END AS document_number, coalesce(x.ok, false) AS may_read, c.effective_version, c.review_due
  FROM (SELECT requirement_id, string_agg(DISTINCT nullif(clause, ''), ', ') AS clause FROM docs.sop_reference WHERE reference_code = :code GROUP BY 1) r
  JOIN docs.sop_coverage c ON c.id = r.requirement_id LEFT JOIN core.department d ON d.id = c.department_id
  LEFT JOIN platform.sop_title t ON t.code = c.catalogue_code LEFT JOIN platform.sop_department o ON o.code = t.owner_code
  LEFT JOIN LATERAL (SELECT docs.may_read(c.document_id, core.current_user_id(), CAST(:departments AS uuid[])) AS ok WHERE c.document_id IS NOT NULL) x ON true
 ORDER BY c.code

-- name: add_regulation_check
INSERT INTO docs.regulation_check (reference_code, status, version_label, published_on, effective_on, source_url, note, checked_by)
VALUES (:code, :status, :version_label, :published_on, :effective_on, :source_url, :note, core.current_user_id()) RETURNING id

-- name: impacts
SELECT m.id, m.number, m.reference_code, g.title, g.reference_no, g.authority, m.old_version, m.new_version, m.status, o.full_name AS opened_by_name, m.opened_at, m.conclusion, c.full_name AS closed_by_name, m.closed_at, m.row_version,
       k.status AS check_status, k.effective_on, k.published_on, k.source_url, k.note AS check_note,
       (SELECT count(*) FROM docs.regulation_impact_item i WHERE i.impact_id = m.id) AS lines,
       (SELECT count(*) FROM docs.regulation_impact_item i WHERE i.impact_id = m.id AND i.decision IS NOT NULL) AS decided,
       (SELECT count(*) FROM docs.regulation_impact_item i WHERE i.impact_id = m.id AND i.decision = 'revise') AS to_revise
  FROM docs.regulation_impact m JOIN platform.regulation g ON g.code = m.reference_code JOIN docs.regulation_check k ON k.id = m.check_id
  JOIN core.app_user o ON o.id = m.opened_by LEFT JOIN core.app_user c ON c.id = m.closed_by
 WHERE (CAST(:impact_id AS uuid) IS NULL OR m.id = CAST(:impact_id AS uuid)) AND (CAST(:code AS text) IS NULL OR m.reference_code = :code)
 ORDER BY m.status DESC, m.opened_at DESC

-- name: open_impact
INSERT INTO docs.regulation_impact (number, reference_code, check_id, old_version, new_version, opened_by)
VALUES (:number, :code, :check_id, :old_version, :new_version, core.current_user_id()) RETURNING id, number

-- name: fill_impact
INSERT INTO docs.regulation_impact_item (impact_id, requirement_id, document_id, version_no, department_id)
SELECT CAST(:impact_id AS uuid), c.id, c.document_id, c.effective_version, c.department_id FROM docs.sop_coverage c
 WHERE c.state <> 'not_applicable' AND c.id IN (SELECT requirement_id FROM docs.sop_reference WHERE reference_code = :code)

-- name: impact_items
-- revised: a newer version than the one in use when the assessment was opened has come into use since.
SELECT i.id, i.requirement_id, c.code, c.title, i.department_id, coalesce(d.name, o.name) AS department_name, c.state, c.stage, CASE WHEN x.ok THEN i.document_id END AS document_id, CASE WHEN x.ok THEN c2.number END AS document_number, coalesce(x.ok, false) AS may_read,
       i.version_no, ev.version_no AS version_now, ov.status AS open_status, coalesce(ev.version_no > coalesce(i.version_no, 0), false) AS revised,
       i.decision, i.rationale, u.full_name AS decided_by_name, i.decided_at, i.change_id, q.number AS change_number, q.status AS change_status, i.row_version
  FROM docs.regulation_impact_item i JOIN docs.sop_coverage c ON c.id = i.requirement_id LEFT JOIN core.department d ON d.id = i.department_id
  LEFT JOIN platform.sop_title t ON t.code = c.catalogue_code LEFT JOIN platform.sop_department o ON o.code = t.owner_code
  LEFT JOIN docs.document c2 ON c2.id = i.document_id LEFT JOIN docs.document_version ev ON ev.document_id = i.document_id AND ev.status = 'effective'
  LEFT JOIN docs.document_version ov ON ov.document_id = i.document_id AND ov.status IN ('draft', 'in_review', 'in_approval', 'approved', 'released')
  LEFT JOIN core.app_user u ON u.id = i.decided_by LEFT JOIN quality.change_request q ON q.id = i.change_id
  LEFT JOIN LATERAL (SELECT docs.may_read(i.document_id, core.current_user_id(), CAST(:departments AS uuid[])) AS ok WHERE i.document_id IS NOT NULL) x ON true
 WHERE (CAST(:impact_id AS uuid) IS NULL OR i.impact_id = CAST(:impact_id AS uuid)) AND (CAST(:requirement_id AS uuid) IS NULL OR i.requirement_id = CAST(:requirement_id AS uuid)) ORDER BY c.code

-- name: decide_impact_item
UPDATE docs.regulation_impact_item SET decision = :decision, rationale = :rationale, decided_by = core.current_user_id(), decided_at = clock_timestamp()
 WHERE id = :item_id AND impact_id = :impact_id AND row_version = :row_version RETURNING row_version

-- name: link_impact_change
UPDATE docs.regulation_impact_item SET change_id = :change_id WHERE impact_id = :impact_id AND id = ANY (CAST(:item_ids AS uuid[])) AND decision = 'revise' AND change_id IS NULL RETURNING id

-- name: regulation_close_impact
UPDATE docs.regulation_impact SET status = 'closed', conclusion = :conclusion, signature_id = :signature_id WHERE id = :impact_id AND status = 'open' AND row_version = :row_version RETURNING row_version

-- name: change_by_number
SELECT id, number, title, status FROM quality.change_request WHERE upper(number) = upper(:number)

-- ---- the SOPs of a department --------------------------------------------------------------------------------
-- name: my_department
SELECT department_id FROM core.app_user WHERE id = core.current_user_id()

-- name: department_sops
SELECT d.id, d.number, d.title, d.status, d.department_id, p.name AS department_name, d.site_wide, d.restricted, d.review_due, coalesce(d.review_due < current_date, false) AS review_overdue,
       ARRAY(SELECT a.department_id FROM docs.access a WHERE a.document_id = d.id AND a.kind = 'department' AND a.active
             UNION SELECT unnest(c.shared_with) FROM docs.sop_coverage c WHERE c.document_id = d.id) AS shared_with,
       ev.version_no AS effective_version, ev.edition AS effective_edition, ev.effective_at, ov.version_no AS open_version, ov.status AS open_status, ov.effective_from AS planned_from,
       u.full_name AS author_name, st.label AS step_label, coalesce(sp.full_name, sr.name) AS step_person, st.due_date AS step_due,
       ARRAY(SELECT c.code || ' ' || c.title FROM docs.sop_coverage c WHERE c.document_id = d.id ORDER BY c.code) AS lines,
       EXISTS (SELECT 1 FROM docs.sop_coverage c WHERE c.document_id = d.id AND c.catalogue_code IS NOT NULL) AS in_library,
       EXISTS (SELECT 1 FROM docs.sop_coverage c WHERE c.document_id = d.id AND c.stage = 'to_confirm') AS to_confirm
  FROM docs.document d LEFT JOIN core.department p ON p.id = d.department_id
  LEFT JOIN docs.document_version ev ON ev.document_id = d.id AND ev.status = 'effective'
  LEFT JOIN docs.document_version ov ON ov.document_id = d.id AND ov.status IN ('draft', 'in_review', 'in_approval', 'approved', 'released')
  LEFT JOIN core.app_user u ON u.id = coalesce(ov.author_id, ev.author_id, (SELECT v.author_id FROM docs.document_version v WHERE v.document_id = d.id ORDER BY v.version_no DESC LIMIT 1))
  LEFT JOIN LATERAL (SELECT * FROM docs.version_step s WHERE s.version_id = ov.id AND s.round = ov.step_round AND s.status = 'waiting' ORDER BY s.seq LIMIT 1) st ON ov.status IN ('in_review', 'in_approval')
  LEFT JOIN core.app_user sp ON sp.id = st.user_id LEFT JOIN core.role sr ON sr.code = st.role_code
 WHERE (d.doc_type = 'sop' OR EXISTS (SELECT 1 FROM docs.sop_coverage c WHERE c.document_id = d.id)) AND docs.may_read(d.id, core.current_user_id(), CAST(:departments AS uuid[]))
 ORDER BY d.number

-- ---- what the page of a document shows -------------------------------------------------------------------------
-- name: document_lines
SELECT c.id, c.code, c.title, c.topic_code, c.state, c.stage, c.decision_kind, c.decided_at FROM docs.sop_coverage c WHERE c.document_id = :document_id ORDER BY c.code

-- name: document_references
SELECT DISTINCT ON (g.sort) g.code, g.title, g.reference_no, g.authority, g.kind, r.clause, k.status, k.version_label FROM docs.sop_coverage c
  JOIN (SELECT requirement_id, reference_code, string_agg(DISTINCT nullif(clause, ''), ', ') AS clause FROM docs.sop_reference GROUP BY 1, 2) r ON r.requirement_id = c.id
  JOIN platform.regulation g ON g.code = r.reference_code
  LEFT JOIN LATERAL (SELECT * FROM docs.regulation_check q WHERE q.reference_code = g.code ORDER BY q.checked_at DESC LIMIT 1) k ON true
 WHERE c.document_id = :document_id ORDER BY g.sort, r.clause NULLS LAST

-- name: document_training
SELECT v.version_no, count(a.id) FILTER (WHERE a.status <> 'cancelled') AS assigned, count(a.id) FILTER (WHERE a.status = 'completed') AS completed,
       count(a.id) FILTER (WHERE a.status = 'assigned') AS waiting, count(a.id) FILTER (WHERE a.status = 'assigned' AND a.due_date < current_date) AS overdue,
       (SELECT count(*) FROM training.curriculum_document c WHERE c.document_id = v.document_id) AS curricula
  FROM docs.document_version v LEFT JOIN training.assignment a ON a.version_id = v.id LEFT JOIN core.app_user u ON u.id = a.user_id
 WHERE v.document_id = :document_id AND v.status = 'effective' AND (CAST(:scope AS uuid[]) IS NULL OR a.id IS NULL OR u.department_id = ANY (CAST(:scope AS uuid[])))
 GROUP BY v.id

-- name: document_training_waiting
SELECT u.full_name, a.due_date, a.due_date < current_date AS overdue FROM training.assignment a JOIN docs.document_version v ON v.id = a.version_id AND v.status = 'effective' JOIN core.app_user u ON u.id = a.user_id
 WHERE v.document_id = :document_id AND a.status = 'assigned' AND (CAST(:scope AS uuid[]) IS NULL OR u.department_id = ANY (CAST(:scope AS uuid[]))) ORDER BY a.due_date, u.full_name LIMIT 50

-- name: document_training_mine
SELECT a.id, a.status, a.due_date, a.completed_at FROM training.assignment a JOIN docs.document_version v ON v.id = a.version_id AND v.status = 'effective'
 WHERE v.document_id = :document_id AND a.user_id = core.current_user_id() AND a.status <> 'cancelled' LIMIT 1

-- name: document_activities
SELECT y.id, y.number, y.title, y.risk,
       (SELECT count(DISTINCT t.user_id) FROM training.practical t WHERE t.activity_id = y.id AND t.status = 'competent') AS competent,
       (SELECT count(DISTINCT z.user_id) FROM training.authorisation z WHERE z.activity_id = y.id AND z.status = 'active' AND z.valid_until >= current_date) AS authorised
  FROM training.activity_need n JOIN training.activity y ON y.id = n.activity_id AND y.status = 'approved' WHERE n.document_id = :document_id AND n.active ORDER BY y.number

-- name: document_events
-- The events linked by hand, the change a version was written under, and the changes raised by an impact assessment.
SELECT e.id AS link_id, CASE WHEN e.deviation_id IS NOT NULL THEN 'deviations' WHEN e.capa_id IS NOT NULL THEN 'capas' ELSE 'changes' END AS kind, coalesce(e.deviation_id, e.capa_id, e.change_id) AS record_id,
       coalesce(v.number, c.number, q.number) AS number, coalesce(v.title, c.action, q.title) AS title, coalesce(v.status, c.status, q.status) AS status, e.note, u.full_name AS linked_by_name, e.linked_at AS at
  FROM docs.document_event e JOIN core.app_user u ON u.id = e.linked_by LEFT JOIN quality.deviation v ON v.id = e.deviation_id LEFT JOIN quality.capa c ON c.id = e.capa_id LEFT JOIN quality.change_request q ON q.id = e.change_id
 WHERE e.document_id = :document_id AND e.active
UNION ALL
SELECT NULL, 'changes', q.id, q.number, q.title, q.status, 'Version ' || v.version_no || ' was written under this change', NULL, v.created_at
  FROM docs.document_version v JOIN quality.change_request q ON q.id = v.quality_change_id WHERE v.document_id = :document_id
UNION ALL
SELECT NULL, 'changes', q.id, q.number, q.title, q.status, 'Raised by impact assessment ' || m.number, NULL, i.decided_at
  FROM docs.regulation_impact_item i JOIN docs.regulation_impact m ON m.id = i.impact_id JOIN quality.change_request q ON q.id = i.change_id WHERE i.document_id = :document_id
 ORDER BY at DESC

-- name: quality_event_by_number
SELECT 'deviation_id' AS field, id FROM quality.deviation WHERE upper(number) = upper(:number)
UNION ALL SELECT 'capa_id', id FROM quality.capa WHERE upper(number) = upper(:number)
UNION ALL SELECT 'change_id', id FROM quality.change_request WHERE upper(number) = upper(:number)

-- name: add_document_event
INSERT INTO docs.document_event (document_id, deviation_id, capa_id, change_id, note, linked_by)
VALUES (:document_id, :deviation_id, :capa_id, :change_id, :note, core.current_user_id()) RETURNING id

-- name: end_document_event
UPDATE docs.document_event SET active = false WHERE id = :link_id AND document_id = :document_id AND active RETURNING id
