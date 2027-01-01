-- 0038_sop_management.sql
-- SOP management on top of the document module: editions, annexures, approval chains from the QMS settings,
-- who may read a document, copy requests and receipts, the quarterly review of the index, periodic review and
-- its extension, specimen signatures, the SOP coverage register, the standard forms, and quality risk assessments.
-- Documents made before this file keep working: every new column is optional.
-- Run as ardva_owner.

-- ---------------------------------------------------------------------------------------------
-- The register: scope, content laid out by a template, editions
-- ---------------------------------------------------------------------------------------------
ALTER TABLE docs.document DROP CONSTRAINT document_doc_type_check;
ALTER TABLE docs.document ADD CONSTRAINT document_doc_type_check CHECK (doc_type IN ('site_master_file', 'policy', 'quality_manual', 'sop', 'bmr',
  'protocol', 'specification', 'work_instruction', 'test_procedure', 'form', 'logbook_form', 'report', 'register'));
ALTER TABLE docs.document
  ADD COLUMN site_id uuid REFERENCES core.site (id),
  ADD COLUMN site_wide boolean NOT NULL DEFAULT false,
  ADD COLUMN restricted boolean NOT NULL DEFAULT false;

ALTER TABLE docs.document_version
  ADD COLUMN edition text CHECK (length(edition) BETWEEN 1 AND 10),
  ADD COLUMN template_id uuid REFERENCES core.config_version (id),
  ADD COLUMN content jsonb CHECK (jsonb_typeof(content) = 'object'),
  ADD COLUMN identity jsonb,
  ADD COLUMN quality_change_id uuid REFERENCES quality.change_request (id),
  ADD COLUMN step_round integer NOT NULL DEFAULT 0;

CREATE TABLE docs.annexure (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  version_id    uuid NOT NULL REFERENCES docs.document_version (id),
  seq           integer NOT NULL CHECK (seq BETWEEN 1 AND 99),
  label         text NOT NULL CHECK (length(btrim(label)) > 0),
  title         text NOT NULL CHECK (length(btrim(title)) BETWEEN 3 AND 200),
  kind          text NOT NULL CHECK (kind IN ('text', 'file', 'form', 'logbook')),
  body          text NOT NULL DEFAULT '',
  file_id       uuid REFERENCES core.file_object (id),
  form_code     text,
  template_code text,
  removed       boolean NOT NULL DEFAULT false,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  CHECK (kind <> 'file' OR file_id IS NOT NULL),
  CHECK (kind <> 'form' OR form_code IS NOT NULL),
  CHECK (kind <> 'logbook' OR template_code IS NOT NULL)
);
CREATE UNIQUE INDEX annexure_place ON docs.annexure (version_id, seq) WHERE NOT removed;

-- The approval chain of one submission, copied from the QMS settings in force that day.
CREATE TABLE docs.version_step (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  version_id    uuid NOT NULL REFERENCES docs.document_version (id),
  round         integer NOT NULL CHECK (round > 0),
  seq           integer NOT NULL CHECK (seq BETWEEN 1 AND 8),
  label         text NOT NULL,
  meaning       text NOT NULL CHECK (meaning IN ('reviewed', 'approved')),
  role_code     text,
  user_id       uuid REFERENCES core.app_user (id),
  due_days      integer CHECK (due_days BETWEEN 1 AND 90),
  due_date      date,
  status        text NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'signed', 'cancelled')),
  signature_id  uuid REFERENCES core.e_signature (id),
  signed_by     uuid REFERENCES core.app_user (id),
  signed_at     timestamptz,
  escalated_at  timestamptz,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (version_id, round, seq)
);

CREATE FUNCTION docs.step_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); author uuid;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.status = 'waiting', 'a step starts unsigned');
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.version_id, NEW.round, NEW.seq, NEW.label, NEW.meaning, NEW.role_code, NEW.user_id)
    IS NOT DISTINCT FROM (OLD.version_id, OLD.round, OLD.seq, OLD.label, OLD.meaning, OLD.role_code, OLD.user_id),
    'a step of a submitted version does not change', 'record_locked');
  IF NEW.status IS NOT DISTINCT FROM OLD.status THEN RETURN NEW; END IF;
  PERFORM quality.need(OLD.status = 'waiting', 'the step is already decided', 'record_locked');
  IF NEW.status = 'signed' THEN
    SELECT v.author_id INTO author FROM docs.document_version v WHERE v.id = NEW.version_id;
    PERFORM quality.need(author <> me, 'the author does not sign a step of the approval', 'segregation_of_duties');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM docs.version_step s WHERE s.version_id = NEW.version_id AND s.round = NEW.round AND s.signed_by = me),
      'each step is signed by a different person', 'segregation_of_duties');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM docs.version_step s WHERE s.version_id = NEW.version_id AND s.round = NEW.round
      AND s.seq < NEW.seq AND s.status <> 'signed'), 'an earlier step is still open');
    PERFORM quality.need(core.may_sign_step(me, NEW.meaning, NEW.role_code, NEW.user_id, 'docs.review', 'docs.approve'),
      'this step belongs to someone else');
    PERFORM quality.need(quality.signed(NEW.signature_id, NEW.meaning, 'docs.document_version', NEW.version_id), 'the step needs your signature');
    NEW.signed_by := me;
    NEW.signed_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER step_guard BEFORE INSERT OR UPDATE ON docs.version_step FOR EACH ROW EXECUTE FUNCTION docs.step_guard();

CREATE OR REPLACE FUNCTION docs.version_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'draft' AND (NEW.title IS DISTINCT FROM OLD.title OR NEW.body IS DISTINCT FROM OLD.body
      OR NEW.file_id IS DISTINCT FROM OLD.file_id OR NEW.change_summary IS DISTINCT FROM OLD.change_summary
      OR NEW.content IS DISTINCT FROM OLD.content OR NEW.template_id IS DISTINCT FROM OLD.template_id
      OR NEW.quality_change_id IS DISTINCT FROM OLD.quality_change_id) THEN
    RAISE EXCEPTION 'the content of a submitted version cannot be changed; return it to draft first'
      USING ERRCODE = 'check_violation', HINT = 'version_locked';
  END IF;
  IF NEW.version_no <> OLD.version_no OR NEW.document_id <> OLD.document_id OR NEW.author_id <> OLD.author_id
     OR NEW.edition IS DISTINCT FROM OLD.edition THEN
    RAISE EXCEPTION 'a version keeps its document, number and author' USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.identity IS NOT NULL AND NEW.identity IS DISTINCT FROM OLD.identity THEN
    RAISE EXCEPTION 'an issued version keeps the company details it was issued with' USING ERRCODE = 'check_violation', HINT = 'record_locked';
  END IF;
  IF OLD.status IN ('superseded', 'retired') AND NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'a superseded or retired version cannot come back' USING ERRCODE = 'check_violation';
  END IF;
  -- With an approval chain, no version reaches approval or use while one of its steps is open.
  IF NEW.status IN ('approved', 'released', 'effective') AND NEW.status <> OLD.status AND EXISTS (
     SELECT 1 FROM docs.version_step s WHERE s.version_id = NEW.id AND s.round = NEW.step_round AND s.status <> 'signed') THEN
    RAISE EXCEPTION 'every step of the approval chain has to be signed first' USING ERRCODE = 'check_violation', HINT = 'steps_open';
  END IF;
  IF NEW.status = 'released' AND OLD.status <> 'released' AND NEW.identity IS NULL THEN
    NEW.identity := (SELECT core.identity_now(d.site_id, d.department_id) FROM docs.document d WHERE d.id = NEW.document_id);
  END IF;
  RETURN NEW;
END
$$;

CREATE FUNCTION docs.annexure_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT' OR NEW.version_id = OLD.version_id, 'an annexure stays with its version', 'record_locked');
  PERFORM quality.need((SELECT v.status FROM docs.document_version v WHERE v.id = NEW.version_id) = 'draft',
    'annexures change only while the version is a draft', 'version_locked');
  RETURN NEW;
END $$;
CREATE TRIGGER annexure_guard BEFORE INSERT OR UPDATE ON docs.annexure FOR EACH ROW EXECUTE FUNCTION docs.annexure_guard();

-- ---------------------------------------------------------------------------------------------
-- Who may read a document
-- ---------------------------------------------------------------------------------------------
CREATE TABLE docs.access (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  document_id   uuid NOT NULL REFERENCES docs.document (id),
  kind          text NOT NULL CHECK (kind IN ('department', 'site', 'user', 'role')),
  department_id uuid REFERENCES core.department (id),
  site_id       uuid REFERENCES core.site (id),
  user_id       uuid REFERENCES core.app_user (id),
  role_code     text,
  active        boolean NOT NULL DEFAULT true,
  reason        text NOT NULL CHECK (length(btrim(reason)) >= 3),
  granted_by    uuid NOT NULL REFERENCES core.app_user (id),
  granted_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  CHECK ((kind = 'department') = (department_id IS NOT NULL) AND (kind = 'site') = (site_id IS NOT NULL)
     AND (kind = 'user') = (user_id IS NOT NULL) AND (kind = 'role') = (role_code IS NOT NULL))
);
CREATE UNIQUE INDEX access_once ON docs.access (document_id, kind, coalesce(department_id, site_id, user_id), role_code) NULLS NOT DISTINCT WHERE active;

-- p_scope: the departments a person may read documents of; NULL is the whole company. A restricted document
-- is read by its own department, the people it is shared with, and those who review, approve or manage documents.
CREATE FUNCTION docs.may_read(p_document uuid, p_user uuid, p_scope uuid[]) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM docs.document d WHERE d.id = p_document AND (
      (NOT d.restricted AND (d.department_id IS NULL OR d.site_wide OR p_scope IS NULL OR d.department_id = ANY (p_scope)))
      OR d.created_by = p_user
      OR EXISTS (SELECT 1 FROM docs.access a WHERE a.document_id = d.id AND a.active AND (a.user_id = p_user
           OR (a.kind = 'department' AND core.in_department(p_user, a.department_id))
           OR (a.kind = 'site' AND EXISTS (SELECT 1 FROM core.department x WHERE x.site_id = a.site_id AND core.in_department(p_user, x.id)))
           OR (a.kind = 'role' AND EXISTS (SELECT 1 FROM core.role_assignment ra JOIN core.role r ON r.id = ra.role_id AND r.active
                 WHERE ra.user_id = p_user AND r.code = a.role_code AND ra.active AND ra.valid_from <= current_date
                   AND (ra.valid_to IS NULL OR ra.valid_to >= current_date)))))
      OR (d.restricted AND (core.in_department(p_user, d.department_id)
           OR EXISTS (SELECT 1 FROM core.user_permissions(p_user) up WHERE up.permission IN ('docs.manage', 'docs.review', 'docs.approve', 'docs.release')
                        AND (up.department_id IS NULL OR up.department_id = d.department_id))))))
$$;

-- ---------------------------------------------------------------------------------------------
-- Copies: requests, receipt, retrieval
-- ---------------------------------------------------------------------------------------------
CREATE TABLE docs.copy_request (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  document_id   uuid NOT NULL REFERENCES docs.document (id),
  copies        integer NOT NULL CHECK (copies BETWEEN 1 AND 5),
  department_id uuid REFERENCES core.department (id),
  location      text NOT NULL CHECK (length(btrim(location)) BETWEEN 2 AND 120),
  reason        text NOT NULL CHECK (length(btrim(reason)) >= 5),
  lost_copy_id  uuid REFERENCES docs.controlled_copy (id),
  deviation_id  uuid REFERENCES quality.deviation (id),
  requested_by  uuid NOT NULL REFERENCES core.app_user (id),
  requested_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  status        text NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'issued', 'refused', 'withdrawn')),
  decided_by    uuid REFERENCES core.app_user (id),
  decided_at    timestamptz,
  decision_note text,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK (lost_copy_id IS NULL OR deviation_id IS NOT NULL)
);
CREATE FUNCTION docs.copy_request_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.requested_by = me AND NEW.status = 'requested', 'a request is made in your own name');
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'requested', 'the request is already decided', 'record_locked');
  PERFORM quality.need((NEW.number, NEW.document_id, NEW.copies, NEW.location, NEW.reason, NEW.requested_by)
    IS NOT DISTINCT FROM (OLD.number, OLD.document_id, OLD.copies, OLD.location, OLD.reason, OLD.requested_by), 'a request is not rewritten', 'record_locked');
  IF NEW.status IN ('issued', 'refused') THEN
    PERFORM quality.need(OLD.requested_by <> me, 'the person who asks does not decide the request', 'segregation_of_duties');
    PERFORM quality.need(NEW.status = 'issued' OR quality.filled(NEW.decision_note, 5), 'say why the request is refused', 'reason_required');
  ELSIF NEW.status = 'withdrawn' THEN
    PERFORM quality.need(OLD.requested_by = me, 'only the person who asked withdraws a request');
  END IF;
  NEW.decided_by := me;
  NEW.decided_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER copy_request_guard BEFORE INSERT OR UPDATE ON docs.copy_request FOR EACH ROW EXECUTE FUNCTION docs.copy_request_guard();

