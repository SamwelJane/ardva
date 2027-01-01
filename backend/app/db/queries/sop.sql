-- SOP management (0038): access, approval steps, annexures, copies, reviews, specimens, coverage, forms.

-- name: may_read_document
SELECT docs.may_read(:document_id, :user_id, CAST(:departments AS uuid[])) AS ok

-- ---- approval steps -----------------------------------------------------------------------------------
-- name: version_steps
SELECT s.id, s.round, s.seq, s.label, s.meaning, s.role_code, r.name AS role_name, s.user_id, p.full_name AS person_name, s.due_date, s.status, s.signed_by,
       u.full_name AS signed_by_name, s.signed_at, s.signature_id, s.escalated_at,
       core.may_sign_step(core.current_user_id(), s.meaning, s.role_code, s.user_id, 'docs.review', 'docs.approve') AS mine
  FROM docs.version_step s LEFT JOIN core.app_user p ON p.id = s.user_id LEFT JOIN core.app_user u ON u.id = s.signed_by
  LEFT JOIN core.role r ON r.code = s.role_code
 WHERE s.version_id = :version_id ORDER BY s.round, s.seq

-- name: add_version_step
INSERT INTO docs.version_step (version_id, round, seq, label, meaning, role_code, user_id, due_days, due_date)
VALUES (:version_id, :round, :seq, :label, :meaning, :role_code, :user_id, :due_days, :due_date) RETURNING id

-- name: sign_version_step
UPDATE docs.version_step SET status = 'signed', signature_id = :signature_id WHERE id = :step_id AND status = 'waiting' RETURNING id

-- name: start_version_step
UPDATE docs.version_step SET due_date = current_date + due_days WHERE id = :step_id AND due_days IS NOT NULL

-- name: cancel_version_steps
UPDATE docs.version_step SET status = 'cancelled' WHERE version_id = :version_id AND status = 'waiting'

-- name: overdue_version_steps
SELECT s.id, s.label, s.due_date, d.number, d.title, d.department_id, v.version_no, coalesce(s.user_id, h.id) AS person_id
  FROM docs.version_step s JOIN docs.document_version v ON v.id = s.version_id AND s.round = v.step_round JOIN docs.document d ON d.id = v.document_id
  LEFT JOIN core.department x ON x.id = d.department_id LEFT JOIN core.app_user h ON h.id = x.head_id
 WHERE s.status = 'waiting' AND s.due_date < current_date AND s.escalated_at IS NULL AND v.status IN ('in_review', 'in_approval')
   AND NOT EXISTS (SELECT 1 FROM docs.version_step e WHERE e.version_id = s.version_id AND e.round = s.round AND e.seq < s.seq AND e.status = 'waiting')

-- name: escalate_version_step
UPDATE docs.version_step SET escalated_at = clock_timestamp() WHERE id = :step_id AND escalated_at IS NULL RETURNING id

-- ---- annexures ----------------------------------------------------------------------------------------
-- name: annexures
SELECT a.id, a.version_id, a.seq, a.label, a.title, a.kind, a.body, a.file_id, f.original_name AS file_name, f.sha256 AS file_sha256, a.form_code, a.template_code, a.row_version
  FROM docs.annexure a LEFT JOIN core.file_object f ON f.id = a.file_id WHERE a.version_id = :version_id AND NOT a.removed ORDER BY a.seq

-- name: add_annexure
INSERT INTO docs.annexure (version_id, seq, label, title, kind, body, file_id, form_code, template_code)
VALUES (:version_id, :seq, :label, :title, :kind, :body, :file_id, :form_code, :template_code) RETURNING id, label, row_version

-- name: update_annexure
UPDATE docs.annexure SET title = :title, kind = :kind, body = :body, file_id = :file_id, form_code = :form_code, template_code = :template_code
 WHERE id = :annexure_id AND version_id = :version_id AND NOT removed AND row_version = :row_version RETURNING row_version

-- name: remove_annexure
UPDATE docs.annexure SET removed = true WHERE id = :annexure_id AND version_id = :version_id AND NOT removed AND row_version = :row_version RETURNING row_version

