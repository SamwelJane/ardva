-- 0040_tenant_branding.sql
-- The look of a company's workspace: three brand colours, one of the approved typefaces, a logo for the top bar and an
-- icon for the browser tab. An empty field means the platform's own look, and a company without a row has that look.
-- This is not the controlled identity of the company (core.config_version, kind 'company'): nothing here reaches a
-- printed or exported record, so it changes with a reason and an audit entry, without signed steps.
-- The colours of a state (success, warning, failure, information) are not here on purpose: no company can change them.
-- Run as ardva_owner.

CREATE TABLE core.tenant_branding (
  tenant_id        uuid PRIMARY KEY DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  primary_colour   text CHECK (primary_colour ~ '^#[0-9a-f]{6}$'),
  secondary_colour text CHECK (secondary_colour ~ '^#[0-9a-f]{6}$'),
  accent_colour    text CHECK (accent_colour ~ '^#[0-9a-f]{6}$'),
  font             text NOT NULL DEFAULT 'system' CHECK (font IN ('system', 'arial', 'verdana', 'georgia')),
  logo_file_id     uuid REFERENCES core.file_object (id),
  icon_file_id     uuid REFERENCES core.file_object (id),
  updated_by       uuid NOT NULL DEFAULT core.current_user_id() REFERENCES core.app_user (id),
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1
);

-- A foreign key does not look at the company. The picture must be one of the same company, and a picture.
CREATE FUNCTION core.tenant_branding_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE f uuid;
BEGIN
  IF core.current_reason() IS NULL THEN
    RAISE EXCEPTION 'a reason is required to change the branding' USING ERRCODE = 'check_violation', HINT = 'reason_required';
  END IF;
  FOREACH f IN ARRAY array_remove(ARRAY[NEW.logo_file_id, NEW.icon_file_id], NULL) LOOP
    IF NOT EXISTS (SELECT 1 FROM core.file_object o WHERE o.id = f AND o.tenant_id = NEW.tenant_id AND o.content_type IN ('image/png', 'image/jpeg')) THEN
      RAISE EXCEPTION 'the picture is not a PNG or JPEG file of this company' USING ERRCODE = 'check_violation';
    END IF;
  END LOOP;
  NEW.updated_by := coalesce(core.current_user_id(), NEW.updated_by);
  RETURN NEW;
END $$;
CREATE TRIGGER branding_guard BEFORE INSERT OR UPDATE ON core.tenant_branding FOR EACH ROW EXECUTE FUNCTION core.tenant_branding_guard();

SELECT core.enable_tenant_rls('core.tenant_branding'::regclass);
CREATE TRIGGER no_delete BEFORE DELETE ON core.tenant_branding FOR EACH ROW EXECUTE FUNCTION core.forbid_delete();
CREATE TRIGGER touch BEFORE UPDATE ON core.tenant_branding FOR EACH ROW EXECUTE FUNCTION core.touch_row();
CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON core.tenant_branding FOR EACH ROW EXECUTE FUNCTION audit.capture('reason', 'tenant_id');
GRANT SELECT ON core.tenant_branding TO ardva_app, ardva_reporting;
GRANT INSERT, UPDATE ON core.tenant_branding TO ardva_app;
