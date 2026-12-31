-- 0015_quality_records.sql
-- Quality management, second part: change control, complaints, returned
-- product, recalls, audits and inspections, supplier qualification and
-- management review. Each record has a life cycle checked here as well as in
-- the services: who may take each step, what must be complete first, and that
-- a finished record never changes. Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('change.propose',        'quality', 'Propose a change'),
  ('change.assess',         'quality', 'Assess the impact and risk of proposed changes'),
  ('change.approve',        'quality', 'Approve or reject changes and close them after review'),
  ('complaint.record',      'quality', 'Record complaints and returned product'),
  ('complaint.investigate', 'quality', 'Classify and investigate complaints'),
  ('complaint.approve',     'quality', 'Approve complaint investigations and the reply'),
  ('return.decide',         'quality', 'Decide what happens to returned product'),
  ('recall.manage',         'quality', 'Propose recalls and keep the recall contact list'),
  ('recall.approve',        'quality', 'Decide a recall and close it after reconciliation'),
  ('audit.manage',          'quality', 'Plan and conduct audits and record findings'),
  ('audit.respond',         'quality', 'Respond to audit findings assigned to you'),
  ('audit.close',           'quality', 'Close audit findings and audits'),
  ('supplier.manage',       'quality', 'Propose suppliers and keep their qualification file'),
  ('supplier.approve',      'quality', 'Approve, review and disqualify suppliers'),
  ('review.manage',         'quality', 'Prepare management reviews'),
  ('review.approve',        'quality', 'Approve management reviews (senior management)');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('change_proposer', 'Change proposer', 'May propose changes (give it to every GMP role)', ARRAY['change.propose'], 'quality'),
  ('complaint_handler', 'Complaint handler', 'Records complaints and returned product',
     ARRAY['quality.read', 'complaint.record'], 'quality'),
  ('qa_specialist', 'QA specialist', 'Assesses changes, investigates complaints, runs audits, suppliers and reviews',
     ARRAY['quality.read', 'change.assess', 'complaint.investigate', 'return.decide', 'recall.manage', 'audit.manage',
           'audit.respond', 'supplier.manage', 'review.manage', 'capa.manage'], 'quality'),
  ('qa_decision_maker', 'QA decision maker', 'Approves changes, complaints, recalls, audits and suppliers (often the head of QA)',
     ARRAY['quality.read', 'change.approve', 'complaint.approve', 'recall.approve', 'audit.close', 'supplier.approve'],
     'quality'),
  ('auditee', 'Auditee', 'Responds to audit findings assigned to them', ARRAY['quality.read', 'audit.respond'], 'quality'),
  ('senior_management', 'Senior management', 'Approves the management review', ARRAY['quality.read', 'review.approve'],
     'quality');

-- ---- helpers --------------------------------------------------------------------------------
CREATE FUNCTION quality.need(ok boolean, message text, hint text DEFAULT NULL) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  IF NOT coalesce(ok, false) THEN
    RAISE EXCEPTION '%', message USING ERRCODE = 'check_violation', HINT = coalesce(hint, '');
  END IF;
END $$;

-- A signature by the signed-in person, with this meaning, on this record.
CREATE FUNCTION quality.signed(sig uuid, meaning text, tbl text, rec uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM core.e_signature s WHERE s.id = sig AND s.meaning = signed.meaning
                   AND s.signer_user_id = core.current_user_id() AND s.record_table = tbl AND s.record_id = rec::text)
$$;

CREATE FUNCTION quality.filled(t text, n integer DEFAULT 3) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$ SELECT length(btrim(coalesce(t, ''))) >= n $$;

-- CAPAs from complaints, audit findings and management reviews point to their source.
ALTER TABLE quality.capa ADD COLUMN source_id uuid, ADD COLUMN source_ref text;

-- ---- change control ----------------------------------------------------------------------------
CREATE TABLE quality.change_request (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id           uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number              text NOT NULL,
  title               text NOT NULL CHECK (length(btrim(title)) BETWEEN 5 AND 200),
  description         text NOT NULL CHECK (length(btrim(description)) >= 10),
  justification       text NOT NULL CHECK (length(btrim(justification)) >= 10),
  change_type         text NOT NULL CHECK (change_type IN ('process', 'equipment', 'facility', 'document', 'material',
                        'supplier', 'computer_system', 'organisation', 'other')),
  temporary_until     date,
  department_id       uuid REFERENCES core.department (id),
  proposed_by         uuid NOT NULL REFERENCES core.app_user (id),
  proposed_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  status              text NOT NULL DEFAULT 'proposed'
                        CHECK (status IN ('proposed', 'approval', 'implementation', 'review', 'closed', 'rejected')),
  risk                text CHECK (risk IN ('low', 'medium', 'high')),
  impact_assessment   text,
  regulatory_impact   boolean,
  validation_needed   boolean,
  training_needed     boolean,
  documents_affected  text,
  assessed_by         uuid REFERENCES core.app_user (id),
  assessed_at         timestamptz,
  returned_reason     text,
  approved_by         uuid REFERENCES core.app_user (id),
  approved_at         timestamptz,
  approval_signature  uuid REFERENCES core.e_signature (id),
  rejected_reason     text,
  implemented_note    text,
  review_text         text,
  closed_by           uuid REFERENCES core.app_user (id),
  closed_at           timestamptz,
  close_signature     uuid REFERENCES core.e_signature (id),
  updated_at          timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version         integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE TABLE quality.change_action (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  change_id   uuid NOT NULL REFERENCES quality.change_request (id),
  seq         smallint NOT NULL CHECK (seq > 0),
  description text NOT NULL CHECK (length(btrim(description)) >= 5),
  owner_id    uuid NOT NULL REFERENCES core.app_user (id),
  due_date    date NOT NULL,
  status      text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done', 'cancelled')),
  note        text,
  done_at     timestamptz,
  updated_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, change_id, seq)
);

