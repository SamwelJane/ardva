-- 0026_migration.sql
-- Import and migration tools (schema migration): loading records from an earlier system with their original
-- dates, rehearsed first, reconciled field by field, and approved by QA before the live load.
--   target   the record types that can be loaded and their tables
--   run      one load: the source file's SHA-256, the rows as mapped to the target columns (kept with the run),
--            the rows rejected while mapping with their reasons, the rehearsal report, QA's approval with a
--            signature, and the live load report
-- migration.load(run, live) inserts the rows into the target table with row triggers off (record guards would
-- set today's dates and demand each step's signatures again; the earlier system holds those), then
--   * writes one audit event per record (HISTORY_LOAD, the whole row, the run number as the reason),
--   * checks every foreign key of the loaded rows,
--   * compares every loaded field with the source row and the SHA-256 of the source rows with the loaded rows,
-- and returns the report. A rehearsal undoes the load inside the function and keeps only the report. A live
-- load needs a rehearsal that reconciled and QA's approval (another person), except the labelled demo
-- history of a demo company. A load whose report does not reconcile is undone.
-- Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('migration.run',     'analytics', 'Prepare and rehearse loads of records from an earlier system'),
  ('migration.approve', 'analytics', 'Approve the live load of a rehearsed migration (QA)');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('migration_lead', 'Migration lead', 'Prepares, rehearses and runs loads of records from an earlier system',
     ARRAY['analytics.read', 'migration.run'], 'analytics');
UPDATE platform.role_template SET permissions = permissions || ARRAY['migration.approve'] WHERE code = 'qa_governance';

CREATE SCHEMA migration AUTHORIZATION ardva_owner;

CREATE TABLE migration.target (
  kind        text PRIMARY KEY,
  table_name  text NOT NULL UNIQUE,
  title       text NOT NULL,
  module_code text NOT NULL
);
INSERT INTO migration.target VALUES
  ('suppliers', 'quality.supplier', 'Suppliers', 'quality'),
  ('deviations', 'quality.deviation', 'Deviations', 'quality'),
  ('capas', 'quality.capa', 'CAPA', 'quality'),
  ('changes', 'quality.change_request', 'Change requests', 'quality'),
  ('mbrs', 'prod.mbr', 'Master batch records', 'production'),
  ('batches', 'prod.batch', 'Batches', 'production'),
  ('assets', 'eng.asset', 'Equipment and assets', 'engineering'),
  ('work_orders', 'eng.work_order', 'Work orders', 'engineering'),
  ('calibrations', 'eng.calibration', 'Calibrations', 'engineering');

CREATE TABLE migration.run (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id          uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number             text NOT NULL,
  kind               text NOT NULL REFERENCES migration.target (kind),
  source_system      text NOT NULL CHECK (length(btrim(source_system)) >= 2),
  file_name          text NOT NULL,
  file_sha256        text NOT NULL CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
  rows               jsonb NOT NULL CHECK (jsonb_typeof(rows) = 'array'),
  rows_sha256        text NOT NULL DEFAULT '',
  rejected           jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(rejected) = 'array'),
  demo               boolean NOT NULL DEFAULT false,
  status             text NOT NULL DEFAULT 'prepared' CHECK (status IN ('prepared', 'rehearsed', 'rehearsal_failed', 'approved', 'loaded', 'cancelled')),
  rehearsal          jsonb,
  rehearsed_at       timestamptz,
  approved_by        uuid REFERENCES core.app_user (id),
  approved_at        timestamptz,
  approve_signature  uuid REFERENCES core.e_signature (id),
  load_report        jsonb,
  loaded_at          timestamptz,
  cancel_reason      text,
  created_by         uuid NOT NULL REFERENCES core.app_user (id),
  created_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version        integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE UNIQUE INDEX run_loaded_once ON migration.run (tenant_id, kind, file_sha256) WHERE status = 'loaded';

