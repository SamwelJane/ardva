-- Codes on records, their labels and their scans (schema ident).

-- ---- records that can carry a code ------------------------------------------------------------------------------------
-- name: ident_candidates
SELECT r.kind, r.id, r.number, r.title, r.status, r.gtin, r.batch, r.expiry_date,
       ARRAY(SELECT c.symbology FROM ident.code c WHERE c.kind = r.kind AND c.record_id = r.id AND c.status IN ('active', 'suspended') ORDER BY 1) AS codes
  FROM ident.record r
 WHERE r.kind = :kind AND (r.in_use OR CAST(:search AS text) IS NOT NULL)
   AND (CAST(:search AS text) IS NULL OR r.number ILIKE '%' || CAST(:search AS text) || '%' OR r.title ILIKE '%' || CAST(:search AS text) || '%' OR r.batch ILIKE '%' || CAST(:search AS text) || '%')
   AND (CAST(:without AS text) IS NULL OR NOT EXISTS (SELECT 1 FROM ident.code c WHERE c.kind = r.kind AND c.record_id = r.id AND c.symbology = :without AND c.status IN ('active', 'suspended')))
   AND (r.kind <> 'documents' OR docs.may_read(r.id, :user_id, CAST(:departments AS uuid[])))
 ORDER BY r.number DESC LIMIT :most

-- name: ident_records
SELECT r.* FROM ident.record r WHERE r.kind = :kind AND r.id = ANY (CAST(:ids AS uuid[]))

-- name: ident_by_number
SELECT r.kind, r.id, r.number, r.title FROM ident.record r WHERE upper(r.number) = :number ORDER BY r.kind

-- name: ident_by_gtin
SELECT r.kind, r.id, r.number, r.title FROM ident.record r WHERE r.kind = 'materials' AND r.gtin = :gtin ORDER BY r.in_use DESC, r.number

-- name: ident_by_batch
SELECT r.kind, r.id, r.number, r.title FROM ident.record r WHERE r.kind = 'lots' AND r.gtin = :gtin AND (upper(r.batch) = :batch OR r.number = :batch) ORDER BY r.number

-- name: ident_coverage
SELECT r.kind, count(*) AS records, count(*) FILTER (WHERE EXISTS (SELECT 1 FROM ident.code c WHERE c.kind = r.kind AND c.record_id = r.id AND c.status = 'active')) AS with_code
  FROM ident.record r WHERE r.in_use AND r.kind = ANY (CAST(:kinds AS text[])) GROUP BY r.kind

-- ---- what a label or a scan shows of a record --------------------------------------------------------------------------
-- name: ident_facts_materials
SELECT x.id, x.code AS number, x.name AS title, CASE WHEN x.active THEN 'active' ELSE 'inactive' END AS status, x.kind AS material_kind, x.gtin, x.storage, x.unit
  FROM stock.material x WHERE x.id = ANY (CAST(:ids AS uuid[]))

-- name: ident_facts_lots
SELECT x.id, x.number, m.name AS title, x.status, x.status_reason, m.code AS material_code, m.kind AS material_kind, m.gtin, x.supplier_name, x.supplier_lot,
       CASE WHEN m.kind IN ('finished', 'intermediate') THEN coalesce(nullif(x.supplier_lot, ''), x.number) END AS batch,
       x.expiry_date, x.retest_date, x.manufactured_on, m.storage, x.location, stock.balance(x.id) AS balance, m.unit, m.controlled,
       ARRAY(SELECT q.number FROM quality.recall q WHERE NOT q.is_mock AND q.status IN ('in_progress', 'closed') AND q.batches && a.refs ORDER BY 1) AS recalls,
       ARRAY(SELECT q.number FROM quality.recall q WHERE NOT q.is_mock AND q.status = 'proposed' AND q.batches && a.refs ORDER BY 1) AS recalls_proposed
  FROM stock.lot x JOIN stock.material m ON m.id = x.material_id
 CROSS JOIN LATERAL (SELECT CASE WHEN m.kind IN ('finished', 'intermediate') THEN ARRAY[x.number, x.supplier_lot, upper(x.supplier_lot)] ELSE ARRAY[x.number] END AS refs) a
 WHERE x.id = ANY (CAST(:ids AS uuid[]))

