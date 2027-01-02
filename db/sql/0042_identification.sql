-- 0042_identification.sql
-- Codes on things (schema ident): which printed code stands for which record, what was printed, and what was scanned.
--   code       one row per code of a record: the record stays where it is (stock, prod, lab, eng, docs); nothing of it is
--              kept here but its number and name at the time, for the list
--   template   the layout of a label: size, printer resolution, kind of code, fields
--   print_job  every label file that was made: how many, for which printer, by whom, and why again (insert-only)
--   scan       what was scanned and what the answer was (insert-only)
--   setting    what the company shows to people without an account: nothing, until it is switched on
-- A code says which record is meant. Whether the thing may be used is read from the record at the time of the scan.
-- Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('code.read',     NULL, 'See the codes of records, what was printed and what was scanned'),
  ('code.generate', NULL, 'Make codes for records and print their labels'),
  ('code.control',  NULL, 'Suspend, reinstate, revoke and replace codes'),
  ('code.settings', NULL, 'Set up label templates and what people without an account may see');
INSERT INTO platform.role_template (code, name, description, permissions) VALUES
  ('label_officer', 'Label officer', 'Makes codes for records, prints their labels, and suspends, replaces or revokes codes', ARRAY['code.read', 'code.generate', 'code.control']);
UPDATE platform.role_template SET permissions = permissions || ARRAY['code.read', 'code.settings'] WHERE code = 'company_admin';
UPDATE platform.role_template SET permissions = permissions || ARRAY['code.read'] WHERE code = 'auditor';

CREATE SCHEMA ident AUTHORIZATION ardva_owner;

CREATE TABLE ident.code (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  token          text NOT NULL UNIQUE CHECK (token ~ '^[0-9A-HJKMNP-TV-Z]{16}$'),
  kind           text NOT NULL CHECK (kind IN ('materials', 'lots', 'locations', 'dispatches', 'batches', 'samples', 'reagents', 'assets', 'areas', 'standards', 'documents')),
  record_id      uuid NOT NULL,
  symbology      text NOT NULL CHECK (symbology IN ('qr', 'gs1_link', 'gs1_datamatrix', 'gs1_128', 'code128', 'ean13', 'itf14')),
  content        text NOT NULL CHECK (length(content) BETWEEN 1 AND 400),
  lookup         text NOT NULL CHECK (length(lookup) BETWEEN 1 AND 200),  -- what a reading is compared with: the token, the GS1 identity or the number
  number         text NOT NULL,
  title          text NOT NULL,
  status         text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'revoked', 'replaced')),
  status_reason  text,
  status_by      uuid REFERENCES core.app_user (id),
  status_at      timestamptz,
  replaced_by    uuid REFERENCES ident.code (id) DEFERRABLE INITIALLY DEFERRED,
  public         boolean NOT NULL DEFAULT false,
  created_by     uuid NOT NULL DEFAULT core.current_user_id() REFERENCES core.app_user (id),
  created_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  CHECK ((status = 'replaced') = (replaced_by IS NOT NULL)),
  CHECK (status = 'active' OR status_reason IS NOT NULL OR status = 'replaced')
);
-- One code of a kind in use for a record.
CREATE UNIQUE INDEX code_in_use ON ident.code (tenant_id, kind, record_id, symbology) WHERE status IN ('active', 'suspended');
CREATE INDEX code_lookup ON ident.code (tenant_id, lookup);
CREATE INDEX code_public ON ident.code (lookup) WHERE public;
CREATE INDEX code_record ON ident.code (tenant_id, kind, record_id);

