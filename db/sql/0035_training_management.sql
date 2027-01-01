-- 0035_training_management.sql
-- Training and personnel, third part. Five states are kept apart, each with its own record and its own person:
-- assigned -> completed (the trainee signs) -> knowledge passed (an attempt) -> practical competence (an assessor
-- signs) -> authorised for one activity (signed by somebody else again).
-- Adds the employee file, courses with versions, sessions, practical training, authorisations, exceptions, training
-- needs and the training impact of a new document version. An approved activity can be tied to an operation in another
-- module; the database then refuses the step to a person without the authorisation. Nothing is refused until a company
-- approves such an activity. Every table, column, state and address of 0009 and 0012 stays. Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('training.deliver',   'training', 'Run training sessions, sign attendance and record supervised practice'),
  ('training.approve',   'training', 'Approve courses, activities and exceptions, and decide the training impact of a new document version'),
  ('training.authorise', 'training', 'Authorise people for activities, suspend and withdraw authorisations');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('trainer', 'Trainer', 'Runs sessions, signs attendance and supervises practical training',
     ARRAY['training.read', 'training.deliver'], 'training'),
  ('training_approver', 'Training approver (QA)', 'Approves courses, activities and exceptions, and authorises people',
     ARRAY['training.read', 'training.approve', 'training.authorise'], 'training');

-- ---- the employee file: what the user account does not hold ----------------------------------------------------
CREATE TABLE training.profile (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id         uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  user_id           uuid NOT NULL UNIQUE REFERENCES core.app_user (id),
  employee_no       text CHECK (length(btrim(employee_no)) BETWEEN 1 AND 30),
  supervisor_id     uuid REFERENCES core.app_user (id),
  job_document_id   uuid REFERENCES docs.document (id),
  responsibilities  text,
  started_on        date,
  updated_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version       integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, employee_no)
);
CREATE INDEX profile_by_supervisor ON training.profile (supervisor_id);
CREATE FUNCTION training.profile_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE up uuid := NEW.supervisor_id; n integer := 0;
BEGIN
  IF TG_OP = 'UPDATE' THEN PERFORM quality.need(NEW.user_id = OLD.user_id, 'a file stays with its person', 'record_locked'); END IF;
  WHILE up IS NOT NULL LOOP
    n := n + 1;
    PERFORM quality.need(up <> NEW.user_id AND n < 20, 'nobody is their own supervisor, directly or through others', 'supervisor_loop');
    SELECT supervisor_id INTO up FROM training.profile WHERE user_id = up;
  END LOOP;
  RETURN NEW;
END $$;

-- ---- courses ----------------------------------------------------------------------------------------------------
CREATE TABLE training.course (
  id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id               uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code                    text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  version_no              smallint NOT NULL DEFAULT 1 CHECK (version_no > 0),
  number                  text GENERATED ALWAYS AS (code || ' v' || version_no) STORED,
  title                   text NOT NULL CHECK (length(btrim(title)) BETWEEN 3 AND 200),
  category                text NOT NULL CHECK (category IN ('induction', 'gmp', 'hygiene', 'data_integrity', 'documentation', 'quality', 'technical', 'computer_system', 'safety', 'other')),
  format                  text NOT NULL CHECK (format IN ('self_study', 'classroom', 'online', 'practical')),
  objectives              text NOT NULL CHECK (length(btrim(objectives)) >= 10),
  duration_minutes        integer CHECK (duration_minutes BETWEEN 1 AND 10000),
  pass_mark               numeric(5, 2) NOT NULL DEFAULT 80 CHECK (pass_mark BETWEEN 1 AND 100),
  questions_drawn         smallint CHECK (questions_drawn BETWEEN 1 AND 100),
  max_attempts            smallint CHECK (max_attempts BETWEEN 1 AND 10),
  due_days                smallint NOT NULL DEFAULT 14 CHECK (due_days BETWEEN 1 AND 180),
  refresher_months        smallint CHECK (refresher_months BETWEEN 1 AND 60),
  effectiveness_days      smallint CHECK (effectiveness_days BETWEEN 7 AND 365),
  effectiveness_criteria  text,
  prerequisites           text[] NOT NULL DEFAULT '{}',
  retrain                 boolean NOT NULL DEFAULT true,
  change_note             text,
  status                  text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'submitted', 'approved', 'superseded', 'retired')),
  author_id               uuid NOT NULL REFERENCES core.app_user (id),
  approved_by             uuid REFERENCES core.app_user (id),
  approved_at             timestamptz,
  signature_id            uuid REFERENCES core.e_signature (id),
  status_reason           text,
  updated_at              timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version             integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code, version_no),
  CHECK (effectiveness_days IS NULL OR quality.filled(effectiveness_criteria, 5)),
  CHECK (version_no = 1 OR quality.filled(change_note, 5)),
  CHECK (NOT code = ANY (prerequisites))
);
CREATE UNIQUE INDEX course_one_approved ON training.course (tenant_id, code) WHERE status = 'approved';
CREATE UNIQUE INDEX course_one_draft ON training.course (tenant_id, code) WHERE status IN ('draft', 'submitted');

CREATE TABLE training.course_item (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  course_id    uuid NOT NULL REFERENCES training.course (id),
  sort         smallint NOT NULL CHECK (sort > 0),
  kind         text NOT NULL CHECK (kind IN ('document', 'file', 'link', 'text')),
  title        text NOT NULL CHECK (length(btrim(title)) >= 2),
  body         text,
  url          text CHECK (url ~ '^https://[^\s]+$'),
  document_id  uuid REFERENCES docs.document (id),
  file_id      uuid REFERENCES core.file_object (id),
  active       boolean NOT NULL DEFAULT true,
  CHECK (CASE kind WHEN 'document' THEN document_id IS NOT NULL WHEN 'file' THEN file_id IS NOT NULL
                   WHEN 'link' THEN url IS NOT NULL ELSE quality.filled(body, 10) END)
);
CREATE INDEX course_item_by_course ON training.course_item (course_id);

CREATE TABLE training.course_question (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  course_id   uuid NOT NULL REFERENCES training.course (id),
  sort        smallint NOT NULL CHECK (sort > 0),
  kind        text NOT NULL CHECK (kind IN ('single', 'true_false', 'short')),
  text        text NOT NULL CHECK (length(btrim(text)) > 5),
  options     jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(options) = 'array'),
  correct     smallint,
  guidance    text,
  points      smallint NOT NULL DEFAULT 1 CHECK (points BETWEEN 1 AND 20),
  active      boolean NOT NULL DEFAULT true,
  CHECK (CASE WHEN kind = 'short' THEN correct IS NULL AND quality.filled(guidance, 5)
              WHEN kind = 'true_false' THEN jsonb_array_length(options) = 2 AND coalesce(correct, -1) BETWEEN 0 AND 1
              ELSE jsonb_array_length(options) BETWEEN 2 AND 6 AND coalesce(correct, -1) BETWEEN 0 AND jsonb_array_length(options) - 1 END)
);
CREATE INDEX course_question_by_course ON training.course_question (course_id);

CREATE FUNCTION training.versioned_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
DECLARE tbl text := 'training.' || TG_TABLE_NAME;
DECLARE keep text[] := ARRAY['number', 'status', 'approved_by', 'approved_at', 'signature_id', 'status_reason', 'updated_at', 'row_version'];
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.author_id = me AND NEW.status = 'draft', 'a draft is written in the signed-in person''s name');
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.code = OLD.code AND NEW.version_no = OLD.version_no AND NEW.author_id = OLD.author_id, 'code, version and author stay the same', 'record_locked');
  PERFORM quality.need(OLD.status NOT IN ('superseded', 'retired'), 'a superseded or retired version stays as it is', 'record_locked');
  PERFORM quality.need(OLD.status = 'draft' OR (to_jsonb(NEW) - keep) = (to_jsonb(OLD) - keep), 'only a draft can be changed; make a new version', 'record_locked');
  IF NEW.status <> OLD.status THEN
    PERFORM quality.need((OLD.status, NEW.status) IN (('draft', 'submitted'), ('submitted', 'draft'), ('submitted', 'approved'), ('draft', 'retired'), ('submitted', 'retired'), ('approved', 'superseded'), ('approved', 'retired')),
      'this step does not follow the present state');
    IF NEW.status = 'approved' THEN
      PERFORM quality.need(me IS DISTINCT FROM OLD.author_id, 'nobody approves what they wrote', 'segregation_of_duties');
      PERFORM quality.need(NEW.approved_by = me AND quality.signed(NEW.signature_id, 'approved', tbl, OLD.id), 'approval needs the approver''s signature');
      NEW.approved_at := clock_timestamp();
    ELSE
      PERFORM quality.need(NEW.approved_by IS NOT DISTINCT FROM OLD.approved_by AND NEW.approved_at IS NOT DISTINCT FROM OLD.approved_at
        AND NEW.signature_id IS NOT DISTINCT FROM OLD.signature_id, 'the approval stays as recorded', 'record_locked');
      PERFORM quality.need(NEW.status NOT IN ('retired') OR quality.filled(NEW.status_reason), 'give the reason');
    END IF;
  ELSE
    PERFORM quality.need(NEW.approved_by IS NOT DISTINCT FROM OLD.approved_by AND NEW.signature_id IS NOT DISTINCT FROM OLD.signature_id, 'the approval stays as recorded', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION training.course_content_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need((SELECT status = 'draft' FROM training.course WHERE id = NEW.course_id), 'material and questions are changed only while the course is a draft', 'version_locked');
  IF TG_OP = 'UPDATE' THEN PERFORM quality.need(NEW.course_id = OLD.course_id, 'it stays with its course'); END IF;
  RETURN NEW;
END $$;

-- ---- sessions -----------------------------------------------------------------------------------------------------
CREATE TABLE training.session (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  course_id      uuid NOT NULL REFERENCES training.course (id),
  place          text NOT NULL CHECK (length(btrim(place)) >= 2),
  starts_at      timestamptz NOT NULL,
  ends_at        timestamptz NOT NULL,
  trainer_id     uuid NOT NULL REFERENCES core.app_user (id),
  capacity       smallint NOT NULL CHECK (capacity BETWEEN 1 AND 500),
  status         text NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'held', 'cancelled')),
  status_reason  text,
  notes          text,
  held_by        uuid REFERENCES core.app_user (id),
  held_at        timestamptz,
  signature_id   uuid REFERENCES core.e_signature (id),
  created_by     uuid NOT NULL REFERENCES core.app_user (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK (ends_at > starts_at AND ends_at < starts_at + interval '31 days')
);
CREATE INDEX session_by_time ON training.session (tenant_id, starts_at);