ALTER TABLE docs.controlled_copy
  ADD COLUMN department_id uuid REFERENCES core.department (id),
  ADD COLUMN request_id uuid REFERENCES docs.copy_request (id),
  ADD COLUMN received_by uuid REFERENCES core.app_user (id),
  ADD COLUMN received_at timestamptz,
  ADD COLUMN retrieval_note text,
  ADD COLUMN destroyed_at timestamptz,
  ADD COLUMN destroyed_by uuid REFERENCES core.app_user (id);
CREATE FUNCTION docs.copy_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need((NEW.version_id, NEW.copy_no, NEW.issued_by, NEW.issued_at) IS NOT DISTINCT FROM (OLD.version_id, OLD.copy_no, OLD.issued_by, OLD.issued_at),
    'a copy keeps its number and who issued it', 'record_locked');
  PERFORM quality.need(OLD.received_at IS NULL OR (NEW.received_by, NEW.received_at) IS NOT DISTINCT FROM (OLD.received_by, OLD.received_at), 'the receipt is already recorded', 'record_locked');
  PERFORM quality.need(NEW.received_at IS NOT DISTINCT FROM OLD.received_at OR (NEW.received_by = core.current_user_id() AND NEW.received_by <> OLD.issued_by),
    'the person who receives a copy confirms it, not the one who issued it', 'segregation_of_duties');
  PERFORM quality.need(NEW.destroyed_at IS NULL OR NEW.status = 'retrieved', 'only a retrieved copy is destroyed');
  RETURN NEW;
END $$;
CREATE TRIGGER copy_guard BEFORE UPDATE ON docs.controlled_copy FOR EACH ROW EXECUTE FUNCTION docs.copy_guard();

-- ---------------------------------------------------------------------------------------------
-- Periodic review, its one extension, and the review of the index
-- ---------------------------------------------------------------------------------------------
CREATE TABLE docs.periodic_review (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  document_id   uuid NOT NULL REFERENCES docs.document (id),
  version_id    uuid NOT NULL REFERENCES docs.document_version (id),
  outcome       text NOT NULL CHECK (outcome IN ('no_change', 'revise', 'retire')),
  findings      text NOT NULL CHECK (length(btrim(findings)) >= 10),
  was_due       date,
  next_due      date,
  reviewed_by   uuid NOT NULL REFERENCES core.app_user (id),
  reviewed_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  signature_id  uuid NOT NULL REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1
);
CREATE FUNCTION docs.periodic_review_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'a signed review does not change', 'record_locked');
  PERFORM quality.need(NEW.reviewed_by = core.current_user_id() AND quality.signed(NEW.signature_id, 'reviewed', 'docs.document', NEW.document_id),
    'the reviewer signs the review');
  PERFORM quality.need((SELECT v.status = 'effective' AND v.document_id = NEW.document_id FROM docs.document_version v WHERE v.id = NEW.version_id),
    'the effective version is the one reviewed');
  RETURN NEW;
END $$;
CREATE TRIGGER periodic_review_guard BEFORE INSERT OR UPDATE ON docs.periodic_review FOR EACH ROW EXECUTE FUNCTION docs.periodic_review_guard();

CREATE TABLE docs.review_extension (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  document_id   uuid NOT NULL REFERENCES docs.document (id),
  version_id    uuid NOT NULL REFERENCES docs.document_version (id),
  cycle_start   timestamptz NOT NULL,
  old_due       date NOT NULL,
  new_due       date NOT NULL,
  reason        text NOT NULL CHECK (length(btrim(reason)) >= 10),
  requested_by  uuid NOT NULL REFERENCES core.app_user (id),
  requested_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  status        text NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'approved', 'refused', 'withdrawn')),
  decided_by    uuid REFERENCES core.app_user (id),
  decided_at    timestamptz,
  decision_note text,
  signature_id  uuid REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  CHECK (new_due > old_due)
);
CREATE UNIQUE INDEX extension_one_open ON docs.review_extension (document_id) WHERE status = 'requested';
CREATE FUNCTION docs.review_extension_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); s jsonb := coalesce((core.config_now('qms_settings', 'qms')).content -> 'review', '{}'); used int;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.requested_by = me AND NEW.status = 'requested', 'an extension is asked for in your own name');
    SELECT count(*) INTO used FROM docs.review_extension e WHERE e.document_id = NEW.document_id AND e.cycle_start = NEW.cycle_start AND e.status IN ('requested', 'approved');
    PERFORM quality.need(used < coalesce((s ->> 'extensions_allowed')::int, 1), 'the review date of this document was already extended as often as the QMS settings allow', 'extension_used');
    PERFORM quality.need(NEW.new_due <= (NEW.old_due + make_interval(months => coalesce((s ->> 'extension_months')::int, 12)))::date,
      format('an extension is at most %s months', coalesce(s ->> 'extension_months', '12')));
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'requested', 'the extension is already decided', 'record_locked');
  PERFORM quality.need((NEW.document_id, NEW.version_id, NEW.old_due, NEW.new_due, NEW.reason, NEW.requested_by, NEW.cycle_start)
    IS NOT DISTINCT FROM (OLD.document_id, OLD.version_id, OLD.old_due, OLD.new_due, OLD.reason, OLD.requested_by, OLD.cycle_start), 'a request is not rewritten', 'record_locked');
  IF NEW.status = 'withdrawn' THEN
    PERFORM quality.need(OLD.requested_by = me, 'only the person who asked withdraws a request');
  ELSE
    PERFORM quality.need(OLD.requested_by <> me, 'the person who asks does not decide the extension', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, CASE NEW.status WHEN 'approved' THEN 'approved' ELSE 'rejected' END, 'docs.review_extension', NEW.id), 'the decision is signed');
    PERFORM quality.need(NEW.status = 'approved' OR quality.filled(NEW.decision_note, 5), 'say why the extension is refused', 'reason_required');
  END IF;
  NEW.decided_by := me;
  NEW.decided_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER review_extension_guard BEFORE INSERT OR UPDATE ON docs.review_extension FOR EACH ROW EXECUTE FUNCTION docs.review_extension_guard();

CREATE TABLE docs.index_review (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  period_start  date NOT NULL,
  period_end    date NOT NULL CHECK (period_end > period_start),
  status        text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'completed')),
  opened_by     uuid NOT NULL REFERENCES core.app_user (id),
  opened_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  conclusion    text,
  completed_by  uuid REFERENCES core.app_user (id),
  completed_at  timestamptz,
  signature_id  uuid REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE UNIQUE INDEX index_review_one_open ON docs.index_review (tenant_id) WHERE status = 'open';
CREATE TABLE docs.index_review_item (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  review_id     uuid NOT NULL REFERENCES docs.index_review (id),
  document_id   uuid NOT NULL REFERENCES docs.document (id),
  number        text NOT NULL,
  title         text NOT NULL,
  edition       text,
  effective_on  date,
  review_due    date,
  finding       text CHECK (finding IN ('correct', 'overdue', 'copy_missing', 'wrong_entry', 'to_retire')),
  note          text,
  checked_by    uuid REFERENCES core.app_user (id),
  checked_at    timestamptz,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (review_id, document_id)
);
CREATE FUNCTION docs.index_review_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.opened_by = core.current_user_id() AND NEW.status = 'open', 'a review is opened in your own name');
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'open', 'a completed review does not change', 'record_locked');
  IF NEW.status = 'completed' THEN
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM docs.index_review_item i WHERE i.review_id = NEW.id AND i.finding IS NULL), 'every line of the index has to be checked first');
    PERFORM quality.need(quality.filled(NEW.conclusion, 5), 'write the conclusion of the review');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'reviewed', 'docs.index_review', NEW.id), 'the review is signed');
    NEW.completed_by := core.current_user_id();
    NEW.completed_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER index_review_guard BEFORE INSERT OR UPDATE ON docs.index_review FOR EACH ROW EXECUTE FUNCTION docs.index_review_guard();
CREATE FUNCTION docs.index_item_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need((SELECT r.status FROM docs.index_review r WHERE r.id = NEW.review_id) = 'open', 'a completed review does not change', 'record_locked');
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need((NEW.review_id, NEW.document_id, NEW.number, NEW.title, NEW.edition, NEW.effective_on, NEW.review_due)
      IS NOT DISTINCT FROM (OLD.review_id, OLD.document_id, OLD.number, OLD.title, OLD.edition, OLD.effective_on, OLD.review_due), 'the index line is kept as it stood', 'record_locked');
    PERFORM quality.need(NEW.finding IS NULL OR NEW.finding = 'correct' OR quality.filled(NEW.note, 5), 'say what is wrong with this line', 'reason_required');
    NEW.checked_by := core.current_user_id();
    NEW.checked_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER index_item_guard BEFORE INSERT OR UPDATE ON docs.index_review_item FOR EACH ROW EXECUTE FUNCTION docs.index_item_guard();

-- The register of specimen signatures: what each person's handwritten signature and initials look like.
CREATE TABLE docs.signature_specimen (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  user_id       uuid NOT NULL REFERENCES core.app_user (id),
  initials      text NOT NULL CHECK (length(btrim(initials)) BETWEEN 1 AND 10),
  file_id       uuid REFERENCES core.file_object (id),
  status        text NOT NULL DEFAULT 'given' CHECK (status IN ('given', 'verified', 'replaced')),
  given_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  verified_by   uuid REFERENCES core.app_user (id),
  verified_at   timestamptz,
  replaced_at   timestamptz,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX specimen_one_current ON docs.signature_specimen (user_id) WHERE status <> 'replaced';
CREATE UNIQUE INDEX specimen_initials ON docs.signature_specimen (tenant_id, upper(initials)) WHERE status <> 'replaced';
CREATE FUNCTION docs.specimen_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.user_id = core.current_user_id() AND NEW.status = 'given', 'everyone gives their own specimen');
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.user_id, NEW.initials, NEW.file_id) IS NOT DISTINCT FROM (OLD.user_id, OLD.initials, OLD.file_id), 'give a new specimen instead of changing this one', 'record_locked');
  PERFORM quality.need(OLD.status <> 'replaced', 'this specimen was replaced', 'record_locked');
  IF NEW.status = 'verified' AND OLD.status = 'given' THEN
    PERFORM quality.need(NEW.user_id <> core.current_user_id(), 'someone else confirms your specimen', 'segregation_of_duties');
    NEW.verified_by := core.current_user_id();
    NEW.verified_at := clock_timestamp();
  ELSIF NEW.status = 'replaced' THEN
    NEW.replaced_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER specimen_guard BEFORE INSERT OR UPDATE ON docs.signature_specimen FOR EACH ROW EXECUTE FUNCTION docs.specimen_guard();

