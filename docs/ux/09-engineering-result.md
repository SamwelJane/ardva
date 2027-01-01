# Facility and engineering: result and test report

31 December 2026, branch `ux/eqms-transformation`. The assessment and gap analysis, written before the change, are in
`08-engineering-assessment.md`; the numbers below (F1, 7 and so on) are from there.

This is a development test report, not a validation, and no statement of compliance. The change needs change control, an
impact assessment and an OQ run by the validation lead before a client uses it.

## 1. What there is now

### Already available, and kept

Asset register, calibration with its tolerance decision, qualification stages in order, preventive, breakdown, corrective and
modification work with a second person, reliability, monitoring with excursions, cleaning with hold times, pest control,
waste, My tasks, the KPIs and all signatures. No record, address, API path or approval was removed.

### Improved

| Part | Change |
| --- | --- |
| Return to service (F1) | Signed, for a GMP-critical asset, by a supervisor or QA who did not take it out |
| Fit for use (F2, F4) | One function gives every reason: also a rejected calibration, work in progress, work not verified, impact not assessed |
| Work that affects GMP (F3) | Opens an impact assessment; the asset waits for it |
| Cancelling a breakdown (F5) | GMP-critical assets: before the work starts, by a supervisor who did not report it |
| Deviation and change numbers (F6) | Must exist in Quality management when that module is on. A modification starts only with an approved change |
| Reference standards (F7) | A calibration names a registered standard whose certificate covered the day |
| Retiring (F8), contractors (F9) | Not with open work; only approved suppliers from the register |
| Asset page | State and reason first, then place, owner, life, calibration, performance, plans, parts, documents, work, quality events |
| Work order page | Steps with who and when, and what the work waits for; checklist, permits, hours and parts on one page |
| Forms | Assets, standards, areas, people and documents are chosen, not typed. A form opened from an asset or a scan is already filled in |
| Equipment performance | A 90 per cent range beside the mean time between breakdowns |
| Menu | Overview, Equipment, Calibration and qualification, Maintenance, Facilities and utilities, Hygiene and waste, Reports and procedures |

### New

| Part | What it does |
| --- | --- |
| Areas | Site, building, floor, room, with the assets, points and stations in each |
| Criticality | High, medium or low with its basis |
| Impact assessments | Opened by the system or by hand, assessed by validation, closed by QA. After a failed calibration they show the batches made since the last good one |
| Reference standards | Each certificate, who issued it, what it is traceable to, until when |
| Requirements and tests | Which user requirement each qualification test shows, and which is not yet shown |
| Planning | Assigned person, dates, hours, contractor, on hold with the reason; board and calendar |
| Checklists, hours, inspections | From the plan to each work order; every item answered before the work is done |
| Permits to work | Hazards, precautions, isolation points with their locks; issued and closed by someone other than who asked |
| Parts | Requested from the warehouse on a requisition; the asset names its spare parts and shows the warehouse's stock |
| Cleaning and pest schedules | Overdue and missed cleaning; stations past their interval |
| Overview, utilities, reports, scan, labels, procedures | Section 3 |

### Later

Equipment named in the batch record (29), live readings from a building management system (30), meters and maintenance by
running hours (31), costs (32), temperature mapping studies (33), pest control site map (34), work without a connection (35).
Each needs a named system, data the company does not record yet, or its own change control.

## 2. Mandatory, recommended, future

| Class | Parts |
| --- | --- |
| Always enforced | F1 to F5, F8, F9; second persons and signatures; the checklist, when the plan has one; the permit, when the work needs one |
| Enforced once set up | Registered standards (from the first one on); deviation and change numbers (while Quality management is on) |
| Recommended | Areas, criticality, cleaning plans, requirements on GMP-critical assets, linked procedures |
| Information only | Overview, calendar, performance, chance of a breakdown |

The rules above are enforced by the database and the service. The screens only leave out what would be refused.

## 3. Screens and how they are built

| Screen | Content |
| --- | --- |
| Overview | Three groups of figures: may it be used, maintenance, to review and check. A figure is shown to people whose work it is and opens the records it counts |
| Calendar | Month on a wide screen, list of days on a phone. Late items first. Dates change on the record, not by dragging |
| Work board | To plan, planned, in progress, on hold, to verify. A card moves when the step is taken on the record |
| Utilities | Each utility with its latest readings and limits. Readings are marked as entered by hand or imported; none is live |
| Reports | 15, with the basis stated and a file. An estimate is marked as one |
| Scan a code | Works with readers that type; from the found asset a breakdown is reported directly |

Nothing new was added to the look: the shared table, form, record page and chips, navy and white with green, amber and red, always with
words beside the colour. Lists keep search, filters, sorting, pages and export as before.