CREATE TABLE training.session_person (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id       uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  session_id      uuid NOT NULL REFERENCES training.session (id),
  user_id         uuid NOT NULL REFERENCES core.app_user (id),
  status          text NOT NULL DEFAULT 'invited' CHECK (status IN ('invited', 'attended', 'absent', 'excused', 'withdrawn')),
  note            text,
  feedback_score  smallint CHECK (feedback_score BETWEEN 1 AND 5),
  feedback_text   text,
  UNIQUE (session_id, user_id)
);
CREATE INDEX session_person_by_user ON training.session_person (user_id);

CREATE FUNCTION training.session_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me AND NEW.status = 'planned', 'a session is planned in the signed-in person''s name');
    PERFORM quality.need((SELECT status = 'approved' FROM training.course WHERE id = NEW.course_id), 'a session is planned for an approved course', 'course_not_approved');
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'planned', 'a session that was held or cancelled stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.course_id = OLD.course_id AND NEW.created_by = OLD.created_by, 'number and course stay the same', 'record_locked');
  IF NEW.status = 'held' THEN
    PERFORM quality.need(NEW.held_by = me AND me = NEW.trainer_id, 'attendance is signed by the trainer of the session');
    PERFORM quality.need(NEW.starts_at <= clock_timestamp(), 'attendance is signed after the session has started', 'too_early');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'witnessed', 'training.session', OLD.id), 'attendance needs the trainer''s signature');
    PERFORM quality.need(EXISTS (SELECT 1 FROM training.session_person WHERE session_id = OLD.id AND status = 'attended'), 'nobody is marked as present; cancel the session instead');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM training.session_person WHERE session_id = OLD.id AND status = 'invited'), 'mark everybody as present, absent or excused', 'attendance_open');
    NEW.held_at := clock_timestamp();
  ELSIF NEW.status = 'cancelled' THEN
    PERFORM quality.need(quality.filled(NEW.status_reason), 'give the reason for cancelling the session');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION training.session_person_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE s record;
BEGIN
  SELECT * INTO s FROM training.session WHERE id = NEW.session_id FOR UPDATE;
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need(NEW.session_id = OLD.session_id AND NEW.user_id = OLD.user_id, 'it stays with its person and session', 'record_locked');
    IF (NEW.feedback_score, NEW.feedback_text) IS DISTINCT FROM (OLD.feedback_score, OLD.feedback_text) THEN
      PERFORM quality.need(NEW.user_id = core.current_user_id() AND OLD.feedback_score IS NULL AND s.status = 'held' AND OLD.status = 'attended' AND NEW.status = OLD.status,
        'feedback is given once, by a person who was present', 'record_locked');
      RETURN NEW;
    END IF;
    IF NEW.status IS NOT DISTINCT FROM OLD.status AND NEW.note IS NOT DISTINCT FROM OLD.note THEN RETURN NEW; END IF;
    IF s.status = 'held' THEN  -- a correction after signing: the reason and the old value are in the audit trail
      PERFORM quality.need(core.current_user_id() IS DISTINCT FROM NEW.user_id AND quality.filled(NEW.note, 5), 'a correction after the attendance was signed gives its reason, and is not made by the person', 'segregation_of_duties');
      PERFORM quality.need(NEW.status IN ('attended', 'absent', 'excused'), 'choose present, absent or excused');
      PERFORM quality.need(NOT EXISTS (SELECT 1 FROM training.enrolment e WHERE e.user_id = NEW.user_id AND e.course_id = s.course_id AND e.status = 'completed' AND e.completed_at >= s.held_at),
        'the person has completed the course with this attendance; raise a deviation instead', 'record_locked');
      RETURN NEW;
    END IF;
  END IF;
  PERFORM quality.need(s.status = 'planned', 'the session is not open any more', 'record_locked');
  PERFORM quality.need(NEW.user_id <> s.trainer_id, 'the trainer is not a participant', 'segregation_of_duties');
  PERFORM quality.need(NEW.status = 'withdrawn' OR (SELECT count(*) FROM training.session_person WHERE session_id = s.id AND status <> 'withdrawn' AND user_id <> NEW.user_id) < s.capacity,
    'the session is full', 'session_full');
  RETURN NEW;
END $$;

-- ---- enrolments and attempts --------------------------------------------------------------------------------------
CREATE TABLE training.enrolment (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id         uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  user_id           uuid NOT NULL REFERENCES core.app_user (id),
  course_id         uuid NOT NULL REFERENCES training.course (id),
  curriculum_id     uuid REFERENCES training.curriculum (id),
  source            text NOT NULL CHECK (source IN ('curriculum', 'manual', 'session', 'refresher', 'retraining', 'need')),
  source_ref        text,
  due_date          date NOT NULL,
  status            text NOT NULL DEFAULT 'assigned' CHECK (status IN ('assigned', 'completed', 'cancelled')),
  assigned_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  extra_attempts    smallint NOT NULL DEFAULT 0 CHECK (extra_attempts BETWEEN 0 AND 10),
  completed_at      timestamptz,
  score             numeric(5, 2),
  signature_id      uuid REFERENCES core.e_signature (id),
  certificate_no    text,
  cancelled_reason  text,
  updated_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version       integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, certificate_no)
);
CREATE UNIQUE INDEX enrolment_one_open ON training.enrolment (user_id, course_id) WHERE status = 'assigned';
CREATE INDEX enrolment_by_user ON training.enrolment (user_id, status);

CREATE TABLE training.course_attempt (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  enrolment_id   uuid NOT NULL REFERENCES training.enrolment (id),
  user_id        uuid NOT NULL REFERENCES core.app_user (id),
  attempt_no     smallint NOT NULL CHECK (attempt_no > 0),
  questions      uuid[] NOT NULL CHECK (cardinality(questions) > 0),
  answers        jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(answers) = 'object'),
  marks          jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(marks) = 'object'),
  status         text NOT NULL DEFAULT 'started' CHECK (status IN ('started', 'to_mark', 'marked', 'void')),
  pass_mark      numeric(5, 2) NOT NULL,
  score          numeric(5, 2) CHECK (score BETWEEN 0 AND 100),
  passed         boolean,
  started_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  submitted_at   timestamptz,
  marked_by      uuid REFERENCES core.app_user (id),
  marked_at      timestamptz,
  mark_note      text,
  voided_by      uuid REFERENCES core.app_user (id),
  void_reason    text,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (enrolment_id, attempt_no)
);
CREATE UNIQUE INDEX course_attempt_one_open ON training.course_attempt (enrolment_id) WHERE status IN ('started', 'to_mark');

-- Present in a session of the course that was signed after the training was assigned.
CREATE FUNCTION training.attended(p_enrolment uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM training.enrolment e
                   JOIN training.session s ON s.course_id = e.course_id AND s.status = 'held' AND s.held_at >= e.assigned_at
                   JOIN training.session_person sp ON sp.session_id = s.id AND sp.user_id = e.user_id AND sp.status = 'attended'
                  WHERE e.id = p_enrolment)
$$;
CREATE FUNCTION training.needs_session(p_format text) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$ SELECT p_format <> 'self_study' $$;

