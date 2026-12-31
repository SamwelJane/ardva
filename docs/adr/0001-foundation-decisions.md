# Decision records for phase P1

Each record: the decision, why, and what would make us revisit it.
Status of all records: accepted for P1, open to review at gate G1.

## ADR-001 One FastAPI application, modules inside it

One deployable with the foundation and the seven modules as packages. A record,
its audit entry and its signature are written in one database transaction, and
there is one system to validate. Revisit if one module's load needs its own
scaling.

## ADR-002 Tenancy by row-level security

Every company table has `tenant_id`; PostgreSQL policies limit every query to the
company set for the transaction (`app.tenant_id`, set with `set_config(..., true)`
so it ends with the transaction). The application role cannot bypass the
policies, and the owner is subject to them too (`FORCE ROW LEVEL SECURITY`).
The platform console uses its own role with no privilege on company tables; it
reaches a company only through `core.provision_tenant`. Tests:
`db/tests/test_foundation.sql` sections 1 and 3.

## ADR-003 SQL first, named queries

Migrations are reviewed SQL files in `db/sql`; Alembic only runs them in order.
Rules that protect records (no deletes, reasons for changes, append-only audit
trail, signatures by the signed-in person only, segregation of duties) live in
the database, so they hold whatever code writes to it. Services use named
queries in `backend/app/db/queries/*.sql`, and `tests/test_queries_run.py` runs
every one of them against a migrated database as the role the service uses.

## ADR-004 Built-in sign-in for P1; single sign-on through an adapter

The plan proposed Keycloak as the identity service, and listed that choice as an
open decision. P1 implements sign-in inside the API instead: scrypt passwords,
TOTP authenticator codes with replay protection, lock-out, idle sessions, and
badge with PIN for shared tablets, which a general identity product does not
offer out of the box. Signatures need a fresh password (and code where the
company asks), which is simpler and better controlled inside the application.
Company directories (Microsoft Entra ID, Google, others) will connect through an
OIDC/SAML adapter in P2; Keycloak can still sit behind that adapter for clients
who want it. **Decision needed from Ardva at gate G1:** confirm this, or keep
Keycloak as the primary identity service (then sign-in moves out of the API and
the signature re-authentication flow is redesigned).

## ADR-005 A small frontend toolchain

The plan named Vite, React Router, TanStack Query and React Hook Form. P1 uses
React with esbuild, a 40-line router on the History API and a small data hook,
because the foundation screens need little more, and every third-party package
in a validated system has to be assessed and kept up to date. Revisit when the
module screens in P2 need caching across screens or complex forms; adding
TanStack Query and React Hook Form then is a contained change.

## ADR-006 Audit trail integrity

Each company's events form a SHA-256 hash chain (`audit.hash_of`). The trail is
append-only: the application role has no UPDATE or DELETE privilege, and
triggers refuse changes even by the owner. A database superuser can switch
triggers off, which the chain still exposes (`audit.verify_chain`), and an
export can be verified offline with `backend/app/domain/audit_chain.py`, which
is tested to compute exactly the database's hashes.

## ADR-007 Module roles arrive with the module

A new company gets only the foundation roles. Switching a module on (a signed
change) adds that module's standard roles, so companies never see roles for
modules they do not use.

## ADR-008 Out-of-limit logbook values are recorded, not refused

Refusing a reading outside its limits would push people to write a different
number. The value is kept as read, flagged in the book, needs a comment and
always needs second-person verification.

## ADR-009 Effective-date activation

A version released for a future date becomes effective when that date comes.
The scheduled worker (`python -m app.worker`) does this for every company; the
same activation also runs at the start of a document read, so a document is
never shown out of date between worker runs. Either way the audit trail shows
the actor "System (effective-date activation)", never the reader.

## ADR-010 The standard logbook library comes from the prototype, converted once

`db/tools/gen_logbook_library.py` converts the prototype's catalogue: yes/no
becomes a yes/no column, pass/fail a choice; "person" columns (done by, checked
by) are dropped because every entry already records its author and verifier;
calculated columns were dropped at first and added in data migration 0011 once
calculated columns existed (ADR-013). The converted
library is reviewed as `db/data/logbook_library.json`, and a test checks every
logbook in it is a valid template.