-- name: move_annexure
UPDATE docs.annexure SET seq = :seq, label = :label WHERE id = :annexure_id AND (seq, label) IS DISTINCT FROM (CAST(:seq AS integer), CAST(:label AS text))

-- name: copy_annexures
INSERT INTO docs.annexure (version_id, seq, label, title, kind, body, file_id, form_code, template_code)
SELECT CAST(:to_version AS uuid), a.seq, a.label, a.title, a.kind, a.body, a.file_id, a.form_code, a.template_code
  FROM docs.annexure a WHERE a.version_id = :from_version AND NOT a.removed

-- ---- who may read ---------------------------------------------------------------------------------------
-- name: document_access
SELECT a.id, a.kind, a.department_id, a.site_id, a.user_id, a.role_code, coalesce(d.name, s.name, u.full_name, r.name, a.role_code) AS name, a.reason, a.active,
       g.full_name AS granted_by_name, a.granted_at, a.row_version
  FROM docs.access a LEFT JOIN core.department d ON d.id = a.department_id LEFT JOIN core.site s ON s.id = a.site_id LEFT JOIN core.app_user u ON u.id = a.user_id
  LEFT JOIN core.role r ON r.code = a.role_code JOIN core.app_user g ON g.id = a.granted_by
 WHERE a.document_id = :document_id ORDER BY a.active DESC, a.granted_at DESC

-- name: grant_access
INSERT INTO docs.access (document_id, kind, department_id, site_id, user_id, role_code, reason, granted_by)
VALUES (:document_id, :kind, :department_id, :site_id, :user_id, :role_code, :reason, core.current_user_id()) RETURNING id

-- name: end_access
UPDATE docs.access SET active = false WHERE id = :access_id AND document_id = :document_id AND active RETURNING id

-- name: set_document_scope
UPDATE docs.document SET restricted = :restricted, site_wide = :site_wide, site_id = :site_id WHERE id = :document_id AND row_version = :row_version RETURNING row_version

-- ---- copy requests ----------------------------------------------------------------------------------------
-- name: copy_requests
SELECT r.id, r.number, r.document_id, d.number AS document_number, d.title AS document_title, d.department_id AS owner_department_id, r.copies, r.department_id, dp.name AS department_name,
       r.location, r.reason, r.lost_copy_id, c.copy_no AS lost_copy_no, v.number AS deviation_number, r.requested_by, u.full_name AS requested_by_name, r.requested_at, r.status,
       x.full_name AS decided_by_name, r.decided_at, r.decision_note, r.row_version
  FROM docs.copy_request r JOIN docs.document d ON d.id = r.document_id JOIN core.app_user u ON u.id = r.requested_by LEFT JOIN core.app_user x ON x.id = r.decided_by
  LEFT JOIN core.department dp ON dp.id = r.department_id LEFT JOIN docs.controlled_copy c ON c.id = r.lost_copy_id LEFT JOIN quality.deviation v ON v.id = r.deviation_id
 WHERE (CAST(:document_id AS uuid) IS NULL OR r.document_id = :document_id) AND (NOT CAST(:open_only AS boolean) OR r.status = 'requested')
   AND (CAST(:everyone AS boolean) OR r.requested_by = core.current_user_id())
 ORDER BY r.requested_at DESC LIMIT 300

-- name: copy_request
SELECT r.*, d.department_id AS owner_department_id, d.number AS document_number FROM docs.copy_request r JOIN docs.document d ON d.id = r.document_id WHERE r.id = :request_id

-- name: create_copy_request
INSERT INTO docs.copy_request (number, document_id, copies, department_id, location, reason, lost_copy_id, deviation_id, requested_by)
VALUES (:number, :document_id, :copies, :department_id, :location, :reason, :lost_copy_id, :deviation_id, core.current_user_id()) RETURNING id, number, row_version

-- name: decide_copy_request
UPDATE docs.copy_request SET status = :status, decision_note = :note WHERE id = :request_id AND status = 'requested' AND row_version = :row_version RETURNING row_version

-- name: receive_copy
UPDATE docs.controlled_copy SET received_by = core.current_user_id(), received_at = clock_timestamp()
 WHERE id = :copy_id AND status = 'issued' AND received_at IS NULL AND row_version = :row_version RETURNING row_version