CREATE FUNCTION training.course_attempt_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); e record; c record; q record; total numeric := 0; got numeric := 0; m numeric; written boolean := false;
BEGIN
  SELECT * INTO e FROM training.enrolment WHERE id = NEW.enrolment_id;
  SELECT * INTO c FROM training.course WHERE id = e.course_id;
  IF TG_OP = 'INSERT' THEN
    IF NEW.user_id IS DISTINCT FROM me OR e.user_id IS DISTINCT FROM me OR e.status <> 'assigned' THEN
      RAISE EXCEPTION 'an assessment is taken by the trainee, on open training' USING ERRCODE = 'insufficient_privilege';
    END IF;
    PERFORM quality.need(NOT training.needs_session(c.format) OR training.attended(e.id), 'the assessment follows the session', 'attendance_needed');
    PERFORM quality.need(c.max_attempts IS NULL OR (SELECT count(*) FROM training.course_attempt a WHERE a.enrolment_id = e.id AND a.status <> 'void') < c.max_attempts + e.extra_attempts,
      'every attempt is used; talk to the trainer', 'attempts_used');
    PERFORM quality.need((SELECT count(*) FROM training.course_question x WHERE x.id = ANY (NEW.questions) AND x.course_id = c.id AND x.active) = cardinality(NEW.questions), 'the questions belong to the course');
    NEW.status := 'started'; NEW.answers := '{}'; NEW.marks := '{}'; NEW.score := NULL; NEW.passed := NULL; NEW.pass_mark := c.pass_mark;
    NEW.attempt_no := (SELECT coalesce(max(attempt_no), 0) + 1 FROM training.course_attempt WHERE enrolment_id = e.id);
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.enrolment_id = OLD.enrolment_id AND NEW.user_id = OLD.user_id AND NEW.questions = OLD.questions AND NEW.attempt_no = OLD.attempt_no
    AND NEW.pass_mark = OLD.pass_mark AND NEW.started_at = OLD.started_at, 'an attempt stays as it was started', 'record_locked');
  PERFORM quality.need(e.status = 'assigned', 'the training is not open any more', 'record_locked');
  IF NEW.status = 'void' THEN
    PERFORM quality.need(OLD.status <> 'void' AND quality.filled(NEW.void_reason, 5) AND NEW.voided_by = me, 'an attempt is made void with the reason');
    PERFORM quality.need(me <> OLD.user_id, 'nobody makes their own attempt void', 'segregation_of_duties');
    PERFORM quality.need((NEW.answers, NEW.marks, NEW.score, NEW.passed) IS NOT DISTINCT FROM (OLD.answers, OLD.marks, OLD.score, OLD.passed), 'answers and marks stay on file', 'record_locked');
    RETURN NEW;
  END IF;
  IF OLD.status = 'started' THEN  -- handed in: the database marks what it can
    PERFORM quality.need(me = OLD.user_id AND NEW.status = 'to_mark', 'an attempt is handed in by the trainee');
    NEW.submitted_at := clock_timestamp(); NEW.marks := '{}';
  ELSIF OLD.status = 'to_mark' THEN
    PERFORM quality.need(NEW.status = 'marked' AND NEW.answers = OLD.answers AND NEW.submitted_at = OLD.submitted_at, 'answers stay as they were given', 'record_locked');
    PERFORM quality.need(NEW.marked_by = me AND me <> OLD.user_id, 'written answers are marked by somebody else', 'segregation_of_duties');
  ELSE
    PERFORM quality.need(false, 'a marked attempt stays as it is', 'record_locked');
  END IF;
  FOR q IN SELECT * FROM training.course_question WHERE id = ANY (OLD.questions) LOOP
    total := total + q.points;
    IF q.kind = 'short' THEN
      written := true;
      IF OLD.status = 'to_mark' THEN
        m := (NEW.marks ->> q.id::text)::numeric;
        PERFORM quality.need(m BETWEEN 0 AND q.points, 'give every written answer between 0 and its points');
      ELSE m := 0; END IF;
    ELSE
      m := CASE WHEN NEW.answers ->> q.id::text = q.correct::text THEN q.points ELSE 0 END;
      NEW.marks := NEW.marks || jsonb_build_object(q.id::text, m);
    END IF;
    got := got + m;
  END LOOP;
  IF OLD.status = 'started' AND written THEN RETURN NEW; END IF;
  NEW.status := 'marked'; NEW.marked_at := clock_timestamp();
  NEW.score := round(100 * got / total, 2); NEW.passed := NEW.score >= OLD.pass_mark;
  RETURN NEW;
END $$;

CREATE FUNCTION training.enrolment_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c record;
BEGIN
  SELECT * INTO c FROM training.course WHERE id = NEW.course_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(c.status = 'approved' AND NEW.status = 'assigned', 'training is assigned on an approved course', 'course_not_approved');
    NEW.assigned_at := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'assigned', 'completed or cancelled training stays as it is', 'record_locked');
  PERFORM quality.need(NEW.user_id = OLD.user_id AND NEW.course_id = OLD.course_id AND NEW.assigned_at = OLD.assigned_at AND NEW.source = OLD.source, 'training keeps its trainee and course', 'record_locked');
  IF NEW.extra_attempts <> OLD.extra_attempts THEN PERFORM quality.need(core.current_user_id() <> OLD.user_id, 'nobody gives themselves another attempt', 'segregation_of_duties'); END IF;
  IF NEW.status = 'completed' THEN
    IF OLD.user_id IS DISTINCT FROM core.current_user_id() THEN
      RAISE EXCEPTION 'training is completed by the trainee' USING ERRCODE = 'insufficient_privilege';
    END IF;
    PERFORM quality.need(quality.signed(NEW.signature_id, 'trained', 'training.enrolment', OLD.id), 'training is completed with the trainee''s signature');
    PERFORM quality.need(NOT training.needs_session(c.format) OR training.attended(OLD.id), 'the trainer signs your attendance first', 'attendance_needed');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM training.course_question q WHERE q.course_id = c.id AND q.active)
      OR EXISTS (SELECT 1 FROM training.course_attempt a WHERE a.enrolment_id = OLD.id AND a.status = 'marked' AND a.passed), 'pass the assessment before completing the training', 'assessment_required');
    PERFORM quality.need(NEW.certificate_no IS NOT NULL, 'a completed course has a certificate number');
    NEW.score := (SELECT max(a.score) FROM training.course_attempt a WHERE a.enrolment_id = OLD.id AND a.status = 'marked' AND a.passed);
    NEW.completed_at := clock_timestamp();
  ELSE
    PERFORM quality.need(NEW.certificate_no IS NULL AND NEW.completed_at IS NULL AND NEW.signature_id IS NULL AND NEW.score IS NULL, 'a certificate belongs to completed training');
    IF NEW.status = 'cancelled' THEN PERFORM quality.need(quality.filled(NEW.cancelled_reason), 'give a reason for cancelling training'); END IF;
  END IF;
  RETURN NEW;
END $$;

-- ---- programmes: more ways to say who and what ---------------------------------------------------------------------
ALTER TABLE training.curriculum
  ADD COLUMN kind text NOT NULL DEFAULT 'role' CHECK (kind IN ('induction', 'role', 'department', 'gmp', 'technical', 'other')),
  ADD COLUMN objectives text,
  ADD COLUMN refresher_months smallint CHECK (refresher_months BETWEEN 1 AND 60);
CREATE TABLE training.curriculum_audience (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  curriculum_id  uuid NOT NULL REFERENCES training.curriculum (id),
  department_id  uuid REFERENCES core.department (id),
  job_title      text CHECK (length(btrim(job_title)) >= 2),
  active         boolean NOT NULL DEFAULT true,
  CHECK (department_id IS NOT NULL OR job_title IS NOT NULL)
);
CREATE UNIQUE INDEX curriculum_audience_once ON training.curriculum_audience (curriculum_id, coalesce(department_id::text, ''), lower(coalesce(job_title, ''))) WHERE active;
CREATE TABLE training.curriculum_course (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  curriculum_id  uuid NOT NULL REFERENCES training.curriculum (id),
  course_code    text NOT NULL,
  active         boolean NOT NULL DEFAULT true
);
CREATE UNIQUE INDEX curriculum_course_once ON training.curriculum_course (curriculum_id, course_code) WHERE active;
CREATE TABLE training.curriculum_activity (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  curriculum_id  uuid NOT NULL REFERENCES training.curriculum (id),
  activity_code  text NOT NULL,
  active         boolean NOT NULL DEFAULT true
);
CREATE UNIQUE INDEX curriculum_activity_once ON training.curriculum_activity (curriculum_id, activity_code) WHERE active;

-- Who follows a programme today: by role, by department, by job title, or by both of these. Not people who left.
CREATE VIEW training.curriculum_person WITH (security_invoker = true) AS
  SELECT cr.curriculum_id, ra.user_id
    FROM training.curriculum_role cr JOIN training.curriculum c ON c.id = cr.curriculum_id AND c.active
    JOIN core.role_assignment ra ON ra.role_id = cr.role_id AND ra.active AND ra.valid_from <= current_date AND (ra.valid_to IS NULL OR ra.valid_to >= current_date)
    JOIN core.app_user u ON u.id = ra.user_id AND u.status <> 'disabled'
   WHERE cr.active
  UNION
  SELECT ca.curriculum_id, u.id
    FROM training.curriculum_audience ca JOIN training.curriculum c ON c.id = ca.curriculum_id AND c.active
    JOIN core.app_user u ON u.status <> 'disabled' AND (ca.department_id IS NULL OR u.department_id = ca.department_id)
     AND (ca.job_title IS NULL OR lower(btrim(u.job_title)) = lower(btrim(ca.job_title)))
   WHERE ca.active;