## ADR-011 Training is tied to document versions

An assignment is for one version. A new effective version assigns training again
and cancels open training on the older one; completed training on older versions
stays in the record. Questions belong to a version and lock with it, so the
assessment a trainee passed is the one approved with the document.

## ADR-012 A scheduled worker without a message queue for P2

The plan named Redis and a worker queue. The only scheduled job in P2 is
effective-date activation, which needs no queue: `app.worker` loops over the
active companies every few minutes. A queue (for report generation, exports and
page reading) is added in P3 when those jobs exist.

## ADR-013 Calculated columns are worked out by the server and stored

A calculated column (duration, difference, sum, average) is computed by
`app.domain.logbook_schema.check_values` when the entry is saved and stored
with the typed values, so the record shows exactly what the system worked out
at the time, and a later change to the formula (a new template version) never
changes old entries. A typed value for a calculated column is refused. The
screen shows the same result while typing, only as a preview. Released
migration 0008 was not edited: 0011 adds the calculated columns to the library.

## ADR-014 Qualifications, visitors and effectiveness checks live in the Training module

They are personnel records and use the same people, roles and signatures, so
they sit in the `training` schema and switch on with the Training and
personnel module. Each rule that protects a GMP area (an assessor's signature
for a qualification, no clean-room entry for a visitor with a health concern
or without the briefing, a checker who is not the trainee) is enforced by a
database trigger or check as well as by the service. Other modules ask
`PersonnelService.is_qualified` before work that needs a qualification.

## ADR-015 Paper pages: the reader proposes, people record and check

Tesseract runs in the worker, not in the request, because reading takes seconds
and the page must never wait on it. It reads printed and clear writing well and
handwriting poorly, so its output is only a proposal: stored once as it was
read, shown beside the image with the unsure fields marked, and never written
into the logbook by itself. Every paper entry is typed by a person (attributable
to them, with the name written on the paper kept as `written_by`) and the page
is checked by someone else with one signature that covers the image's SHA-256
and every line. Checking the page instead of each line keeps the comparison with
the image as one act. A handwriting model can replace Tesseract later behind the
same `Reader` interface; the engine and version are recorded with every page.

## ADR-016 PDF/A-2b through pikepdf, checked twice

Ghostscript conversion was considered and not used: it re-renders the page and
can change what was signed off. Instead the PDF is drawn with embedded fonts
from the start and pikepdf adds what PDF/A needs (output intent, XMP) without
touching the page content, then validates the bytes it wrote with its PDF/A-2b
rules (taken from the veraPDF profiles; it approves only what it recognises).
PDF/A-2b, not 1b, because the draft watermark uses transparency. veraPDF runs in
CI as the independent check.

## ADR-017 Deviation and CAPA rules live in the database as well as the services

Each step of a deviation (who classifies, who writes the investigation, who
closes, what must be complete first) is checked by the service for a clear
message and again by `quality.deviation_guard`, so no other path into the
database (a script, a later module, a support fix) can skip a step. CAPAs are a
separate record type, not part of the deviation, because they come from other
sources too (audits, complaints, management review) and outlive the deviation.
The investigation due dates (30 days, 15 for critical) are defaults in
`app/services/quality.py`; a company setting for them comes with the company
procedures screen.

## ADR-018 One record page and one route set for the other quality records

Change control, complaints, returns, recalls, suppliers, audits and management
reviews share a shape: create, list, read, and named steps, some signed. The
API exposes them as `/api/v1/quality/{kind}` with an explicit request model for
every create and every step (`app/api/v1/quality_records.py`), and the services
keep one explicit method per step with its own permission and segregation of
duties checks (`app/services/quality_records.py`). The screen is one record
page driven by a spec per kind (`qualitySpecs.tsx`). Each rule is enforced again
by a guard trigger per table (0015), so the generic screen can never offer a
step the database would allow out of order. Deviations and CAPAs keep their own
pages because their investigation forms are richer.

## ADR-019 Management review figures are a snapshot