CREATE FUNCTION quality.change_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.proposed_by = me, 'a change is proposed in the proposer''s own name');
    NEW.status := 'proposed'; NEW.proposed_at := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status NOT IN ('closed', 'rejected'), 'a finished change stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.proposed_by = OLD.proposed_by AND NEW.proposed_at = OLD.proposed_at
    AND (OLD.status = 'proposed' OR (NEW.description = OLD.description AND NEW.justification = OLD.justification
         AND NEW.change_type = OLD.change_type)),
    'the proposal is fixed once it is assessed; propose a new change instead', 'record_locked');
  IF NEW.status = OLD.status THEN
    PERFORM quality.need(OLD.status IN ('proposed', 'implementation'), 'this change moves only by its next step',
                         'record_locked');
    RETURN NEW;
  END IF;
  IF OLD.status = 'proposed' AND NEW.status = 'approval' THEN
    PERFORM quality.need(NEW.assessed_by = me AND me <> OLD.proposed_by,
      'the impact is assessed by someone other than the proposer', 'segregation_of_duties');
    PERFORM quality.need(NEW.risk IS NOT NULL AND quality.filled(NEW.impact_assessment, 10)
      AND NEW.regulatory_impact IS NOT NULL AND NEW.validation_needed IS NOT NULL AND NEW.training_needed IS NOT NULL,
      'the risk, the impact and the regulatory, validation and training questions are answered', 'assessment_incomplete');
    NEW.assessed_at := clock_timestamp(); NEW.returned_reason := NULL;
  ELSIF OLD.status = 'approval' AND NEW.status = 'proposed' THEN
    PERFORM quality.need(quality.filled(NEW.returned_reason), 'say what the assessment still needs');
    PERFORM quality.need(me IS NOT NULL AND me <> OLD.assessed_by, 'an assessment is returned by its approver',
                         'segregation_of_duties');
  ELSIF OLD.status = 'approval' AND NEW.status IN ('implementation', 'rejected') THEN
    PERFORM quality.need(NEW.approved_by = me AND me NOT IN (OLD.proposed_by, OLD.assessed_by),
      'a change is approved by someone who neither proposed nor assessed it', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.approval_signature, CASE NEW.status WHEN 'rejected' THEN 'rejected' ELSE 'approved' END,
      'quality.change_request', NEW.id), 'the decision needs the approver''s signature');
    PERFORM quality.need(NEW.status = 'implementation' OR quality.filled(NEW.rejected_reason), 'say why the change is rejected');
    PERFORM quality.need(NEW.status = 'rejected' OR EXISTS (SELECT 1 FROM quality.change_action a WHERE a.change_id = NEW.id
      AND a.status <> 'cancelled'), 'plan at least one implementation action before approval', 'actions_needed');
    NEW.approved_at := clock_timestamp();
  ELSIF OLD.status = 'implementation' AND NEW.status = 'review' THEN
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM quality.change_action a WHERE a.change_id = NEW.id AND a.status = 'open'),
      'every action is done or cancelled first', 'actions_open');
    PERFORM quality.need(quality.filled(NEW.implemented_note, 10), 'describe how the change was implemented');
  ELSIF OLD.status = 'review' AND NEW.status = 'closed' THEN
    PERFORM quality.need(NEW.closed_by = me AND me <> OLD.proposed_by,
      'the review after the change is signed by someone other than the proposer', 'segregation_of_duties');
    PERFORM quality.need(quality.filled(NEW.review_text, 10), 'record whether the change achieved its aim without side effects');
    PERFORM quality.need(quality.signed(NEW.close_signature, 'verified', 'quality.change_request', NEW.id),
      'closing needs the reviewer''s signature');
    NEW.closed_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a change cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION quality.change_action_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE st text;