-- name: ident_facts_locations
SELECT x.id, x.code AS number, x.name AS title, CASE WHEN x.active THEN 'active' ELSE 'inactive' END AS status, x.zone, x.storage_class, x.restricted
  FROM stock.location x WHERE x.id = ANY (CAST(:ids AS uuid[]))

-- name: ident_facts_dispatches
SELECT x.id, x.number, x.customer AS title, x.status, x.customer, x.order_ref, m.name AS product, x.quantity || ' ' || m.unit AS quantity, x.packages, x.carrier, x.shipped_at AS shipped_on
  FROM stock.dispatch x JOIN stock.material m ON m.id = x.material_id WHERE x.id = ANY (CAST(:ids AS uuid[]))

-- name: ident_facts_batches
SELECT x.id, x.number, r.product AS title, x.status, r.product, concat_ws(' ', r.number, 'version', r.version) AS batch_record, x.planned_qty || ' ' || r.unit AS planned_qty, a.number || ' ' || a.name AS line,
       x.started_at AS started_on, x.completed_at AS completed_on, x.hold_reason IS NOT NULL AS on_hold, x.hold_reason,
       ARRAY(SELECT q.number FROM quality.recall q WHERE NOT q.is_mock AND q.status IN ('in_progress', 'closed') AND q.batches && ARRAY[x.number] ORDER BY 1) AS recalls,
       ARRAY(SELECT q.number FROM quality.recall q WHERE NOT q.is_mock AND q.status = 'proposed' AND q.batches && ARRAY[x.number] ORDER BY 1) AS recalls_proposed
  FROM prod.batch x JOIN prod.mbr r ON r.id = x.mbr_id LEFT JOIN eng.asset a ON a.id = x.line_id WHERE x.id = ANY (CAST(:ids AS uuid[]))

-- name: ident_facts_samples
SELECT x.id, x.number, x.source_ref AS title, x.status, x.source_ref, s.code AS specification, x.sampled_at AS sampled_on, x.storage, x.due_on, x.keep_until, x.disposed_at IS NOT NULL AS disposed
  FROM lab.sample x JOIN lab.spec s ON s.id = x.spec_id WHERE x.id = ANY (CAST(:ids AS uuid[]))

-- name: ident_facts_reagents
SELECT x.id, x.number, x.name AS title, x.status, x.kind AS reagent_kind, coalesce(x.lot_number, x.source_lot) AS lot_number, x.strength || coalesce(' ' || x.strength_unit, '') AS strength, x.expiry_date, x.use_by, x.storage
  FROM lab.reagent x WHERE x.id = ANY (CAST(:ids AS uuid[]))

-- name: ident_facts_assets
SELECT x.id, x.number, x.name AS title, x.status, x.kind AS asset_kind, x.location, x.manufacturer, x.model, x.serial_no, u.full_name AS owner, x.criticality, s.blocks, s.warnings,
       eng.condition(s.blocks, s.warnings) AS condition, eng.calibration_due(x.id) AS calibration_due, eng.qualification_state(x.id) AS qualification, eng.qualified_until(x.id) AS qualified_until,
       (SELECT min(p.next_due) FROM eng.pm_plan p WHERE p.asset_id = x.id AND p.active) AS next_maintenance,
       (SELECT string_agg(w.number, ', ' ORDER BY w.number) FROM eng.work_order w WHERE w.asset_id = x.id AND w.status IN ('open', 'in_progress', 'done')) AS open_work
  FROM eng.asset x LEFT JOIN core.app_user u ON u.id = x.owner_id CROSS JOIN LATERAL (SELECT eng.blocks(x.id) AS blocks, eng.warnings(x.id) AS warnings) s
 WHERE x.id = ANY (CAST(:ids AS uuid[]))

-- name: ident_facts_areas
SELECT x.id, x.code AS number, x.name AS title, CASE WHEN x.active THEN 'active' ELSE 'inactive' END AS status, x.kind AS area_kind, x.grade, x.purpose, eng.area_path(x.id) AS path
  FROM eng.area x WHERE x.id = ANY (CAST(:ids AS uuid[]))

-- name: ident_facts_standards
SELECT x.id, x.number, x.name AS title, x.status, x.measures, x.serial_no, x.range_text, eng.standard_valid_until(x.id) AS valid_until
  FROM eng.standard x WHERE x.id = ANY (CAST(:ids AS uuid[]))

