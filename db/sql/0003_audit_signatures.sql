-- 0003_audit_signatures.sql
-- Append-only, hash-chained audit trail and electronic signatures
-- (21 CFR Part 11 §11.10(e), §11.50, §11.70, §11.200; EU GMP Annex 11 §9, §14).
-- Run as ardva_owner.

-- ---------------------------------------------------------------------------
-- Audit trail
-- ---------------------------------------------------------------------------
CREATE TABLE audit.audit_event (
  id            bigint GENERATED ALWAYS AS IDENTITY,
  tenant_id     uuid NOT NULL,
  occurred_at   timestamptz NOT NULL,
  user_id       uuid,
  actor         text NOT NULL,
  action        text NOT NULL,
  table_name    text,
  record_id     text,
  changes       jsonb,
  reason        text,
  signature_id  uuid,
  prev_hash     text NOT NULL,
  hash          text NOT NULL,
  PRIMARY KEY (id, occurred_at)
) PARTITION BY RANGE (occurred_at);

CREATE INDEX audit_event_record ON audit.audit_event (tenant_id, table_name, record_id);
CREATE INDEX audit_event_time   ON audit.audit_event (tenant_id, occurred_at);
CREATE INDEX audit_event_user   ON audit.audit_event (tenant_id, user_id, occurred_at);

CREATE TABLE audit.audit_event_default PARTITION OF audit.audit_event DEFAULT;

-- The last hash per company. Locking this row puts each company's events in one order.
CREATE TABLE audit.chain_head (
  tenant_id  uuid PRIMARY KEY,
  last_id    bigint,
  last_hash  text NOT NULL
);

CREATE FUNCTION audit.create_month_partition(month_start date) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  m date := date_trunc('month', month_start)::date;
  name text := format('audit_event_y%sm%s', to_char(m, 'YYYY'), to_char(m, 'MM'));
BEGIN
  IF to_regclass('audit.' || name) IS NULL THEN
    EXECUTE format('CREATE TABLE audit.%I PARTITION OF audit.audit_event FOR VALUES FROM (%L) TO (%L)',
                   name, m, (m + interval '1 month')::date);
  END IF;
  RETURN name;
END
$$;

-- Run monthly by the scheduler so partitions always exist ahead of time.
CREATE FUNCTION audit.ensure_partitions(months_ahead int DEFAULT 3) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE i int;
BEGIN
  FOR i IN 0..months_ahead LOOP
    PERFORM audit.create_month_partition((date_trunc('month', clock_timestamp()) + make_interval(months => i))::date);
  END LOOP;
END
$$;

DO $$ BEGIN
  PERFORM audit.create_month_partition((date_trunc('month', clock_timestamp()) - interval '1 month')::date);
  PERFORM audit.ensure_partitions(12);
END $$;