BEGIN
  SELECT status INTO st FROM quality.change_request WHERE id = NEW.change_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(st IN ('proposed', 'approval', 'implementation'), 'actions are planned before the change is finished');
    NEW.status := 'open';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'open', 'a finished action stays as it is', 'record_locked');
  PERFORM quality.need(NEW.change_id = OLD.change_id AND NEW.seq = OLD.seq AND NEW.description = OLD.description,
    'the action is fixed; cancel it and plan another', 'record_locked');
  IF NEW.status = 'done' THEN
    PERFORM quality.need(st = 'implementation', 'nothing is implemented before the change is approved', 'not_approved');
    PERFORM quality.need(core.current_user_id() = OLD.owner_id, 'an action is recorded as done by its owner');
    PERFORM quality.need(quality.filled(NEW.note, 5), 'say what was done, with references');
    NEW.done_at := clock_timestamp();
  ELSIF NEW.status = 'cancelled' THEN
    PERFORM quality.need(quality.filled(NEW.note), 'say why the action is cancelled');
  END IF;
  RETURN NEW;
END $$;

-- ---- complaints --------------------------------------------------------------------------------
CREATE TABLE quality.complaint (
  id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id            uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number               text NOT NULL,
  received_at          timestamptz NOT NULL,
  channel              text NOT NULL CHECK (channel IN ('phone', 'email', 'letter', 'visit', 'distributor', 'regulator', 'other')),
  complainant          text NOT NULL CHECK (length(btrim(complainant)) >= 2),
  contact              text,
  product              text NOT NULL CHECK (length(btrim(product)) >= 2),
  batch                text,
  description          text NOT NULL CHECK (length(btrim(description)) >= 10),
  category             text NOT NULL CHECK (category IN ('quality', 'packaging', 'labelling', 'efficacy', 'adverse_event',
                         'suspected_falsified', 'other')),
  adverse_event        boolean NOT NULL DEFAULT false,
  recorded_by          uuid NOT NULL REFERENCES core.app_user (id),
  recorded_at          timestamptz NOT NULL DEFAULT clock_timestamp(),
  status               text NOT NULL DEFAULT 'received'
                         CHECK (status IN ('received', 'investigation', 'approval', 'closed')),
  classification       text CHECK (classification IN ('minor', 'major', 'critical')),
  investigator_id      uuid REFERENCES core.app_user (id),
  due_date             date,
  triaged_by           uuid REFERENCES core.app_user (id),
  pv_reference         text,
  batch_record_reviewed boolean,
  retained_sample_tested boolean,
  finding              text CHECK (finding IN ('confirmed', 'not_confirmed', 'inconclusive')),
  root_cause           text,
  conclusion           text,
  deviation_id         uuid REFERENCES quality.deviation (id),
  returned_reason      text,
  response             text,
  responded_on         date,
  closed_by            uuid REFERENCES core.app_user (id),
  closed_at            timestamptz,
  signature_id         uuid REFERENCES core.e_signature (id),
  updated_at           timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version          integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK (category <> 'adverse_event' OR adverse_event)
);

CREATE FUNCTION quality.complaint_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.recorded_by = me, 'a complaint is recorded in the signed-in person''s name');
    PERFORM quality.need(NEW.received_at <= clock_timestamp() + interval '5 minutes', 'a complaint cannot be received in the future');
    NEW.status := 'received'; NEW.recorded_at := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'closed', 'a closed complaint stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.received_at = OLD.received_at AND NEW.description = OLD.description
    AND NEW.complainant = OLD.complainant AND NEW.recorded_by = OLD.recorded_by AND NEW.product = OLD.product
    AND NEW.batch IS NOT DISTINCT FROM OLD.batch, 'what the complainant said stays as it was recorded', 'record_locked');
  PERFORM quality.need(NOT (OLD.adverse_event AND NOT NEW.adverse_event), 'an adverse event report cannot be withdrawn');
  IF OLD.status = 'investigation' AND (NEW.root_cause IS DISTINCT FROM OLD.root_cause OR NEW.conclusion IS DISTINCT FROM OLD.conclusion
      OR NEW.finding IS DISTINCT FROM OLD.finding) THEN
    PERFORM quality.need(me = OLD.investigator_id, 'the investigation is written by its investigator');
  END IF;
  IF NEW.status = OLD.status THEN
    PERFORM quality.need(OLD.status IN ('received', 'investigation'), 'a complaint waiting for approval changes only by approval or return',
                         'record_locked');
    RETURN NEW;
  END IF;
  IF OLD.status = 'received' AND NEW.status = 'investigation' THEN
    PERFORM quality.need(NEW.triaged_by = me AND NEW.classification IS NOT NULL AND NEW.investigator_id IS NOT NULL
      AND NEW.due_date IS NOT NULL, 'a complaint is classified and assigned by the signed-in person');
  ELSIF OLD.status = 'investigation' AND NEW.status = 'approval' THEN
    PERFORM quality.need(me = OLD.investigator_id, 'the investigation is submitted by its investigator');
    PERFORM quality.need(NEW.finding IS NOT NULL AND NEW.batch_record_reviewed IS NOT NULL AND NEW.retained_sample_tested IS NOT NULL
      AND quality.filled(NEW.root_cause, 5) AND quality.filled(NEW.conclusion), 'the batch review, sample test, finding, cause and conclusion are needed',
      'investigation_incomplete');
    PERFORM quality.need(NOT NEW.adverse_event OR quality.filled(NEW.pv_reference),
      'an adverse event is passed to pharmacovigilance first: record its reference', 'pv_needed');
    NEW.returned_reason := NULL;
  ELSIF OLD.status = 'approval' AND NEW.status = 'investigation' THEN
    PERFORM quality.need(quality.filled(NEW.returned_reason), 'say what the investigation still needs');
    PERFORM quality.need(me IS NOT NULL AND me <> OLD.investigator_id, 'an investigation is returned by its approver', 'segregation_of_duties');
  ELSIF OLD.status = 'approval' AND NEW.status = 'closed' THEN
    PERFORM quality.need(NEW.closed_by = me AND me <> OLD.investigator_id, 'a complaint is closed by someone other than its investigator',
      'segregation_of_duties');
    PERFORM quality.need(quality.filled(NEW.response, 10) AND NEW.responded_on IS NOT NULL, 'record the reply sent to the complainant');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'quality.complaint', NEW.id), 'closing needs the approver''s signature');
    NEW.closed_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a complaint cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- ---- returned product ------------------------------------------------------------------------