-- The edition in force only: one that was replaced or is not in force yet is never named.
-- name: ident_facts_documents
SELECT x.id, x.number, coalesce(v.title, x.title) AS title, x.status, x.doc_type, CASE WHEN v.id IS NOT NULL THEN coalesce(v.edition, v.version_no::text) END AS edition, v.id AS version_id, v.effective_from,
       x.review_due, d.name AS department, x.department_id
  FROM docs.document x LEFT JOIN docs.document_version v ON v.document_id = x.id AND v.status = 'effective' LEFT JOIN core.department d ON d.id = x.department_id
 WHERE x.id = ANY (CAST(:ids AS uuid[]))

-- ---- codes ----------------------------------------------------------------------------------------------------------------
-- name: ident_codes
SELECT c.id, c.token, c.kind, c.record_id, c.symbology, c.content, c.number, c.title, c.status, c.status_reason, c.status_at, c.public, c.created_at, u.full_name AS created_by_name, c.row_version,
       coalesce(p.labels, 0) AS labels, p.last_printed, coalesce(s.scans, 0) AS scans, s.last_scan
  FROM ident.code c JOIN core.app_user u ON u.id = c.created_by
  LEFT JOIN LATERAL (SELECT sum(j.copies * greatest(cardinality(j.serials), 1)) AS labels, max(j.printed_at) AS last_printed FROM ident.print_job j WHERE j.code_id = c.id) p ON true
  LEFT JOIN LATERAL (SELECT count(*) AS scans, max(x.scanned_at) AS last_scan FROM ident.scan x WHERE x.code_id = c.id) s ON true
 WHERE c.kind = ANY (CAST(:kinds AS text[])) AND (CAST(:status AS text) IS NULL OR c.status = :status) AND (CAST(:record_id AS uuid) IS NULL OR c.record_id = :record_id)
   AND (CAST(:search AS text) IS NULL OR c.number ILIKE '%' || CAST(:search AS text) || '%' OR c.title ILIKE '%' || CAST(:search AS text) || '%' OR c.content ILIKE '%' || CAST(:search AS text) || '%')
   AND (c.kind <> 'documents' OR docs.may_read(c.record_id, :user_id, CAST(:departments AS uuid[])))
 ORDER BY c.created_at DESC LIMIT :most

-- name: ident_code
SELECT c.*, u.full_name AS created_by_name, s.full_name AS status_by_name, n.token AS replaced_by_token FROM ident.code c JOIN core.app_user u ON u.id = c.created_by
  LEFT JOIN core.app_user s ON s.id = c.status_by LEFT JOIN ident.code n ON n.id = c.replaced_by WHERE c.id = :code_id

-- name: ident_codes_by_id
SELECT c.* FROM ident.code c WHERE c.id = ANY (CAST(:ids AS uuid[]))

-- name: ident_codes_by_lookup
SELECT c.* FROM ident.code c WHERE c.lookup = :lookup ORDER BY array_position(ARRAY['revoked', 'suspended', 'active', 'replaced'], c.status), c.created_at DESC

-- name: ident_live_codes
SELECT c.id, c.record_id FROM ident.code c WHERE c.kind = :kind AND c.symbology = :symbology AND c.record_id = ANY (CAST(:ids AS uuid[])) AND c.status IN ('active', 'suspended')

-- name: ident_revoked
SELECT DISTINCT c.lookup FROM ident.code c WHERE c.kind = :kind AND c.symbology <> 'qr' AND c.status = 'revoked' AND c.lookup = ANY (CAST(:lookups AS text[]))

-- name: ident_add_code
INSERT INTO ident.code (token, kind, record_id, symbology, content, lookup, number, title, public) VALUES (:token, :kind, :record_id, :symbology, :content, :lookup, :number, :title, :public) RETURNING id

-- name: ident_set_status
UPDATE ident.code SET status = :status WHERE id = :code_id AND row_version = :row_version RETURNING id

-- name: ident_set_public
UPDATE ident.code SET public = :public WHERE id = :code_id AND row_version = :row_version RETURNING id

-- name: ident_replace_code
SELECT ident.replace_code(:code_id, :row_version, :new_id, :token, :content, :lookup, :number, :title) AS id