-- name: destroy_copy
UPDATE docs.controlled_copy SET destroyed_by = core.current_user_id(), destroyed_at = clock_timestamp()
 WHERE id = :copy_id AND status = 'retrieved' AND destroyed_at IS NULL AND row_version = :row_version RETURNING row_version

-- name: copy_register
SELECT c.id, d.id AS document_id, d.number, d.title, d.department_id, v.version_no, v.edition, v.status AS version_status, c.copy_no, c.holder, c.location, dp.name AS department_name, c.status,
       c.issued_at, ui.full_name AS issued_by_name, c.received_at, uc.full_name AS received_by_name, c.retrieved_at, ur.full_name AS retrieved_by_name, c.retrieval_note,
       c.destroyed_at, ud.full_name AS destroyed_by_name, c.row_version, c.issued_by, c.status = 'issued' AND v.status <> 'effective' AS must_retrieve
  FROM docs.controlled_copy c JOIN docs.document_version v ON v.id = c.version_id JOIN docs.document d ON d.id = v.document_id JOIN core.app_user ui ON ui.id = c.issued_by
  LEFT JOIN core.app_user uc ON uc.id = c.received_by LEFT JOIN core.app_user ur ON ur.id = c.retrieved_by LEFT JOIN core.app_user ud ON ud.id = c.destroyed_by
  LEFT JOIN core.department dp ON dp.id = c.department_id
 WHERE (CAST(:document_id AS uuid) IS NULL OR d.id = :document_id) AND (NOT CAST(:open_only AS boolean) OR c.status = 'issued')
   AND docs.may_read(d.id, core.current_user_id(), CAST(:departments AS uuid[]))
 ORDER BY d.number, v.version_no DESC, c.copy_no LIMIT 2000

-- ---- periodic review -----------------------------------------------------------------------------------------
-- name: reviews_due
SELECT d.id, d.number, d.title, d.department_id, dp.name AS department_name, d.review_due, d.review_due - current_date AS days_left, v.id AS version_id, v.version_no, v.edition, v.effective_at,
       ov.status AS open_status, e.id AS extension_id, e.status AS extension_status, e.new_due
  FROM docs.document d JOIN docs.document_version v ON v.document_id = d.id AND v.status = 'effective' LEFT JOIN core.department dp ON dp.id = d.department_id
  LEFT JOIN docs.document_version ov ON ov.document_id = d.id AND ov.status IN ('draft', 'in_review', 'in_approval', 'approved', 'released')
  LEFT JOIN LATERAL (SELECT * FROM docs.review_extension x WHERE x.document_id = d.id AND x.cycle_start >= v.effective_at ORDER BY x.requested_at DESC LIMIT 1) e ON true
 WHERE d.review_due <= current_date + CAST(:within_days AS integer) AND docs.may_read(d.id, core.current_user_id(), CAST(:departments AS uuid[]))
 ORDER BY d.review_due LIMIT 500

-- name: periodic_reviews
SELECT r.id, r.outcome, r.findings, r.was_due, r.next_due, r.reviewed_at, u.full_name AS reviewed_by_name, v.version_no, v.edition
  FROM docs.periodic_review r JOIN core.app_user u ON u.id = r.reviewed_by JOIN docs.document_version v ON v.id = r.version_id
 WHERE r.document_id = :document_id ORDER BY r.reviewed_at DESC

-- name: add_periodic_review
INSERT INTO docs.periodic_review (document_id, version_id, outcome, findings, was_due, next_due, reviewed_by, signature_id)
VALUES (:document_id, :version_id, :outcome, :findings, :was_due, :next_due, core.current_user_id(), :signature_id) RETURNING id

-- name: set_review_due
UPDATE docs.document SET review_due = :review_due WHERE id = :document_id RETURNING row_version

-- name: review_cycle_start
SELECT greatest(v.effective_at, (SELECT max(r.reviewed_at) FROM docs.periodic_review r WHERE r.version_id = v.id AND r.outcome = 'no_change')) AS at
  FROM docs.document_version v WHERE v.document_id = :document_id AND v.status = 'effective'