The review's inputs are calculated from the records when it is prepared (and
can be recalculated while it is a draft), then fixed when the meeting is held,
so the approved review shows exactly the figures management looked at.

## ADR-020 One record framework for the module services; the database computes the figures

Warehouse, production and laboratory records follow the same shape as the
quality records: a kind, a numbered record, steps that each take one request
model, child rows and signatures. The services share `RecordsBase`
(`backend/app/services/records_base.py`), which looks up the record, checks the
row version, takes signatures through `SignatureService` and collects wrong
signatures before any change is made. The API routes come from one factory,
`make_router` (`backend/app/api/v1/records_router.py`), and the screens from
one configurable record page with a base path per module. Adding a record type
means a migration, named queries, a handler per step and a screen spec, not a
new framework.

Figures that decide compliance are worked out by PostgreSQL, never sent by the
client: the stock of a lot is the sum of its movements (`stock.balance`), the
system quantity of a count, whether a batch value is within the master
record's limits (`within_limits`) and whether a laboratory result is within
specification (`within_spec`). The service reads them back to decide what
follows, such as opening an OOS investigation. Numbers travel from the browser
as decimal strings, so a value such as 0.1 is stored exactly.

Cross-module rules apply only when the other module is switched on: a batch is
released only when its deviations are closed if Quality management is on, and a
lot or batch needs an approved QC sample if the laboratory is on (ADR on module
independence).

## ADR-021 Trend statistics are judged as recorded; serial numbers are random

Out-of-trend checks run when a value is recorded, in Python
(`app/domain/statistics.py`), because the rules (individuals chart limits from
the moving range, the eight Nelson rules, the change from the initial
stability result) are clearer and easier to verify there than in SQL. Every
formula is written out in the module and checked against hand-worked figures.
A new batch value is judged against up to 30 earlier batches (at least 8), so
an unusual value cannot widen its own limits and hide itself. The trend chart
judges each point the same way, so the chart and the out-of-trend records
always agree. The database still decides whether a value is within its
specification or limits (ADR-020); a statistical signal never overrides that.

Serial numbers are 12 characters drawn with `secrets` from 32 letters and
digits that are not easily misread (no 0, O, 1, I): about 1.2 × 10^18
possibilities, so the chance of guessing a valid number is far below the 1 in
10,000 that serialisation rules for medicines commonly require. The database
keeps them unique per GTIN, limits them to one per pack received, and refuses
to ship a serialised order without one shipped serial per pack. Reporting to
national verification repositories is not built: it is per country and per
client, and is listed as an integration.

## ADR-022 Fitness for use is derived, never stored

An asset's fitness for use, its next calibration date and its qualification
state are SQL functions over its records (`eng.fit_for_use`,
`eng.calibration_due`, `eng.qualification_state`), not columns someone sets.
A calibration approved, a PQ approved or a breakdown verified changes the
answer at once, and nobody can mark an asset fit while a record says
otherwise. Other modules (batch records, logbooks) can call the same function
when they need to check equipment before use. Reliability figures are worked
out from verified breakdowns in `app/domain/reliability.py`, with the method
chosen by how many failures there are (means only below five, a Weibull fit
from five), as the plan describes.

## ADR-023 One calculation per KPI, from the records it opens

Each of the 63 KPIs is one entry in `app/kpi/catalogue.py` and one named query
in `app/db/queries/kpi.sql`. The query returns the records behind the figure,
each marked as counting in the numerator, the denominator or with an amount;
the engine works the figure out from those rows and nothing else. Every
dashboard tile, chart point and KPI page calls the same engine, so a figure is
the same everywhere and always opens exactly the records it counts (tested for
every ratio and count KPI in `tests/test_kpi.py`).

Month boundaries are the company's calendar months in its time zone, passed to
the queries as both times and dates so date columns (due dates) and time
columns (closures) are cut at the same local midnight.

Month-end positions come in two kinds. Those that can be worked out for any
past date from immutable records (backlog, overdue actions, stock near expiry,
qualification as approved by then) are recalculated. Those that depend on
today's state (a supplier's status, a plan's next due date) are saved once by
the scheduled worker after the month ends, insert-only, and read back; a month
without a saved value says so rather than showing today's figure for it.

