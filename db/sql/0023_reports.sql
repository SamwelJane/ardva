-- 0023_reports.sql
-- Numbered management reports (schema analytics). A report is a snapshot of the figures the KPI engine
-- worked out for a period, kept unchanged, with its SHA-256, and signed in three steps by three different
-- people: prepared (authored) -> reviewed -> approved. The system never works a KPI out for a report: the
-- service copies the engine's figures into the content, so a report always matches the screens.
--   RPT-512  Monthly QMS performance report   one complete month
--   RPT-513  Annual quality report            one complete calendar year
--   RPT-514  Inspection readiness package     the twelve months up to a complete month
--   RPT-515  Management review KPI pack       one to twelve complete months
-- Numbers: <code>-<period>-R<revision>, e.g. RPT-512-2026-11-R1. Preparing a report again for the same
-- period gives the next revision; an approved revision is never changed, a later approval supersedes it.
-- Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('report.prepare', 'analytics', 'Prepare numbered management reports from the KPI figures'),
  ('report.review',  'analytics', 'Review numbered management reports'),
  ('report.approve', 'analytics', 'Approve numbered management reports (QA)');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('report_author', 'Report author', 'Prepares the monthly, annual, inspection and management review reports',
     ARRAY['analytics.read', 'report.prepare'], 'analytics'),
  ('report_reviewer', 'Report reviewer', 'Reviews numbered management reports', ARRAY['analytics.read', 'report.review'], 'analytics'),
  ('report_approver', 'Report approver', 'Approves numbered management reports', ARRAY['analytics.read', 'report.approve'], 'analytics');

CREATE TABLE analytics.report (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id          uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code               text NOT NULL CHECK (code IN ('RPT-512', 'RPT-513', 'RPT-514', 'RPT-515')),
  title              text NOT NULL CHECK (length(btrim(title)) >= 5),
  period_start       date NOT NULL,
  period_end         date NOT NULL,
  revision           integer NOT NULL DEFAULT 1,
  number             text NOT NULL,
  content            jsonb NOT NULL CHECK (jsonb_typeof(content) = 'object'),
  content_sha256     text NOT NULL DEFAULT '',
  status             text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'prepared', 'reviewed', 'approved', 'withdrawn', 'superseded')),
  created_by         uuid NOT NULL REFERENCES core.app_user (id),
  created_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  prepared_by        uuid REFERENCES core.app_user (id),
  prepared_at        timestamptz,
  prepare_signature  uuid REFERENCES core.e_signature (id),
  reviewed_by        uuid REFERENCES core.app_user (id),
  reviewed_at        timestamptz,
  review_signature   uuid REFERENCES core.e_signature (id),
  review_note        text,
  approved_by        uuid REFERENCES core.app_user (id),
  approved_at        timestamptz,
  approve_signature  uuid REFERENCES core.e_signature (id),
  withdrawn_reason   text,
  updated_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version        integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  UNIQUE (tenant_id, code, period_start, period_end, revision),
  CHECK (period_end >= period_start)
);