-- ---- labels -----------------------------------------------------------------------------------------------------------------
-- name: ident_templates
SELECT t.*, u.full_name AS created_by_name FROM ident.template t JOIN core.app_user u ON u.id = t.created_by ORDER BY t.active DESC, t.kind, t.name

-- name: ident_template
SELECT t.* FROM ident.template t WHERE t.id = :template_id

-- name: ident_add_template
INSERT INTO ident.template (name, kind, width_mm, height_mm, dpi, symbology, fields, show_company, show_logo)
VALUES (:name, :kind, :width_mm, :height_mm, :dpi, :symbology, CAST(:fields AS text[]), :show_company, :show_logo) RETURNING id

-- name: ident_update_template
UPDATE ident.template SET name = :name, width_mm = :width_mm, height_mm = :height_mm, dpi = :dpi, symbology = :symbology, fields = CAST(:fields AS text[]), show_company = :show_company,
       show_logo = :show_logo, active = :active WHERE id = :template_id AND row_version = :row_version RETURNING id

-- name: ident_printed_before
SELECT DISTINCT c.number FROM ident.print_job j JOIN ident.code c ON c.id = j.code_id
 WHERE j.code_id = ANY (CAST(:ids AS uuid[])) AND (CASE WHEN CAST(:serials AS text[]) = '{}' THEN j.serials = '{}' ELSE j.serials && CAST(:serials AS text[]) END) ORDER BY 1

-- name: ident_add_print
INSERT INTO ident.print_job (run_id, code_id, template_id, layout, format, copies, serials, reason, sha256)
VALUES (:run_id, :code_id, :template_id, CAST(:layout AS jsonb), :format, :copies, CAST(:serials AS text[]), :reason, :sha256)

-- name: ident_prints
SELECT j.id, j.run_id, j.code_id, c.kind, c.record_id, c.number, c.title, c.symbology, j.layout, j.format, j.copies, cardinality(j.serials) AS serials, j.again, j.reason, j.sha256, u.full_name AS printed_by_name, j.printed_at
  FROM ident.print_job j JOIN ident.code c ON c.id = j.code_id JOIN core.app_user u ON u.id = j.printed_by
 WHERE c.kind = ANY (CAST(:kinds AS text[])) AND (CAST(:code_id AS uuid) IS NULL OR j.code_id = :code_id)
   AND (c.kind <> 'documents' OR docs.may_read(c.record_id, :user_id, CAST(:departments AS uuid[])))
 ORDER BY j.printed_at DESC LIMIT :most

-- Serial numbers of a lot that have no printed label yet, in the order they were made.
-- name: ident_serials_to_print
SELECT s.serial FROM stock.serial s WHERE s.lot_id = :lot_id AND s.status = 'commissioned'
   AND NOT EXISTS (SELECT 1 FROM ident.print_job j WHERE j.code_id = :code_id AND s.serial = ANY (j.serials)) ORDER BY s.created_at, s.serial LIMIT :most

-- name: ident_serials_of_lot
SELECT s.serial FROM stock.serial s WHERE s.lot_id = :lot_id AND s.status = 'commissioned' AND s.serial = ANY (CAST(:serials AS text[]))

-- name: ident_serial_counts
SELECT count(*) FILTER (WHERE s.status = 'commissioned') AS commissioned,
       count(*) FILTER (WHERE s.status = 'commissioned' AND EXISTS (SELECT 1 FROM ident.print_job j WHERE j.code_id = :code_id AND s.serial = ANY (j.serials))) AS printed
  FROM stock.serial s WHERE s.lot_id = :lot_id

-- ---- scans --------------------------------------------------------------------------------------------------------------------
-- name: ident_add_scan
INSERT INTO ident.scan (code_id, kind, record_id, number, text, outcome, finding, method) VALUES (:code_id, :kind, :record_id, :number, :text, :outcome, :finding, :method) RETURNING id, scanned_at

-- name: ident_earlier_scans
SELECT count(*) AS times, max(s.scanned_at) AS last_at, (array_agg(u.full_name ORDER BY s.scanned_at DESC))[1] AS last_by
  FROM ident.scan s LEFT JOIN core.app_user u ON u.id = s.scanned_by WHERE s.text = :text AND s.scanned_at > now() - interval '365 days'