-- What each person must hold: one line for each document and course, whatever the number of programmes behind it.
CREATE VIEW training.requirement WITH (security_invoker = true) AS
  SELECT cp.user_id, 'document'::text AS kind, cd.document_id, NULL::text AS course_code, d.number AS ref, d.title,
         min(c.due_days) AS due_days, (array_agg(c.id ORDER BY c.due_days, c.code))[1] AS curriculum_id, array_agg(DISTINCT c.id) AS curricula, array_agg(DISTINCT c.name) AS programmes
    FROM training.curriculum_person cp JOIN training.curriculum c ON c.id = cp.curriculum_id
    JOIN training.curriculum_document cd ON cd.curriculum_id = c.id AND cd.active JOIN docs.document d ON d.id = cd.document_id
   GROUP BY cp.user_id, cd.document_id, d.number, d.title
  UNION ALL
  SELECT cp.user_id, 'course', NULL, cc.course_code, cc.course_code, co.title, min(co.due_days),
         (array_agg(c.id ORDER BY c.due_days, c.code))[1], array_agg(DISTINCT c.id), array_agg(DISTINCT c.name)
    FROM training.curriculum_person cp JOIN training.curriculum c ON c.id = cp.curriculum_id
    JOIN training.curriculum_course cc ON cc.curriculum_id = c.id AND cc.active
    JOIN training.course co ON co.code = cc.course_code AND co.status = 'approved'
   GROUP BY cp.user_id, cc.course_code, co.title;

-- ---- training on documents: more sources, impact of a new version, exceptions --------------------------------------------
ALTER TABLE training.assignment ADD COLUMN source_ref text;
ALTER TABLE training.assignment DROP CONSTRAINT assignment_source_check;
ALTER TABLE training.assignment ADD CONSTRAINT assignment_source_check CHECK (source IN ('curriculum', 'manual', 'retraining', 'refresher', 'need'));
DROP INDEX training.assignment_once;
DROP INDEX training.assignment_one_open_retraining;
CREATE UNIQUE INDEX assignment_once ON training.assignment (user_id, version_id) WHERE status <> 'cancelled' AND source IN ('curriculum', 'manual');
CREATE UNIQUE INDEX assignment_one_open_retraining ON training.assignment (user_id, version_id) WHERE status = 'assigned' AND source IN ('retraining', 'refresher', 'need');
CREATE INDEX assignment_by_document ON training.assignment (user_id, document_id);

CREATE TABLE training.version_impact (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  version_id    uuid NOT NULL UNIQUE REFERENCES docs.document_version (id),
  decision      text NOT NULL CHECK (decision IN ('retrain', 'no_retrain')),
  reason        text NOT NULL CHECK (length(btrim(reason)) >= 10),
  decided_by    uuid NOT NULL REFERENCES core.app_user (id),
  decided_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  signature_id  uuid NOT NULL REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1
);
CREATE FUNCTION training.version_impact_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v record;
BEGIN
  SELECT * INTO v FROM docs.document_version WHERE id = NEW.version_id;
  IF TG_OP = 'UPDATE' THEN PERFORM quality.need(NEW.version_id = OLD.version_id AND NEW.id = OLD.id AND NEW.signature_id <> OLD.signature_id, 'a changed decision needs a new signature', 'record_locked'); END IF;
  PERFORM quality.need(v.version_no > 1, 'the first version of a document is always trained');
  PERFORM quality.need(v.status IN ('draft', 'in_review', 'in_approval', 'approved', 'released'), 'the training impact is decided before the version is effective', 'version_locked');
  PERFORM quality.need(NEW.decided_by = core.current_user_id() AND NEW.decided_by <> v.author_id, 'the author of a version does not decide its training impact', 'segregation_of_duties');
  PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'training.version_impact', NEW.id), 'the decision needs a signature');
  NEW.decided_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE TABLE training.waiver (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  kind          text NOT NULL CHECK (kind IN ('waiver', 'equivalence', 'extension')),
  user_id       uuid NOT NULL REFERENCES core.app_user (id),
  document_id   uuid REFERENCES docs.document (id),
  course_code   text,
  reason        text NOT NULL CHECK (length(btrim(reason)) >= 10),
  evidence      text,
  file_id       uuid REFERENCES core.file_object (id),
  valid_until   date NOT NULL,
  status        text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'refused', 'ended')),
  requested_by  uuid NOT NULL REFERENCES core.app_user (id),
  requested_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  decided_by    uuid REFERENCES core.app_user (id),
  decided_at    timestamptz,
  decide_note   text,
  signature_id  uuid REFERENCES core.e_signature (id),
  end_reason    text,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK (num_nonnulls(document_id, course_code) = 1),
  CHECK (kind <> 'equivalence' OR quality.filled(evidence, 5))
);
CREATE INDEX waiver_by_user ON training.waiver (user_id) WHERE status = 'approved';
CREATE FUNCTION training.waiver_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.requested_by = me AND NEW.status = 'proposed', 'an exception is asked for in the signed-in person''s name');
    PERFORM quality.need(NEW.valid_until > current_date AND NEW.valid_until <= current_date + 1100, 'an exception ends on a later day, within three years', 'bad_date');
    RETURN NEW;
  END IF;
  PERFORM quality.need((to_jsonb(NEW) - ARRAY['status', 'decided_by', 'decided_at', 'decide_note', 'signature_id', 'end_reason', 'updated_at', 'row_version'])
    = (to_jsonb(OLD) - ARRAY['status', 'decided_by', 'decided_at', 'decide_note', 'signature_id', 'end_reason', 'updated_at', 'row_version']), 'what was asked for stays as written', 'record_locked');
  PERFORM quality.need((OLD.status, NEW.status) IN (('proposed', 'approved'), ('proposed', 'refused'), ('approved', 'ended')), 'this step does not follow the present state', 'record_locked');
  IF NEW.status = 'ended' THEN
    PERFORM quality.need(quality.filled(NEW.end_reason), 'give the reason');
  ELSE
    PERFORM quality.need(NEW.decided_by = me AND me <> OLD.requested_by AND me <> OLD.user_id, 'an exception is decided by somebody other than the person and who asked for it', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, CASE NEW.status WHEN 'approved' THEN 'approved' ELSE 'rejected' END, 'training.waiver', OLD.id), 'the decision needs a signature');
    PERFORM quality.need(NEW.status = 'approved' OR quality.filled(NEW.decide_note), 'give the reason for refusing');
    NEW.decided_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;

-- ---- activities, practical training, authorisation -----------------------------------------------------------------------
CREATE TABLE training.activity (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code           text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  version_no     smallint NOT NULL DEFAULT 1 CHECK (version_no > 0),
  number         text GENERATED ALWAYS AS (code || ' v' || version_no) STORED,
  title          text NOT NULL CHECK (length(btrim(title)) BETWEEN 3 AND 200),
  category       text NOT NULL CHECK (category IN ('manufacturing', 'packaging', 'sampling', 'weighing', 'gowning', 'cleaning', 'equipment', 'laboratory', 'warehouse', 'maintenance', 'documentation', 'other')),
  department_id  uuid REFERENCES core.department (id),
  risk           text NOT NULL CHECK (risk IN ('standard', 'critical')),
  description    text NOT NULL CHECK (length(btrim(description)) >= 10),
  checklist      jsonb NOT NULL CHECK (jsonb_typeof(checklist) = 'array' AND jsonb_array_length(checklist) BETWEEN 1 AND 60),
  criteria       text NOT NULL CHECK (length(btrim(criteria)) >= 5),
  min_runs       smallint NOT NULL DEFAULT 1 CHECK (min_runs BETWEEN 0 AND 50),
  valid_months   smallint NOT NULL CHECK (valid_months BETWEEN 1 AND 60),
  operation      text CHECK (operation IN ('batch_step', 'lab_result', 'calibration', 'maintenance', 'cleaning', 'issue')),
  scope_ref      text,
  reassess       boolean NOT NULL DEFAULT false,
  change_note    text,
  status         text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'submitted', 'approved', 'superseded', 'retired')),
  author_id      uuid NOT NULL REFERENCES core.app_user (id),
  approved_by    uuid REFERENCES core.app_user (id),
  approved_at    timestamptz,
  signature_id   uuid REFERENCES core.e_signature (id),
  status_reason  text,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code, version_no),
  CHECK (scope_ref IS NULL OR operation IS NOT NULL),
  CHECK (version_no = 1 OR quality.filled(change_note, 5))
);
CREATE UNIQUE INDEX activity_one_approved ON training.activity (tenant_id, code) WHERE status = 'approved';
CREATE UNIQUE INDEX activity_one_draft ON training.activity (tenant_id, code) WHERE status IN ('draft', 'submitted');

CREATE TABLE training.activity_need (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  activity_id  uuid NOT NULL REFERENCES training.activity (id),
  document_id  uuid REFERENCES docs.document (id),
  course_code  text,
  type_id      uuid REFERENCES training.qualification_type (id),
  active       boolean NOT NULL DEFAULT true,
  CHECK (num_nonnulls(document_id, course_code, type_id) = 1)
);
CREATE UNIQUE INDEX activity_need_once ON training.activity_need (activity_id, coalesce(document_id::text, course_code, type_id::text)) WHERE active;
CREATE FUNCTION training.activity_need_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need((SELECT status = 'draft' FROM training.activity WHERE id = NEW.activity_id), 'what an activity needs is changed only while it is a draft', 'version_locked');
  RETURN NEW;
