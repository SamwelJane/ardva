-- 0027_integrations.sql
-- Integrations (schema integration): the outbound API for client systems, webhooks, and email and SMS
-- notifications, all leaving through one outbox.
--   api_key      read-only keys for client systems: a name, scopes, an expiry; only the SHA-256 of the key is
--                kept (the key is shown once); revoked with a reason
--   api_access   every call made with a key: path, result, when (insert-only)
--   webhook      HTTPS endpoints that receive events, signed with HMAC-SHA256 (secret kept encrypted)
--   notify_rule  which event goes by email or SMS to the people holding which role
--   outbox       what is to be sent: written in the same transaction as the event (so nothing is sent for a
--                change that was undone, and nothing is lost), delivered and retried by the worker
-- Events: deviation.reported, deviation.critical, deviation.closed, batch.released, batch.rejected,
-- excursion.action, report.approved. A payload names the record and what happened, never personal data.
-- Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('integration.manage', 'analytics', 'Manage API keys, webhooks and email and SMS notification rules');
UPDATE platform.role_template SET permissions = permissions || ARRAY['integration.manage'] WHERE code = 'integration_operator';

ALTER TABLE core.app_user ADD COLUMN mobile text CHECK (mobile IS NULL OR mobile ~ '^\+[1-9][0-9]{7,14}$');

CREATE SCHEMA integration AUTHORIZATION ardva_owner;

CREATE TABLE integration.api_key (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  name           text NOT NULL CHECK (length(btrim(name)) >= 3),
  prefix         text NOT NULL UNIQUE CHECK (prefix ~ '^[a-z0-9]{10}$'),
  key_sha256     text NOT NULL CHECK (key_sha256 ~ '^[0-9a-f]{64}$'),
  scopes         text[] NOT NULL CHECK (cardinality(scopes) >= 1
                   AND scopes <@ ARRAY['kpis.read', 'batches.read', 'deviations.read', 'lots.read']),
  expires_on     date NOT NULL,
  created_by     uuid NOT NULL REFERENCES core.app_user (id),
  created_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  last_used_at   timestamptz,
  revoked_at     timestamptz,
  revoked_by     uuid REFERENCES core.app_user (id),
  revoke_reason  text,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  CHECK (expires_on <= (created_at AT TIME ZONE 'UTC')::date + 366)
);

CREATE TABLE integration.api_access (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  key_id      uuid NOT NULL REFERENCES integration.api_key (id),
  method      text NOT NULL,
  path        text NOT NULL,
  status      smallint NOT NULL,
  rows        integer,
  at          timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX api_access_key ON integration.api_access (tenant_id, key_id, at);

CREATE TABLE integration.webhook (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  name         text NOT NULL CHECK (length(btrim(name)) >= 3),
  url          text NOT NULL CHECK (url ~ '^https://[^\s/]+(/\S*)?$'),
  events       text[] NOT NULL CHECK (cardinality(events) >= 1 AND events <@ ARRAY['deviation.reported', 'deviation.critical',
                 'deviation.closed', 'batch.released', 'batch.rejected', 'excursion.action', 'report.approved']),
  secret_enc   text NOT NULL,
  active       boolean NOT NULL DEFAULT true,
  created_by   uuid NOT NULL REFERENCES core.app_user (id),
  created_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1
);

CREATE TABLE integration.notify_rule (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  event        text NOT NULL CHECK (event IN ('deviation.reported', 'deviation.critical', 'deviation.closed', 'batch.released',
                 'batch.rejected', 'excursion.action', 'report.approved')),
  channel      text NOT NULL CHECK (channel IN ('email', 'sms')),
  role_code    text NOT NULL,
  active       boolean NOT NULL DEFAULT true,
  created_by   uuid NOT NULL REFERENCES core.app_user (id),
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, event, channel, role_code)
);

CREATE TABLE integration.outbox (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  channel          text NOT NULL CHECK (channel IN ('webhook', 'email', 'sms')),
  webhook_id       uuid REFERENCES integration.webhook (id),
  address          text,
  event            text NOT NULL,
  payload          jsonb NOT NULL,
  status           text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'dead')),
  attempts         smallint NOT NULL DEFAULT 0,
  next_attempt_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  last_error       text,
  created_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  sent_at          timestamptz,
  CHECK ((channel = 'webhook') = (webhook_id IS NOT NULL) AND (channel = 'webhook' OR address IS NOT NULL))
);
CREATE INDEX outbox_due ON integration.outbox (tenant_id, next_attempt_at) WHERE status = 'pending';