CREATE TABLE ident.template (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  name          text NOT NULL CHECK (length(btrim(name)) BETWEEN 3 AND 80),
  kind          text NOT NULL CHECK (kind IN ('materials', 'lots', 'locations', 'dispatches', 'batches', 'samples', 'reagents', 'assets', 'areas', 'standards', 'documents')),
  width_mm      numeric(5, 1) NOT NULL CHECK (width_mm BETWEEN 15 AND 210),
  height_mm     numeric(5, 1) NOT NULL CHECK (height_mm BETWEEN 10 AND 297),
  dpi           integer NOT NULL CHECK (dpi IN (203, 300, 600)),
  symbology     text NOT NULL CHECK (symbology IN ('qr', 'gs1_link', 'gs1_datamatrix', 'gs1_128', 'code128', 'ean13', 'itf14')),
  fields        text[] NOT NULL DEFAULT '{}' CHECK (cardinality(fields) <= 10),
  show_company  boolean NOT NULL DEFAULT true,
  show_logo     boolean NOT NULL DEFAULT false,
  active        boolean NOT NULL DEFAULT true,
  created_by    uuid NOT NULL DEFAULT core.current_user_id() REFERENCES core.app_user (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, name)
);

CREATE TABLE ident.print_job (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  run_id       uuid NOT NULL,  -- the labels made in one go
  code_id      uuid NOT NULL REFERENCES ident.code (id),
  template_id  uuid REFERENCES ident.template (id),
  layout       jsonb NOT NULL,  -- the layout as it was then: the template may change
  format       text NOT NULL CHECK (format IN ('pdf', 'zpl', 'png', 'svg')),
  copies       integer NOT NULL CHECK (copies BETWEEN 1 AND 1000),
  serials      text[] NOT NULL DEFAULT '{}',
  again        boolean NOT NULL DEFAULT false,
  reason       text,
  sha256       text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  printed_by   uuid NOT NULL DEFAULT core.current_user_id() REFERENCES core.app_user (id),
  printed_at   timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX print_job_code ON ident.print_job (code_id, printed_at);
CREATE INDEX print_job_time ON ident.print_job (tenant_id, printed_at);

CREATE TABLE ident.scan (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code_id     uuid REFERENCES ident.code (id),
  kind        text,
  record_id   uuid,
  number      text,
  text        text NOT NULL CHECK (length(text) <= 200),
  outcome     text NOT NULL CHECK (outcome IN ('ok', 'attention', 'stop', 'unknown', 'no_access')),
  finding     text CHECK (length(finding) <= 40),
  method      text NOT NULL CHECK (method IN ('camera', 'reader', 'typed', 'link', 'public')),
  scanned_by  uuid DEFAULT core.current_user_id() REFERENCES core.app_user (id),  -- empty: somebody without an account
  scanned_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK ((method = 'public') = (scanned_by IS NULL))
);
CREATE INDEX scan_time ON ident.scan (tenant_id, scanned_at);
CREATE INDEX scan_record ON ident.scan (record_id, scanned_at) WHERE record_id IS NOT NULL;
CREATE INDEX scan_person ON ident.scan (tenant_id, scanned_by, scanned_at);

CREATE TABLE ident.setting (
  tenant_id       uuid PRIMARY KEY DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  public_enabled  boolean NOT NULL DEFAULT false,
  public_note     text NOT NULL DEFAULT '' CHECK (length(public_note) <= 500),
  public_contact  text NOT NULL DEFAULT '' CHECK (length(public_contact) <= 200),
  updated_by      uuid NOT NULL DEFAULT core.current_user_id() REFERENCES core.app_user (id),
  updated_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version     integer NOT NULL DEFAULT 1
);

-- ---------------------------------------------------------------------------------------------
-- Rules
-- ---------------------------------------------------------------------------------------------
CREATE FUNCTION ident.code_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE k text;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.status = 'active', 'a new code is in use');
    PERFORM quality.need(EXISTS (SELECT 1 FROM ident.record r WHERE r.kind = NEW.kind AND r.id = NEW.record_id AND r.tenant_id = NEW.tenant_id), 'the record of the code was not found');
    -- A revoked GS1 identity or number stays revoked: the same bars on a new label could not be told from the old ones.
    PERFORM quality.need(NEW.symbology = 'qr' OR NOT EXISTS (SELECT 1 FROM ident.code c WHERE c.tenant_id = NEW.tenant_id AND c.lookup = NEW.lookup
        AND c.kind = NEW.kind AND c.status = 'revoked'), 'this identity was revoked and is not issued again', 'identity_revoked');
  ELSE
    PERFORM quality.need((NEW.id, NEW.tenant_id, NEW.token, NEW.kind, NEW.record_id, NEW.symbology, NEW.content, NEW.lookup, NEW.number, NEW.title, NEW.created_by, NEW.created_at)
        IS NOT DISTINCT FROM (OLD.id, OLD.tenant_id, OLD.token, OLD.kind, OLD.record_id, OLD.symbology, OLD.content, OLD.lookup, OLD.number, OLD.title, OLD.created_by, OLD.created_at),
        'what a code stands for cannot be changed');
    IF NEW.status <> OLD.status THEN
      PERFORM quality.need((OLD.status = 'active' AND NEW.status IN ('suspended', 'revoked', 'replaced')) OR (OLD.status = 'suspended' AND NEW.status IN ('active', 'revoked', 'replaced')),
          format('a code that is %s cannot become %s', OLD.status, NEW.status), 'code_final');
      PERFORM quality.need(core.current_reason() IS NOT NULL, 'a reason is required to change the status of a code', 'reason_required');
      NEW.status_reason := core.current_reason();
      NEW.status_by := core.current_user_id();
      NEW.status_at := clock_timestamp();
    ELSE
      PERFORM quality.need((NEW.status_reason, NEW.status_by, NEW.status_at, NEW.replaced_by) IS NOT DISTINCT FROM (OLD.status_reason, OLD.status_by, OLD.status_at, OLD.replaced_by),
          'the status of a code is changed as a whole');
      PERFORM quality.need(NEW.public = OLD.public OR core.current_reason() IS NOT NULL, 'a reason is required to change who may see a code', 'reason_required');
    END IF;
  END IF;
  IF NEW.public AND (TG_OP = 'INSERT' OR NOT OLD.public) THEN
    IF NEW.kind = 'materials' THEN SELECT m.kind INTO k FROM stock.material m WHERE m.id = NEW.record_id;
    ELSIF NEW.kind = 'lots' THEN SELECT m.kind INTO k FROM stock.lot l JOIN stock.material m ON m.id = l.material_id WHERE l.id = NEW.record_id;
    END IF;
    PERFORM quality.need(k IS NOT DISTINCT FROM 'finished', 'only the codes of finished products and their lots can be shown to people without an account', 'not_public');
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER code_guard BEFORE INSERT OR UPDATE ON ident.code FOR EACH ROW EXECUTE FUNCTION ident.code_guard();