-- ---------------------------------------------------------------------------------------------
-- The SOP coverage register. The catalogue is a list of what a pharmaceutical company usually needs; it says
-- nothing about compliance. Each company decides what applies to it.
-- ---------------------------------------------------------------------------------------------
CREATE TABLE platform.sop_requirement (
  code text PRIMARY KEY, area text NOT NULL, title text NOT NULL, basis text NOT NULL,
  applies_when text NOT NULL DEFAULT '' CHECK (applies_when IN ('', 'sterile', 'cs', 'serial'))
);
CREATE TABLE platform.sop_department (code text PRIMARY KEY, name text NOT NULL);
CREATE TABLE platform.sop_title (
  code text PRIMARY KEY, title text NOT NULL, basis text NOT NULL,
  requirement_code text REFERENCES platform.sop_requirement (code), -- NULL: useful, but no requirement of the list asks for it
  owner_code text NOT NULL REFERENCES platform.sop_department (code), shared_codes text[] NOT NULL DEFAULT '{}', site_wide boolean NOT NULL DEFAULT false
);
CREATE TABLE docs.sop_requirement (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code           text NOT NULL CHECK (length(btrim(code)) BETWEEN 1 AND 40),
  title          text NOT NULL CHECK (length(btrim(title)) BETWEEN 3 AND 200),
  area           text NOT NULL,
  basis          text NOT NULL DEFAULT '',
  catalogue_code text REFERENCES platform.sop_title (code),
  site_id        uuid REFERENCES core.site (id),
  department_id  uuid REFERENCES core.department (id),
  shared_with    uuid[] NOT NULL DEFAULT '{}',
  site_wide      boolean NOT NULL DEFAULT false,
  applicable     boolean NOT NULL DEFAULT true,
  not_applicable_reason text,
  owner_id       uuid REFERENCES core.app_user (id),
  target_date    date,
  document_id    uuid REFERENCES docs.document (id),
  created_by     uuid NOT NULL REFERENCES core.app_user (id),
  created_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE NULLS NOT DISTINCT (tenant_id, code, site_id),
  CHECK (applicable OR length(btrim(not_applicable_reason)) >= 5)
);
-- Where each requirement stands follows from its document; nobody types it.
CREATE VIEW docs.sop_coverage WITH (security_invoker = true) AS
SELECT r.*, d.number AS document_number, d.title AS document_title, d.status AS document_status, d.review_due, ev.edition AS effective_edition, ev.version_no AS effective_version, ov.status AS open_status,
  CASE WHEN NOT r.applicable THEN 'not_applicable'
       WHEN d.id IS NULL THEN CASE WHEN r.owner_id IS NULL AND r.target_date IS NULL THEN 'required' ELSE 'not_created' END
       WHEN d.status = 'retired' THEN 'obsolete'
       WHEN ev.id IS NOT NULL THEN CASE WHEN ov.id IS NULL THEN 'effective' ELSE 'under_revision' END
       WHEN ov.status = 'draft' THEN 'draft' WHEN ov.status = 'in_review' THEN 'under_review' WHEN ov.status = 'in_approval' THEN 'awaiting_approval'
       WHEN ov.status IN ('approved', 'released') THEN 'approved' ELSE 'not_created' END AS coverage
  FROM docs.sop_requirement r
  LEFT JOIN docs.document d ON d.id = r.document_id
  LEFT JOIN docs.document_version ev ON ev.document_id = d.id AND ev.status = 'effective'
  LEFT JOIN docs.document_version ov ON ov.document_id = d.id AND ov.status IN ('draft', 'in_review', 'in_approval', 'approved', 'released');

-- The standard forms of the eQMS. A company adopts each as a controlled form (configuration kind 'form').
CREATE TABLE platform.standard_form (
  code text PRIMARY KEY, title text NOT NULL, orientation text NOT NULL CHECK (orientation IN ('portrait', 'landscape')),
  source text NOT NULL CHECK (source IN ('blank', 'document', 'live', 'change', 'year', 'month', 'complaint', 'recall', 'deviation', 'capa', 'audit', 'risk')),
  procedure_code text NOT NULL REFERENCES platform.sop_title (code), sort smallint NOT NULL UNIQUE
);

-- ---------------------------------------------------------------------------------------------
-- Quality risk assessments (ICH Q9): failure modes scored with the scales of the QMS settings
-- ---------------------------------------------------------------------------------------------
CREATE TABLE quality.risk_assessment (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  title          text NOT NULL CHECK (length(btrim(title)) BETWEEN 5 AND 200),
  source         text NOT NULL CHECK (source IN ('process', 'equipment', 'facility', 'material', 'supplier', 'change', 'deviation', 'complaint', 'computer_system', 'other')),
  source_ref     text,
  purpose        text NOT NULL CHECK (length(btrim(purpose)) >= 10),
  scope          text NOT NULL CHECK (length(btrim(scope)) >= 5),
  references_used text NOT NULL DEFAULT '',
  department_id  uuid REFERENCES core.department (id),
  scales         jsonb NOT NULL,
  team           uuid[] NOT NULL DEFAULT '{}',
  conclusion     text,
  communication  text,
  status         text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'in_review', 'approved', 'closed', 'cancelled')),
  review_due     date,
  created_by     uuid NOT NULL REFERENCES core.app_user (id),
  created_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  submitted_at   timestamptz,
  submit_signature uuid REFERENCES core.e_signature (id),
  approved_by    uuid REFERENCES core.app_user (id),
  approved_at    timestamptz,
  approve_signature uuid REFERENCES core.e_signature (id),
  closed_by      uuid REFERENCES core.app_user (id),
  closed_at      timestamptz,
  close_signature uuid REFERENCES core.e_signature (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE TABLE quality.risk_line (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  assessment_id  uuid NOT NULL REFERENCES quality.risk_assessment (id),
  seq            integer NOT NULL CHECK (seq > 0),
  step           text NOT NULL CHECK (length(btrim(step)) >= 2),
  failure_mode   text NOT NULL CHECK (length(btrim(failure_mode)) >= 3),
  effect         text NOT NULL CHECK (length(btrim(effect)) >= 3),
  cause          text NOT NULL CHECK (length(btrim(cause)) >= 3),
  controls       text NOT NULL DEFAULT '',
  severity       smallint NOT NULL CHECK (severity BETWEEN 1 AND 10),
  occurrence     smallint NOT NULL CHECK (occurrence BETWEEN 1 AND 10),
  detectability  smallint NOT NULL CHECK (detectability BETWEEN 1 AND 10),
  score          integer GENERATED ALWAYS AS (severity * occurrence * detectability) STORED,
  action         text NOT NULL DEFAULT '',
  capa_id        uuid REFERENCES quality.capa (id),
  after_severity smallint CHECK (after_severity BETWEEN 1 AND 10),
  after_occurrence smallint CHECK (after_occurrence BETWEEN 1 AND 10),
  after_detectability smallint CHECK (after_detectability BETWEEN 1 AND 10),
  after_score    integer GENERATED ALWAYS AS (after_severity * after_occurrence * after_detectability) STORED,
  removed        boolean NOT NULL DEFAULT false,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (assessment_id, seq),
  CHECK (num_nonnulls(after_severity, after_occurrence, after_detectability) IN (0, 3))
);

CREATE FUNCTION quality.risk_band(p_scales jsonb, p_score integer) RETURNS jsonb LANGUAGE sql IMMUTABLE AS $$
  SELECT b FROM jsonb_array_elements(p_scales -> 'bands') b WHERE p_score BETWEEN (b ->> 'low')::int AND (b ->> 'high')::int LIMIT 1
$$;

CREATE FUNCTION quality.risk_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me AND NEW.status = 'draft', 'a risk assessment starts as your draft');
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.number, NEW.created_by, NEW.created_at, NEW.scales) IS NOT DISTINCT FROM (OLD.number, OLD.created_by, OLD.created_at, OLD.scales),
    'an assessment keeps its number and the scales it was scored with', 'record_locked');
  PERFORM quality.need(OLD.status NOT IN ('closed', 'cancelled'), 'a closed assessment does not change', 'record_locked');
  IF OLD.status <> 'draft' THEN
    PERFORM quality.need((NEW.title, NEW.source, NEW.source_ref, NEW.purpose, NEW.scope, NEW.references_used, NEW.department_id, NEW.team, NEW.conclusion, NEW.communication)
      IS NOT DISTINCT FROM (OLD.title, OLD.source, OLD.source_ref, OLD.purpose, OLD.scope, OLD.references_used, OLD.department_id, OLD.team, OLD.conclusion, OLD.communication),
      'a submitted assessment is not edited; return it to draft first', 'record_locked');
  END IF;
  IF NEW.status = OLD.status THEN RETURN NEW; END IF;
  PERFORM quality.need((OLD.status, NEW.status) IN (('draft', 'in_review'), ('draft', 'cancelled'), ('in_review', 'draft'), ('in_review', 'approved'), ('approved', 'closed')),
    'the assessment is not at that step', 'record_locked');
  IF NEW.status = 'in_review' THEN
    PERFORM quality.need(EXISTS (SELECT 1 FROM quality.risk_line l WHERE l.assessment_id = NEW.id AND NOT l.removed), 'score at least one failure mode first');
    PERFORM quality.need(quality.filled(NEW.conclusion, 10), 'write the conclusion of the assessment');
    PERFORM quality.need(quality.signed(NEW.submit_signature, 'authored', 'quality.risk_assessment', NEW.id), 'the author signs when submitting');
    -- An unacceptable risk needs an action.
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM quality.risk_line l WHERE l.assessment_id = NEW.id AND NOT l.removed
      AND quality.risk_band(NEW.scales, l.score) ->> 'tone' = 'bad' AND NOT quality.filled(l.action, 5)), 'every unacceptable risk needs an action');
    NEW.submitted_at := clock_timestamp();
  ELSIF NEW.status = 'approved' THEN
    PERFORM quality.need(NEW.created_by <> me AND NOT (me = ANY (NEW.team)), 'the approver took no part in the assessment', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.approve_signature, 'approved', 'quality.risk_assessment', NEW.id), 'the approval is signed');
    NEW.approved_by := me; NEW.approved_at := clock_timestamp();
  ELSIF NEW.status = 'closed' THEN
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM quality.risk_line l WHERE l.assessment_id = NEW.id AND NOT l.removed AND quality.filled(l.action) AND l.after_score IS NULL),
      'score every risk that had an action again before closing');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM quality.risk_line l JOIN quality.capa c ON c.id = l.capa_id WHERE l.assessment_id = NEW.id AND NOT l.removed AND c.status NOT IN ('closed', 'cancelled')),
      'a linked CAPA is still open');
    PERFORM quality.need(quality.signed(NEW.close_signature, 'verified', 'quality.risk_assessment', NEW.id), 'the closure is signed');
    NEW.closed_by := me; NEW.closed_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER risk_guard BEFORE INSERT OR UPDATE ON quality.risk_assessment FOR EACH ROW EXECUTE FUNCTION quality.risk_guard();

CREATE FUNCTION quality.risk_line_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE a quality.risk_assessment;
BEGIN
  SELECT * INTO a FROM quality.risk_assessment x WHERE x.id = NEW.assessment_id;
  PERFORM quality.need(NEW.severity <= jsonb_array_length(a.scales -> 'severity') AND NEW.occurrence <= jsonb_array_length(a.scales -> 'occurrence')
    AND NEW.detectability <= jsonb_array_length(a.scales -> 'detectability') AND coalesce(NEW.after_severity, 1) <= jsonb_array_length(a.scales -> 'severity')
    AND coalesce(NEW.after_occurrence, 1) <= jsonb_array_length(a.scales -> 'occurrence') AND coalesce(NEW.after_detectability, 1) <= jsonb_array_length(a.scales -> 'detectability'),
    'the score is outside the scale of this assessment');
  IF a.status = 'approved' AND TG_OP = 'UPDATE' THEN
    PERFORM quality.need((NEW.step, NEW.failure_mode, NEW.effect, NEW.cause, NEW.controls, NEW.severity, NEW.occurrence, NEW.detectability, NEW.action, NEW.removed, NEW.assessment_id, NEW.seq)
      IS NOT DISTINCT FROM (OLD.step, OLD.failure_mode, OLD.effect, OLD.cause, OLD.controls, OLD.severity, OLD.occurrence, OLD.detectability, OLD.action, OLD.removed, OLD.assessment_id, OLD.seq),
      'after approval only the result of the actions is added', 'record_locked');
  ELSE
    PERFORM quality.need(a.status = 'draft', 'a submitted assessment is not edited; return it to draft first', 'record_locked');
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER risk_line_guard BEFORE INSERT OR UPDATE ON quality.risk_line FOR EACH ROW EXECUTE FUNCTION quality.risk_line_guard();