-- Only the delivery fields of an outbox row change, and a sent or dead row stays.
CREATE FUNCTION integration.outbox_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(NEW.channel = OLD.channel AND NEW.webhook_id IS NOT DISTINCT FROM OLD.webhook_id
    AND NEW.address IS NOT DISTINCT FROM OLD.address AND NEW.event = OLD.event AND NEW.payload = OLD.payload
    AND NEW.created_at = OLD.created_at, 'what is sent never changes', 'record_locked');
  PERFORM quality.need(OLD.status = 'pending', 'a sent or abandoned message stays as it is', 'record_locked');
  PERFORM quality.need(NEW.attempts >= OLD.attempts, 'attempts only count up', 'record_locked');
  IF NEW.status = 'sent' THEN NEW.sent_at := clock_timestamp(); END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION integration.api_key_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'a key is made in the signed-in person''s name');
    PERFORM quality.need(NEW.expires_on > current_date, 'a key expires in the future');
    NEW.revoked_at := NULL; NEW.revoked_by := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.prefix = OLD.prefix AND NEW.key_sha256 = OLD.key_sha256 AND NEW.scopes = OLD.scopes
    AND NEW.expires_on = OLD.expires_on AND NEW.created_by = OLD.created_by, 'a key never changes: make a new one', 'record_locked');
  IF NEW.revoked_at IS NOT NULL AND OLD.revoked_at IS NULL THEN
    PERFORM quality.need(NEW.revoked_by = me AND quality.filled(NEW.revoke_reason, 5), 'revoking a key needs a reason');
  ELSE
    PERFORM quality.need(NEW.revoked_at IS NOT DISTINCT FROM OLD.revoked_at, 'a revoked key stays revoked', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION integration.insert_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'records of % are never changed', TG_TABLE_NAME USING ERRCODE = 'P0001', HINT = 'record_locked';
END $$;

-- Where a key's company and hash are found before the company is known (the request carries only the key).
CREATE FUNCTION integration.key_for_prefix(p_prefix text)
RETURNS TABLE (tenant_id uuid, key_id uuid, key_sha256 text, scopes text[], usable boolean, name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, integration, platform AS $$
  SELECT k.tenant_id, k.id, k.key_sha256, k.scopes,
         k.revoked_at IS NULL AND k.expires_on >= current_date AND t.status = 'active', k.name
    FROM integration.api_key k JOIN platform.tenant t ON t.id = k.tenant_id
   WHERE k.prefix = p_prefix
$$;

-- An event: one outbox row per active webhook that wants it and per person who holds a notified role and has
-- an address for the channel.
CREATE FUNCTION integration.emit(p_event text, p_payload jsonb) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, integration, core AS $$
DECLARE n integer := 0; k integer;
BEGIN
  INSERT INTO integration.outbox (channel, webhook_id, event, payload)
  SELECT 'webhook', w.id, p_event, p_payload FROM integration.webhook w
   WHERE w.tenant_id = core.current_tenant() AND w.active AND p_event = ANY (w.events);
  GET DIAGNOSTICS k = ROW_COUNT; n := n + k;
  INSERT INTO integration.outbox (channel, address, event, payload)
  SELECT DISTINCT r.channel, CASE r.channel WHEN 'email' THEN u.email ELSE u.mobile END, p_event, p_payload
    FROM integration.notify_rule r
    JOIN core.role ro ON ro.tenant_id = r.tenant_id AND ro.code = r.role_code AND ro.active
    JOIN core.role_assignment ra ON ra.role_id = ro.id AND ra.active AND ra.valid_from <= current_date
         AND (ra.valid_to IS NULL OR ra.valid_to >= current_date)
    JOIN core.app_user u ON u.id = ra.user_id AND u.status = 'active'
   WHERE r.tenant_id = core.current_tenant() AND r.active AND r.event = p_event
     AND CASE r.channel WHEN 'email' THEN u.email ELSE u.mobile END IS NOT NULL;
  GET DIAGNOSTICS k = ROW_COUNT; n := n + k;
  RETURN n;
END $$;

-- A test message to one webhook, so its owner can check the endpoint and its signature check.
CREATE FUNCTION integration.test_webhook(p_webhook uuid) RETURNS uuid
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, integration, core AS $$
  INSERT INTO integration.outbox (channel, webhook_id, event, payload)
  SELECT 'webhook', w.id, 'test', jsonb_build_object('record', 'webhook', 'id', w.id, 'at', clock_timestamp())
    FROM integration.webhook w WHERE w.id = p_webhook AND w.tenant_id = core.current_tenant() AND w.active
  RETURNING id
$$;

CREATE FUNCTION integration.on_deviation() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, integration, core AS $$
DECLARE base jsonb := jsonb_build_object('record', 'deviation', 'id', NEW.id, 'number', NEW.number, 'at', clock_timestamp());
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM integration.emit('deviation.reported', base || jsonb_build_object('category', NEW.category));
  ELSE
    IF NEW.classification = 'critical' AND OLD.classification IS DISTINCT FROM 'critical' THEN
      PERFORM integration.emit('deviation.critical', base);
    END IF;
    IF NEW.status = 'closed' AND OLD.status <> 'closed' THEN
      PERFORM integration.emit('deviation.closed', base || jsonb_build_object('classification', NEW.classification));
    END IF;
  END IF;
  RETURN NULL;
END $$;

CREATE FUNCTION integration.on_batch() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, integration, core AS $$
BEGIN
  IF NEW.status IN ('released', 'rejected') AND OLD.status IS DISTINCT FROM NEW.status THEN
    PERFORM integration.emit('batch.' || NEW.status, jsonb_build_object('record', 'batch', 'id', NEW.id, 'number', NEW.number,
      'at', clock_timestamp()));
  END IF;
  RETURN NULL;
END $$;

CREATE FUNCTION integration.on_monitoring() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, integration, core, eng AS $$
BEGIN
  IF NEW.level = 'action' THEN
    PERFORM integration.emit('excursion.action', jsonb_build_object('record', 'monitoring_result', 'id', NEW.id,
      'point', (SELECT code FROM eng.monitoring_point WHERE id = NEW.point_id), 'sampled_at', NEW.sampled_at, 'at', clock_timestamp()));
  END IF;
  RETURN NULL;
END $$;

CREATE FUNCTION integration.on_report() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, integration, core AS $$
BEGIN
  IF NEW.status = 'approved' AND OLD.status <> 'approved' THEN
    PERFORM integration.emit('report.approved', jsonb_build_object('record', 'report', 'id', NEW.id, 'number', NEW.number,
      'at', clock_timestamp()));
  END IF;
  RETURN NULL;
END $$;

CREATE TRIGGER emit_events AFTER INSERT OR UPDATE ON quality.deviation FOR EACH ROW EXECUTE FUNCTION integration.on_deviation();
CREATE TRIGGER emit_events AFTER UPDATE ON prod.batch FOR EACH ROW EXECUTE FUNCTION integration.on_batch();
CREATE TRIGGER emit_events AFTER INSERT ON eng.monitoring_result FOR EACH ROW EXECUTE FUNCTION integration.on_monitoring();
CREATE TRIGGER emit_events AFTER UPDATE ON analytics.report FOR EACH ROW EXECUTE FUNCTION integration.on_report();
CREATE TRIGGER outbox_guard BEFORE UPDATE ON integration.outbox FOR EACH ROW EXECUTE FUNCTION integration.outbox_guard();
CREATE TRIGGER api_key_guard BEFORE INSERT OR UPDATE ON integration.api_key FOR EACH ROW EXECUTE FUNCTION integration.api_key_guard();
CREATE TRIGGER access_insert_only BEFORE UPDATE ON integration.api_access FOR EACH ROW EXECUTE FUNCTION integration.insert_only();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['integration.api_key', 'integration.api_access', 'integration.webhook', 'integration.notify_rule',
                           'integration.outbox'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['integration.api_key', 'integration.webhook', 'integration.notify_rule'] LOOP
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
END
$$;

-- The key lookup (integration.key_for_prefix) runs before any company is in context: as the owner it may read
-- every key, and returns only the one whose prefix was given.
CREATE POLICY owner_key_lookup ON integration.api_key FOR SELECT TO ardva_owner USING (true);

REVOKE ALL ON FUNCTION integration.outbox_guard(), integration.api_key_guard(), integration.insert_only(), integration.emit(text, jsonb),
  integration.on_deviation(), integration.on_batch(), integration.on_monitoring(), integration.on_report(),
  integration.key_for_prefix(text), integration.test_webhook(uuid) FROM PUBLIC;
GRANT USAGE ON SCHEMA integration TO ardva_app;
GRANT SELECT, INSERT, UPDATE ON integration.api_key, integration.webhook, integration.notify_rule TO ardva_app;
GRANT SELECT, INSERT ON integration.api_access TO ardva_app;
GRANT SELECT, UPDATE (status, attempts, next_attempt_at, last_error, sent_at) ON integration.outbox TO ardva_app;
GRANT EXECUTE ON FUNCTION integration.key_for_prefix(text), integration.test_webhook(uuid) TO ardva_app;