END $$;

CREATE TABLE training.practical (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  activity_id   uuid NOT NULL REFERENCES training.activity (id),
  user_id       uuid NOT NULL REFERENCES core.app_user (id),
  trainer_id    uuid NOT NULL REFERENCES core.app_user (id),
  due_date      date NOT NULL,
  status        text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'ready', 'competent', 'not_competent', 'cancelled')),
  opened_by     uuid NOT NULL REFERENCES core.app_user (id),
  opened_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  trainee_signature uuid REFERENCES core.e_signature (id),
  ready_at      timestamptz,
  results       jsonb CHECK (jsonb_typeof(results) = 'array'),
  assessor_id   uuid REFERENCES core.app_user (id),
  assessed_at   timestamptz,
  outcome_note  text,
  signature_id  uuid REFERENCES core.e_signature (id),
  status_reason text,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE UNIQUE INDEX practical_one_open ON training.practical (user_id, activity_id) WHERE status IN ('open', 'ready');
CREATE INDEX practical_by_user ON training.practical (user_id, status);
CREATE TABLE training.practical_run (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id           uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  practical_id        uuid NOT NULL REFERENCES training.practical (id),
  done_on             date NOT NULL,
  reference           text,
  note                text NOT NULL CHECK (length(btrim(note)) >= 5),
  recorded_by         uuid NOT NULL REFERENCES core.app_user (id),
  recorded_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  trainer_authorised  boolean NOT NULL DEFAULT false
);
CREATE INDEX practical_run_by_practical ON training.practical_run (practical_id);