-- ---------------------------------------------------------------------------------------------
-- Tenancy, audit, grants, permissions
-- ---------------------------------------------------------------------------------------------
DO $$
DECLARE x text;
BEGIN
  FOREACH x IN ARRAY ARRAY['docs.annexure', 'docs.version_step', 'docs.access', 'docs.copy_request', 'docs.periodic_review', 'docs.review_extension', 'docs.index_review',
                           'docs.index_review_item', 'docs.signature_specimen', 'docs.sop_requirement', 'quality.risk_assessment', 'quality.risk_line'] LOOP
    PERFORM core.enable_tenant_rls(x::regclass);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', x);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION audit.capture(''reason'', ''id'')', x);
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', x);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE ON %s TO ardva_app', x);
    IF x NOT LIKE 'docs.%' THEN EXECUTE format('GRANT SELECT ON %s TO ardva_reporting', x); END IF;  -- the reporting store reads no document
  END LOOP;
  FOREACH x IN ARRAY ARRAY['platform.sop_requirement', 'platform.sop_department', 'platform.sop_title', 'platform.standard_form'] LOOP
    EXECUTE format('GRANT SELECT ON %s TO ardva_app, ardva_platform, ardva_reporting', x);
  END LOOP;
END $$;
CREATE TRIGGER keep_context AFTER INSERT ON quality.risk_assessment FOR EACH ROW EXECUTE FUNCTION core.keep_context();
GRANT SELECT ON docs.sop_coverage TO ardva_app;
REVOKE ALL ON FUNCTION docs.may_read(uuid, uuid, uuid[]), quality.risk_band(jsonb, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION docs.may_read(uuid, uuid, uuid[]) TO ardva_app;
GRANT EXECUTE ON FUNCTION quality.risk_band(jsonb, integer) TO ardva_app, ardva_reporting;

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('docs.manage',  'documents', 'Set who may read a document, keep the coverage register, review the index and confirm specimen signatures'),
  ('risk.manage',  'quality', 'Prepare quality risk assessments'),
  ('risk.approve', 'quality', 'Approve and close quality risk assessments');
UPDATE platform.role_template SET permissions = permissions || ARRAY['docs.manage'] WHERE code IN ('doc_qa_release', 'doc_controller');
UPDATE platform.role_template SET permissions = permissions || ARRAY['risk.manage'] WHERE code = 'qa_specialist';
UPDATE platform.role_template SET permissions = permissions || ARRAY['risk.approve'] WHERE code = 'qa_decision_maker';

-- A message when a step of an approval chain is late.
DO $$
DECLARE c record;
BEGIN
  FOR c IN SELECT conrelid::regclass AS tbl, conname, pg_get_constraintdef(oid) AS def FROM pg_constraint
            WHERE contype = 'c' AND connamespace = 'integration'::regnamespace AND pg_get_constraintdef(oid) LIKE '%training.need_raised%' LOOP
    EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', c.tbl, c.conname);
    EXECUTE format('ALTER TABLE %s ADD CONSTRAINT %I %s', c.tbl, c.conname,
                   replace(c.def, '''training.need_raised''::text', '''training.need_raised''::text, ''approval.overdue''::text'));
  END LOOP;
END $$;
CREATE FUNCTION docs.step_late() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, docs AS $$
BEGIN
  PERFORM integration.emit('approval.overdue', (SELECT jsonb_build_object('record', 'document', 'id', d.id, 'number', d.number, 'step', NEW.label, 'due', NEW.due_date, 'at', clock_timestamp())
    FROM docs.document_version v JOIN docs.document d ON d.id = v.document_id WHERE v.id = NEW.version_id));
  RETURN NULL;
END $$;
CREATE TRIGGER step_late AFTER UPDATE ON docs.version_step FOR EACH ROW WHEN (OLD.escalated_at IS NULL AND NEW.escalated_at IS NOT NULL) EXECUTE FUNCTION docs.step_late();
REVOKE ALL ON FUNCTION docs.step_late() FROM PUBLIC;

-- ---------------------------------------------------------------------------------------------
-- Reference lists (Ad reference specification)
-- ---------------------------------------------------------------------------------------------
INSERT INTO platform.sop_requirement (code, area, title, basis, applies_when) VALUES
  ('RS-001', 'Foundation, quality system and IT', 'Quality manual and quality policy', 'ICH Q10; EU GMP Ch 1', ''),
  ('RS-002', 'Foundation, quality system and IT', 'Site master file', 'PIC/S; WHO; PPB', ''),
  ('RS-003', 'Foundation, quality system and IT', 'Organisation chart, job descriptions and delegation of duties', 'EU GMP Ch 2', ''),
  ('RS-004', 'Foundation, quality system and IT', 'User access management and access review', 'Annex 11 §12', ''),
  ('RS-005', 'Foundation, quality system and IT', 'Passwords, MFA and account security', 'Annex 11 §12', ''),
  ('RS-006', 'Foundation, quality system and IT', 'Electronic signatures', '21 CFR Part 11; Annex 11 §14', ''),
  ('RS-007', 'Foundation, quality system and IT', 'Audit trail and audit trail review', 'Annex 11 §9', ''),
  ('RS-008', 'Foundation, quality system and IT', 'Backup, restore and archive', 'Annex 11 §7, §17', ''),
  ('RS-009', 'Foundation, quality system and IT', 'Business continuity and disaster recovery', 'Annex 11 §16', ''),
  ('RS-010', 'Foundation, quality system and IT', 'IT security incidents and personal data breaches', 'Kenya DPA 2019', ''),
  ('RS-011', 'Foundation, quality system and IT', 'Record retention and destruction', 'EU GMP Ch 4', ''),
  ('RS-012', 'Foundation, quality system and IT', 'Data protection and privacy', 'Kenya DPA 2019', ''),
  ('RS-013', 'Foundation, quality system and IT', 'Data integrity policy (ALCOA+)', 'PIC/S PI 041', ''),
  ('RS-014', 'Foundation, quality system and IT', 'Use of the system and data entry', 'Annex 11', ''),
  ('RS-015', 'Document management', 'Preparation, review, approval and control of SOPs', 'EU GMP Ch 4', ''),
  ('RS-016', 'Document management', 'Good documentation practice', 'EU GMP Ch 4', ''),
  ('RS-017', 'Document management', 'Document numbering and templates', 'EU GMP Ch 4', ''),
  ('RS-018', 'Document management', 'Specifications for materials and products', 'EU GMP Ch 4', ''),
  ('RS-019', 'Document management', 'Analytical test procedures', 'EU GMP Ch 6', ''),
  ('RS-020', 'Document management', 'Master batch records', 'EU GMP Ch 4', ''),
  ('RS-021', 'Document management', 'Issuance and reconciliation of controlled records', 'EU GMP Ch 4', ''),
  ('RS-022', 'Document management', 'Logbook management', 'EU GMP Ch 4', ''),
  ('RS-023', 'Document management', 'Digitising paper records and true copies', 'Annex 11', ''),
  ('RS-024', 'Document management', 'Archiving of documents', 'EU GMP Ch 4', ''),
  ('RS-025', 'Document management', 'Artwork and label design, approval and change', 'EU GMP Ch 5', ''),
  ('RS-026', 'QMS and regulatory', 'Deviation management', 'EU GMP Ch 1', ''),
  ('RS-027', 'QMS and regulatory', 'Root cause analysis', 'ICH Q10', ''),
  ('RS-028', 'QMS and regulatory', 'CAPA', 'ICH Q10', ''),
  ('RS-029', 'QMS and regulatory', 'Change control', 'ICH Q10; Annex 15', ''),
  ('RS-030', 'QMS and regulatory', 'Quality risk management', 'ICH Q9(R1)', ''),
  ('RS-031', 'QMS and regulatory', 'Nitrosamine risk assessment', 'WHO; EMA; FDA', ''),
  ('RS-032', 'QMS and regulatory', 'Elemental impurities risk assessment', 'ICH Q3D', ''),
  ('RS-033', 'QMS and regulatory', 'Cross-contamination risk in shared facilities', 'EU GMP Ch 3, 5', ''),
  ('RS-034', 'QMS and regulatory', 'Self-inspection', 'EU GMP Ch 9', ''),
  ('RS-035', 'QMS and regulatory', 'Supplier audits', 'EU GMP Ch 5', ''),
  ('RS-036', 'QMS and regulatory', 'Regulatory and client inspections', 'PPB', ''),
  ('RS-037', 'QMS and regulatory', 'Market complaints', 'EU GMP Ch 8', ''),
  ('RS-038', 'QMS and regulatory', 'Suspected falsified products', 'WHO; PPB', ''),
  ('RS-039', 'QMS and regulatory', 'Returned goods', 'WHO GDP', ''),
  ('RS-040', 'QMS and regulatory', 'Recall and mock recall', 'EU GMP Ch 8', ''),
  ('RS-041', 'QMS and regulatory', 'Notifications to PPB', 'PPB', ''),
  ('RS-042', 'QMS and regulatory', 'Pharmacovigilance', 'PPB guidelines', ''),
  ('RS-043', 'QMS and regulatory', 'Product registrations, renewals and variations', 'PPB', ''),
  ('RS-044', 'QMS and regulatory', 'Product quality review', 'EU GMP Ch 1', ''),
  ('RS-045', 'QMS and regulatory', 'Management review', 'ICH Q10', ''),
  ('RS-046', 'QMS and regulatory', 'Quality (technical) agreements', 'EU GMP Ch 7', ''),
  ('RS-047', 'QMS and regulatory', 'Outsourced activities', 'EU GMP Ch 7', ''),
  ('RS-048', 'QMS and regulatory', 'Lessons learned', 'ICH Q10', ''),
  ('RS-049', 'QMS and regulatory', 'Batch numbering and expiry date assignment', 'EU GMP Ch 4', ''),
  ('RS-050', 'QMS and regulatory', 'Batch record review and batch release', 'EU GMP Ch 1; Annex 16', ''),
  ('RS-051', 'Validation', 'Validation master plan', 'Annex 15', ''),
  ('RS-052', 'Validation', 'Process validation and continued process verification', 'Annex 15', ''),
  ('RS-053', 'Validation', 'Packaging validation', 'Annex 15', ''),
  ('RS-054', 'Validation', 'Cleaning validation and verification', 'Annex 15 §10', ''),
  ('RS-055', 'Validation', 'Hold-time studies', 'WHO TRS 992 Annex 4', ''),
  ('RS-056', 'Validation', 'Technology transfer and new product introduction', 'WHO TRS 961 Annex 7', ''),
  ('RS-057', 'Validation', 'Analytical method validation, verification and transfer', 'ICH Q2(R2), Q14', ''),
  ('RS-058', 'Validation', 'Temperature mapping of stores and vehicles', 'WHO TRS 961 Annex 9', ''),
  ('RS-059', 'Validation', 'Transport validation', 'WHO GDP', ''),
  ('RS-060', 'Validation', 'Equipment qualification', 'Annex 15', ''),
  ('RS-061', 'Validation', 'Utility qualification', 'Annex 15', ''),
  ('RS-062', 'Validation', 'Computerised system validation', 'Annex 11; GAMP 5', ''),
  ('RS-063', 'Validation', 'Periodic review of systems and equipment', 'Annex 11 §11; Annex 15', ''),
  ('RS-064', 'Warehouse and sales', 'Supplier qualification and approved supplier list', 'EU GMP Ch 5', ''),
  ('RS-065', 'Warehouse and sales', 'Receipt of starting materials', 'EU GMP Ch 5', ''),
  ('RS-066', 'Warehouse and sales', 'Receipt of packaging materials', 'EU GMP Ch 5', ''),
  ('RS-067', 'Warehouse and sales', 'Status labelling and quarantine', 'EU GMP Ch 5', ''),
  ('RS-068', 'Warehouse and sales', 'Sampling of starting materials', 'Annex 8', ''),
  ('RS-069', 'Warehouse and sales', 'Sampling of packaging materials', 'ISO 2859-1', ''),
  ('RS-070', 'Warehouse and sales', 'Sampling booth operation and cleaning', 'EU GMP Ch 3', ''),
  ('RS-071', 'Warehouse and sales', 'Release and rejection of materials', 'EU GMP Ch 5', ''),
  ('RS-072', 'Warehouse and sales', 'Retesting of materials', 'ICH Q7', ''),
  ('RS-073', 'Warehouse and sales', 'Storage conditions and monitoring', 'WHO GDP', ''),
  ('RS-074', 'Warehouse and sales', 'First-expiry-first-out and stock rotation', 'WHO GDP', ''),
  ('RS-075', 'Warehouse and sales', 'Cycle counts and stock reconciliation', 'WHO GDP', ''),
  ('RS-076', 'Warehouse and sales', 'Spillages and damaged goods', 'WHO GDP', ''),
  ('RS-077', 'Warehouse and sales', 'Dispensing', 'EU GMP Ch 5', ''),
  ('RS-078', 'Warehouse and sales', 'Issue, return and reconciliation of printed packaging', 'EU GMP Ch 5', ''),
  ('RS-079', 'Warehouse and sales', 'Finished goods receipt and storage', 'EU GMP Ch 5', ''),
  ('RS-080', 'Warehouse and sales', 'Customer qualification and licence check', 'WHO GDP', ''),
  ('RS-081', 'Warehouse and sales', 'Order processing and invoicing', 'Company policy', ''),
  ('RS-082', 'Warehouse and sales', 'Dispatch, transport and cold chain', 'WHO GDP', ''),
  ('RS-083', 'Warehouse and sales', 'Customer returns', 'WHO GDP', ''),
  ('RS-084', 'Warehouse and sales', 'Rejected materials and destruction', 'EU GMP Ch 5', ''),
  ('RS-085', 'Warehouse and sales', 'Controlled substances', 'Narcotic Drugs and Psychotropic Substances (Control) Act; PPB', 'cs'),
  ('RS-086', 'Warehouse and sales', 'Serialisation and track and trace', 'PPB (to confirm)', 'serial'),
  ('RS-087', 'Warehouse and sales', 'Pallet and storage area hygiene', 'WHO GDP', ''),
  ('RS-088', 'Warehouse and sales', 'Third-party logistics providers', 'WHO GDP', ''),
  ('RS-089', 'Production', 'Production planning and campaigns', 'EU GMP Ch 5', ''),
  ('RS-090', 'Production', 'Line clearance', 'EU GMP Ch 5', ''),
  ('RS-091', 'Production', 'Cleaning and status labelling of rooms and equipment', 'EU GMP Ch 5', ''),
  ('RS-092', 'Production', 'Operating SOPs for each machine', 'EU GMP Ch 4', ''),
  ('RS-093', 'Production', 'Cleaning SOPs for each machine', 'EU GMP Ch 5', ''),
  ('RS-094', 'Production', 'In-process controls', 'EU GMP Ch 5', ''),
  ('RS-095', 'Production', 'Batch record execution', 'EU GMP Ch 4', ''),
  ('RS-096', 'Production', 'Yields and reconciliation', 'EU GMP Ch 5', ''),
  ('RS-097', 'Production', 'Coding and overprinting checks on packs', 'EU GMP Ch 5', ''),
  ('RS-098', 'Production', 'QA on-line inspection and AQL of finished packs', 'EU GMP Ch 5', ''),
  ('RS-099', 'Production', 'Rework, reprocessing and recovery', 'EU GMP Ch 5; ICH Q7', ''),
  ('RS-100', 'Production', 'Bulk and intermediate hold times', 'WHO TRS 992', ''),
  ('RS-101', 'Production', 'Entry to production areas and personnel flow', 'EU GMP Ch 3', ''),
  ('RS-102', 'Production', 'Production waste', 'EU GMP Ch 3', ''),
  ('RS-103', 'Production', 'Equipment and room logbooks', 'EU GMP Ch 4', ''),
  ('RS-104', 'QC laboratory', 'Sample receipt and registration', 'EU GMP Ch 6', ''),
  ('RS-105', 'QC laboratory', 'Testing of materials and products', 'EU GMP Ch 6', ''),
  ('RS-106', 'QC laboratory', 'Review and approval of analytical data', 'EU GMP Ch 6', ''),
  ('RS-107', 'QC laboratory', 'Chromatography integration rules and manual integration', 'PIC/S PI 041', ''),
  ('RS-108', 'QC laboratory', 'OOS investigation', 'FDA OOS guidance; MHRA', ''),
  ('RS-109', 'QC laboratory', 'OOT investigation', 'MHRA', ''),
  ('RS-110', 'QC laboratory', 'Laboratory incidents', 'MHRA', ''),
  ('RS-111', 'QC laboratory', 'Stability programme', 'ICH Q1A(R2), Q1E', ''),
  ('RS-112', 'QC laboratory', 'Stability chamber qualification and monitoring', 'Annex 15', ''),
  ('RS-113', 'QC laboratory', 'Primary and working reference standards', 'EU GMP Ch 6', ''),
  ('RS-114', 'QC laboratory', 'Reagents and volumetric solutions', 'EU GMP Ch 6', ''),
  ('RS-115', 'QC laboratory', 'Laboratory glassware', 'EU GMP Ch 6', ''),
  ('RS-116', 'QC laboratory', 'Retention samples', 'Annex 19', ''),
  ('RS-117', 'QC laboratory', 'Certificates of analysis', 'EU GMP Ch 6', ''),
  ('RS-118', 'QC laboratory', 'Laboratory instrument qualification and calibration', 'USP <1058>', ''),
  ('RS-119', 'QC laboratory', 'Water testing', 'Pharmacopoeia', ''),
  ('RS-120', 'QC laboratory', 'Environmental monitoring', 'Annex 1', ''),
  ('RS-121', 'QC laboratory', 'Analyst qualification', 'EU GMP Ch 6', ''),
  ('RS-122', 'QC laboratory', 'Contract laboratory testing', 'EU GMP Ch 7', ''),
  ('RS-123', 'QC laboratory', 'Microbiology: media preparation and growth promotion', 'Pharmacopoeia', ''),
  ('RS-124', 'QC laboratory', 'Microbiology: cultures and identification of isolates', 'Pharmacopoeia', ''),
  ('RS-125', 'Facility and engineering', 'Asset register and equipment identification', 'EU GMP Ch 3', ''),
  ('RS-126', 'Facility and engineering', 'Calibration programme', 'EU GMP Ch 3', ''),
  ('RS-127', 'Facility and engineering', 'Preventive maintenance', 'EU GMP Ch 3', ''),
  ('RS-128', 'Facility and engineering', 'Breakdown maintenance', 'EU GMP Ch 3', ''),
  ('RS-129', 'Facility and engineering', 'Equipment performance and reliability', 'ICH Q10', ''),
  ('RS-130', 'Facility and engineering', 'Commissioning and decommissioning', 'ISPE', ''),
  ('RS-131', 'Facility and engineering', 'Purified water operation and sanitisation', 'Pharmacopoeia', ''),
  ('RS-132', 'Facility and engineering', 'HVAC operation, filter changes and pressure differences', 'EU GMP Ch 3', ''),
  ('RS-133', 'Facility and engineering', 'Compressed air and other process gases', 'ISO 8573-1', ''),
  ('RS-134', 'Facility and engineering', 'Cleanroom monitoring', 'Annex 1', ''),
  ('RS-135', 'Facility and engineering', 'Spare parts', 'EU GMP Ch 3', ''),
  ('RS-136', 'Facility and engineering', 'Facility and building maintenance', 'EU GMP Ch 3', ''),
  ('RS-137', 'Facility and engineering', 'Engineering drawings', 'EU GMP Ch 4', ''),
  ('RS-138', 'Facility and engineering', 'Cleaning and disinfection of premises', 'EU GMP Ch 3', ''),
  ('RS-139', 'Facility and engineering', 'Pest control', 'EU GMP Ch 3', ''),
  ('RS-140', 'Facility and engineering', 'Waste management', 'EU GMP Ch 3; NEMA', ''),
  ('RS-141', 'Facility and engineering', 'Tooling and change parts', 'EU GMP Ch 3', ''),
  ('RS-142', 'Facility and engineering', 'Site security and physical access', 'EU GMP Ch 3', ''),
  ('RS-143', 'Training and personnel', 'Induction training', 'EU GMP Ch 2', ''),
  ('RS-144', 'Training and personnel', 'GMP refresher training', 'EU GMP Ch 2', ''),
  ('RS-145', 'Training and personnel', 'SOP training', 'EU GMP Ch 2', ''),
  ('RS-146', 'Training and personnel', 'On-the-job training and practical assessment', 'EU GMP Ch 2', ''),
  ('RS-147', 'Training and personnel', 'Training effectiveness', 'ICH Q10', ''),
  ('RS-148', 'Training and personnel', 'Trainer qualification', 'EU GMP Ch 2', ''),
  ('RS-149', 'Training and personnel', 'Personnel hygiene, medical examination and illness reporting', 'EU GMP Ch 2', ''),
  ('RS-150', 'Training and personnel', 'Gowning and gowning qualification', 'EU GMP Ch 2; Annex 1', ''),
  ('RS-151', 'Training and personnel', 'Visitors and contractors', 'EU GMP Ch 2', ''),
  ('RS-152', 'Training and personnel', 'Job descriptions and delegation', 'EU GMP Ch 2', ''),
  ('RS-153', 'Sterile products', 'Contamination control strategy', 'Annex 1 §2', 'sterile'),
  ('RS-154', 'Sterile products', 'Aseptic process simulation (media fills)', 'Annex 1 §9', 'sterile'),
  ('RS-155', 'Sterile products', 'Sterilisation and depyrogenation', 'Annex 1 §8', 'sterile'),
  ('RS-156', 'Sterile products', 'Sterilising filter integrity testing', 'Annex 1 §8', 'sterile'),
  ('RS-157', 'Sterile products', 'Container closure integrity', 'Annex 1 §8', 'sterile'),
  ('RS-158', 'Sterile products', '100% visual inspection of parenterals', 'Annex 1 §8', 'sterile'),
  ('RS-159', 'Sterile products', 'Aseptic gowning qualification', 'Annex 1 §7', 'sterile'),
  ('RS-160', 'Sterile products', 'Cleanroom disinfection with sporicides', 'Annex 1 §6', 'sterile'),
  ('RS-161', 'QMS and regulatory', 'Data integrity incidents: reporting, investigation and impact assessment', 'PIC/S PI 041; MHRA GxP data integrity guidance', ''),
  ('RS-162', 'Warehouse and sales', 'Material master data: creation, approval and change', 'EU GMP Ch 4, Ch 5', ''),
  ('RS-163', 'Training and personnel', 'Training records and certificates', 'EU GMP Ch 2, Ch 4', '');

INSERT INTO platform.sop_department (code, name) VALUES
  ('QA', 'Quality assurance'),
  ('VA', 'Validation'),
  ('QC', 'Quality control laboratory'),
  ('PR', 'Production'),
  ('WH', 'Warehouse and distribution'),
  ('EN', 'Engineering and maintenance'),
  ('HR', 'HR and training'),
  ('RA', 'Regulatory affairs'),
  ('IT', 'IT and computerised systems'),
  ('HS', 'Health, safety and environment');

INSERT INTO platform.sop_title (code, title, basis, requirement_code, owner_code, shared_codes, site_wide) VALUES
  ('QA-001', 'Quality manual and quality policy', 'ICH Q10; EU GMP Ch 1', 'RS-001', 'QA', ARRAY[]::text[], false),
  ('QA-002', 'Site master file', 'PIC/S; WHO; PPB', 'RS-002', 'QA', ARRAY[]::text[], false),
  ('QA-003', 'Preparation, review, approval and control of SOPs', 'EU GMP Ch 4', 'RS-015', 'QA', ARRAY[]::text[], true),
  ('QA-004', 'Good documentation practice', 'EU GMP Ch 4', 'RS-016', 'QA', ARRAY[]::text[], true),
  ('QA-005', 'Document numbering and templates', 'EU GMP Ch 4', 'RS-017', 'QA', ARRAY[]::text[], false),
  ('QA-006', 'Specifications for materials and products', 'EU GMP Ch 4', 'RS-018', 'QA', ARRAY['QC','WH','RA']::text[], false),
  ('QA-007', 'Master batch records', 'EU GMP Ch 4', 'RS-020', 'QA', ARRAY['PR','QC','RA']::text[], false),
  ('QA-008', 'Issuance and reconciliation of controlled records', 'EU GMP Ch 4', 'RS-021', 'QA', ARRAY['PR','QC','WH','EN']::text[], false),
  ('QA-009', 'Logbook management', 'EU GMP Ch 4', 'RS-022', 'QA', ARRAY['PR','QC','WH','EN']::text[], false),
  ('QA-010', 'Archiving of documents', 'EU GMP Ch 4', 'RS-024', 'QA', ARRAY[]::text[], true),
  ('QA-011', 'Record retention and destruction', 'EU GMP Ch 4', 'RS-011', 'QA', ARRAY[]::text[], true),
  ('QA-012', 'Artwork and label design, approval and change', 'EU GMP Ch 5', 'RS-025', 'QA', ARRAY['RA','WH','PR']::text[], false),
  ('QA-013', 'Data integrity policy (ALCOA+)', 'PIC/S PI 041', 'RS-013', 'QA', ARRAY[]::text[], true),
  ('QA-014', 'Data integrity incidents: reporting, investigation and impact assessment', 'PIC/S PI 041; MHRA GxP data integrity guidance', 'RS-161', 'QA', ARRAY[]::text[], true),
  ('QA-015', 'Deviation management', 'EU GMP Ch 1', 'RS-026', 'QA', ARRAY[]::text[], true),
  ('QA-016', 'Root cause analysis', 'ICH Q10', 'RS-027', 'QA', ARRAY[]::text[], true),
  ('QA-017', 'CAPA', 'ICH Q10', 'RS-028', 'QA', ARRAY[]::text[], true),
  ('QA-018', 'Change control', 'ICH Q10; Annex 15', 'RS-029', 'QA', ARRAY[]::text[], true),
  ('QA-019', 'Quality risk management', 'ICH Q9(R1)', 'RS-030', 'QA', ARRAY[]::text[], true),
  ('QA-020', 'Nitrosamine risk assessment', 'WHO; EMA; FDA', 'RS-031', 'QA', ARRAY[]::text[], false),
  ('QA-021', 'Elemental impurities risk assessment', 'ICH Q3D', 'RS-032', 'QA', ARRAY[]::text[], false),
  ('QA-022', 'Cross-contamination risk in shared facilities', 'EU GMP Ch 3, 5', 'RS-033', 'QA', ARRAY['PR','EN','VA']::text[], false),
  ('QA-023', 'Self-inspection', 'EU GMP Ch 9', 'RS-034', 'QA', ARRAY[]::text[], true),
  ('QA-024', 'Supplier audits', 'EU GMP Ch 5', 'RS-035', 'QA', ARRAY['WH','QC']::text[], false),
  ('QA-025', 'Supplier qualification and approved supplier list', 'EU GMP Ch 5', 'RS-064', 'QA', ARRAY['WH','QC','EN']::text[], false),
  ('QA-026', 'Quality (technical) agreements', 'EU GMP Ch 7', 'RS-046', 'QA', ARRAY['QC','WH','RA']::text[], false),
  ('QA-027', 'Outsourced activities', 'EU GMP Ch 7', 'RS-047', 'QA', ARRAY['QC','WH','EN']::text[], false),
  ('QA-028', 'Batch numbering and expiry date assignment', 'EU GMP Ch 4', 'RS-049', 'QA', ARRAY['PR','WH']::text[], false),
  ('QA-029', 'Batch record review and batch release', 'EU GMP Ch 1; Annex 16', 'RS-050', 'QA', ARRAY['PR','QC','WH']::text[], false),
  ('QA-030', 'Release and rejection of materials', 'EU GMP Ch 5', 'RS-071', 'QA', ARRAY['QC','WH']::text[], false),
  ('QA-031', 'Market complaints', 'EU GMP Ch 8', 'RS-037', 'QA', ARRAY['QC','PR','WH','RA']::text[], false),
  ('QA-032', 'Suspected falsified products', 'WHO; PPB', 'RS-038', 'QA', ARRAY['WH','RA']::text[], false),
  ('QA-033', 'Returned goods', 'WHO GDP', 'RS-039', 'QA', ARRAY['WH']::text[], false),
  ('QA-034', 'Recall and mock recall', 'EU GMP Ch 8', 'RS-040', 'QA', ARRAY['WH','RA']::text[], false),
  ('QA-035', 'Product quality review', 'EU GMP Ch 1', 'RS-044', 'QA', ARRAY['QC','PR','VA','RA']::text[], false),
  ('QA-036', 'Management review', 'ICH Q10', 'RS-045', 'QA', ARRAY['HEADS']::text[], false),
  ('QA-037', 'Lessons learned', 'ICH Q10', 'RS-048', 'QA', ARRAY[]::text[], true),
  ('QA-038', 'QA on-line inspection and AQL of finished packs', 'EU GMP Ch 5', 'RS-098', 'QA', ARRAY['PR']::text[], false),
  ('QA-039', 'Certification of batches by the authorised person before release', 'Annex 16; PPB', 'RS-050', 'QA', ARRAY[]::text[], false),
  ('QA-040', 'Escalation of quality issues to senior management', 'ICH Q10', NULL, 'QA', ARRAY[]::text[], true),
  ('VA-001', 'Validation master plan', 'Annex 15', 'RS-051', 'VA', ARRAY[]::text[], false),
  ('VA-002', 'Process validation and continued process verification', 'Annex 15', 'RS-052', 'VA', ARRAY['PR','QC']::text[], false),
  ('VA-003', 'Packaging validation', 'Annex 15', 'RS-053', 'VA', ARRAY['PR']::text[], false),
  ('VA-004', 'Cleaning validation and verification', 'Annex 15 §10', 'RS-054', 'VA', ARRAY['PR','QC']::text[], false),
  ('VA-005', 'Hold-time studies', 'WHO TRS 992 Annex 4', 'RS-055', 'VA', ARRAY['PR','QC']::text[], false),
  ('VA-006', 'Technology transfer and new product introduction', 'WHO TRS 961 Annex 7', 'RS-056', 'VA', ARRAY['PR','QC','RA']::text[], false),
  ('VA-007', 'Analytical method validation, verification and transfer', 'ICH Q2(R2), Q14', 'RS-057', 'VA', ARRAY['QC']::text[], false),
  ('VA-008', 'Temperature mapping of stores and vehicles', 'WHO TRS 961 Annex 9', 'RS-058', 'VA', ARRAY['WH','EN','QC']::text[], false),
  ('VA-009', 'Transport validation', 'WHO GDP', 'RS-059', 'VA', ARRAY['WH']::text[], false),
  ('VA-010', 'Equipment qualification', 'Annex 15', 'RS-060', 'VA', ARRAY['EN','PR','QC']::text[], false),
  ('VA-011', 'Utility qualification', 'Annex 15', 'RS-061', 'VA', ARRAY['EN']::text[], false),
  ('VA-012', 'Computerised system validation', 'Annex 11; GAMP 5', 'RS-062', 'VA', ARRAY['IT','QC']::text[], false),
  ('VA-013', 'Periodic review of systems and equipment', 'Annex 11 §11; Annex 15', 'RS-063', 'VA', ARRAY['IT','EN']::text[], false),
  ('VA-014', 'User requirement specifications', 'Annex 15 §3', 'RS-060', 'VA', ARRAY['EN','IT','PR','QC']::text[], false),
  ('VA-015', 'Preparation and approval of validation protocols and reports', 'Annex 15', 'RS-051', 'VA', ARRAY[]::text[], false),
  ('QC-001', 'Sample receipt and registration', 'EU GMP Ch 6', 'RS-104', 'QC', ARRAY['WH','PR']::text[], false),
  ('QC-002', 'Testing of materials and products', 'EU GMP Ch 6', 'RS-105', 'QC', ARRAY[]::text[], false),
  ('QC-003', 'Review and approval of analytical data', 'EU GMP Ch 6', 'RS-106', 'QC', ARRAY[]::text[], false),
  ('QC-004', 'Chromatography integration rules and manual integration', 'PIC/S PI 041', 'RS-107', 'QC', ARRAY[]::text[], false),
  ('QC-005', 'Analytical test procedures', 'EU GMP Ch 6', 'RS-019', 'QC', ARRAY[]::text[], false),
  ('QC-006', 'Certificates of analysis', 'EU GMP Ch 6', 'RS-117', 'QC', ARRAY[]::text[], false),
  ('QC-007', 'OOS investigation', 'FDA OOS guidance; MHRA', 'RS-108', 'QC', ARRAY['QA','PR']::text[], false),
  ('QC-008', 'OOT investigation', 'MHRA', 'RS-109', 'QC', ARRAY['QA']::text[], false),
  ('QC-009', 'Laboratory incidents', 'MHRA', 'RS-110', 'QC', ARRAY[]::text[], false),
  ('QC-010', 'Stability programme', 'ICH Q1A(R2), Q1E', 'RS-111', 'QC', ARRAY['QA','RA']::text[], false),
  ('QC-011', 'Stability chamber qualification and monitoring', 'Annex 15', 'RS-112', 'QC', ARRAY[]::text[], false),
  ('QC-012', 'Primary and working reference standards', 'EU GMP Ch 6', 'RS-113', 'QC', ARRAY[]::text[], false),
  ('QC-013', 'Reagents and volumetric solutions', 'EU GMP Ch 6', 'RS-114', 'QC', ARRAY[]::text[], false),
  ('QC-014', 'Laboratory glassware', 'EU GMP Ch 6', 'RS-115', 'QC', ARRAY[]::text[], false),
  ('QC-015', 'Retention samples', 'Annex 19', 'RS-116', 'QC', ARRAY['QA','WH']::text[], false),
  ('QC-016', 'Laboratory instrument qualification and calibration', 'USP general chapter 1058', 'RS-118', 'QC', ARRAY['VA','EN']::text[], false),
  ('QC-017', 'Water testing', 'Pharmacopoeia', 'RS-119', 'QC', ARRAY['EN','PR']::text[], false),
  ('QC-018', 'Environmental monitoring', 'Annex 1', 'RS-120', 'QC', ARRAY['PR','EN']::text[], false),
  ('QC-019', 'Analyst qualification', 'EU GMP Ch 6', 'RS-121', 'QC', ARRAY[]::text[], false),
  ('QC-020', 'Contract laboratory testing', 'EU GMP Ch 7', 'RS-122', 'QC', ARRAY['QA']::text[], false),
  ('QC-021', 'Microbiology: media preparation and growth promotion', 'Pharmacopoeia', 'RS-123', 'QC', ARRAY[]::text[], false),
  ('QC-022', 'Microbiology: cultures and identification of isolates', 'Pharmacopoeia', 'RS-124', 'QC', ARRAY[]::text[], false),
  ('QC-023', 'Operation, calibration and cleaning of the high-performance liquid chromatograph (HPLC)', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-024', 'Operation, calibration and cleaning of the gas chromatograph (GC)', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-025', 'Operation, calibration and cleaning of the UV-visible spectrophotometer', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-026', 'Operation, calibration and cleaning of the FTIR spectrophotometer', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-027', 'Operation, calibration and cleaning of the dissolution test apparatus', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-028', 'Operation, calibration and cleaning of the disintegration tester', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-029', 'Operation, calibration and cleaning of the friability tester', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-030', 'Operation, calibration and cleaning of the tablet hardness tester', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-031', 'Operation, calibration and cleaning of the Karl Fischer titrator', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-032', 'Operation, calibration and cleaning of the potentiometric autotitrator', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-033', 'Operation, calibration and cleaning of the pH meter', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-034', 'Operation, calibration and cleaning of the conductivity meter', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-035', 'Operation, calibration and cleaning of the analytical and micro balances', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-036', 'Operation, calibration and cleaning of the melting point apparatus', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-037', 'Operation, calibration and cleaning of the polarimeter', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-038', 'Operation, calibration and cleaning of the total organic carbon (TOC) analyser', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-039', 'Operation, calibration and cleaning of the refractometer', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-040', 'Operation, calibration and cleaning of the viscometer', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-041', 'Operation, calibration and cleaning of the hot air oven and muffle furnace', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-042', 'Operation, calibration and cleaning of the fume hood', 'USP general chapter 1058; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-043', 'Operation, calibration and cleaning of the autoclave (microbiology)', 'Pharmacopoeia; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-044', 'Operation, calibration and cleaning of the laminar air flow and biosafety cabinet', 'Pharmacopoeia; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-045', 'Operation, calibration and cleaning of the incubators', 'Pharmacopoeia; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-046', 'Operation, calibration and cleaning of the colony counter', 'Pharmacopoeia; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-047', 'Operation, calibration and cleaning of the microscope', 'Pharmacopoeia; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-048', 'Operation, calibration and cleaning of the particle counter (portable)', 'Pharmacopoeia; EU GMP Ch 6', 'RS-118', 'QC', ARRAY[]::text[], false),
  ('QC-049', 'Preparation and standardisation of volumetric solutions', 'Pharmacopoeia', 'RS-114', 'QC', ARRAY[]::text[], false),
  ('QC-050', 'Handling of laboratory waste and spent solvents', 'EU GMP Ch 3', NULL, 'QC', ARRAY[]::text[], false),
  ('PR-001', 'Production planning and campaigns', 'EU GMP Ch 5', 'RS-089', 'PR', ARRAY[]::text[], false),
  ('PR-002', 'Entry to production areas and personnel flow', 'EU GMP Ch 3', 'RS-101', 'PR', ARRAY['QC','WH','EN','QA']::text[], false),
  ('PR-003', 'Line clearance', 'EU GMP Ch 5', 'RS-090', 'PR', ARRAY['QA']::text[], false),
  ('PR-004', 'Cleaning and status labelling of rooms and equipment', 'EU GMP Ch 5', 'RS-091', 'PR', ARRAY['QA','EN','QC']::text[], false),
  ('PR-005', 'Batch record execution', 'EU GMP Ch 4', 'RS-095', 'PR', ARRAY['QA','QC']::text[], false),
  ('PR-006', 'In-process controls', 'EU GMP Ch 5', 'RS-094', 'PR', ARRAY['QC','QA']::text[], false),
  ('PR-007', 'Yields and reconciliation', 'EU GMP Ch 5', 'RS-096', 'PR', ARRAY['QA','WH']::text[], false),
  ('PR-008', 'Bulk and intermediate hold times', 'WHO TRS 992', 'RS-100', 'PR', ARRAY['QC','VA']::text[], false),
  ('PR-009', 'Rework, reprocessing and recovery', 'EU GMP Ch 5; ICH Q7', 'RS-099', 'PR', ARRAY['QA','QC']::text[], false),
  ('PR-010', 'Coding and overprinting checks on packs', 'EU GMP Ch 5', 'RS-097', 'PR', ARRAY['QA','WH']::text[], false),
  ('PR-011', 'Equipment and room logbooks', 'EU GMP Ch 4', 'RS-103', 'PR', ARRAY['EN','QC','QA']::text[], false),
  ('PR-012', 'Production waste', 'EU GMP Ch 3', 'RS-102', 'PR', ARRAY['EN','HS']::text[], false),
  ('PR-013', 'Operation of the vibro sifter', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-014', 'Operation of the rapid mixer granulator', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-015', 'Operation of the fluid bed dryer', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-016', 'Operation of the multimill or cone mill', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-017', 'Operation of the octagonal or bin blender', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-018', 'Operation of the tablet compression machine', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-019', 'Operation of the tablet deduster and metal detector', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-020', 'Operation of the tablet coating pan', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-021', 'Operation of the capsule filling machine', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-022', 'Operation of the capsule polishing and sorting machine', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-023', 'Operation of the blister packing machine', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-024', 'Operation of the strip packing machine', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-025', 'Operation of the cartoning machine', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-026', 'Operation of the checkweigher', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-027', 'Operation of the batch coding printer (inkjet or laser)', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-028', 'Operation of the shrink wrapping and case sealing machine', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-029', 'Operation of the liquid manufacturing vessel and filling line (if liquids are made)', 'EU GMP Ch 3, Ch 4', 'RS-092', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-030', 'Cleaning of the vibro sifter', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-031', 'Cleaning of the rapid mixer granulator', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-032', 'Cleaning of the fluid bed dryer', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-033', 'Cleaning of the multimill or cone mill', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-034', 'Cleaning of the octagonal or bin blender', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-035', 'Cleaning of the tablet compression machine', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-036', 'Cleaning of the tablet deduster and metal detector', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-037', 'Cleaning of the tablet coating pan', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-038', 'Cleaning of the capsule filling machine', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-039', 'Cleaning of the capsule polishing and sorting machine', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-040', 'Cleaning of the blister packing machine', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-041', 'Cleaning of the strip packing machine', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-042', 'Cleaning of the cartoning machine', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-043', 'Cleaning of the checkweigher', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-044', 'Cleaning of the batch coding printer (inkjet or laser)', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-045', 'Cleaning of the shrink wrapping and case sealing machine', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-046', 'Cleaning of the liquid manufacturing vessel and filling line (if liquids are made)', 'EU GMP Ch 5; Annex 15', 'RS-093', 'PR', ARRAY['EN','QA','VA']::text[], false),
  ('PR-047', 'Status labelling of materials and in-process containers', 'EU GMP Ch 5', 'RS-091', 'PR', ARRAY['WH','QC']::text[], false),
  ('PR-048', 'Reconciliation of printed packaging materials on the line', 'EU GMP Ch 5', 'RS-078', 'PR', ARRAY['WH','QA']::text[], false),
  ('PR-049', 'Handling of rejects and line samples', 'EU GMP Ch 5', NULL, 'PR', ARRAY['QA','QC']::text[], false),
  ('WH-001', 'Receipt of starting materials', 'EU GMP Ch 5', 'RS-065', 'WH', ARRAY[]::text[], false),
  ('WH-002', 'Receipt of packaging materials', 'EU GMP Ch 5', 'RS-066', 'WH', ARRAY[]::text[], false),
  ('WH-003', 'Status labelling and quarantine', 'EU GMP Ch 5', 'RS-067', 'WH', ARRAY['QC','QA','PR']::text[], false),
  ('WH-004', 'Sampling of starting materials', 'Annex 8', 'RS-068', 'WH', ARRAY['QC']::text[], false),
  ('WH-005', 'Sampling of packaging materials', 'ISO 2859-1', 'RS-069', 'WH', ARRAY['QC']::text[], false),
  ('WH-006', 'Sampling booth operation and cleaning', 'EU GMP Ch 3', 'RS-070', 'WH', ARRAY['QC','EN']::text[], false),
  ('WH-007', 'Retesting of materials', 'ICH Q7', 'RS-072', 'WH', ARRAY[]::text[], false),
  ('WH-008', 'Storage conditions and monitoring', 'WHO GDP', 'RS-073', 'WH', ARRAY['QA','EN']::text[], false),
  ('WH-009', 'First-expiry-first-out and stock rotation', 'WHO GDP', 'RS-074', 'WH', ARRAY[]::text[], false),
  ('WH-010', 'Cycle counts and stock reconciliation', 'WHO GDP', 'RS-075', 'WH', ARRAY[]::text[], false),
  ('WH-011', 'Spillages and damaged goods', 'WHO GDP', 'RS-076', 'WH', ARRAY['HS']::text[], false),
  ('WH-012', 'Pallet and storage area hygiene', 'WHO GDP', 'RS-087', 'WH', ARRAY[]::text[], false),
  ('WH-013', 'Material master data: creation, approval and change', 'EU GMP Ch 4, Ch 5', 'RS-162', 'WH', ARRAY['QC','QA','IT']::text[], false),
  ('WH-014', 'Dispensing', 'EU GMP Ch 5', 'RS-077', 'WH', ARRAY['PR','QA']::text[], false),
  ('WH-015', 'Issue, return and reconciliation of printed packaging', 'EU GMP Ch 5', 'RS-078', 'WH', ARRAY['PR','QA']::text[], false),
  ('WH-016', 'Finished goods receipt and storage', 'EU GMP Ch 5', 'RS-079', 'WH', ARRAY[]::text[], false),
  ('WH-017', 'Customer qualification and licence check', 'WHO GDP', 'RS-080', 'WH', ARRAY[]::text[], false),
  ('WH-018', 'Order processing and invoicing', 'Company policy', 'RS-081', 'WH', ARRAY[]::text[], false),
  ('WH-019', 'Dispatch, transport and cold chain', 'WHO GDP', 'RS-082', 'WH', ARRAY['QA']::text[], false),
  ('WH-020', 'Third-party logistics providers', 'WHO GDP', 'RS-088', 'WH', ARRAY[]::text[], false),
  ('WH-021', 'Customer returns', 'WHO GDP', 'RS-083', 'WH', ARRAY['QA']::text[], false),
  ('WH-022', 'Rejected materials and destruction', 'EU GMP Ch 5', 'RS-084', 'WH', ARRAY['QA','HS','EN']::text[], false),
  ('WH-023', 'Controlled substances', 'Narcotic Drugs and Psychotropic Substances (Control) Act; PPB', 'RS-085', 'WH', ARRAY['QA','PR','QC','RA']::text[], false),
  ('WH-024', 'Serialisation and track and trace', 'PPB (to confirm)', 'RS-086', 'WH', ARRAY['PR','IT','RA']::text[], false),
  ('WH-025', 'Daily verification of warehouse and dispensing balances', 'EU GMP Ch 3', 'RS-126', 'WH', ARRAY['PR','QC','EN']::text[], false),
  ('WH-026', 'Operation of forklifts and pallet trucks', 'Company safety policy', NULL, 'WH', ARRAY[]::text[], false),
  ('WH-027', 'Cold room and refrigerator operation and alarm response', 'WHO GDP', 'RS-073', 'WH', ARRAY['EN','QA']::text[], false),
  ('WH-028', 'Use and download of temperature data loggers in transit', 'WHO GDP', 'RS-082', 'WH', ARRAY[]::text[], false),
  ('WH-029', 'Handling of hazardous and flammable materials in stores', 'EU GMP Ch 3', NULL, 'WH', ARRAY['HS','QC']::text[], false),
  ('EN-001', 'Asset register and equipment identification', 'EU GMP Ch 3', 'RS-125', 'EN', ARRAY[]::text[], false),
  ('EN-002', 'Calibration programme', 'EU GMP Ch 3', 'RS-126', 'EN', ARRAY['QC','PR','WH']::text[], false),
  ('EN-003', 'Preventive maintenance', 'EU GMP Ch 3', 'RS-127', 'EN', ARRAY['PR','QC']::text[], false),
  ('EN-004', 'Breakdown maintenance', 'EU GMP Ch 3', 'RS-128', 'EN', ARRAY['PR','QA']::text[], false),
  ('EN-005', 'Equipment performance and reliability', 'ICH Q10', 'RS-129', 'EN', ARRAY[]::text[], false),
  ('EN-006', 'Commissioning and decommissioning', 'ISPE', 'RS-130', 'EN', ARRAY[]::text[], false),
  ('EN-007', 'Purified water operation and sanitisation', 'Pharmacopoeia', 'RS-131', 'EN', ARRAY['QC','PR']::text[], false),
  ('EN-008', 'HVAC operation, filter changes and pressure differences', 'EU GMP Ch 3', 'RS-132', 'EN', ARRAY['PR','QC']::text[], false),
  ('EN-009', 'Compressed air and other process gases', 'ISO 8573-1', 'RS-133', 'EN', ARRAY['PR','QC']::text[], false),
  ('EN-010', 'Cleanroom monitoring', 'Annex 1', 'RS-134', 'EN', ARRAY['QC','PR']::text[], false),
  ('EN-011', 'Spare parts', 'EU GMP Ch 3', 'RS-135', 'EN', ARRAY[]::text[], false),
  ('EN-012', 'Facility and building maintenance', 'EU GMP Ch 3', 'RS-136', 'EN', ARRAY[]::text[], false),
  ('EN-013', 'Engineering drawings', 'EU GMP Ch 4', 'RS-137', 'EN', ARRAY[]::text[], false),
  ('EN-014', 'Cleaning and disinfection of premises', 'EU GMP Ch 3', 'RS-138', 'EN', ARRAY['PR','QC','WH']::text[], false),
  ('EN-015', 'Pest control', 'EU GMP Ch 3', 'RS-139', 'EN', ARRAY['WH','QA']::text[], false),
  ('EN-016', 'Waste management', 'EU GMP Ch 3; NEMA', 'RS-140', 'EN', ARRAY[]::text[], true),
  ('EN-017', 'Tooling and change parts', 'EU GMP Ch 3', 'RS-141', 'EN', ARRAY['PR']::text[], false),
  ('EN-018', 'Site security and physical access', 'EU GMP Ch 3', 'RS-142', 'EN', ARRAY[]::text[], true),
  ('EN-019', 'Operation and maintenance of the purified water generation system (RO and EDI)', 'EU GMP Ch 3', 'RS-136', 'EN', ARRAY[]::text[], false),
  ('EN-020', 'Operation and maintenance of the air handling units', 'EU GMP Ch 3', 'RS-136', 'EN', ARRAY[]::text[], false),
  ('EN-021', 'Operation and maintenance of the dust collectors', 'EU GMP Ch 3', 'RS-136', 'EN', ARRAY[]::text[], false),
  ('EN-022', 'Operation and maintenance of the air compressors and dryers', 'EU GMP Ch 3', 'RS-136', 'EN', ARRAY[]::text[], false),
  ('EN-023', 'Operation and maintenance of the boiler or steam generator', 'EU GMP Ch 3', 'RS-136', 'EN', ARRAY[]::text[], false),
  ('EN-024', 'Operation and maintenance of the chillers and cooling towers', 'EU GMP Ch 3', 'RS-136', 'EN', ARRAY[]::text[], false),
  ('EN-025', 'Operation and maintenance of the diesel generator', 'EU GMP Ch 3', 'RS-136', 'EN', ARRAY[]::text[], false),
  ('EN-026', 'Operation and maintenance of the effluent treatment plant', 'EU GMP Ch 3', 'RS-136', 'EN', ARRAY[]::text[], false),
  ('EN-027', 'Sanitisation of the purified water distribution loop', 'Pharmacopoeia', 'RS-131', 'EN', ARRAY[]::text[], false),
  ('EN-028', 'HEPA filter integrity testing', 'Annex 1; ISO 14644-3', 'RS-134', 'EN', ARRAY['VA','QC']::text[], false),
  ('EN-029', 'Pressure differential monitoring and alarm response', 'EU GMP Ch 3', 'RS-132', 'EN', ARRAY['PR','QC']::text[], false),
  ('EN-030', 'Work permits and hot work in GMP areas', 'Company safety policy', NULL, 'EN', ARRAY['HS','PR']::text[], false),
  ('HR-001', 'Organisation chart and key personnel', 'EU GMP Ch 2', 'RS-003', 'HR', ARRAY[]::text[], true),
  ('HR-002', 'Job descriptions and delegation', 'EU GMP Ch 2', 'RS-152', 'HR', ARRAY[]::text[], true),
  ('HR-003', 'Induction training', 'EU GMP Ch 2', 'RS-143', 'HR', ARRAY[]::text[], true),
  ('HR-004', 'GMP refresher training', 'EU GMP Ch 2', 'RS-144', 'HR', ARRAY[]::text[], true),
  ('HR-005', 'SOP training', 'EU GMP Ch 2', 'RS-145', 'HR', ARRAY[]::text[], true),
  ('HR-006', 'On-the-job training and practical assessment', 'EU GMP Ch 2', 'RS-146', 'HR', ARRAY[]::text[], true),
  ('HR-007', 'Training effectiveness', 'ICH Q10', 'RS-147', 'HR', ARRAY['HEADS']::text[], false),
  ('HR-008', 'Trainer qualification', 'EU GMP Ch 2', 'RS-148', 'HR', ARRAY['HEADS']::text[], false),
  ('HR-009', 'Training records and certificates', 'EU GMP Ch 2, Ch 4', 'RS-163', 'HR', ARRAY[]::text[], true),
  ('HR-010', 'Personnel hygiene, medical examination and illness reporting', 'EU GMP Ch 2', 'RS-149', 'HR', ARRAY[]::text[], true),
  ('HR-011', 'Gowning and gowning qualification', 'EU GMP Ch 2; Annex 1', 'RS-150', 'HR', ARRAY['PR','QC','WH','EN']::text[], false),
  ('HR-012', 'Visitors and contractors', 'EU GMP Ch 2', 'RS-151', 'HR', ARRAY[]::text[], true),
  ('HR-013', 'Recruitment, qualification and competence of new staff', 'EU GMP Ch 2', NULL, 'HR', ARRAY[]::text[], false),
  ('HR-014', 'Annual medical examination of production and QC staff', 'EU GMP Ch 2', 'RS-149', 'HR', ARRAY['PR','QC']::text[], false),
  ('RA-001', 'Product registrations, renewals and variations', 'PPB', 'RS-043', 'RA', ARRAY['QA','QC']::text[], false),
  ('RA-002', 'Notifications to PPB', 'PPB', 'RS-041', 'RA', ARRAY['QA']::text[], false),
  ('RA-003', 'Pharmacovigilance', 'PPB guidelines', 'RS-042', 'RA', ARRAY['QA']::text[], false),
  ('RA-004', 'Regulatory and client inspections', 'PPB', 'RS-036', 'RA', ARRAY[]::text[], true),
  ('RA-005', 'Preparation of product dossiers (CTD) for registration', 'PPB; ICH M4', 'RS-043', 'RA', ARRAY['QC','PR','VA']::text[], false),
  ('RA-006', 'Review and approval of product information and leaflets', 'PPB', 'RS-043', 'RA', ARRAY['QA','WH']::text[], false),
  ('RA-007', 'Handling of regulatory commitments and inspection findings', 'PPB', 'RS-036', 'RA', ARRAY['QA']::text[], false),
  ('IT-001', 'User access management and access review', 'Annex 11 §12', 'RS-004', 'IT', ARRAY[]::text[], true),
  ('IT-002', 'Passwords, MFA and account security', 'Annex 11 §12', 'RS-005', 'IT', ARRAY[]::text[], true),
  ('IT-003', 'Electronic signatures', '21 CFR Part 11; Annex 11 §14', 'RS-006', 'IT', ARRAY[]::text[], true),
  ('IT-004', 'Audit trail and audit trail review', 'Annex 11 §9', 'RS-007', 'IT', ARRAY['QA','QC']::text[], false),
  ('IT-005', 'Backup, restore and archive', 'Annex 11 §7, §17', 'RS-008', 'IT', ARRAY['QC','EN']::text[], false),
  ('IT-006', 'Business continuity and disaster recovery', 'Annex 11 §16', 'RS-009', 'IT', ARRAY['HEADS']::text[], false),
  ('IT-007', 'IT security incidents and personal data breaches', 'Kenya DPA 2019', 'RS-010', 'IT', ARRAY[]::text[], true),
  ('IT-008', 'Data protection and privacy', 'Kenya DPA 2019', 'RS-012', 'IT', ARRAY[]::text[], true),
  ('IT-009', 'Use of the system and data entry', 'Annex 11', 'RS-014', 'IT', ARRAY[]::text[], true),
  ('IT-010', 'Digitising paper records and true copies', 'Annex 11', 'RS-023', 'IT', ARRAY['QA','QC','PR']::text[], false),
  ('IT-011', 'Computerised system inventory and classification', 'Annex 11; GAMP 5', 'RS-062', 'IT', ARRAY['VA','QA']::text[], false),
  ('IT-012', 'IT change and configuration management', 'Annex 11 §10', 'RS-029', 'IT', ARRAY['QA','VA']::text[], false),
  ('IT-013', 'Time synchronisation of computerised systems', 'Annex 11 §9', NULL, 'IT', ARRAY['QC','EN']::text[], false),
  ('IT-014', 'Antivirus, patching and network security', 'Annex 11 §12', NULL, 'IT', ARRAY[]::text[], false),
  ('HS-001', 'Emergency response and evacuation', 'OSHA 2007 (Kenya)', NULL, 'HS', ARRAY[]::text[], true),
  ('HS-002', 'Fire prevention and fire-fighting equipment', 'Fire Risk Reduction Rules 2007 (Kenya)', NULL, 'HS', ARRAY[]::text[], true),
  ('HS-003', 'Personal protective equipment', 'OSHA 2007 (Kenya)', NULL, 'HS', ARRAY[]::text[], true),
  ('HS-004', 'Chemical handling and material safety data sheets', 'OSHA 2007 (Kenya)', NULL, 'HS', ARRAY['QC','WH','PR','EN']::text[], false),
  ('HS-005', 'Lockout and tagout of equipment', 'OSHA 2007 (Kenya)', NULL, 'HS', ARRAY['EN','PR']::text[], false),
  ('HS-006', 'Accident and near-miss reporting', 'OSHA 2007 (Kenya)', NULL, 'HS', ARRAY[]::text[], true),
  ('HS-007', 'Occupational exposure to potent compounds', 'EU GMP Ch 3; OSHA 2007', NULL, 'HS', ARRAY['PR','QC','WH']::text[], false),
  ('HS-008', 'Environmental monitoring of emissions and effluent', 'EMCA 1999; NEMA', 'RS-140', 'HS', ARRAY['EN']::text[], false),
  ('ST-001', 'Contamination control strategy', 'Annex 1 §2', 'RS-153', 'PR', ARRAY['QA','QC','PR','EN']::text[], false),
  ('ST-002', 'Aseptic process simulation (media fills)', 'Annex 1 §9', 'RS-154', 'PR', ARRAY['PR','QC','QA']::text[], false),
  ('ST-003', 'Sterilisation and depyrogenation', 'Annex 1 §8', 'RS-155', 'PR', ARRAY['PR','VA','EN']::text[], false),
  ('ST-004', 'Sterilising filter integrity testing', 'Annex 1 §8', 'RS-156', 'PR', ARRAY['PR','QC']::text[], false),
  ('ST-005', 'Container closure integrity', 'Annex 1 §8', 'RS-157', 'QC', ARRAY['QC','VA']::text[], false),
  ('ST-006', '100% visual inspection of parenterals', 'Annex 1 §8', 'RS-158', 'PR', ARRAY['PR','QA']::text[], false),
  ('ST-007', 'Aseptic gowning qualification', 'Annex 1 §7', 'RS-159', 'PR', ARRAY['PR','QC','HR']::text[], false),
  ('ST-008', 'Cleanroom disinfection with sporicides', 'Annex 1 §6', 'RS-160', 'PR', ARRAY['PR','QC','EN']::text[], false),
  ('ST-009', 'Operation of the steam steriliser (autoclave) for production', 'Annex 1 §8', 'RS-155', 'PR', ARRAY[]::text[], false),
  ('ST-010', 'Operation of the depyrogenation tunnel', 'Annex 1 §8', 'RS-155', 'PR', ARRAY[]::text[], false),
  ('ST-011', 'Aseptic interventions and behaviour in grade A and B', 'Annex 1 §7, §8', NULL, 'PR', ARRAY['PR','QA']::text[], false),
  ('ST-012', 'Environmental and personnel monitoring in grade A and B', 'Annex 1 §9', 'RS-120', 'QC', ARRAY['QC','PR']::text[], false),
  ('ST-013', 'Transfer of materials into cleanrooms', 'Annex 1 §4', NULL, 'PR', ARRAY['PR','WH','QC']::text[], false);

INSERT INTO platform.standard_form (code, title, orientation, source, procedure_code, sort) VALUES
  ('dm-1', 'SOP template', 'portrait', 'blank', 'QA-003', 1),
  ('dm-2', 'SOP issuance and retrieval log', 'landscape', 'document', 'QA-003', 2),
  ('dm-3', 'Requisition to copy an SOP', 'portrait', 'blank', 'QA-003', 3),
  ('dm-4', 'SOP master index', 'landscape', 'live', 'QA-003', 4),
  ('dm-5', 'Specimen stamps', 'portrait', 'live', 'QA-003', 5),
  ('cc-1', 'Change control form', 'portrait', 'change', 'QA-018', 6),
  ('cc-2', 'Change control register', 'landscape', 'year', 'QA-018', 7),
  ('cmp-1', 'Market complaint log', 'landscape', 'year', 'QA-031', 8),
  ('cmp-2', 'Complaint receipt acknowledgement', 'portrait', 'complaint', 'QA-031', 9),
  ('rcl-1', 'Recall initiation form', 'portrait', 'recall', 'QA-034', 10),
  ('rcl-2', 'Recall log', 'landscape', 'year', 'QA-034', 11),
  ('rcl-3', 'Customer distribution details', 'landscape', 'recall', 'QA-034', 12),
  ('rcl-4', 'Customer notification form', 'portrait', 'recall', 'QA-034', 13),
  ('rcl-5', 'Recall assessment form for PPB', 'portrait', 'recall', 'QA-034', 14),
  ('dev-1', 'Deviation report', 'portrait', 'deviation', 'QA-015', 15),
  ('dev-2', 'Deviation log', 'landscape', 'month', 'QA-015', 16),
  ('capa-1', 'CAPA form', 'portrait', 'capa', 'QA-017', 17),
  ('capa-2', 'CAPA log', 'landscape', 'year', 'QA-017', 18),
  ('ret-1', 'Goods returned log', 'landscape', 'year', 'QA-033', 19),
  ('si-1', 'Self-inspection form', 'landscape', 'audit', 'QA-023', 20),
  ('qrm-1', 'QRM register', 'landscape', 'year', 'QA-019', 21),
  ('qrm-2', 'FMEA worksheet', 'landscape', 'risk', 'QA-019', 22),
  ('qrm-3', 'QRM document template', 'portrait', 'risk', 'QA-019', 23);