-- A replacement needs the old code out of the way first and the new one to point at: the pointer is checked at the end.
CREATE FUNCTION ident.code_replacement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(EXISTS (SELECT 1 FROM ident.code c WHERE c.id = NEW.replaced_by AND c.tenant_id = NEW.tenant_id AND c.kind = NEW.kind
      AND c.record_id = NEW.record_id AND c.symbology = NEW.symbology AND c.content <> NEW.content), 'a code is replaced by another one of the same record', 'same_content');
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER code_replacement AFTER UPDATE ON ident.code DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.status = 'replaced') EXECUTE FUNCTION ident.code_replacement();

CREATE FUNCTION ident.replace_code(p_old uuid, p_version integer, p_new uuid, p_token text, p_content text, p_lookup text, p_number text, p_title text) RETURNS uuid
LANGUAGE plpgsql AS $$
DECLARE o ident.code;
BEGIN
  SELECT * INTO o FROM ident.code WHERE id = p_old FOR UPDATE;
  IF o.id IS NULL OR o.row_version <> p_version THEN RETURN NULL; END IF;
  PERFORM quality.need(o.content <> p_content, 'a new code would be the same as the old one', 'same_content');
  PERFORM quality.need(o.status IN ('active', 'suspended'), format('a code that is %s cannot become replaced', o.status), 'code_final');
  UPDATE ident.code SET status = 'replaced', replaced_by = p_new WHERE id = p_old;
  INSERT INTO ident.code (id, token, kind, record_id, symbology, content, lookup, number, title, public)
  VALUES (p_new, p_token, o.kind, o.record_id, o.symbology, p_content, p_lookup, p_number, p_title, o.public);
  RETURN p_new;
