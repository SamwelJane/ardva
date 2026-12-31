-- 0005_auth_platform_staff.sql
-- Sign-in helpers and Ardva platform staff accounts.
-- Run as ardva_owner.

-- Sign-in starts from the company code, before any company is set for the request.
CREATE FUNCTION core.tenant_id_for_code(p_code text) RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, platform AS $$
  SELECT id FROM platform.tenant WHERE code = upper(btrim(p_code)) AND status = 'active'
$$;
REVOKE ALL ON FUNCTION core.tenant_id_for_code(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION core.tenant_id_for_code(text) TO ardva_app;

-- Ardva staff who run the platform console. They configure companies; they
-- have no database privilege on company records (see 0004 and the tests).
CREATE TABLE platform.staff (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email            text NOT NULL UNIQUE CHECK (email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  full_name        text NOT NULL,
  password_hash    text NOT NULL,
  mfa_secret_enc   text,
  mfa_enabled      boolean NOT NULL DEFAULT false,
  mfa_last_step    bigint,
  status           text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'locked', 'disabled')),
  failed_attempts  smallint NOT NULL DEFAULT 0,
  locked_until     timestamptz,
  created_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1
);
CREATE TRIGGER staff_touch BEFORE UPDATE ON platform.staff FOR EACH ROW EXECUTE FUNCTION core.touch_row();

CREATE TABLE platform.staff_session (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  staff_id      uuid NOT NULL REFERENCES platform.staff (id),
  token_hash    text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
  mfa_verified  boolean NOT NULL DEFAULT false,
  created_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  last_seen_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  expires_at    timestamptz NOT NULL,
  revoked_at    timestamptz
);

-- Append-only log of what platform staff did.
CREATE TABLE platform.platform_event (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  occurred_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  staff_id     uuid REFERENCES platform.staff (id),
  actor        text NOT NULL,
  action       text NOT NULL CHECK (action ~ '^[A-Z][A-Z_]{2,39}$'),
  target       text,
  details      jsonb
);
CREATE TRIGGER platform_event_no_change BEFORE UPDATE OR DELETE ON platform.platform_event
  FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER platform_event_no_truncate BEFORE TRUNCATE ON platform.platform_event
  FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();

GRANT SELECT, INSERT, UPDATE ON platform.staff, platform.staff_session TO ardva_platform;
GRANT SELECT, INSERT ON platform.platform_event TO ardva_platform;