Targets have history: each change is a new signed row, never an update.

## ADR-024 Governance records feed the KPIs directly

The computerised systems register, audit trail reviews, ALCOA+ assessments, the
validation master plan and the AI register are ordinary GMP records with the
same guards, signatures and audit trail as the rest, and the KPIs that measure
them (KPI-02, 10, 11, 53, 61, 62, 63) read them like any other. The AI rules
from the plan are database constraints: a model in a GMP use cannot be
learning, generative or without human review, and cannot be approved before it
is validated. Imports keep each file's SHA-256 with a uniqueness constraint per
source, and write rows through the same tables (and checks) as typed records.


## ADR-025 Dashboard panels and "Needs attention" read records, never work out KPIs

The plan's special charts (scorecard by area, raised against closed, ranked categories, open items by age,
yield by product, the laboratory control chart, validation status, what falls due in six months) come from
`backend/app/kpi/extras.py` and `kpi_extras.sql`. They count records; where a panel restates KPIs (the
scorecard) it takes the engine's states. "Needs attention" lists the records themselves as they stand today,
each linked to its page. A department filter limits every KPI whose records carry a department; the others are
marked "Site figure" rather than shown as if they were filtered.

## ADR-026 Numbered reports are snapshots of the engine's figures

RPT-512 (monthly QMS performance), RPT-513 (annual quality report), RPT-514 (inspection readiness package) and
RPT-515 (management review KPI pack) copy what the KPI engine gives the dashboards for their months into the
report's content, which the database keeps unchanged with its SHA-256. Numbers are `<code>-<period>-R<revision>`;
preparing again gives the next revision, and approving it supersedes the earlier one. Prepared, reviewed and
approved are three signatures by three people, enforced by the database. The PDF/A is drawn from the content, so
a report printed later shows the figures it was approved with. The RPT numbers 513 to 515 are assigned here; the
plan names RPT-512 only.

## ADR-027 History is loaded by one audited loader with rehearsal and approval