-- name: extensions
SELECT e.id, e.document_id, d.number AS document_number, d.title AS document_title, d.department_id, e.old_due, e.new_due, e.reason, e.requested_by, u.full_name AS requested_by_name, e.requested_at, e.status,
       x.full_name AS decided_by_name, e.decided_at, e.decision_note, e.row_version
  FROM docs.review_extension e JOIN docs.document d ON d.id = e.document_id JOIN core.app_user u ON u.id = e.requested_by LEFT JOIN core.app_user x ON x.id = e.decided_by
 WHERE (CAST(:document_id AS uuid) IS NULL OR e.document_id = :document_id) AND (NOT CAST(:open_only AS boolean) OR e.status = 'requested')
 ORDER BY e.requested_at DESC LIMIT 300

-- name: extension
SELECT e.*, d.department_id, d.number AS document_number FROM docs.review_extension e JOIN docs.document d ON d.id = e.document_id WHERE e.id = :extension_id

-- name: add_extension
INSERT INTO docs.review_extension (document_id, version_id, cycle_start, old_due, new_due, reason, requested_by)
VALUES (:document_id, :version_id, :cycle_start, :old_due, :new_due, :reason, core.current_user_id()) RETURNING id, row_version

-- name: decide_extension
UPDATE docs.review_extension SET status = :status, decision_note = :note, signature_id = :signature_id
 WHERE id = :extension_id AND status = 'requested' AND row_version = :row_version RETURNING row_version

-- ---- review of the index ------------------------------------------------------------------------------------
-- name: index_reviews
SELECT r.id, r.number, r.period_start, r.period_end, r.status, r.conclusion, o.full_name AS opened_by_name, r.opened_at, c.full_name AS completed_by_name, r.completed_at, r.row_version,
       (SELECT count(*) FROM docs.index_review_item i WHERE i.review_id = r.id) AS lines,
       (SELECT count(*) FROM docs.index_review_item i WHERE i.review_id = r.id AND i.finding IS NOT NULL) AS checked,
       (SELECT count(*) FROM docs.index_review_item i WHERE i.review_id = r.id AND i.finding <> 'correct') AS findings
  FROM docs.index_review r JOIN core.app_user o ON o.id = r.opened_by LEFT JOIN core.app_user c ON c.id = r.completed_by ORDER BY r.opened_at DESC LIMIT 100

-- name: index_review
SELECT * FROM docs.index_review WHERE id = :review_id

-- name: index_review_items
SELECT i.id, i.document_id, i.number, i.title, i.edition, i.effective_on, i.review_due, i.finding, i.note, u.full_name AS checked_by_name, i.checked_at, i.row_version
  FROM docs.index_review_item i LEFT JOIN core.app_user u ON u.id = i.checked_by WHERE i.review_id = :review_id ORDER BY i.number

-- name: open_index_review
INSERT INTO docs.index_review (number, period_start, period_end, opened_by) VALUES (:number, :period_start, :period_end, core.current_user_id()) RETURNING id, number, row_version

-- name: fill_index_review
INSERT INTO docs.index_review_item (review_id, document_id, number, title, edition, effective_on, review_due)
SELECT CAST(:review_id AS uuid), d.id, d.number, d.title, coalesce(v.edition, v.version_no::text), v.effective_at::date, d.review_due
  FROM docs.document d JOIN docs.document_version v ON v.document_id = d.id AND v.status = 'effective' WHERE d.status = 'effective'

-- name: check_index_item
UPDATE docs.index_review_item SET finding = :finding, note = :note WHERE id = :item_id AND review_id = :review_id AND row_version = :row_version RETURNING row_version

-- name: check_index_rest
UPDATE docs.index_review_item SET finding = 'correct' WHERE review_id = :review_id AND id = ANY (CAST(:item_ids AS uuid[])) AND finding IS NULL

-- name: complete_index_review
UPDATE docs.index_review SET status = 'completed', conclusion = :conclusion, signature_id = :signature_id WHERE id = :review_id AND status = 'open' AND row_version = :row_version RETURNING row_version