END $$;

CREATE FUNCTION ident.print_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c ident.code;
BEGIN
  SELECT * INTO c FROM ident.code WHERE id = NEW.code_id AND tenant_id = NEW.tenant_id FOR UPDATE;
  PERFORM quality.need(c.id IS NOT NULL, 'the code was not found');
  PERFORM quality.need(c.status = 'active', format('a code that is %s is not printed', c.status), 'code_not_active');
  NEW.again := CASE WHEN NEW.serials = '{}' THEN EXISTS (SELECT 1 FROM ident.print_job j WHERE j.code_id = NEW.code_id AND j.serials = '{}')
                    ELSE EXISTS (SELECT 1 FROM ident.print_job j WHERE j.code_id = NEW.code_id AND j.serials && NEW.serials) END;
  PERFORM quality.need(NOT NEW.again OR quality.filled(NEW.reason), 'labels of this code were made before: say why they are needed again', 'reason_required');
  RETURN NEW;
END $$;
CREATE TRIGGER print_guard BEFORE INSERT ON ident.print_job FOR EACH ROW EXECUTE FUNCTION ident.print_guard();

CREATE FUNCTION ident.insert_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% is a record of what happened and cannot be changed', TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
END $$;
CREATE TRIGGER insert_only BEFORE UPDATE OR DELETE ON ident.print_job FOR EACH ROW EXECUTE FUNCTION ident.insert_only();
CREATE TRIGGER insert_only BEFORE UPDATE OR DELETE ON ident.scan FOR EACH ROW EXECUTE FUNCTION ident.insert_only();

-- The reference of a scan is checked like that of a code: a foreign key does not look at the company.
CREATE FUNCTION ident.scan_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(NEW.code_id IS NULL OR EXISTS (SELECT 1 FROM ident.code c WHERE c.id = NEW.code_id AND c.tenant_id = NEW.tenant_id), 'the code was not found');
  NEW.scanned_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER scan_guard BEFORE INSERT ON ident.scan FOR EACH ROW EXECUTE FUNCTION ident.scan_guard();

CREATE FUNCTION ident.setup_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(core.current_reason() IS NOT NULL, 'a reason is required for this change', 'reason_required');
  IF TG_TABLE_NAME = 'setting' THEN
    NEW.updated_by := coalesce(core.current_user_id(), NEW.updated_by);
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER setup_guard BEFORE INSERT OR UPDATE ON ident.setting FOR EACH ROW EXECUTE FUNCTION ident.setup_guard();
CREATE TRIGGER setup_guard BEFORE INSERT OR UPDATE ON ident.template FOR EACH ROW EXECUTE FUNCTION ident.setup_guard();