CREATE FUNCTION migration.run_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'a load is prepared in the signed-in person''s name');
    PERFORM quality.need(NOT NEW.demo OR (SELECT is_demo FROM platform.tenant WHERE id = core.current_tenant()),
      'demo history is for demo companies only');
    PERFORM quality.need(jsonb_array_length(NEW.rows) BETWEEN 1 AND 50000, 'a load has 1 to 50,000 rows');
    NEW.number := 'MIG-' || to_char(clock_timestamp(), 'YYYY') || '-' ||
                  lpad((1 + (SELECT count(*) FROM migration.run r WHERE r.tenant_id = core.current_tenant()))::text, 4, '0');
    NEW.rows_sha256 := encode(sha256(convert_to(NEW.rows::text, 'UTF8')), 'hex');
    NEW.status := 'prepared'; NEW.rehearsal := NULL; NEW.load_report := NULL; NEW.approved_by := NULL; NEW.approve_signature := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.rows = OLD.rows AND NEW.rows_sha256 = OLD.rows_sha256 AND NEW.file_sha256 = OLD.file_sha256
    AND NEW.kind = OLD.kind AND NEW.rejected = OLD.rejected AND NEW.demo = OLD.demo AND NEW.created_by = OLD.created_by,
    'the rows of a load never change: prepare a new load', 'record_locked');
  IF NEW.status IN ('rehearsed', 'rehearsal_failed', 'loaded') AND NEW.status IS DISTINCT FROM OLD.status THEN
    PERFORM quality.need(current_setting('migration.loading', true) = OLD.id::text, 'only the loader records a rehearsal or a load', 'record_locked');
  ELSIF NEW.status = 'approved' AND OLD.status <> 'approved' THEN
    PERFORM quality.need(OLD.status = 'rehearsed', 'a load is approved after a rehearsal that reconciled');
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.created_by, 'QA approves the load, not the person who prepared it', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.approve_signature, 'approved', 'migration.run', NEW.id), 'approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSIF NEW.status = 'cancelled' AND OLD.status <> 'cancelled' THEN
    PERFORM quality.need(OLD.status IN ('prepared', 'rehearsed', 'rehearsal_failed', 'approved'), 'a loaded run stays');
    PERFORM quality.need(quality.filled(NEW.cancel_reason, 5), 'give the reason for cancelling');
  ELSIF NEW.status IS DISTINCT FROM OLD.status THEN
    RAISE EXCEPTION 'the load cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'P0001', HINT = 'record_locked';
  ELSE
    PERFORM quality.need(NEW.rehearsal IS NOT DISTINCT FROM OLD.rehearsal AND NEW.load_report IS NOT DISTINCT FROM OLD.load_report,
      'reports are written by the loader', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

-- The loader. Returns the report; a rehearsal or a load that does not reconcile leaves no rows behind.
CREATE FUNCTION migration.load(p_run uuid, p_live boolean) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, migration, core, audit AS $$
DECLARE
  r migration.run;
  tbl text;
  src jsonb;
  orig jsonb;
  src_lines text[] := '{}';
  dst_lines text[] := '{}';
  cols text[];
  table_cols text[];
  tenant_check text;
  i integer := 0;
  new_id uuid;
  ids uuid[] := '{}';
  loaded jsonb;
  expected jsonb;
  k text;
  mismatches jsonb := '[]';
  fk_problems jsonb := '[]';
  fk record;
  missing bigint;
  before_count bigint;
  after_count bigint;
  src_hash text;
  dst_hash text;
  report jsonb;
  ok boolean;
BEGIN
  SELECT * INTO r FROM migration.run WHERE id = p_run AND tenant_id = core.current_tenant();
  IF NOT FOUND THEN
    RAISE EXCEPTION 'the load was not found' USING ERRCODE = 'no_data_found';
  END IF;
  IF p_live THEN
    PERFORM quality.need(r.status = 'approved' OR (r.demo AND r.status IN ('prepared', 'rehearsed')), 'a live load needs QA''s approval after a reconciled rehearsal');
  ELSE
    PERFORM quality.need(r.status IN ('prepared', 'rehearsed', 'rehearsal_failed'), 'this load cannot be rehearsed now');
  END IF;
  PERFORM quality.need(r.rows_sha256 = encode(sha256(convert_to(r.rows::text, 'UTF8')), 'hex'), 'the rows no longer match their SHA-256', 'integrity');
  SELECT table_name INTO tbl FROM migration.target WHERE kind = r.kind;
  EXECUTE format('SELECT count(*) FROM %s', tbl) INTO before_count;
  SELECT array_agg(attname::text) INTO table_cols FROM pg_attribute
   WHERE attrelid = tbl::regclass AND attnum > 0 AND NOT attisdropped AND attgenerated = '' AND attidentity = '';

  BEGIN  -- a subtransaction: a rehearsal, or a load that does not reconcile, is undone at its end
    PERFORM set_config('session_replication_role', 'replica', true);
    FOR orig IN SELECT value FROM jsonb_array_elements(r.rows) LOOP
      i := i + 1;
      src := (orig - 'tenant_id') || jsonb_build_object('id', coalesce(orig ->> 'id', gen_random_uuid()::text));
      PERFORM quality.need(NOT EXISTS (SELECT 1 FROM jsonb_object_keys(src) key WHERE NOT key = ANY (table_cols)),
        format('row %s has fields that are not loaded into %s: %s', i, tbl,
               (SELECT string_agg(key, ', ') FROM jsonb_object_keys(src) key WHERE NOT key = ANY (table_cols))));
      SELECT array_agg(quote_ident(key)) INTO cols FROM jsonb_object_keys(src) key;
      EXECUTE format('INSERT INTO %s (%s) SELECT %s FROM jsonb_populate_record(NULL::%s, $1) RETURNING id',
                     tbl, array_to_string(cols, ', '), array_to_string(cols, ', '), tbl) INTO new_id USING src;
      ids := ids || new_id;
      -- field by field: what was loaded against the source row, both read through the table's column types
      EXECUTE format('SELECT to_jsonb(t) FROM %s t WHERE id = $1', tbl) INTO loaded USING new_id;
      EXECUTE format('SELECT to_jsonb(jsonb_populate_record(NULL::%s, $1))', tbl) INTO expected USING src;
      FOR k IN SELECT key FROM jsonb_object_keys(src) key WHERE expected ? key LOOP
        IF (loaded -> k) IS DISTINCT FROM (expected -> k) AND jsonb_array_length(mismatches) < 100 THEN
          mismatches := mismatches || jsonb_build_object('row', i, 'field', k, 'source', expected -> k, 'loaded', loaded -> k);
        END IF;
      END LOOP;
      -- checksums over the same fields: the source row as typed by the table, and the row as loaded
      src_lines := src_lines || (SELECT coalesce(jsonb_object_agg(key, value), '{}')::text FROM jsonb_each(expected) WHERE orig ? key AND key <> 'tenant_id');
      dst_lines := dst_lines || (SELECT coalesce(jsonb_object_agg(key, value), '{}')::text FROM jsonb_each(loaded) WHERE orig ? key AND key <> 'tenant_id');
    END LOOP;
    PERFORM set_config('session_replication_role', 'origin', true);

    -- every foreign key of the loaded rows points at an existing record of this company
    FOR fk IN SELECT a.attname AS col, cl.oid::regclass::text AS ref, ra.attname AS refcol
                FROM pg_constraint c JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
                JOIN pg_class cl ON cl.oid = c.confrelid JOIN pg_attribute ra ON ra.attrelid = c.confrelid AND ra.attnum = c.confkey[1]
               WHERE c.conrelid = tbl::regclass AND c.contype = 'f' AND cardinality(c.conkey) = 1 LOOP
      tenant_check := CASE WHEN EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = fk.ref::regclass AND attname = 'tenant_id' AND NOT attisdropped)
                           THEN ' AND x.tenant_id = core.current_tenant()' ELSE '' END;
      EXECUTE format('SELECT count(*) FROM %s t WHERE t.id = ANY ($1) AND t.%I IS NOT NULL AND NOT EXISTS (SELECT 1 FROM %s x WHERE x.%I = t.%I%s)',
                     tbl, fk.col, fk.ref, fk.refcol, fk.col, tenant_check) INTO missing USING ids;
      IF missing > 0 THEN
        fk_problems := fk_problems || jsonb_build_object('field', fk.col, 'refers_to', fk.ref, 'rows', missing);
      END IF;
    END LOOP;

    EXECUTE format('SELECT count(*) FROM %s', tbl) INTO after_count;
    src_hash := encode(sha256(convert_to(array_to_string(src_lines, E'\n'), 'UTF8')), 'hex');
    dst_hash := encode(sha256(convert_to(array_to_string(dst_lines, E'\n'), 'UTF8')), 'hex');
    ok := after_count - before_count = jsonb_array_length(r.rows) AND src_hash = dst_hash AND jsonb_array_length(mismatches) = 0 AND jsonb_array_length(fk_problems) = 0;
    report := jsonb_build_object('table', tbl, 'rows', jsonb_array_length(r.rows), 'rejected', jsonb_array_length(r.rejected),
      'before', before_count, 'after', after_count, 'loaded', after_count - before_count,
      'file_sha256', r.file_sha256, 'rows_sha256', r.rows_sha256, 'source_sha256', src_hash, 'loaded_sha256', dst_hash, 'mismatches', mismatches, 'foreign_keys', fk_problems,
      'reconciled', ok, 'live', p_live, 'at', clock_timestamp());
    IF NOT p_live OR NOT ok THEN
      RAISE EXCEPTION 'undo' USING ERRCODE = 'P0R01';
    END IF;
    -- the audit trail of each loaded record
    FOR new_id IN SELECT unnest(ids) LOOP
      EXECUTE format('SELECT to_jsonb(t) - ''tenant_id'' FROM %s t WHERE id = $1', tbl) INTO loaded USING new_id;
      PERFORM audit.append('HISTORY_LOAD', tbl, new_id::text, loaded, 'Loaded by ' || r.number || ' from ' || r.source_system, NULL);
    END LOOP;
  EXCEPTION WHEN SQLSTATE 'P0R01' THEN
    NULL;  -- undone; the report stays
  END;

  PERFORM set_config('migration.loading', r.id::text, true);
  IF p_live AND (report ->> 'reconciled')::boolean THEN
    UPDATE migration.run SET status = 'loaded', load_report = report, loaded_at = clock_timestamp() WHERE id = r.id;
  ELSIF NOT p_live THEN
    UPDATE migration.run SET status = CASE WHEN (report ->> 'reconciled')::boolean THEN 'rehearsed' ELSE 'rehearsal_failed' END,
           rehearsal = report, rehearsed_at = clock_timestamp() WHERE id = r.id;
  END IF;
  PERFORM set_config('migration.loading', '', true);
  RETURN report;
END $$;

CREATE TRIGGER run_guard BEFORE INSERT OR UPDATE ON migration.run FOR EACH ROW EXECUTE FUNCTION migration.run_guard();
SELECT core.enable_tenant_rls('migration.run'::regclass);
CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON migration.run FOR EACH ROW EXECUTE FUNCTION audit.capture('reason', 'id');
CREATE TRIGGER no_delete BEFORE DELETE ON migration.run FOR EACH ROW EXECUTE FUNCTION core.forbid_delete();
CREATE TRIGGER touch BEFORE UPDATE ON migration.run FOR EACH ROW EXECUTE FUNCTION core.touch_row();

REVOKE ALL ON FUNCTION migration.run_guard(), migration.load(uuid, boolean) FROM PUBLIC;
GRANT USAGE ON SCHEMA migration TO ardva_app, ardva_reporting;
GRANT SELECT ON migration.target TO ardva_app, ardva_reporting;
GRANT SELECT, INSERT, UPDATE ON migration.run TO ardva_app;
GRANT EXECUTE ON FUNCTION migration.load(uuid, boolean) TO ardva_app;