-- name: master_index
SELECT d.id, d.number, d.title, d.doc_type, dp.name AS department_name, v.edition, v.version_no, v.effective_at, d.review_due, d.status
  FROM docs.document d JOIN docs.document_version v ON v.document_id = d.id AND v.status = 'effective' LEFT JOIN core.department dp ON dp.id = d.department_id
 WHERE d.status = 'effective' AND (CAST(:doc_type AS text) IS NULL OR d.doc_type = :doc_type) AND docs.may_read(d.id, core.current_user_id(), CAST(:departments AS uuid[])) ORDER BY d.number

-- ---- specimen signatures ---------------------------------------------------------------------------------------
-- name: specimens
SELECT s.id, s.user_id, u.full_name, u.username, u.job_title, s.initials, s.file_id, s.status, s.given_at, x.full_name AS verified_by_name, s.verified_at, s.replaced_at, s.row_version
  FROM docs.signature_specimen s JOIN core.app_user u ON u.id = s.user_id LEFT JOIN core.app_user x ON x.id = s.verified_by
 WHERE (CAST(:history AS boolean) OR s.status <> 'replaced') AND (CAST(:user_id AS uuid) IS NULL OR s.user_id = :user_id) ORDER BY u.full_name, s.given_at DESC

-- name: replace_specimen
UPDATE docs.signature_specimen SET status = 'replaced' WHERE user_id = core.current_user_id() AND status <> 'replaced'

-- name: add_specimen
INSERT INTO docs.signature_specimen (user_id, initials, file_id) VALUES (core.current_user_id(), :initials, :file_id) RETURNING id

-- name: verify_specimen
UPDATE docs.signature_specimen SET status = 'verified' WHERE id = :specimen_id AND status = 'given' AND row_version = :row_version RETURNING row_version

-- ---- coverage ------------------------------------------------------------------------------------------------------
-- name: coverage
SELECT c.id, c.code, c.title, c.area, c.basis, c.catalogue_code, c.site_id, s.name AS site_name, c.department_id, d.name AS department_name, d.code AS department_code, c.site_wide, c.shared_with,
       c.applicable, c.not_applicable_reason, c.owner_id, u.full_name AS owner_name, c.target_date, c.document_id, c.document_number, c.document_title, c.effective_edition, c.effective_version,
       c.review_due, c.coverage, c.row_version, coalesce(c.target_date < current_date, false) AND c.coverage NOT IN ('effective', 'under_revision', 'not_applicable') AS late
  FROM docs.sop_coverage c LEFT JOIN core.site s ON s.id = c.site_id LEFT JOIN core.department d ON d.id = c.department_id LEFT JOIN core.app_user u ON u.id = c.owner_id
 WHERE (CAST(:state AS text) IS NULL OR c.coverage = :state) AND (CAST(:department_id AS uuid) IS NULL OR c.department_id = :department_id) AND (CAST(:site_id AS uuid) IS NULL OR c.site_id = :site_id)
   AND (CAST(:search AS text) IS NULL OR c.code ILIKE '%' || :search || '%' OR c.title ILIKE '%' || :search || '%')
 ORDER BY c.code, s.name

-- name: sop_requirement
SELECT * FROM docs.sop_coverage WHERE id = :requirement_id

-- name: catalogue
SELECT t.code, t.title, t.basis, t.requirement_code, q.title AS requirement_title, coalesce(q.area, 'Company additions') AS area, coalesce(q.applies_when, '') AS applies_when, t.owner_code, o.name AS owner_name, t.shared_codes, t.site_wide,
       EXISTS (SELECT 1 FROM docs.sop_requirement r WHERE r.catalogue_code = t.code) AS adopted
  FROM platform.sop_title t LEFT JOIN platform.sop_requirement q ON q.code = t.requirement_code JOIN platform.sop_department o ON o.code = t.owner_code ORDER BY t.code