CREATE TABLE quality.product_return (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id          uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number             text NOT NULL,
  customer           text NOT NULL CHECK (length(btrim(customer)) >= 2),
  product            text NOT NULL CHECK (length(btrim(product)) >= 2),
  batch              text NOT NULL CHECK (length(btrim(batch)) >= 1),
  quantity           numeric(14, 3) NOT NULL CHECK (quantity > 0),
  unit               text NOT NULL CHECK (length(btrim(unit)) >= 1),
  reason             text NOT NULL CHECK (length(btrim(reason)) >= 5),
  complaint_id       uuid REFERENCES quality.complaint (id),
  packaging_intact   boolean NOT NULL,
  storage_assured    boolean NOT NULL,
  received_at        timestamptz NOT NULL,
  recorded_by        uuid NOT NULL REFERENCES core.app_user (id),
  status             text NOT NULL DEFAULT 'quarantine' CHECK (status IN ('quarantine', 'decided', 'completed')),
  disposition        text CHECK (disposition IN ('return_to_stock', 'destroy', 'retain_for_investigation')),
  justification      text,
  decided_by         uuid REFERENCES core.app_user (id),
  decided_at         timestamptz,
  signature_id       uuid REFERENCES core.e_signature (id),
  completed_note     text,
  completed_by       uuid REFERENCES core.app_user (id),
  completed_at       timestamptz,
  updated_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version        integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE FUNCTION quality.return_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.recorded_by = me, 'a return is recorded in the signed-in person''s name');
    NEW.status := 'quarantine';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'completed', 'a completed return stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.batch = OLD.batch AND NEW.quantity = OLD.quantity
    AND NEW.packaging_intact = OLD.packaging_intact AND NEW.storage_assured = OLD.storage_assured
    AND NEW.recorded_by = OLD.recorded_by, 'what was received stays as it was recorded', 'record_locked');
  IF OLD.status = 'quarantine' AND NEW.status = 'decided' THEN
    PERFORM quality.need(NEW.decided_by = me, 'the decision is made by the signed-in person');
    PERFORM quality.need(NEW.disposition <> 'return_to_stock' OR (OLD.packaging_intact AND OLD.storage_assured),
      'returned product goes back to stock only in intact packaging with storage conditions assured', 'not_resaleable');
    PERFORM quality.need(quality.filled(NEW.justification, 10), 'justify the decision');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'quality.product_return', NEW.id), 'the decision needs a signature');
    NEW.decided_at := clock_timestamp();
  ELSIF OLD.status = 'decided' AND NEW.status = 'completed' THEN
    PERFORM quality.need(NEW.completed_by = me AND quality.filled(NEW.completed_note, 5), 'record what was done with the product');
    NEW.completed_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a return cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- ---- recalls -------------------------------------------------------------------------------------