## 4. Database, API and integration changes

| Change | Detail |
| --- | --- |
| Migration | `0033_engineering_management.sql` (Alembic `0027_engineering_management`): twelve new tables, new columns, guards and indexes. No table or column is renamed or removed. It ran on a copy of the Pharm Dawa demo data |
| Security | Every new table has row security per company, the audit trigger and no deletion |
| API | New kinds under `/api/v1/engineering/{kind}`: areas, standards, impacts, permits; new steps on the others; `overview`, `calendar`, `utilities`, `reports`, `scan`, `lookups`, `procedures`, asset labels. Existing paths are unchanged |
| Permissions | New: `maintenance.plan` and `permit.issue`, given to the planner and supervisor roles. The list of names of active people may now also be read with `asset.manage`, to choose an asset's owner |
| Quality management | Checks deviation and change numbers; deviations and changes that name an asset are on its page; suppliers give providers and contractors |
| Warehouse | Requisitions for parts; stock of spare parts is read, never kept twice |
| Document management | Links open the version in force |
| Production | The batches made in the affected period are listed in an impact assessment |
| Notices to other systems | Two new events: an asset is out of use, an impact assessment was opened |
| Installation check | `approved-configuration.json` lists migration 0033 |

## 5. Before using it

1. Back up, then apply the migration. The new pages do not work before it.
2. A company that already uses engineering opens Administration, Roles, "Updates to standard roles" and takes the changes.
   Until then nobody can plan work or issue permits.
3. Expect more assets shown as not fit for use on the first day: the new reasons apply to existing assets. Records verified
   before the change do not open assessments.
4. Set up areas, criticality, standards, checklists, cleaning plans and procedures. Register the standards together: from the
   first one on, a calibration must name one, or an approved provider.

## 6. Tests

| Check | Result |
| --- | --- |
| Type check and build of the screens | Passed |
| Backend suite, all files | 1,521 passed, 0 failed, 2 skipped (they need `numpy` and an S3 server). After the merge with the analytics work the files it touches ran again: all passed |
| Database suites, 25 files | 588 passed, 0 failed |
| All 23 browser suites, desktop and phone | 1,212 passed, 0 failed, on the merged code |
| One maintenance job through the real screens and server, on a copy of the demo data | Passed: area, criticality, plan with checklist, order, assignment, permit, start, hold, checklist, hours, completion, verification, impact assessment; planner, supervisor, validation and QA on a desktop, technician on a phone |
| Engineering pages on the same server, desktop and phone | No sideways scrolling and no script errors |
| Overview figures, 15 reports, calendar and choice lists on the demo data | All answer; the figures agree with the lists they open |
| Headings in order, every control named, no sideways scrolling | 10 pages, desktop and phone: nothing found |

New: `test_engineering_management.py` (10 tests of the service, also by the wrong person and out of turn),
`db/tests/test_engineering_management.sql` (65 checks that the database refuses what a program must not do),
`test_engineering_management_ui.py` (90 checks). All run in CI.

### Changes to existing tests

| Test | Change | Why |
| --- | --- | --- |
| `test_engineering_ui` | Its stand-in answers the new choice lists with nothing to choose | The forms ask for them; the numbers are then typed as before |
| `test_modules_ui` | Names of the engineering menu groups | The menu changed |
| `test_queries_run` | Values for the new queries | It runs every query of the system |

### Found by testing and corrected

| Finding | Correction |
| --- | --- |
| After work that affects GMP the page said "the asset is back in service", while it waited for its assessment | The message and the signature text say that it is not fit for use yet |
| Tables showed times in UTC and the fields of the same record in company time, also for permits | Engineering tables use company time |

## 7. Limits and open points

1. The system does not make a person safe. A permit here records the decision; the site's own safety rules decide who may
   issue one and whether a paper permit hangs at the machine as well.
2. A batch record does not name the equipment used. Unfit equipment is shown here but not refused there (29).
3. A chance of a breakdown is given only from five breakdowns of one asset, and assumes they follow one pattern. It is
   not a reason to skip maintenance.
4. The list of batches in an impact assessment holds every batch made in the period; the assessor decides which used the asset.
5. The demo company has no areas, standards or permits yet; those lists start empty.
6. Only Chromium was used. Other browsers, real phones, screen readers and a handheld reader were not tried.
7. Requirements URS-160 to URS-174 have proposed risk ratings, for the validation lead to review.
8. KPI-35 (planned hours used) could now be measured from recorded hours. It belongs to Data analytics and is left to it.
9. `ruff` and `mypy` report 1 and 29 findings in two demo data files that were there before this change.
