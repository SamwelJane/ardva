# Production and QC laboratory: result and test report

1 January 2027, branch `ux/eqms-transformation`. The assessment and gap analysis, written before the change, are in
`10-production-lab-assessment.md`; the numbers below (P1, 27 and so on) are from there.

This is a development test report, not a validation, and no statement of compliance. The change needs change control, an
impact assessment and an OQ run by the validation lead before a client uses it.

## 1. What there is now

### Already available, and kept

Versioned master batch records and specifications approved with a signature by someone else; line clearance by two people;
steps in order; critical steps verified by a second person; release by a QA person who took no part; samples reviewed by someone
who entered no result; results that are never changed; the OOS investigation in two phases; out-of-trend rules, control charts and
capability; methods; stability studies; numbering, audit trail and signatures. No record, address, API path or approval was removed.

### Improved

| Part | Change |
| --- | --- |
| Release (P1, P7) | The database refuses it while a sample, OOS, out-of-trend record, correction, reconciliation or deviation is open, or when no sample was tested to the right specification |
| Deviation numbers (P2) | Must exist in Quality management when that module is on |
| Dispensing (P3, P4) | Several lots for one step, gross and tare, balance, tolerance; quantities follow the planned batch size (section 4) |
| Results | Replicates with mean and RSD; assay, titration and loss on drying worked out from the raw figures, with the formula shown |
| Traceability (P6) | A result names its instrument, reagents and method version, a step its equipment. Unfit or expired ones are refused |
| Replaced specification (P8) | The reviewer sees that the limits are from a version since replaced |
| Batch page | Plan, stages, what stands in the way of the next decision, required and recorded side by side, materials, samples, quality records, files, signatures with what each was for |
| Menu | Overview, Production management, QC laboratory, Laboratory resources, Performance |

### New

| Part | What it does |
| --- | --- |
| Overview | Production, QC laboratory, and what holds up both. Each figure opens the records it counts |
| Production orders | Product, quantity, day, priority; approved by someone other than the author; batches and quantity released |
| Schedule | Lines and days, plan above what happened, double booking shown, moved only with a reason, first plan kept |
| Batch hold (10) | By a supervisor or QA; nothing is recorded until someone else in QA lifts it |
| In-process readings (6) | Repeated readings with their interval; the system works out the mean |
| Corrections (11) | Asked for with a reason, decided and signed by a second person, both values kept. Not possible for a result out of specification |
| Reconciliation, yield limits (7, 8) | With the formula; a deviation when outside the limit |
| Packaging (9) | A packaging master record and batch that name their bulk batch |
| Production review (12) | Signed, by someone who did not complete the batch |
| Sample handling (14, 15) | Receipt, analyst and day for each test, label, retention, disposal |
| Reagents and standards (18) | Approved by a second person; dates, opening, strength, and every result they were used for |
| Stability schedule, instrument view (19, 20) | Across all studies; from the engineering register, no second list |
| Reports, prints, files (22, 25) | 13 reports with a file; batch record, certificate of analysis and labels as PDF; printouts attached and never removed |
| Procedures and rules (23, 24) | Controlled documents linked to the work; three rules a company can switch on |

### Later

Connected balances and instruments (27), a schedule that plans itself (28), only qualified people offered for a step (29), rework
and reprocessing (30), laboratory notebook and microbiology (31), suggestions by AI (32). Each needs a named system, data
the company does not record yet, or its own change control. Nothing of this is simulated in the screens.

## 2. Mandatory, recommended, future

| Class | Parts |
| --- | --- |
| Always enforced | P1 to P3, P7; holds; corrections by two people; approved orders; approved reagents in date; fit equipment, when one is named |
| Enforced once written in the master record or specification | Yield limits, reconciliation, readings, tolerance, equipment to name, replicates, RSD, rounding |
| Enforced once switched on | Production review before release, sample receipt before results, an instrument with every measured result |
| Recommended | Plan with line and person, due days, retention, linked procedures |
| Information only | Overview, schedule conflicts, material shortage, reports |

The rules are enforced by the database and the service. The screens only leave out what would be refused.

## 3. Who works where

| Role | Starts with |
| --- | --- |
| Production planner (new) | Orders and schedule |
| Production manager (new) | Orders to approve, records to review, rules |
| Operator, supervisor | The batch: the next step, readings, verification, corrections |
| QC manager (new) | Tests to assign |
| Analyst, reviewer | Own tests and reagents; results and corrections to decide |
| QA batch release | Completed batches with what is still open |

My tasks lists each of these. Navy and white with green, amber and red are kept, always with words beside the colour.

## 4. Database, API, calculation and integration changes