Record guards set dates to now and demand each step's signature, so migrated history cannot go through them.
One function, `migration.load`, owned by the schema owner, inserts a load's rows with row triggers off
(`session_replication_role`, granted to the owner alone by a cluster file), checks every foreign key, compares
every field and the checksums of source and loaded rows, counts records before and after, and writes one
`HISTORY_LOAD` audit event per record naming the load. A rehearsal undoes the load inside the function and keeps
the report. A live load needs a rehearsal that reconciled and QA's approval with a signature by another person;
the same file is never loaded twice. The only exception is labelled demo history in a demo company, which the
database checks. History loads raise no events (no webhooks for last year's deviations).

## ADR-028 Integrations leave through a transactional outbox

Events (deviation reported, critical, closed; batch released, rejected; action-level excursion; report approved)
are written by database triggers into `integration.outbox` in the same transaction as the change, so nothing is
sent for a change that was undone and nothing is lost if delivery fails. The worker delivers webhooks (HMAC-SHA256
signature over timestamp and body, delivery id for de-duplication), email (SMTP) and SMS (an HTTPS gateway) and
retries after 1, 5, 30, 120 and 360 minutes, then marks the message abandoned. Messages name the record, never
people or details. The outbound API is read-only, keyed per client system with scopes and an expiry of at most a
year, keeps only the key's SHA-256, logs every call, and is rate-limited.

## ADR-029 Reporting store and role sync

Dashboards, KPI pages and reports read through `ARDVA_REPORTING_DATABASE_URL` when it is set (role
`ardva_reporting`, read-only, row-level security as for the application, no access to secrets), which can point
at a streaming replica; the session is always checked on the primary first. Companies that switched a module on
before a release added permissions or roles to it get them through a role sync that only adds, previewed and
applied with a reason by the company administrator.

## ADR-030 Performance, security and recovery are tested, not assumed

A volume run (`backend/tests/perf`) loads a large site's year and times the dashboards, every KPI, the reports,
the longest lists and the audit chain against stated targets; it found the executive and quality dashboards at
9-10 s and led to the indexes of `0028_kpi_indexes.sql` and to computing baseline months only for falling or
rising targets (now 1.3 s and 0.3 s). Tenancy separation is checked over the whole catalogue so a new table
cannot be forgotten; OWASP checks are generated from the route table. The disaster recovery rehearsal restores
a base backup and replays WAL to a point in time, then verifies every company's audit chain and the counts at
that time. The on-premise installer ends with an installation qualification report against the approved
configuration of the build.

## ADR-031 The validation package is generated from the requirements and the executed tests

`validation/requirements.csv` holds every numbered user requirement with its clause, specification, the tests
that prove it and its risk ratings (patient safety, product quality, data integrity); the highest rating sets the
test depth (computer software assurance). `validation/oq/run_oq.py` runs every suite and keeps each log with its
SHA-256; `validation/build_docs.py` maps the results to the requirements and writes the traceability matrix, the
Part 11 and Annex 11 matrix, the OQ report and the validation summary. A test that could not run is "not executed",
never passed; open items (including work not done yet) are a register the summary lists, and the release decision
stays with Ardva QA's signature. The ratings were proposed by the build team from the requirement text and are for
the validation lead and the GMP expert to review.

## ADR-032 The client's PQ is executed and signed in the system

Validation protocols, scripts, runs, step results and test deviations are GMP records with the same guards as the
rest (schema `val`): QA, not the author, approves a protocol before execution; scripts are fixed once approved;
the tester records each step in order and cannot change it; a failed step needs a test deviation before the run
is signed "executed" (a new signature meaning); QA closes deviations with the retest decision and closes the
protocol only when every script passed or its failure was accepted without a retest. The client pack templates
are generic and adapted by the client while they are drafts. Training accounts are made only in a demo company,
in the administrator's name; nothing in the tooling signs in anyone's name or provisions a company outside the
platform console.

## ADR-033 One classification of modules and sub-modules drives the menu

The seven modules and their numbered sub-modules come from the approved design and are kept in one list
(`frontend/src/lib/modules.ts`). Each module is its own menu group, in the design's order, with the design's menu
headings; a screen is listed where the design places it, not where its tables live, and keeps needing its own
module switched on (the module switch and the backend checks are unchanged). If the module a screen is listed in
is off, the screen falls back to its own module, so switching a module off never hides another module's screens.
`docs/modules.md` is generated from the same list, so the documented classification and the menu cannot drift
apart; sub-modules without a screen are shown as such rather than left out.

## ADR-034 Single sign-on is OpenID Connect, linked by the person, and never signs a record

The adapter foreseen in ADR-004 is built for OpenID Connect (code flow with PKCE; Entra ID, Google, Keycloak and
others). SAML is not built: a company that has only SAML puts a broker such as Keycloak in front. Each person links
their own directory account after signing in and giving their password again. Accounts are never matched by e-mail,
because whoever controls an address in the directory could then take over an account here. Signing in returns to a
page of the web app, which posts the code, so the session cookies stay `SameSite=Strict`. The directory's second
factor replaces ours only when the company chooses it and the token says one was used. Electronic signatures still ask
for the password (and code) of this system, so everyone keeps one. Only RS256, PS256 and ES256 tokens are accepted,
and the client secret is sent only to the directory it was entered for. An administrator can unlink an account; that
ends its sessions.

## ADR-035 Files go to a volume or to an S3-compatible store

`ARDVA_FILE_STORAGE` chooses `local` (on-premise default) or `s3`. The database keeps each file's SHA-256 as before
and it is checked at every download; uploads also send the checksum to the store. A missing or altered file is an
integrity failure and is logged; a store that does not answer is an outage and says so. Production refuses a store
without TLS. `python -m app.cli copy-files` moves an installation from a volume and reads every copy back.

## ADR-036 The cloud runs the same images from a Helm chart, on a platform made by Terraform

The chart (`deploy/helm/ardva`) suits any Kubernetes; the Terraform (`deploy/cloud/terraform`) is for AWS: EKS Auto
Mode, RDS PostgreSQL 16 and S3. The region has no default because it is the client's data protection decision. The
migration job runs as the managed database's administrator, which is not a superuser. The application's cloud identity
may read and add files but not delete them.