CREATE TABLE training.authorisation (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  user_id        uuid NOT NULL REFERENCES core.app_user (id),
  activity_id    uuid NOT NULL REFERENCES training.activity (id),
  practical_id   uuid NOT NULL REFERENCES training.practical (id),
  conditions     text,
  valid_until    date NOT NULL,
  status         text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'withdrawn', 'superseded')),
  granted_by     uuid NOT NULL REFERENCES core.app_user (id),
  granted_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  signature_id   uuid NOT NULL REFERENCES core.e_signature (id),
  status_reason  text,
  status_by      uuid REFERENCES core.app_user (id),
  status_at      timestamptz,
  restored_signature uuid REFERENCES core.e_signature (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE UNIQUE INDEX authorisation_one ON training.authorisation (user_id, activity_id) WHERE status IN ('active', 'suspended');
CREATE INDEX authorisation_by_user ON training.authorisation (user_id, status);

-- ---- where a person stands. Everything else asks these functions, so every screen and check gives the same answer --------
-- When the person was last trained on this version, or on an older one that needed no retraining since: training counts from
-- the newest version that asked for it. A matrix asks this for every person and document, so it goes by the indexes.
CREATE FUNCTION training.document_trained_at(p_user uuid, p_version uuid) RETURNS timestamptz LANGUAGE plpgsql STABLE AS $$
DECLARE doc uuid; this integer; since integer;
BEGIN
  SELECT v.document_id, v.version_no INTO doc, this FROM docs.document_version v WHERE v.id = p_version;
  SELECT max(x.version_no) INTO since FROM docs.document_version x WHERE x.document_id = doc AND x.version_no <= this
     AND NOT EXISTS (SELECT 1 FROM training.version_impact i WHERE i.version_id = x.id AND i.decision = 'no_retrain');
  RETURN (SELECT max(a.completed_at) FROM training.assignment a JOIN docs.document_version t ON t.id = a.version_id
           WHERE a.user_id = p_user AND a.document_id = doc AND a.status = 'completed' AND t.version_no BETWEEN coalesce(since, 0) AND this);
END $$;
CREATE FUNCTION training.course_trained_at(p_user uuid, p_code text) RETURNS timestamptz LANGUAGE plpgsql STABLE AS $$
DECLARE since integer;
BEGIN
  SELECT max(x.version_no) INTO since FROM training.course x WHERE x.code = p_code AND x.approved_at IS NOT NULL AND x.retrain;
  RETURN (SELECT max(e.completed_at) FROM training.enrolment e JOIN training.course t ON t.id = e.course_id
           WHERE e.user_id = p_user AND e.status = 'completed' AND t.code = p_code AND t.version_no >= coalesce(since, 0));
END $$;

-- done, waived, updating (trained before; new training is open and not late): the person may go on working.
-- assigned, overdue, failed, due_again, missing: not. none: there is nothing effective to be trained on.
CREATE FUNCTION training.document_state(p_user uuid, p_document uuid, OUT state text, OUT done_at timestamptz, OUT valid_until date, OUT due_date date, OUT open_id uuid)
LANGUAGE plpgsql STABLE AS $$
DECLARE ver uuid; src text; months integer;
BEGIN
  SELECT v.id INTO ver FROM docs.document_version v WHERE v.document_id = p_document AND v.status = 'effective';
  SELECT w.valid_until INTO valid_until FROM training.waiver w WHERE w.user_id = p_user AND w.document_id = p_document AND w.status = 'approved' AND w.kind <> 'extension' AND w.valid_until >= current_date ORDER BY w.valid_until DESC LIMIT 1;
  IF FOUND THEN state := 'waived'; RETURN; END IF;
  IF ver IS NULL THEN state := 'none'; RETURN; END IF;
  SELECT a.id, a.due_date, a.source INTO open_id, due_date, src FROM training.assignment a WHERE a.user_id = p_user AND a.document_id = p_document AND a.version_id = ver AND a.status = 'assigned' ORDER BY (a.source = 'retraining') DESC, a.due_date LIMIT 1;
  done_at := training.document_trained_at(p_user, ver);
  IF done_at IS NOT NULL THEN
    SELECT min(c.refresher_months) INTO months FROM training.curriculum c JOIN training.curriculum_document cd ON cd.curriculum_id = c.id AND cd.active AND cd.document_id = p_document
     WHERE c.active AND c.refresher_months IS NOT NULL AND EXISTS (SELECT 1 FROM training.curriculum_person cp WHERE cp.curriculum_id = c.id AND cp.user_id = p_user);
    valid_until := (done_at::date + make_interval(months => months))::date;
  END IF;
  IF open_id IS NOT NULL THEN
    state := CASE WHEN due_date < current_date THEN 'overdue' WHEN src = 'retraining' OR valid_until < current_date THEN 'assigned'
                  WHEN EXISTS (SELECT 1 FROM training.assignment a WHERE a.user_id = p_user AND a.document_id = p_document AND a.status = 'completed') THEN 'updating' ELSE 'assigned' END;
  ELSIF done_at IS NULL THEN state := 'missing';
  ELSIF valid_until < current_date THEN state := 'due_again';
  ELSE state := 'done'; END IF;
END $$;

CREATE FUNCTION training.course_state(p_user uuid, p_code text, OUT state text, OUT done_at timestamptz, OUT valid_until date, OUT due_date date, OUT open_id uuid)
LANGUAGE plpgsql STABLE AS $$
DECLARE c record; src text; extra integer;
BEGIN
  SELECT w.valid_until INTO valid_until FROM training.waiver w WHERE w.user_id = p_user AND w.course_code = p_code AND w.status = 'approved' AND w.kind <> 'extension' AND w.valid_until >= current_date ORDER BY w.valid_until DESC LIMIT 1;
  IF FOUND THEN state := 'waived'; RETURN; END IF;
  SELECT * INTO c FROM training.course WHERE code = p_code AND status = 'approved';
  IF NOT FOUND THEN state := 'none'; RETURN; END IF;
  SELECT e.id, e.due_date, e.source, e.extra_attempts INTO open_id, due_date, src, extra FROM training.enrolment e WHERE e.user_id = p_user AND e.course_id = c.id AND e.status = 'assigned';
  done_at := training.course_trained_at(p_user, p_code);
  valid_until := (done_at::date + make_interval(months => c.refresher_months))::date;
  IF open_id IS NOT NULL THEN
    state := CASE WHEN due_date < current_date THEN 'overdue'
                  WHEN c.max_attempts IS NOT NULL AND (SELECT count(*) FROM training.course_attempt a WHERE a.enrolment_id = open_id AND a.status = 'marked' AND NOT a.passed) >= c.max_attempts + extra THEN 'failed'
                  WHEN src = 'retraining' OR valid_until < current_date THEN 'assigned'
                  WHEN EXISTS (SELECT 1 FROM training.enrolment e JOIN training.course t ON t.id = e.course_id WHERE e.user_id = p_user AND t.code = p_code AND e.status = 'completed') THEN 'updating' ELSE 'assigned' END;
  ELSIF done_at IS NULL THEN state := 'missing';
  ELSIF valid_until < current_date THEN state := 'due_again';
  ELSE state := 'done'; END IF;
END $$;

CREATE FUNCTION training.requirement_state(p_user uuid, p_document uuid, p_code text, OUT state text, OUT done_at timestamptz, OUT valid_until date, OUT due_date date, OUT open_id uuid)
LANGUAGE plpgsql STABLE AS $$
BEGIN
  IF p_document IS NOT NULL THEN SELECT * INTO state, done_at, valid_until, due_date, open_id FROM training.document_state(p_user, p_document);
  ELSE SELECT * INTO state, done_at, valid_until, due_date, open_id FROM training.course_state(p_user, p_code); END IF;
END $$;

-- What an activity needs, and what this person has of it. blocks: without it the person is not authorised.
CREATE FUNCTION training.activity_needs(p_user uuid, p_activity uuid)
RETURNS TABLE (kind text, ref text, title text, document_id uuid, state text, valid_until date, due_date date, blocks boolean) LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN n.document_id IS NOT NULL THEN 'document' ELSE 'course' END, coalesce(d.number, n.course_code), coalesce(d.title, c.title, n.course_code), n.document_id, s.state, s.valid_until, s.due_date,
         s.state NOT IN ('done', 'waived', 'updating')
    FROM training.activity_need n LEFT JOIN docs.document d ON d.id = n.document_id LEFT JOIN training.course c ON c.code = n.course_code AND c.status = 'approved'
   CROSS JOIN LATERAL training.requirement_state(p_user, n.document_id, n.course_code) s
   WHERE n.activity_id = p_activity AND n.active AND n.type_id IS NULL
  UNION ALL
  SELECT 'qualification', t.code, t.name, NULL, CASE WHEN q.id IS NULL THEN 'missing' WHEN q.valid_until < current_date THEN 'expired' WHEN q.valid_until <= current_date + 30 THEN 'expiring' ELSE 'done' END,
         q.valid_until, NULL, q.id IS NULL OR q.valid_until < current_date
    FROM training.activity_need n JOIN training.qualification_type t ON t.id = n.type_id
    LEFT JOIN training.qualification q ON q.type_id = t.id AND q.user_id = p_user AND q.status = 'active'
   WHERE n.activity_id = p_activity AND n.active
$$;

-- authorised, attention (allowed, but something ends or is open), suspended, expired, lapsed (something it needs is
-- missing now), competent (assessed, nobody authorised it yet), in_training, not_authorised.
CREATE FUNCTION training.activity_state(p_user uuid, p_code text, OUT state text, OUT authorisation_id uuid, OUT valid_until date, OUT why text)
LANGUAGE plpgsql STABLE AS $$
DECLARE a record; cur record; missing text; soon text;
BEGIN
  SELECT * INTO cur FROM training.activity WHERE code = p_code AND status = 'approved';
  SELECT z.*, t.version_no INTO a FROM training.authorisation z JOIN training.activity t ON t.id = z.activity_id
   WHERE z.user_id = p_user AND t.code = p_code AND z.status IN ('active', 'suspended') ORDER BY t.version_no DESC LIMIT 1;
  IF NOT FOUND THEN
    SELECT CASE WHEN bool_or(p.status = 'competent' AND p.activity_id = cur.id) THEN 'competent' WHEN bool_or(p.status IN ('open', 'ready')) THEN 'in_training' ELSE 'not_authorised' END INTO state
      FROM training.practical p JOIN training.activity t ON t.id = p.activity_id WHERE p.user_id = p_user AND t.code = p_code;
    why := CASE state WHEN 'competent' THEN 'Assessed as competent, but not authorised yet' WHEN 'in_training' THEN 'Practical training is not finished' ELSE 'No authorisation' END;
    RETURN;
  END IF;
  authorisation_id := a.id; valid_until := a.valid_until;
  IF a.status = 'suspended' THEN state := 'suspended'; why := 'The authorisation is suspended: ' || a.status_reason; RETURN; END IF;
  IF a.valid_until < current_date THEN state := 'expired'; why := 'The authorisation ended on ' || a.valid_until; RETURN; END IF;
  IF EXISTS (SELECT 1 FROM training.activity x WHERE x.code = p_code AND x.version_no > a.version_no AND x.approved_at IS NOT NULL AND x.reassess) THEN
    state := 'lapsed'; why := 'The activity changed and needs a new assessment'; RETURN;
  END IF;
  SELECT string_agg(n.ref || ' (' || replace(n.state, '_', ' ') || ')', ', ' ORDER BY n.ref) FILTER (WHERE n.blocks), string_agg(n.ref || ' (' || replace(n.state, '_', ' ') || ')', ', ' ORDER BY n.ref) FILTER (WHERE n.state IN ('updating', 'expiring'))
    INTO missing, soon FROM training.activity_needs(p_user, coalesce(cur.id, a.activity_id)) n;
  IF missing IS NOT NULL THEN state := 'lapsed'; why := 'Not in place: ' || missing; RETURN; END IF;
  IF a.valid_until <= current_date + 30 THEN state := 'attention'; why := concat_ws(', ', 'Ends on ' || a.valid_until, soon);
  ELSIF soon IS NOT NULL THEN state := 'attention'; why := soon;
  ELSE state := 'authorised'; END IF;
END $$;
CREATE FUNCTION training.may_perform(p_user uuid, p_code text) RETURNS boolean LANGUAGE sql STABLE AS $$ SELECT state IN ('authorised', 'attention') FROM training.activity_state(p_user, p_code) $$;

CREATE FUNCTION training.practical_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); act record;
BEGIN
  SELECT * INTO act FROM training.activity WHERE id = NEW.activity_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.opened_by = me AND NEW.status = 'open' AND act.status = 'approved', 'practical training is opened on an approved activity');
    PERFORM quality.need(NEW.user_id <> NEW.trainer_id, 'nobody trains themselves', 'segregation_of_duties');
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status IN ('open', 'ready'), 'finished practical training stays as it is', 'record_locked');
  PERFORM quality.need(NEW.user_id = OLD.user_id AND NEW.activity_id = OLD.activity_id AND NEW.number = OLD.number AND NEW.trainer_id <> OLD.user_id, 'it stays with its person and activity', 'record_locked');
  IF NEW.status = OLD.status THEN RETURN NEW; END IF;
  IF NEW.status = 'ready' THEN
    PERFORM quality.need(OLD.status = 'open' AND me = OLD.user_id AND quality.signed(NEW.trainee_signature, 'trained', 'training.practical', OLD.id), 'the trainee signs that the practical training was given');
    PERFORM quality.need((SELECT count(*) FROM training.practical_run r WHERE r.practical_id = OLD.id) >= act.min_runs, format('%s supervised runs are needed first', act.min_runs), 'runs_missing');
    NEW.ready_at := clock_timestamp();
  ELSIF NEW.status = 'open' THEN
    PERFORM quality.need(quality.filled(NEW.status_reason), 'give the reason'); NEW.trainee_signature := NULL; NEW.ready_at := NULL;
  ELSIF NEW.status IN ('competent', 'not_competent') THEN
    PERFORM quality.need(OLD.status = 'ready', 'the trainee signs first that the practical training was given', 'not_ready');
    PERFORM quality.need(NEW.assessor_id = me AND me <> OLD.user_id, 'nobody assesses themselves', 'segregation_of_duties');
    PERFORM quality.need(act.risk <> 'critical' OR (me <> OLD.trainer_id AND NOT EXISTS (SELECT 1 FROM training.practical_run r WHERE r.practical_id = OLD.id AND r.recorded_by = me)),
      'for a critical activity the assessor is not the trainer', 'segregation_of_duties');
    PERFORM quality.need(jsonb_array_length(NEW.results) = jsonb_array_length(act.checklist) AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(NEW.results) r WHERE coalesce(r ->> 'result', '') NOT IN ('met', 'not_met', 'not_applicable')),
      'answer every point of the checklist', 'checklist_open');
    PERFORM quality.need(NEW.status = 'not_competent' OR NOT EXISTS (
        SELECT 1 FROM jsonb_array_elements(NEW.results) WITH ORDINALITY r(v, n) JOIN jsonb_array_elements(act.checklist) WITH ORDINALITY c(v, n) USING (n)
         WHERE r.v ->> 'result' = 'not_met' OR (r.v ->> 'result' = 'not_applicable' AND (c.v ->> 'critical')::boolean)),
      'a person is competent when every point is met; a critical point is never "not applicable"', 'points_not_met');
    PERFORM quality.need(quality.filled(NEW.outcome_note, 5) AND quality.signed(NEW.signature_id, 'qualified', 'training.practical', OLD.id), 'the assessment needs what was observed and the assessor''s signature');
    NEW.assessed_at := clock_timestamp();
  ELSE
    PERFORM quality.need(quality.filled(NEW.status_reason), 'give the reason for cancelling');
  END IF;
  RETURN NEW;
END $$;
CREATE FUNCTION training.practical_run_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p record;
BEGIN
  SELECT x.*, a.code INTO p FROM training.practical x JOIN training.activity a ON a.id = x.activity_id WHERE x.id = NEW.practical_id FOR UPDATE OF x;
  PERFORM quality.need(p.status = 'open', 'runs are recorded while the practical training is open', 'record_locked');
  PERFORM quality.need(NEW.recorded_by = core.current_user_id() AND NEW.recorded_by <> p.user_id, 'a run is recorded by who supervised it', 'segregation_of_duties');
  PERFORM quality.need(NEW.done_on <= current_date AND NEW.done_on >= p.opened_at::date, 'the day is between the start of the practical training and today', 'bad_date');
  NEW.trainer_authorised := training.may_perform(NEW.recorded_by, p.code); NEW.recorded_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION training.authorisation_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); p record; act record; missing text;