-- ---------------------------------------------------------------------------------------------
-- What can carry a code: the records of the modules, side by side. Only a view: nothing is copied. It is read with the
-- rights of the person asking, so row security of every table holds.
-- ---------------------------------------------------------------------------------------------
CREATE VIEW ident.record WITH (security_invoker = true) AS
  SELECT 'materials' AS kind, x.id, x.tenant_id, x.code AS number, x.name AS title, CASE WHEN x.active THEN 'active' ELSE 'inactive' END AS status, x.active AS in_use,
         x.gtin, NULL::text AS batch, NULL::date AS expiry_date FROM stock.material x
  UNION ALL
  SELECT 'lots', x.id, x.tenant_id, x.number, m.name, x.status, x.status <> 'rejected', m.gtin, CASE WHEN m.kind IN ('finished', 'intermediate') THEN coalesce(nullif(x.supplier_lot, ''), x.number) END, x.expiry_date
    FROM stock.lot x JOIN stock.material m ON m.id = x.material_id
  UNION ALL
  SELECT 'locations', x.id, x.tenant_id, x.code, x.name, CASE WHEN x.active THEN 'active' ELSE 'inactive' END, x.active, NULL, NULL, NULL FROM stock.location x
  UNION ALL
  SELECT 'dispatches', x.id, x.tenant_id, x.number, x.customer, x.status, x.status <> 'cancelled', NULL, NULL, NULL FROM stock.dispatch x
  UNION ALL
  SELECT 'batches', x.id, x.tenant_id, x.number, r.product, x.status, x.status <> 'rejected', NULL, NULL, NULL FROM prod.batch x JOIN prod.mbr r ON r.id = x.mbr_id
  UNION ALL
  SELECT 'samples', x.id, x.tenant_id, x.number, x.source_ref, x.status, true, NULL, NULL, NULL FROM lab.sample x
  UNION ALL
  SELECT 'reagents', x.id, x.tenant_id, x.number, x.name, x.status, x.status NOT IN ('rejected', 'finished'), NULL, NULL, least(x.expiry_date, x.use_by) FROM lab.reagent x
  UNION ALL
  SELECT 'assets', x.id, x.tenant_id, x.number, x.name, x.status, x.status <> 'retired', NULL, NULL, NULL FROM eng.asset x
  UNION ALL
  SELECT 'areas', x.id, x.tenant_id, x.code, x.name, CASE WHEN x.active THEN 'active' ELSE 'inactive' END, x.active, NULL, NULL, NULL FROM eng.area x
  UNION ALL
  SELECT 'standards', x.id, x.tenant_id, x.number, x.name, x.status, x.status = 'active', NULL, NULL, NULL FROM eng.standard x
  UNION ALL
  SELECT 'documents', x.id, x.tenant_id, x.number, x.title, x.status, x.status <> 'retired', NULL, NULL, NULL FROM docs.document x;

-- ---------------------------------------------------------------------------------------------
-- People without an account
-- ---------------------------------------------------------------------------------------------
-- The company of a public code, found before any company is in context. An answer only for a code that the company itself
-- made public, while its public page is on, and only if it is clear whose it is: two companies with one GTIN give none.
CREATE FUNCTION ident.public_company(p_lookup text) RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, ident, platform AS $$
  SELECT CASE WHEN count(DISTINCT c.tenant_id) = 1 THEN (min(c.tenant_id::text))::uuid END
    FROM ident.code c JOIN ident.setting s ON s.tenant_id = c.tenant_id AND s.public_enabled
    JOIN platform.tenant t ON t.id = c.tenant_id AND t.status = 'active'
   WHERE c.lookup = p_lookup AND c.public
$$;

-- ---------------------------------------------------------------------------------------------
-- Separation of companies, audit trail, grants
-- ---------------------------------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['ident.code', 'ident.template', 'ident.print_job', 'ident.scan', 'ident.setting'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE INDEX ON %s (tenant_id)', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['ident.code', 'ident.template', 'ident.setting'] LOOP
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', CASE t WHEN 'ident.setting' THEN 'tenant_id' ELSE 'id' END);
  END LOOP;
END $$;
CREATE TRIGGER audit_capture AFTER INSERT ON ident.print_job FOR EACH ROW EXECUTE FUNCTION audit.capture('reason', 'id');

-- ident.public_company runs as the owner, which row security also holds back.
CREATE POLICY owner_public_lookup ON ident.code FOR SELECT TO ardva_owner USING (public);
CREATE POLICY owner_public_lookup ON ident.setting FOR SELECT TO ardva_owner USING (public_enabled);

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA ident FROM PUBLIC;
GRANT USAGE ON SCHEMA ident TO ardva_app, ardva_reporting;
GRANT SELECT, INSERT, UPDATE ON ident.code, ident.template, ident.setting TO ardva_app;
GRANT SELECT ON ident.record TO ardva_app;
GRANT SELECT, INSERT ON ident.print_job, ident.scan TO ardva_app;
GRANT SELECT ON ident.code, ident.template, ident.print_job, ident.scan, ident.setting TO ardva_reporting;
GRANT EXECUTE ON FUNCTION ident.replace_code(uuid, integer, uuid, text, text, text, text, text), ident.public_company(text) TO ardva_app;