CREATE TABLE quality.recall (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id             uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number                text NOT NULL,
  product               text NOT NULL CHECK (length(btrim(product)) >= 2),
  batches               text[] NOT NULL CHECK (cardinality(batches) > 0),
  reason                text NOT NULL CHECK (length(btrim(reason)) >= 10),
  recall_class          text NOT NULL CHECK (recall_class IN ('I', 'II', 'III')),
  recall_level          text NOT NULL CHECK (recall_level IN ('wholesale', 'pharmacy', 'patient')),
  is_mock               boolean NOT NULL DEFAULT false,
  complaint_id          uuid REFERENCES quality.complaint (id),
  deviation_id          uuid REFERENCES quality.deviation (id),
  proposed_by           uuid NOT NULL REFERENCES core.app_user (id),
  proposed_at           timestamptz NOT NULL DEFAULT clock_timestamp(),
  status                text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'in_progress', 'closed', 'not_recalled')),
  decided_by            uuid REFERENCES core.app_user (id),
  decided_at            timestamptz,
  decision_signature    uuid REFERENCES core.e_signature (id),
  decision_note         text,
  authority_notified_at timestamptz,
  authority_reference   text,
  quantity_distributed  numeric(14, 3),
  quantity_recovered    numeric(14, 3),
  effectiveness         text,
  closed_by             uuid REFERENCES core.app_user (id),
  closed_at             timestamptz,
  close_signature       uuid REFERENCES core.e_signature (id),
  updated_at            timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version           integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE TABLE quality.recall_contact (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id         uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  recall_id         uuid NOT NULL REFERENCES quality.recall (id),
  customer          text NOT NULL CHECK (length(btrim(customer)) >= 2),
  batch             text NOT NULL,
  quantity_supplied numeric(14, 3) NOT NULL CHECK (quantity_supplied > 0),
  notified_at       timestamptz,
  quantity_returned numeric(14, 3) CHECK (quantity_returned >= 0),
  note              text,
  updated_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version       integer NOT NULL DEFAULT 1,
  CHECK (quantity_returned IS NULL OR quantity_returned <= quantity_supplied)
);

CREATE FUNCTION quality.recall_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.proposed_by = me, 'a recall is proposed in the signed-in person''s name');
    NEW.status := 'proposed'; NEW.proposed_at := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status NOT IN ('closed', 'not_recalled'), 'a finished recall stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.batches = OLD.batches AND NEW.product = OLD.product
    AND NEW.is_mock = OLD.is_mock AND NEW.proposed_by = OLD.proposed_by
    AND (OLD.status = 'proposed' OR (NEW.recall_class = OLD.recall_class AND NEW.recall_level = OLD.recall_level)),
    'the product, batches and class are fixed once the recall is decided', 'record_locked');
  IF NEW.status = OLD.status THEN
    PERFORM quality.need(OLD.status = 'in_progress' OR OLD.status = 'proposed', 'this recall moves only by its next step');
    RETURN NEW;
  END IF;
  IF OLD.status = 'proposed' AND NEW.status IN ('in_progress', 'not_recalled') THEN
    PERFORM quality.need(NEW.decided_by = me AND me <> OLD.proposed_by, 'a recall is decided by someone other than its proposer',
      'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.decision_signature, CASE NEW.status WHEN 'not_recalled' THEN 'rejected' ELSE 'approved' END,
      'quality.recall', NEW.id), 'the recall decision needs a signature');
    PERFORM quality.need(quality.filled(NEW.decision_note, 5), 'record the reason for the decision');
    PERFORM quality.need(NEW.status = 'not_recalled' OR OLD.is_mock OR NEW.authority_notified_at IS NOT NULL,
      'record when the competent authority was told', 'authority_needed');
    NEW.decided_at := clock_timestamp();
  ELSIF OLD.status = 'in_progress' AND NEW.status = 'closed' THEN
    PERFORM quality.need(NEW.closed_by = me AND me <> OLD.proposed_by, 'a recall is closed by someone other than its proposer',
      'segregation_of_duties');
    PERFORM quality.need(EXISTS (SELECT 1 FROM quality.recall_contact c WHERE c.recall_id = NEW.id), 'list who received the batches');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM quality.recall_contact c WHERE c.recall_id = NEW.id
      AND (c.notified_at IS NULL OR c.quantity_returned IS NULL)), 'every customer is told and their returned quantity recorded',
      'contacts_open');
    PERFORM quality.need(NEW.quantity_distributed IS NOT NULL AND NEW.quantity_recovered IS NOT NULL
      AND quality.filled(NEW.effectiveness, 10), 'reconcile distributed and recovered quantities and judge the recall''s effectiveness');
    PERFORM quality.need(quality.signed(NEW.close_signature, 'verified', 'quality.recall', NEW.id), 'closing needs a signature');
    NEW.closed_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a recall cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION quality.recall_contact_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need((SELECT status FROM quality.recall WHERE id = NEW.recall_id) IN ('proposed', 'in_progress'),
    'the contact list is kept while the recall is open', 'record_locked');
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need(NEW.customer = OLD.customer AND NEW.batch = OLD.batch AND NEW.quantity_supplied = OLD.quantity_supplied
      AND (OLD.notified_at IS NULL OR NEW.notified_at = OLD.notified_at), 'who was supplied, and when they were told, stay as recorded');
  END IF;
  RETURN NEW;