| Change | Detail |
| --- | --- |
| Migration | `0034_production_lab_management.sql` (Alembic `0028_production_lab_management`): twelve new tables, new columns, stricter guards. No table or column is renamed or removed |
| Security | Every new table has row security per company, the audit trigger and no deletion |
| **Calculation changed** | Material quantities and their limits in **new** batches are `quantity × planned size ÷ master size`, to three decimals. Before, a batch of another size asked for the quantity of the master size. Existing batches keep their figures |
| Rounding | Only when the specification names the decimals: half away from zero, before the comparison with the limits. The figure before rounding is kept |
| API | New kinds `orders` and `reagents`, new steps on batches and samples, `overview`, `schedule`, `stability-schedule`, `instruments`, `reports`, `settings`, `lookups`, `procedures`, prints and labels under `/api/v1/production`. Existing paths are unchanged |
| Permissions | Seven new: `plan.manage`, `plan.approve`, `batch.review`, `sample.assign`, `reagent.manage`, `reagent.approve`, `production.settings`. The list of names of active people may also be read with `plan.manage` and `sample.assign`, to choose a person |
| Warehouse | Lots are checked and taken from stock as before; shortage and reservations are read |
| Quality management | Checks deviation numbers; records that name the batch are listed on it |
| Engineering | Gives lines, equipment and instruments with their fitness. A batch record now names the equipment (item 29 of the engineering report) |
| Document management | Linked procedures open in the version in force |
| Data analytics | Unchanged; control charts stay there and are also reached from this menu |

## 5. Before using it

1. Back up, then apply the migration. The new pages do not work before it.
2. A company that already uses production opens Administration, Roles, "Updates to standard roles" and takes the changes.
   Until then nobody can write orders, assign tests or approve reagents.
3. Batches that are completed but not released must meet the stricter release rules. Batches made before the change need an approved
   sample like any other.
4. Add yield limits, stages, equipment and items to reconcile in a **new version** of each master batch record.
5. Register the reagents and standards in use, and decide on the three rules when their procedures are ready.

## 6. Tests

| Check | Result |
| --- | --- |
| Type check and build of the screens | Passed |
| Backend suite, 42 files | 1,630 tests: 1,621 passed at the first run, 2 skipped (they need `numpy` and an S3 server). The other 9 depend on the date (below) and passed with the clock set to the middle of the month |
| Database suites, 25 files | 646 passed, 0 failed |
| All 24 browser suites, desktop and phone | 1,344 passed, 0 failed |
| One order through the real screens and server | Passed: 28 steps by 9 people, from the order to the release by QA, with sample, correction, reconciliation, reagent and prints |
| Migration on a copy of the Pharm Dawa demo company | Passed. 261 batches, 292 samples, 1,451 results, all signatures and audit entries are the same before and after |
| Production pages, 13 reports and prints on that copy, desktop and phone | No script errors, no sideways scrolling; each report answers within a second |
| `ruff`, `mypy` | 1 and 31 findings in demo data and analytics files that were there before; none in this module |

The 9 tests are in `test_kpi`, `test_governance`, `test_reports` and `test_reconciliation`. They ran within the first hours of a
month, while the server (UTC) was still in December and the company already in January. Eight of them fail in the same way
without this change; the ninth compares a figure worked out over the hours of the month so far.

New: `test_production_lab.py` (14 tests of the service, also by the wrong person and out of turn),
`db/tests/test_production_lab.sql` (57 checks that the database refuses what a program must not do),
`test_production_ui.py` (132 checks). All run in CI.

### Changes to existing tests

| Test | Change | Why |
| --- | --- | --- |
| `test_stream_c.sql` | A batch without its own approved sample is now refused; the test then approves one and releases | P1: this test used to release a batch with no sample of its own |
| `test_stream_c.sql`, `test_stream_c2.sql`, `test_stream_c.py` | Eight production roles instead of five | Three new roles |
| `test_stream_c_ui`, `test_stream_c2_ui` | Fields chosen from a list, the form in pages | Master records and specifications are chosen, not typed |
| `test_modules_ui` | Names of the groups; master records and process trends open under Production | The menu changed |
| `test_queries_run` | Values for the new queries | It runs every query of the system |

### Found by testing and corrected

| Finding | Correction |
| --- | --- |
| The search query named a column that does not exist, so the search of the whole system failed for people who may read production | Corrected; a test now searches for a batch, an order and a reagent |
| Reports "until today" used the server's day: work after midnight in the company's time zone was missing | This module uses the company's day |
| A planner and a QC manager could not open the list of people when assigning work | Permission extended, with a test |
| Signatures on steps, corrections and reconciliations were stored but not listed on the batch or its print | Listed with what each was for |

## 7. Limits and open points

1. Readings and weights are typed. No balance or instrument is connected.
2. The schedule shows double booking and shortage; it does not stop them.
3. Warehouse and engineering reports still take "today" from the server (UTC), so for a few hours around midnight they can miss
   the last day. Found here, not changed here.
4. The demo company's batches were loaded without steps. Its batch pages show "0 steps"; orders, plans and reagents start empty.
5. A person's qualification is not checked when a step is recorded (29).
6. Only Chromium was used. Other browsers, real phones and screen readers were not tried.
7. Requirements URS-180 to URS-197 have proposed risk ratings, for the validation lead to review.