CREATE FUNCTION analytics.report_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'a report is prepared in the signed-in person''s name');
    PERFORM quality.need(NEW.period_end < current_date, 'a report covers a period that has ended');
    PERFORM quality.need(date_trunc('month', NEW.period_start) = NEW.period_start
      AND NEW.period_end = (date_trunc('month', NEW.period_end) + interval '1 month - 1 day')::date, 'a report covers whole months');
    PERFORM quality.need(CASE NEW.code
        WHEN 'RPT-512' THEN NEW.period_end = (NEW.period_start + interval '1 month - 1 day')::date
        WHEN 'RPT-513' THEN extract(month FROM NEW.period_start) = 1 AND NEW.period_end = (NEW.period_start + interval '1 year - 1 day')::date
        WHEN 'RPT-514' THEN NEW.period_end = (NEW.period_start + interval '1 year - 1 day')::date
        ELSE NEW.period_end <= (NEW.period_start + interval '1 year - 1 day')::date END,
      'the period fits the report: a month, a calendar year, twelve months, or one to twelve months');
    NEW.revision := 1 + coalesce((SELECT max(r.revision) FROM analytics.report r WHERE r.code = NEW.code
                                    AND r.period_start = NEW.period_start AND r.period_end = NEW.period_end), 0);
    NEW.number := NEW.code || '-' || CASE NEW.code WHEN 'RPT-513' THEN to_char(NEW.period_start, 'YYYY')
                                              WHEN 'RPT-512' THEN to_char(NEW.period_start, 'YYYY-MM')
                                              ELSE to_char(NEW.period_start, 'YYYYMM') || '-' || to_char(NEW.period_end, 'YYYYMM') END
                  || '-R' || NEW.revision;
    NEW.content_sha256 := encode(sha256(convert_to(NEW.content::text, 'UTF8')), 'hex');
    NEW.status := 'draft';
    NEW.prepared_by := NULL; NEW.reviewed_by := NULL; NEW.approved_by := NULL;
    NEW.prepare_signature := NULL; NEW.review_signature := NULL; NEW.approve_signature := NULL;
    NEW.created_at := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.code = OLD.code AND NEW.period_start = OLD.period_start AND NEW.period_end = OLD.period_end
    AND NEW.revision = OLD.revision AND NEW.number = OLD.number AND NEW.content = OLD.content
    AND NEW.content_sha256 = OLD.content_sha256 AND NEW.created_by = OLD.created_by, 'a report''s figures never change', 'record_locked');
  IF NEW.status = 'superseded' THEN  -- set only by the approval of a later revision (below)
    PERFORM quality.need(OLD.status = 'approved' AND current_setting('analytics.superseding', true) = OLD.id::text,
      'a report is superseded only by approving a later revision', 'record_locked');
    RETURN NEW;
  END IF;
  IF OLD.status = 'draft' AND NEW.status = 'prepared' THEN
    PERFORM quality.need(NEW.prepared_by = me AND me = OLD.created_by, 'the person who prepared the report signs it as prepared');
    PERFORM quality.need(quality.signed(NEW.prepare_signature, 'authored', 'analytics.report', NEW.id), 'preparing needs a signature');
    NEW.prepared_at := clock_timestamp();
  ELSIF OLD.status = 'prepared' AND NEW.status = 'reviewed' THEN
    PERFORM quality.need(NEW.reviewed_by = me AND me <> OLD.prepared_by, 'another person reviews the report', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.review_signature, 'reviewed', 'analytics.report', NEW.id), 'the review needs a signature');
    NEW.reviewed_at := clock_timestamp();
  ELSIF OLD.status = 'reviewed' AND NEW.status = 'approved' THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.prepared_by AND me <> OLD.reviewed_by,
      'a third person approves the report', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.approve_signature, 'approved', 'analytics.report', NEW.id), 'approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSIF OLD.status IN ('draft', 'prepared', 'reviewed') AND NEW.status = 'withdrawn' THEN
    PERFORM quality.need(quality.filled(NEW.withdrawn_reason, 5), 'give the reason for withdrawing the report');
  ELSE
    RAISE EXCEPTION 'the report cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'P0001', HINT = 'record_locked';
  END IF;
  PERFORM quality.need(NEW.prepared_by IS NOT DISTINCT FROM OLD.prepared_by OR OLD.status = 'draft', 'signatures stay as signed', 'record_locked');
  PERFORM quality.need(NEW.reviewed_by IS NOT DISTINCT FROM OLD.reviewed_by OR OLD.status = 'prepared', 'signatures stay as signed', 'record_locked');
  RETURN NEW;
END $$;

-- An approval supersedes the earlier approved revisions of the same report and period.
CREATE FUNCTION analytics.report_supersede() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE r record;
BEGIN
  IF NEW.status = 'approved' AND OLD.status = 'reviewed' THEN
    FOR r IN SELECT id FROM analytics.report WHERE code = NEW.code AND period_start = NEW.period_start AND period_end = NEW.period_end
               AND status = 'approved' AND revision < NEW.revision LOOP
      PERFORM set_config('analytics.superseding', r.id::text, true);
      UPDATE analytics.report SET status = 'superseded' WHERE id = r.id;
    END LOOP;
    PERFORM set_config('analytics.superseding', '', true);
  END IF;
  RETURN NULL;
END $$;

CREATE TRIGGER report_guard BEFORE INSERT OR UPDATE ON analytics.report FOR EACH ROW EXECUTE FUNCTION analytics.report_guard();
CREATE TRIGGER report_supersede AFTER UPDATE ON analytics.report FOR EACH ROW EXECUTE FUNCTION analytics.report_supersede();
SELECT core.enable_tenant_rls('analytics.report'::regclass);
CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON analytics.report FOR EACH ROW EXECUTE FUNCTION audit.capture('reason', 'id');
CREATE TRIGGER no_delete BEFORE DELETE ON analytics.report FOR EACH ROW EXECUTE FUNCTION core.forbid_delete();
CREATE TRIGGER touch BEFORE UPDATE ON analytics.report FOR EACH ROW EXECUTE FUNCTION core.touch_row();

REVOKE ALL ON FUNCTION analytics.report_guard(), analytics.report_supersede() FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON analytics.report TO ardva_app;
GRANT SELECT ON analytics.report TO ardva_reporting;