-- name: adopt_catalogue
INSERT INTO docs.sop_requirement (code, title, area, basis, catalogue_code, site_id, department_id, shared_with, site_wide, applicable, not_applicable_reason, created_by)
SELECT t.code, t.title, coalesce(q.area, 'Company additions'), t.basis, t.code, CAST(:site_id AS uuid), (SELECT d.id FROM core.department d WHERE d.code = t.owner_code AND d.active LIMIT 1),
       ARRAY(SELECT d.id FROM core.department d WHERE d.code = ANY (t.shared_codes) AND d.active), t.site_wide,
       coalesce(q.applies_when, '') = '' OR q.applies_when = ANY (CAST(:operations AS text[])),
       CASE WHEN coalesce(q.applies_when, '') = '' OR q.applies_when = ANY (CAST(:operations AS text[])) THEN NULL
            ELSE CASE q.applies_when WHEN 'sterile' THEN 'No sterile manufacture at this company' WHEN 'cs' THEN 'No controlled substances at this company' ELSE 'No serialisation at this company' END END,
       core.current_user_id()
  FROM platform.sop_title t LEFT JOIN platform.sop_requirement q ON q.code = t.requirement_code
 WHERE (CAST(:codes AS text[]) IS NULL OR t.code = ANY (CAST(:codes AS text[])))
ON CONFLICT DO NOTHING RETURNING id

-- name: add_sop_requirement
INSERT INTO docs.sop_requirement (code, title, area, basis, site_id, department_id, site_wide, owner_id, target_date, created_by)
VALUES (:code, :title, :area, :basis, :site_id, :department_id, :site_wide, :owner_id, :target_date, core.current_user_id()) RETURNING id

-- name: update_sop_requirement
UPDATE docs.sop_requirement SET title = :title, department_id = :department_id, site_wide = :site_wide, owner_id = :owner_id, target_date = :target_date, applicable = :applicable,
       not_applicable_reason = :not_applicable_reason, document_id = :document_id
 WHERE id = :requirement_id AND row_version = :row_version RETURNING row_version

-- name: link_sop_requirement
UPDATE docs.sop_requirement SET document_id = :document_id WHERE id = :requirement_id AND document_id IS NULL AND applicable RETURNING id

-- ---- standard forms ------------------------------------------------------------------------------------------------
-- name: standard_forms
SELECT f.code, f.title, f.orientation, f.source, f.procedure_code, t.title AS procedure_title, f.sort, v.id AS config_id, v.version_no, v.content, v.effective_at,
       d.number AS document_number, d.title AS document_title, dv.edition AS document_edition, dv.version_no AS document_version
  FROM platform.standard_form f JOIN platform.sop_title t ON t.code = f.procedure_code
  LEFT JOIN core.config_version v ON v.kind = 'form' AND v.subject = f.code AND v.status = 'effective'
  LEFT JOIN docs.document d ON d.id::text = v.content ->> 'document_id' LEFT JOIN docs.document_version dv ON dv.document_id = d.id AND dv.status = 'effective'
 ORDER BY f.sort

-- name: current_round_signatures
SELECT s.id, s.meaning, s.signer_user_id, s.signer_name, s.signer_username, s.signed_at, s.reason FROM core.e_signature s
 WHERE s.record_table = 'docs.document_version' AND s.record_id = :record_id
   AND s.signed_at >= coalesce((SELECT max(a.signed_at) FROM core.e_signature a WHERE a.record_table = 'docs.document_version' AND a.record_id = :record_id AND a.meaning = 'authored'), '-infinity')
 ORDER BY s.signed_at

-- name: revision_history
SELECT v.version_no, v.edition, v.change_summary, v.effective_at, v.effective_from, v.status, q.number AS change_number FROM docs.document_version v LEFT JOIN quality.change_request q ON q.id = v.quality_change_id
 WHERE v.document_id = :document_id AND v.version_no <= :version_no ORDER BY v.version_no

-- name: identity_for
SELECT core.identity_now(:site_id, :department_id) AS identity

-- name: may_read_file
-- A file of a restricted document is for the readers of that document.
SELECT NOT EXISTS (SELECT 1 FROM docs.document_version v WHERE v.file_id = :file_id AND NOT docs.may_read(v.document_id, core.current_user_id(), NULL))
   AND NOT EXISTS (SELECT 1 FROM docs.annexure a JOIN docs.document_version v ON v.id = a.version_id WHERE a.file_id = :file_id AND NOT docs.may_read(v.document_id, core.current_user_id(), NULL)) AS ok