-- name: ident_scans
SELECT s.id, s.code_id, s.kind, s.record_id, s.number, s.text, s.outcome, s.finding, s.method, u.full_name AS scanned_by_name, s.scanned_at
  FROM ident.scan s LEFT JOIN core.app_user u ON u.id = s.scanned_by
 WHERE (CAST(:code_id AS uuid) IS NULL OR s.code_id = :code_id) AND (CAST(:mine AS uuid) IS NULL OR s.scanned_by = :mine) AND (CAST(:outcome AS text) IS NULL OR s.outcome = :outcome)
   AND (s.kind IS NULL OR s.kind = ANY (CAST(:kinds AS text[])) OR s.scanned_by = :user_id)
   AND (s.kind IS DISTINCT FROM 'documents' OR s.record_id IS NULL OR docs.may_read(s.record_id, :user_id, CAST(:departments AS uuid[])))
 ORDER BY s.scanned_at DESC LIMIT :most

-- ---- overview --------------------------------------------------------------------------------------------------------------------
-- name: ident_counts
SELECT (SELECT count(*) FROM ident.code WHERE status = 'active') AS active, (SELECT count(*) FROM ident.code WHERE status = 'suspended') AS suspended,
       (SELECT count(*) FROM ident.code WHERE status = 'revoked') AS revoked, (SELECT count(*) FROM ident.code WHERE status = 'replaced') AS replaced,
       (SELECT count(*) FROM ident.code c WHERE c.status = 'active' AND NOT EXISTS (SELECT 1 FROM ident.print_job j WHERE j.code_id = c.id)) AS never_printed,
       (SELECT coalesce(sum(copies * greatest(cardinality(serials), 1)), 0) FROM ident.print_job WHERE printed_at > now() - interval '30 days') AS labels_30,
       (SELECT coalesce(sum(copies * greatest(cardinality(serials), 1)), 0) FROM ident.print_job WHERE again AND printed_at > now() - interval '30 days') AS again_30,
       (SELECT count(*) FROM ident.scan WHERE scanned_at > now() - interval '30 days') AS scans_30,
       (SELECT count(*) FROM ident.scan WHERE outcome = 'stop' AND scanned_at > now() - interval '30 days') AS stops_30,
       (SELECT count(*) FROM ident.scan WHERE outcome = 'unknown' AND scanned_at > now() - interval '30 days') AS unknown_30,
       (SELECT count(*) FROM ident.scan WHERE method = 'public' AND scanned_at > now() - interval '30 days') AS public_30

-- name: ident_scan_days
SELECT d.day, count(s.id) FILTER (WHERE s.outcome = 'ok') AS ok, count(s.id) FILTER (WHERE s.outcome = 'attention') AS attention, count(s.id) FILTER (WHERE s.outcome = 'stop') AS stop,
       count(s.id) FILTER (WHERE s.outcome IN ('unknown', 'no_access')) AS other
  FROM (SELECT CAST(generate_series((now() AT TIME ZONE CAST(:tz AS text))::date - 29, (now() AT TIME ZONE CAST(:tz AS text))::date, interval '1 day') AS date) AS day) d
  LEFT JOIN ident.scan s ON (s.scanned_at AT TIME ZONE CAST(:tz AS text))::date = d.day AND s.scanned_at > now() - interval '32 days' GROUP BY d.day ORDER BY d.day

-- ---- what people without an account see ----------------------------------------------------------------------------------------------
-- name: ident_setting
SELECT s.public_enabled, s.public_note, s.public_contact, s.row_version, s.updated_at, u.full_name AS updated_by_name FROM ident.setting s JOIN core.app_user u ON u.id = s.updated_by

-- name: ident_add_setting
INSERT INTO ident.setting (public_enabled, public_note, public_contact) VALUES (:public_enabled, :public_note, :public_contact) RETURNING tenant_id

-- name: ident_update_setting
UPDATE ident.setting SET public_enabled = :public_enabled, public_note = :public_note, public_contact = :public_contact WHERE row_version = :row_version RETURNING tenant_id

-- name: ident_public_company
SELECT ident.public_company(:lookup) AS tenant_id

-- name: ident_tenant_name
SELECT name FROM platform.tenant WHERE id = core.current_tenant()