BEGIN
  SELECT * INTO act FROM training.activity WHERE id = NEW.activity_id;
  IF TG_OP = 'INSERT' THEN
    SELECT * INTO p FROM training.practical WHERE id = NEW.practical_id;
    PERFORM quality.need(NEW.status = 'active' AND act.status = 'approved', 'people are authorised for an approved activity');
    PERFORM quality.need(p.user_id = NEW.user_id AND p.activity_id = NEW.activity_id AND p.status = 'competent', 'a person is authorised after they were assessed as competent', 'not_competent');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM training.practical x WHERE x.user_id = p.user_id AND x.activity_id = p.activity_id AND x.status = 'not_competent' AND x.assessed_at > p.assessed_at),
      'a later assessment was not passed', 'not_competent');
    PERFORM quality.need(NEW.granted_by = me AND me <> NEW.user_id AND me <> p.assessor_id, 'a person is authorised by somebody other than themselves and the assessor', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'training.authorisation', NEW.id), 'an authorisation needs a signature');
    PERFORM quality.need(NEW.valid_until > current_date AND NEW.valid_until <= (p.assessed_at::date + make_interval(months => act.valid_months))::date, 'the authorisation ends within the validity of the assessment', 'bad_date');
    SELECT string_agg(n.ref || ' (' || replace(n.state, '_', ' ') || ')', ', ' ORDER BY n.ref) INTO missing FROM training.activity_needs(NEW.user_id, NEW.activity_id) n WHERE n.blocks;
    PERFORM quality.need(missing IS NULL, 'still missing: ' || coalesce(missing, ''), 'needs_missing');
    NEW.granted_at := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status IN ('active', 'suspended'), 'a withdrawn or replaced authorisation stays as it is', 'record_locked');
  PERFORM quality.need((to_jsonb(NEW) - ARRAY['status', 'status_reason', 'status_by', 'status_at', 'restored_signature', 'updated_at', 'row_version'])
    = (to_jsonb(OLD) - ARRAY['status', 'status_reason', 'status_by', 'status_at', 'restored_signature', 'updated_at', 'row_version']) AND NEW.status <> OLD.status, 'an authorisation cannot be changed; authorise again instead', 'record_locked');
  PERFORM quality.need(quality.filled(NEW.status_reason) AND NEW.status_by = me, 'give the reason');
  IF NEW.status = 'active' THEN
    PERFORM quality.need(me <> OLD.user_id AND quality.signed(NEW.restored_signature, 'approved', 'training.authorisation', OLD.id), 'an authorisation is restored with a signature, by somebody else', 'segregation_of_duties');
  END IF;
  NEW.status_at := clock_timestamp();
  RETURN NEW;
END $$;

-- ---- training needs --------------------------------------------------------------------------------------------------
CREATE TABLE training.need (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  source         text NOT NULL CHECK (source IN ('deviation', 'capa', 'audit', 'change', 'complaint', 'performance', 'role_change', 'absence', 'regulation', 'request')),
  source_ref     text,
  title          text NOT NULL CHECK (length(btrim(title)) BETWEEN 5 AND 200),
  detail         text NOT NULL CHECK (length(btrim(detail)) >= 10),
  status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'training', 'no_training', 'closed')),
  raised_by      uuid NOT NULL REFERENCES core.app_user (id),
  raised_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  document_id    uuid REFERENCES docs.document (id),
  course_code    text,
  due_date       date,
  decided_by     uuid REFERENCES core.app_user (id),
  decided_at     timestamptz,
  decide_note    text,
  close_note     text,
  closed_by      uuid REFERENCES core.app_user (id),
  closed_at      timestamptz,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE FUNCTION training.need_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.status = 'open' AND NEW.raised_by = me, 'a training need is raised in the signed-in person''s name');
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.number = OLD.number AND NEW.source = OLD.source AND NEW.source_ref IS NOT DISTINCT FROM OLD.source_ref AND NEW.raised_by = OLD.raised_by AND NEW.title = OLD.title AND NEW.detail = OLD.detail,
    'what was raised stays as written', 'record_locked');
  PERFORM quality.need((OLD.status, NEW.status) IN (('open', 'training'), ('open', 'no_training'), ('training', 'closed')), 'this step does not follow the present state', 'record_locked');
  IF NEW.status = 'closed' THEN
    PERFORM quality.need(NEW.closed_by = me AND quality.filled(NEW.close_note, 5), 'say what the training achieved');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM training.assignment a WHERE a.source = 'need' AND a.source_ref = OLD.number AND a.status = 'assigned')
      AND NOT EXISTS (SELECT 1 FROM training.enrolment e WHERE e.source = 'need' AND e.source_ref = OLD.number AND e.status = 'assigned'), 'the training from this need is still open', 'training_open');
    NEW.closed_at := clock_timestamp();
  ELSE
    PERFORM quality.need(NEW.decided_by = me AND quality.filled(NEW.decide_note, 5), 'the decision gives its reason');
    PERFORM quality.need(NEW.status = 'no_training' OR (num_nonnulls(NEW.document_id, NEW.course_code) = 1 AND NEW.due_date >= current_date), 'choose one document or course, and the day it is due');
    NEW.decided_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;

-- A change that needs training raises the question when it goes into implementation. A person answers it.
CREATE FUNCTION training.on_change() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, training, core, quality AS $$
BEGIN
  IF core.current_user_id() IS NOT NULL AND EXISTS (SELECT 1 FROM core.tenant_module WHERE module_code = 'training' AND enabled)
     AND NOT EXISTS (SELECT 1 FROM training.need WHERE source = 'change' AND source_ref = NEW.number) THEN
    INSERT INTO core.number_sequence (key, pattern, reset_yearly) VALUES ('training.need', 'TN-{YYYY}-{SEQ:4}', false) ON CONFLICT (tenant_id, key) DO NOTHING;
    INSERT INTO training.need (number, source, source_ref, title, detail, raised_by)
    VALUES (core.next_number('training.need'), 'change', NEW.number, left('Training for change ' || NEW.number || ': ' || NEW.title, 200),
            'The assessment of this change says that training is needed. Affected documents: ' || coalesce(nullif(btrim(NEW.documents_affected), ''), 'not named') || '.', core.current_user_id());
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER raise_training_need AFTER UPDATE ON quality.change_request FOR EACH ROW
  WHEN (NEW.status = 'implementation' AND OLD.status <> 'implementation' AND NEW.training_needed) EXECUTE FUNCTION training.on_change();

-- ---- effectiveness: also after a course ---------------------------------------------------------------------------------
ALTER TABLE training.effectiveness_check ALTER COLUMN assignment_id DROP NOT NULL,
  ADD COLUMN enrolment_id uuid UNIQUE REFERENCES training.enrolment (id), ADD COLUMN retraining_enrolment_id uuid REFERENCES training.enrolment (id), ADD COLUMN criteria text,
  ADD CONSTRAINT effectiveness_of_one CHECK (num_nonnulls(assignment_id, enrolment_id) = 1);

-- ---- the work itself: a step tied to an activity is refused without the authorisation -----------------------------------
CREATE FUNCTION training.check_operation(p_operation text, p_scope text[], p_user uuid) RETURNS void
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, training, core, docs, quality AS $$
DECLARE a record; s record;
BEGIN
  IF p_user IS NULL OR core.current_user_id() IS NULL OR NOT EXISTS (SELECT 1 FROM core.tenant_module WHERE module_code = 'training' AND enabled) THEN RETURN; END IF;
  FOR a IN SELECT code, title FROM training.activity WHERE status = 'approved' AND operation = p_operation
            AND (scope_ref IS NULL OR upper(btrim(scope_ref)) = ANY (SELECT upper(x) FROM unnest(p_scope) x)) ORDER BY code LOOP
    SELECT * INTO s FROM training.activity_state(p_user, a.code);
    IF s.state NOT IN ('authorised', 'attention') THEN
      RAISE EXCEPTION 'This work needs an authorisation for "%" (%). %', a.title, a.code, coalesce(s.why, 'No authorisation') USING ERRCODE = 'insufficient_privilege', HINT = 'not_authorised';
    END IF;
  END LOOP;
END $$;