END $$;

-- ---- suppliers ---------------------------------------------------------------------------------
CREATE TABLE quality.supplier (
  id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id            uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code                 text NOT NULL,
  name                 text NOT NULL CHECK (length(btrim(name)) >= 2),
  kind                 text NOT NULL CHECK (kind IN ('active_substance', 'excipient', 'packaging', 'service', 'laboratory',
                         'equipment', 'distributor', 'other')),
  address              text NOT NULL DEFAULT '',
  materials            text NOT NULL CHECK (length(btrim(materials)) >= 3),
  risk                 text NOT NULL CHECK (risk IN ('low', 'medium', 'high')),
  status               text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'conditional', 'disqualified')),
  proposed_by          uuid NOT NULL REFERENCES core.app_user (id),
  qualification_basis  text,
  quality_agreement_on date,
  conditions           text,
  approved_by          uuid REFERENCES core.app_user (id),
  approved_at          timestamptz,
  next_review          date,
  signature_id         uuid REFERENCES core.e_signature (id),
  disqualified_reason  text,
  updated_at           timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version          integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code),
  UNIQUE (tenant_id, name)
);

-- ---- audits and inspections ------------------------------------------------------------------------
CREATE TABLE quality.audit (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number           text NOT NULL,
  kind             text NOT NULL CHECK (kind IN ('internal', 'supplier', 'inspection', 'client')),
  title            text NOT NULL CHECK (length(btrim(title)) >= 5),
  scope            text NOT NULL CHECK (length(btrim(scope)) >= 5),
  department_id    uuid REFERENCES core.department (id),
  supplier_id      uuid REFERENCES quality.supplier (id),
  auditor          text NOT NULL CHECK (length(btrim(auditor)) >= 2),
  lead_auditor_id  uuid REFERENCES core.app_user (id),
  planned_on       date NOT NULL,
  status           text NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'reported', 'closed', 'cancelled')),
  created_by       uuid NOT NULL REFERENCES core.app_user (id),
  conducted_from   date,
  conducted_to     date,
  summary          text,
  reported_by      uuid REFERENCES core.app_user (id),
  closed_by        uuid REFERENCES core.app_user (id),
  closed_at        timestamptz,
  signature_id     uuid REFERENCES core.e_signature (id),
  cancel_reason    text,
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK ((kind = 'supplier') = (supplier_id IS NOT NULL)),
  CHECK (kind <> 'internal' OR lead_auditor_id IS NOT NULL),
  CHECK (conducted_to IS NULL OR conducted_to >= conducted_from)
);

CREATE TABLE quality.audit_finding (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id       uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  audit_id        uuid NOT NULL REFERENCES quality.audit (id),
  seq             smallint NOT NULL CHECK (seq > 0),
  classification  text NOT NULL CHECK (classification IN ('critical', 'major', 'minor', 'observation')),
  requirement     text NOT NULL CHECK (length(btrim(requirement)) >= 3),
  description     text NOT NULL CHECK (length(btrim(description)) >= 10),
  owner_id        uuid NOT NULL REFERENCES core.app_user (id),
  due_date        date NOT NULL,
  status          text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'responded', 'closed')),
  response        text,
  responded_at    timestamptz,
  closed_by       uuid REFERENCES core.app_user (id),
  closed_at       timestamptz,
  close_note      text,
  updated_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version     integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, audit_id, seq)
);