-- The hash of one event. The same formula is used to write and to verify,
-- and by the offline verifier in backend/app/domain/audit_chain.py.
CREATE FUNCTION audit.hash_of(
  prev_hash text, tenant_id uuid, occurred_at timestamptz, user_id uuid, actor text,
  action text, table_name text, record_id text, changes jsonb, reason text, signature_id uuid)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT encode(sha256(convert_to(concat_ws('|',
    prev_hash,
    tenant_id::text,
    to_char(occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
    coalesce(user_id::text, ''),
    actor,
    action,
    coalesce(table_name, ''),
    coalesce(record_id, ''),
    coalesce(changes::text, ''),
    coalesce(reason, ''),
    coalesce(signature_id::text, '')), 'UTF8')), 'hex')
$$;

-- Writes one event. Only the trigger functions and audit.log_event call it.
CREATE FUNCTION audit.append(
  p_action text, p_table text, p_record text, p_changes jsonb, p_reason text, p_signature uuid)
RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, audit, core AS $$
DECLARE
  t uuid := core.current_tenant();
  uid uuid := core.current_user_id();
  who text;
  prev text;
  at timestamptz;
  h text;
  new_id bigint;
BEGIN
  IF t IS NULL THEN
    RAISE EXCEPTION 'no company set for this request' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF uid IS NOT NULL THEN
    SELECT u.username || ' (' || u.full_name || ')' INTO who FROM core.app_user u WHERE u.id = uid;
    IF who IS NULL THEN
      RAISE EXCEPTION 'unknown user for the audit trail' USING ERRCODE = 'insufficient_privilege';
    END IF;
  ELSE
    who := core.current_actor();
    IF who IS NULL THEN
      RAISE EXCEPTION 'every change needs a signed-in user or a named actor' USING ERRCODE = 'insufficient_privilege';
    END IF;
  END IF;

  INSERT INTO audit.chain_head (tenant_id, last_id, last_hash)
  VALUES (t, NULL, repeat('0', 64)) ON CONFLICT (tenant_id) DO NOTHING;
  SELECT last_hash INTO prev FROM audit.chain_head WHERE tenant_id = t FOR UPDATE;

  at := clock_timestamp();
  h := audit.hash_of(prev, t, at, uid, who, p_action, p_table, p_record, p_changes, p_reason, p_signature);

  INSERT INTO audit.audit_event
    (tenant_id, occurred_at, user_id, actor, action, table_name, record_id, changes, reason, signature_id, prev_hash, hash)
  VALUES (t, at, uid, who, p_action, p_table, p_record, p_changes, p_reason, p_signature, prev, h)
  RETURNING id INTO new_id;

  UPDATE audit.chain_head SET last_id = new_id, last_hash = h WHERE tenant_id = t;
  RETURN new_id;
END
$$;

-- Events that are not row changes: sign-in, export, report issue, support view.
-- Row changes and signatures can only come from the triggers.
CREATE FUNCTION audit.log_event(p_action text, p_table text, p_record text, p_details jsonb, p_reason text)
RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, audit, core AS $$
BEGIN
  IF p_action !~ '^[A-Z][A-Z_]{2,39}$' OR p_action IN ('INSERT', 'UPDATE', 'DELETE', 'SIGN') THEN
    RAISE EXCEPTION 'action % cannot be logged directly', p_action USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN audit.append(p_action, p_table, p_record, p_details, p_reason, NULL);
END
$$;

CREATE FUNCTION audit.verify_chain(t uuid)
RETURNS TABLE (ok boolean, checked bigint, first_bad_id bigint)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, audit, core AS $$
DECLARE
  prev text := repeat('0', 64);
  r audit.audit_event;
  n bigint := 0;
BEGIN
  IF t IS DISTINCT FROM core.current_tenant() THEN
    RAISE EXCEPTION 'a company can only verify its own audit trail' USING ERRCODE = 'insufficient_privilege';
  END IF;
  FOR r IN SELECT * FROM audit.audit_event e WHERE e.tenant_id = t ORDER BY e.id LOOP
    n := n + 1;
    IF r.prev_hash <> prev OR r.hash <> audit.hash_of(r.prev_hash, r.tenant_id, r.occurred_at, r.user_id,
         r.actor, r.action, r.table_name, r.record_id, r.changes, r.reason, r.signature_id) THEN
      RETURN QUERY SELECT false, n, r.id;
      RETURN;
    END IF;
    prev := r.hash;
  END LOOP;
  IF EXISTS (SELECT 1 FROM audit.chain_head c WHERE c.tenant_id = t AND c.last_hash <> prev) THEN
    RETURN QUERY SELECT false, n, NULL::bigint;   -- events missing from the end
    RETURN;
  END IF;
  RETURN QUERY SELECT true, n, NULL::bigint;
END
$$;

-- Nobody, the owner included, changes or removes an audit event.
CREATE FUNCTION audit.forbid_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'the audit trail cannot be changed or deleted' USING ERRCODE = 'insufficient_privilege';
END
$$;
CREATE TRIGGER audit_event_no_update BEFORE UPDATE OR DELETE ON audit.audit_event
  FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER audit_event_no_truncate BEFORE TRUNCATE ON audit.audit_event
  FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER chain_head_no_delete BEFORE DELETE ON audit.chain_head
  FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();

DO $$ BEGIN PERFORM core.enable_tenant_rls('audit.audit_event'::regclass); END $$;

-- Generic row-change capture.
--   TG_ARGV[0] 'reason'  an update needs a reason (app.reason)
--   TG_ARGV[1]           the key column when the table has no id column
CREATE FUNCTION audit.capture() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, audit, core AS $$
DECLARE
  hidden text[] := ARRAY['row_version', 'updated_at', 'tenant_id', 'mfa_last_step',
                         'last_seen_at', 'failed_attempts', 'last_sign_in_at'];
  masked text[] := ARRAY['password_hash', 'mfa_secret_enc', 'badge_hash', 'pin_hash', 'token_hash'];
  o jsonb := CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN to_jsonb(OLD) END;
  n jsonb := CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN to_jsonb(NEW) END;
  ch jsonb := '{}'::jsonb;
  k text;
  keycol text := coalesce(TG_ARGV[1], 'id');
  rid text;
BEGIN
  IF TG_OP = 'INSERT' THEN
    FOR k IN SELECT jsonb_object_keys(n) LOOP
      IF k = ANY (masked) THEN
        IF n -> k <> 'null'::jsonb THEN ch := ch || jsonb_build_object(k, jsonb_build_object('new', '(set)')); END IF;
      ELSIF NOT k = ANY (hidden) AND n -> k <> 'null'::jsonb THEN
        ch := ch || jsonb_build_object(k, jsonb_build_object('new', n -> k));
      END IF;
    END LOOP;
    rid := coalesce(n ->> keycol, n ->> 'tenant_id');
  ELSIF TG_OP = 'UPDATE' THEN
    FOR k IN SELECT jsonb_object_keys(n) LOOP
      IF (o -> k) IS DISTINCT FROM (n -> k) THEN
        IF k = ANY (masked) THEN
          ch := ch || jsonb_build_object(k, jsonb_build_object('changed', true));
        ELSIF NOT k = ANY (hidden) THEN
          ch := ch || jsonb_build_object(k, jsonb_build_object('old', o -> k, 'new', n -> k));
        END IF;
      END IF;
    END LOOP;
    IF ch = '{}'::jsonb THEN
      RETURN NULL;   -- only bookkeeping columns changed
    END IF;
    -- A number issued by core.next_number changes only the counter.
    IF TG_TABLE_NAME = 'number_sequence' AND current_setting('app.numbering', true) = '1'
       AND (ch - 'next_value' - 'last_reset_year') = '{}'::jsonb THEN
      RETURN NULL;
    END IF;
    IF TG_ARGV[0] = 'reason' AND core.current_reason() IS NULL THEN
      RAISE EXCEPTION 'a reason is required to change %.%', TG_TABLE_SCHEMA, TG_TABLE_NAME
        USING ERRCODE = 'check_violation', HINT = 'reason_required';
    END IF;
    rid := coalesce(n ->> keycol, n ->> 'tenant_id');
  ELSE
    rid := coalesce(o ->> keycol, o ->> 'tenant_id');
  END IF;

  PERFORM audit.append(TG_OP, TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME, rid, ch,
                       core.current_reason(), nullif(current_setting('app.signature_id', true), '')::uuid);
  RETURN NULL;
END
$$;

-- GMP records are never deleted; they are deactivated or superseded.
CREATE FUNCTION core.forbid_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% records cannot be deleted; deactivate them instead', TG_TABLE_NAME
    USING ERRCODE = 'insufficient_privilege';
END
$$;

DO $$
DECLARE
  spec text[];
BEGIN
  FOREACH spec SLICE 1 IN ARRAY ARRAY[
    ARRAY['core.tenant_setting',       'tenant_id'],
    ARRAY['core.tenant_module',        'module_code'],
    ARRAY['core.site',                 'id'],
    ARRAY['core.department',           'id'],
    ARRAY['core.app_user',             'id'],
    ARRAY['core.role',                 'id'],
    ARRAY['core.role_assignment',      'id'],
    ARRAY['core.number_sequence',      'key'],
    ARRAY['core.file_object',          'id'],
    ARRAY['core.support_access_grant', 'id']]
  LOOP
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', spec[1], 'reason', spec[2]);
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', spec[1]);
  END LOOP;
END
$$;
CREATE TRIGGER no_delete BEFORE DELETE ON core.password_history
  FOR EACH ROW EXECUTE FUNCTION core.forbid_delete();
CREATE TRIGGER no_delete BEFORE DELETE ON core.session
  FOR EACH ROW EXECUTE FUNCTION core.forbid_delete();

-- ---------------------------------------------------------------------------
-- Electronic signatures
-- ---------------------------------------------------------------------------
CREATE TABLE core.e_signature (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  record_table     text NOT NULL CHECK (record_table ~ '^[a-z_]+\.[a-z_]+$'),
  record_id        text NOT NULL,
  record_version   integer NOT NULL CHECK (record_version > 0),
  meaning          text NOT NULL CHECK (meaning IN
                     ('authored', 'reviewed', 'approved', 'verified', 'released', 'rejected', 'witnessed')),
  signer_user_id   uuid NOT NULL REFERENCES core.app_user (id),
  signer_username  text NOT NULL,
  signer_name      text NOT NULL,
  signed_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  content_sha256   text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
  auth_method      text NOT NULL CHECK (auth_method IN ('password', 'password_totp', 'badge_pin')),
  reason           text,
  UNIQUE (tenant_id, record_table, record_id, record_version, meaning, signer_user_id)
);
CREATE INDEX e_signature_record ON core.e_signature (tenant_id, record_table, record_id);
DO $$ BEGIN PERFORM core.enable_tenant_rls('core.e_signature'::regclass); END $$;

CREATE FUNCTION core.e_signature_before() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core AS $$
DECLARE
  u core.app_user;
BEGIN
  IF core.current_user_id() IS NULL OR NEW.signer_user_id IS DISTINCT FROM core.current_user_id() THEN
    RAISE EXCEPTION 'a signature can only be made by the signed-in person' USING ERRCODE = 'insufficient_privilege';
  END IF;
  SELECT * INTO u FROM core.app_user WHERE id = NEW.signer_user_id;
  IF u.status <> 'active' THEN
    RAISE EXCEPTION 'an inactive or locked account cannot sign' USING ERRCODE = 'insufficient_privilege';
  END IF;
  -- Segregation of duties: the author never reviews, approves, verifies or releases their own record.
  IF NEW.meaning IN ('reviewed', 'approved', 'verified', 'released') AND EXISTS (
       SELECT 1 FROM core.e_signature s
        WHERE s.tenant_id = NEW.tenant_id AND s.record_table = NEW.record_table
          AND s.record_id = NEW.record_id AND s.meaning = 'authored'
          AND s.signer_user_id = NEW.signer_user_id) THEN
    RAISE EXCEPTION 'the author of a record cannot % it', NEW.meaning
      USING ERRCODE = 'check_violation', HINT = 'segregation_of_duties';
  END IF;
  NEW.signer_username := u.username;
  NEW.signer_name := u.full_name;
  NEW.signed_at := clock_timestamp();
  RETURN NEW;
END
$$;
CREATE TRIGGER e_signature_before BEFORE INSERT ON core.e_signature
  FOR EACH ROW EXECUTE FUNCTION core.e_signature_before();

CREATE FUNCTION core.e_signature_after() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, audit AS $$
BEGIN
  PERFORM audit.append('SIGN', NEW.record_table, NEW.record_id,
    jsonb_build_object('meaning', NEW.meaning, 'record_version', NEW.record_version,
                       'content_sha256', NEW.content_sha256, 'auth_method', NEW.auth_method),
    coalesce(NEW.reason, core.current_reason()), NEW.id);
  RETURN NULL;
END
$$;
CREATE TRIGGER e_signature_after AFTER INSERT ON core.e_signature
  FOR EACH ROW EXECUTE FUNCTION core.e_signature_after();

CREATE FUNCTION core.e_signature_forbid() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'electronic signatures cannot be changed or removed' USING ERRCODE = 'insufficient_privilege';
END
$$;
CREATE TRIGGER e_signature_no_change BEFORE UPDATE OR DELETE ON core.e_signature
  FOR EACH ROW EXECUTE FUNCTION core.e_signature_forbid();