CREATE FUNCTION training.on_operation() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, training, core AS $$
DECLARE scope text[];
BEGIN
  CASE TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME
    WHEN 'prod.batch_step' THEN
      SELECT ARRAY[m.code] INTO scope FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id WHERE b.id = NEW.batch_id;
      PERFORM training.check_operation('batch_step', scope, NEW.performed_by);
    WHEN 'lab.result' THEN
      SELECT ARRAY[s.code, NEW.test_key] INTO scope FROM lab.sample x JOIN lab.spec s ON s.id = x.spec_id WHERE x.id = NEW.sample_id;
      PERFORM training.check_operation('lab_result', scope, NEW.entered_by);
    WHEN 'eng.calibration' THEN
      SELECT ARRAY[a.number, a.kind] INTO scope FROM eng.asset a WHERE a.id = NEW.asset_id;
      PERFORM training.check_operation('calibration', scope, NEW.performed_by);
    WHEN 'eng.work_order' THEN
      SELECT ARRAY[a.number, a.kind] INTO scope FROM eng.asset a WHERE a.id = NEW.asset_id;
      PERFORM training.check_operation('maintenance', scope, core.current_user_id());
    WHEN 'eng.cleaning' THEN
      SELECT ARRAY[a.number, a.kind] INTO scope FROM eng.asset a WHERE a.id = NEW.asset_id;
      PERFORM training.check_operation('cleaning', scope, NEW.done_by);
    WHEN 'stock.movement' THEN
      SELECT ARRAY[m.code] INTO scope FROM stock.lot l JOIN stock.material m ON m.id = l.material_id WHERE l.id = NEW.lot_id;
      PERFORM training.check_operation('issue', scope, NEW.by_id);
  END CASE;
  RETURN NEW;
END $$;
CREATE TRIGGER zz_training_check BEFORE UPDATE ON prod.batch_step FOR EACH ROW WHEN (OLD.status = 'pending' AND NEW.status <> 'pending') EXECUTE FUNCTION training.on_operation();
CREATE TRIGGER zz_training_check BEFORE INSERT ON lab.result FOR EACH ROW EXECUTE FUNCTION training.on_operation();
CREATE TRIGGER zz_training_check BEFORE INSERT ON eng.calibration FOR EACH ROW WHEN (NEW.provider_id IS NULL) EXECUTE FUNCTION training.on_operation();
CREATE TRIGGER zz_training_check BEFORE UPDATE ON eng.work_order FOR EACH ROW WHEN (OLD.status = 'open' AND NEW.status = 'in_progress') EXECUTE FUNCTION training.on_operation();
CREATE TRIGGER zz_training_check BEFORE INSERT ON eng.cleaning FOR EACH ROW EXECUTE FUNCTION training.on_operation();
CREATE TRIGGER zz_training_check BEFORE INSERT ON stock.movement FOR EACH ROW WHEN (NEW.kind = 'issue') EXECUTE FUNCTION training.on_operation();

-- ---- notifications ---------------------------------------------------------------------------------------------------------
DO $$
DECLARE c record;
BEGIN
  FOR c IN SELECT conrelid::regclass AS tbl, conname, pg_get_constraintdef(oid) AS def FROM pg_constraint
            WHERE conrelid IN ('integration.webhook'::regclass, 'integration.notify_rule'::regclass) AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%excursion.action%' LOOP
    EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', c.tbl, c.conname);
    EXECUTE format('ALTER TABLE %s ADD CONSTRAINT %I %s', c.tbl, c.conname,
                   replace(c.def, '''excursion.action''::text', '''excursion.action''::text, ''training.overdue''::text, ''training.need_raised''::text'));
  END LOOP;
END
$$;
CREATE FUNCTION integration.on_training_need() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, integration, core, training AS $$
BEGIN
  PERFORM integration.emit('training.need_raised', jsonb_build_object('record', 'training_need', 'id', NEW.id, 'number', NEW.number, 'source', NEW.source, 'at', clock_timestamp()));
  RETURN NULL;
END $$;
CREATE TRIGGER emit_events AFTER INSERT ON training.need FOR EACH ROW EXECUTE FUNCTION integration.on_training_need();

-- When the worker last went through the company's training, and the last day it reported late training.
CREATE TABLE training.sync_state (
  tenant_id   uuid PRIMARY KEY DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  synced_at   timestamptz NOT NULL,
  overdue_on  date
);
-- One message a day for each company while training is late: how much, never about whom.
CREATE FUNCTION training.report_overdue(p_count integer) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, training, core, integration AS $$
BEGIN
  IF p_count < 1 THEN RETURN false; END IF;
  UPDATE training.sync_state SET overdue_on = current_date WHERE overdue_on IS DISTINCT FROM current_date;
  IF NOT FOUND THEN RETURN false; END IF;
  PERFORM integration.emit('training.overdue', jsonb_build_object('record', 'training', 'number', p_count::text, 'count', p_count, 'at', clock_timestamp()));
  RETURN true;
END $$;

-- ---- triggers, row security, audit trail, no deletion, rights -------------------------------------------------------------
CREATE TRIGGER profile_guard BEFORE INSERT OR UPDATE ON training.profile FOR EACH ROW EXECUTE FUNCTION training.profile_guard();
CREATE TRIGGER versioned_guard BEFORE INSERT OR UPDATE ON training.course FOR EACH ROW EXECUTE FUNCTION training.versioned_guard();
CREATE TRIGGER versioned_guard BEFORE INSERT OR UPDATE ON training.activity FOR EACH ROW EXECUTE FUNCTION training.versioned_guard();
CREATE TRIGGER content_guard BEFORE INSERT OR UPDATE ON training.course_item FOR EACH ROW EXECUTE FUNCTION training.course_content_guard();
CREATE TRIGGER content_guard BEFORE INSERT OR UPDATE ON training.course_question FOR EACH ROW EXECUTE FUNCTION training.course_content_guard();
CREATE TRIGGER activity_need_guard BEFORE INSERT OR UPDATE ON training.activity_need FOR EACH ROW EXECUTE FUNCTION training.activity_need_guard();
CREATE TRIGGER session_guard BEFORE INSERT OR UPDATE ON training.session FOR EACH ROW EXECUTE FUNCTION training.session_guard();
CREATE TRIGGER session_person_guard BEFORE INSERT OR UPDATE ON training.session_person FOR EACH ROW EXECUTE FUNCTION training.session_person_guard();
CREATE TRIGGER enrolment_guard BEFORE INSERT OR UPDATE ON training.enrolment FOR EACH ROW EXECUTE FUNCTION training.enrolment_guard();
CREATE TRIGGER course_attempt_guard BEFORE INSERT OR UPDATE ON training.course_attempt FOR EACH ROW EXECUTE FUNCTION training.course_attempt_guard();
CREATE TRIGGER version_impact_guard BEFORE INSERT OR UPDATE ON training.version_impact FOR EACH ROW EXECUTE FUNCTION training.version_impact_guard();
CREATE TRIGGER waiver_guard BEFORE INSERT OR UPDATE ON training.waiver FOR EACH ROW EXECUTE FUNCTION training.waiver_guard();
CREATE TRIGGER practical_guard BEFORE INSERT OR UPDATE ON training.practical FOR EACH ROW EXECUTE FUNCTION training.practical_guard();
CREATE TRIGGER practical_run_guard BEFORE INSERT ON training.practical_run FOR EACH ROW EXECUTE FUNCTION training.practical_run_guard();
CREATE TRIGGER practical_run_no_change BEFORE UPDATE ON training.practical_run FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER authorisation_guard BEFORE INSERT OR UPDATE ON training.authorisation FOR EACH ROW EXECUTE FUNCTION training.authorisation_guard();
CREATE TRIGGER need_guard BEFORE INSERT OR UPDATE ON training.need FOR EACH ROW EXECUTE FUNCTION training.need_guard();

DO $$
DECLARE t text; f text;
BEGIN
  FOREACH t IN ARRAY ARRAY['profile', 'course', 'course_item', 'course_question', 'session', 'session_person', 'enrolment', 'course_attempt', 'curriculum_audience', 'curriculum_course',
                           'curriculum_activity', 'version_impact', 'waiver', 'activity', 'activity_need', 'practical', 'practical_run', 'authorisation', 'need', 'sync_state'] LOOP
    PERFORM core.enable_tenant_rls(('training.' || t)::regclass);
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON training.%I FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE ON training.%I TO ardva_app', t);
    EXECUTE format('GRANT SELECT ON training.%I TO ardva_reporting', t);
    IF t <> 'sync_state' THEN
      EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON training.%I FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    END IF;
  END LOOP;
  FOREACH t IN ARRAY ARRAY['profile', 'course', 'session', 'enrolment', 'course_attempt', 'version_impact', 'waiver', 'activity', 'practical', 'authorisation', 'need'] LOOP
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON training.%I FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
  FOR f IN SELECT p.oid::regprocedure::text FROM pg_proc p WHERE p.pronamespace = 'training'::regnamespace LOOP
    EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC', f);
  END LOOP;
END
$$;
REVOKE UPDATE ON training.practical_run FROM ardva_app;
REVOKE ALL ON FUNCTION integration.on_training_need() FROM PUBLIC;
GRANT SELECT ON training.curriculum_person, training.requirement TO ardva_app, ardva_reporting;
GRANT EXECUTE ON FUNCTION training.attended(uuid), training.needs_session(text), training.document_trained_at(uuid, uuid), training.course_trained_at(uuid, text), training.document_state(uuid, uuid),
  training.course_state(uuid, text), training.requirement_state(uuid, uuid, text), training.activity_needs(uuid, uuid), training.activity_state(uuid, text), training.may_perform(uuid, text) TO ardva_app, ardva_reporting;
GRANT EXECUTE ON FUNCTION training.report_overdue(integer) TO ardva_app;