CREATE FUNCTION quality.audit_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'an audit is planned in the signed-in person''s name');
    -- Internal auditors are independent of the area they audit.
    PERFORM quality.need(NEW.kind <> 'internal' OR NEW.department_id IS NULL OR NOT EXISTS (
      SELECT 1 FROM core.app_user u WHERE u.id = NEW.lead_auditor_id AND u.department_id = NEW.department_id),
      'an internal auditor does not audit their own department', 'segregation_of_duties');
    NEW.status := 'planned';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status NOT IN ('closed', 'cancelled'), 'a finished audit stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.kind = OLD.kind AND NEW.created_by = OLD.created_by
    AND NEW.supplier_id IS NOT DISTINCT FROM OLD.supplier_id AND NEW.department_id IS NOT DISTINCT FROM OLD.department_id,
    'what is audited is fixed once planned', 'record_locked');
  PERFORM quality.need(OLD.status <> 'reported' OR (NEW.summary = OLD.summary AND NEW.conducted_from = OLD.conducted_from
    AND NEW.conducted_to = OLD.conducted_to), 'the audit report stays as reported', 'record_locked');
  IF NEW.status = OLD.status THEN
    RETURN NEW;
  END IF;
  IF OLD.status = 'planned' AND NEW.status = 'reported' THEN
    PERFORM quality.need(NEW.reported_by = me AND NEW.conducted_from IS NOT NULL AND NEW.conducted_to IS NOT NULL
      AND NEW.conducted_from <= current_date AND quality.filled(NEW.summary, 10), 'record when the audit took place and its summary');
  ELSIF OLD.status = 'planned' AND NEW.status = 'cancelled' THEN
    PERFORM quality.need(quality.filled(NEW.cancel_reason), 'say why the audit is cancelled');
  ELSIF OLD.status = 'reported' AND NEW.status = 'closed' THEN
    PERFORM quality.need(NEW.closed_by = me, 'an audit is closed by the signed-in person');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM quality.audit_finding f WHERE f.audit_id = NEW.id AND f.status <> 'closed'),
      'every finding is closed first', 'findings_open');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'quality.audit', NEW.id), 'closing needs a signature');
    NEW.closed_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'an audit cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION quality.finding_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need((SELECT status FROM quality.audit WHERE id = NEW.audit_id) = 'reported',
      'findings are recorded with the audit report');
    NEW.status := 'open';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'closed', 'a closed finding stays as it is', 'record_locked');
  PERFORM quality.need(NEW.audit_id = OLD.audit_id AND NEW.seq = OLD.seq AND NEW.description = OLD.description
    AND NEW.classification = OLD.classification AND NEW.requirement = OLD.requirement, 'a finding stays as it was written', 'record_locked');
  IF OLD.status = 'open' AND NEW.status = 'responded' THEN
    PERFORM quality.need(me = OLD.owner_id, 'a finding is answered by its owner');
    PERFORM quality.need(quality.filled(NEW.response, 10), 'describe the cause and what will be done');
    NEW.responded_at := clock_timestamp();
  ELSIF OLD.status = 'responded' AND NEW.status IN ('open', 'closed') THEN
    PERFORM quality.need(me IS NOT NULL AND me <> OLD.owner_id, 'a response is accepted by someone other than its owner',
      'segregation_of_duties');
    PERFORM quality.need(quality.filled(NEW.close_note), 'say why the response is accepted or not');
    IF NEW.status = 'closed' THEN
      PERFORM quality.need(OLD.classification NOT IN ('critical', 'major') OR EXISTS (SELECT 1 FROM quality.capa c
        WHERE c.source = 'audit' AND c.source_id = NEW.id AND c.status <> 'cancelled'),
        'a critical or major finding is closed with a CAPA', 'capa_needed');
      NEW.closed_by := me; NEW.closed_at := clock_timestamp();
    END IF;
  ELSIF NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'a finding cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- Approval needs the basis for it; a high-risk supplier needs a closed audit of
-- its own from the last three years; disqualification needs a reason.
CREATE FUNCTION quality.supplier_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.proposed_by = me, 'a supplier is proposed in the signed-in person''s name');
    NEW.status := 'proposed';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'disqualified', 'a disqualified supplier is proposed again as a new supplier', 'record_locked');
  PERFORM quality.need(OLD.status NOT IN ('approved', 'conditional') OR NEW.signature_id IS DISTINCT FROM OLD.signature_id
    OR (NEW.materials = OLD.materials AND NEW.risk = OLD.risk AND NEW.kind = OLD.kind AND NEW.name = OLD.name),
    'what an approved supplier is approved for changes only with a new approval', 'reapproval_needed');
  PERFORM quality.need(NEW.code = OLD.code AND NEW.proposed_by = OLD.proposed_by, 'the supplier code stays the same', 'record_locked');
  IF NEW.status IN ('approved', 'conditional') AND (OLD.status IS DISTINCT FROM NEW.status OR NEW.approved_at IS DISTINCT FROM OLD.approved_at
      OR NEW.signature_id IS DISTINCT FROM OLD.signature_id OR NEW.next_review IS DISTINCT FROM OLD.next_review) THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.proposed_by, 'a supplier is approved by someone other than its proposer',
      'segregation_of_duties');
    PERFORM quality.need(quality.filled(NEW.qualification_basis, 10) AND NEW.next_review > current_date,
      'record the basis of the approval and the next review date');
    PERFORM quality.need(NEW.kind NOT IN ('active_substance', 'excipient', 'packaging', 'laboratory') OR NEW.quality_agreement_on IS NOT NULL,
      'a GMP supplier has a quality agreement', 'agreement_needed');
    PERFORM quality.need(NEW.status <> 'conditional' OR quality.filled(NEW.conditions), 'state the conditions');
    PERFORM quality.need(NEW.risk <> 'high' OR EXISTS (SELECT 1 FROM quality.audit a WHERE a.supplier_id = NEW.id
      AND a.status = 'closed' AND a.conducted_to >= current_date - 1095), 'a high-risk supplier is audited first (in the last three years)',
      'audit_needed');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'quality.supplier', NEW.id), 'the approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSIF NEW.status = 'disqualified' AND OLD.status <> 'disqualified' THEN
    PERFORM quality.need(quality.filled(NEW.disqualified_reason), 'say why the supplier is disqualified');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'rejected', 'quality.supplier', NEW.id), 'disqualifying needs a signature');
  ELSIF NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'a supplier cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- ---- management review -------------------------------------------------------------------------
CREATE TABLE quality.management_review (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  period_from    date NOT NULL,
  period_to      date NOT NULL,
  inputs         jsonb NOT NULL,
  prepared_by    uuid NOT NULL REFERENCES core.app_user (id),
  status         text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'held', 'approved')),
  held_on        date,
  attendees      text,
  conclusions    text,
  decisions      text,
  approved_by    uuid REFERENCES core.app_user (id),
  approved_at    timestamptz,
  signature_id   uuid REFERENCES core.e_signature (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK (period_to >= period_from)
);

CREATE FUNCTION quality.review_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.prepared_by = me, 'a review is prepared in the signed-in person''s name');
    NEW.status := 'draft';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'approved', 'an approved review stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.prepared_by = OLD.prepared_by
    AND (OLD.status = 'draft' OR (NEW.inputs = OLD.inputs AND NEW.conclusions = OLD.conclusions AND NEW.decisions = OLD.decisions)),
    'the record of the meeting stays as it was held', 'record_locked');
  IF NEW.status = OLD.status THEN
    RETURN NEW;
  END IF;
  IF OLD.status = 'draft' AND NEW.status = 'held' THEN
    PERFORM quality.need(NEW.held_on IS NOT NULL AND NEW.held_on <= current_date AND quality.filled(NEW.attendees)
      AND quality.filled(NEW.conclusions, 10) AND quality.filled(NEW.decisions, 5),
      'record when it was held, who attended, the conclusions and the decisions');
  ELSIF OLD.status = 'held' AND NEW.status = 'approved' THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.prepared_by, 'the review is approved by senior management, not its preparer',
      'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'quality.management_review', NEW.id), 'approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a review cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- ---- triggers, row-level security, audit trail -----------------------------------------------------
CREATE TRIGGER change_guard BEFORE INSERT OR UPDATE ON quality.change_request FOR EACH ROW EXECUTE FUNCTION quality.change_guard();
CREATE TRIGGER change_action_guard BEFORE INSERT OR UPDATE ON quality.change_action FOR EACH ROW EXECUTE FUNCTION quality.change_action_guard();
CREATE TRIGGER complaint_guard BEFORE INSERT OR UPDATE ON quality.complaint FOR EACH ROW EXECUTE FUNCTION quality.complaint_guard();
CREATE TRIGGER return_guard BEFORE INSERT OR UPDATE ON quality.product_return FOR EACH ROW EXECUTE FUNCTION quality.return_guard();
CREATE TRIGGER recall_guard BEFORE INSERT OR UPDATE ON quality.recall FOR EACH ROW EXECUTE FUNCTION quality.recall_guard();
CREATE TRIGGER recall_contact_guard BEFORE INSERT OR UPDATE ON quality.recall_contact FOR EACH ROW EXECUTE FUNCTION quality.recall_contact_guard();
CREATE TRIGGER supplier_guard BEFORE INSERT OR UPDATE ON quality.supplier FOR EACH ROW EXECUTE FUNCTION quality.supplier_guard();
CREATE TRIGGER audit_guard BEFORE INSERT OR UPDATE ON quality.audit FOR EACH ROW EXECUTE FUNCTION quality.audit_guard();
CREATE TRIGGER finding_guard BEFORE INSERT OR UPDATE ON quality.audit_finding FOR EACH ROW EXECUTE FUNCTION quality.finding_guard();
CREATE TRIGGER review_guard BEFORE INSERT OR UPDATE ON quality.management_review FOR EACH ROW EXECUTE FUNCTION quality.review_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['quality.change_request', 'quality.change_action', 'quality.complaint', 'quality.product_return',
                           'quality.recall', 'quality.recall_contact', 'quality.supplier', 'quality.audit',
                           'quality.audit_finding', 'quality.management_review'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
END
$$;
CREATE INDEX change_by_status ON quality.change_request (tenant_id, status);
CREATE INDEX complaint_by_status ON quality.complaint (tenant_id, status, due_date);
CREATE INDEX finding_by_owner ON quality.audit_finding (owner_id, status);
CREATE INDEX supplier_review ON quality.supplier (tenant_id, next_review) WHERE status IN ('approved', 'conditional');

REVOKE ALL ON FUNCTION quality.change_guard(), quality.change_action_guard(), quality.complaint_guard(), quality.return_guard(),
  quality.recall_guard(), quality.recall_contact_guard(), quality.supplier_guard(), quality.audit_guard(),
  quality.finding_guard(), quality.review_guard() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION quality.need(boolean, text, text), quality.signed(uuid, text, text, uuid), quality.filled(text, integer)
  TO ardva_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA quality TO ardva_app;
GRANT SELECT ON ALL TABLES IN SCHEMA quality TO ardva_reporting;
