# Facility and engineering: assessment and gap analysis (before the change)

Made on 31 December 2026 from commit 8c1fb64 plus the uncommitted warehouse work, by reading the module's schema
(`db/sql/0019`, `0020`), services, API, screens, tests and the Pharm Dawa demo data. The result is in
`09-engineering-result.md`.

Regulations are named by document and chapter as the source of an idea. Whether one applies depends on the company's
licence, market and use of the system; that decision belongs to the company's quality unit. Nothing here is a claim of
compliance.

## 1. What exists

| Part | What it does | State |
| --- | --- | --- |
| Assets | Equipment, instruments, utilities, rooms, computer systems; GMP-critical or not; in service, out of service, retired | Works. "Fit for use" is worked out from the records. Location is free text; no owner, dates, specification, criticality or parent |
| Calibration | Points as found and as left; the database decides pass or out of tolerance; signed by a second person | Works, well enforced. The reference standard is free text |
| Qualification | DQ, IQ, OQ, PQ, requalification in order, approved by QA with a signature, with validity | Works. Only the summary is kept: no requirements, tests or evidence |
| Maintenance | Plans with an interval; work orders for preventive, breakdown, corrective and modification work; verified by a second person, signed for GMP-critical assets | Works. No planning, assignment, checklist, labour, parts, hold or permit |
| Reliability | MTBF, MTTR, availability; Weibull from five breakdowns | Works. No statement of uncertainty |
| Monitoring | Points with alert and action limits, trend, excursions assessed by QC and closed by QA | Works. Imported and typed readings look the same; utilities have no page |
| Cleaning | Record, second-person check, clean hold time | Works. No schedule, so a missed cleaning is invisible |
| Pest control | Stations and checks | Works. No schedule, contractor or trend |
| Waste | Stored, handed over, certificate | Works. The contractor is free text |
| Tasks, search, dashboards | My Tasks lists the open steps; KPIs in Data analytics; four figures on Home | Works. No operational overview or calendar in the module |
| Screens | One list and record page for each kind, and a reliability table | Clear and consistent, but few. Asset numbers are typed by hand |

Roles: maintenance technician, planner, supervisor, validation engineer, QA engineering approver, equipment user,
monitoring sampler, monitoring reviewer, cleaning operator.

What must stay: the database rules and signatures, the audit trail, numbering, the names of all columns and states, every
address and API path, the KPI definitions, imports, demo data and every existing test.

## 2. Faults found in existing controls

These are not missing features but ways around a control that exists. They come first.

| # | Finding | Effect | Priority |
| --- | --- | --- | --- |
| F1 | "Return to service" of a GMP-critical asset needs only a reason from the planner who took it out, even while work is open | Equipment returns to GMP use without completion, second person or signature | Critical |
| F2 | An instrument whose latest calibration was rejected keeps the due date of the older one and stays "fit for use" | A failed instrument is shown as calibrated | Critical |
| F3 | Work that affects GMP, and every modification, is verified by engineering and the asset stays "qualified" | A change to the qualified state is never assessed | Critical |
| F4 | "Fit for use" ignores work in progress and work not yet verified, except breakdowns | Equipment under maintenance is shown as fit | Critical |
| F5 | A breakdown can be cancelled by the person who reported it, also after repair has started | Half-repaired equipment becomes fit again without verification | Critical |
| F6 | Deviation and change numbers are accepted as any text | A modification can run under a change that does not exist or is not approved | High |
| F7 | The certificate of the reference standard is not checked | An instrument is calibrated against an expired standard | High |
| F8 | An asset is retired while work on it is open, and its plans stay active | Open work is lost; plans of retired assets linger | Medium |
| F9 | A waste contractor whose supplier status is "disqualified" is accepted | Waste goes to a contractor QA has refused | High |

## 3. Gap analysis

Kind: **G** GMP or regulatory control, **O** operational, **S** safety of people. When: **now** (this change) or
**later**. Needs: D database, A API, I integration, U screens.

| # | Area | Existing functionality | Missing functionality | Recommended improvement | Priority | Kind | When | Needs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Assets | Register | No reason why an asset is not fit; no condition such as "under maintenance" | One database function gives every reason that blocks use, and every warning; list, profile, labels and overview all use it | Critical | G | now | D A U |
| 2 | Assets | GMP-critical yes or no | No degree of criticality with its basis | Criticality high, medium or low with the reasoning, shown in lists and used to order work | High | G O | now | D A U |
| 3 | Assets | Maker, model, serial number | No owner, supplier, dates, specification, parent or tooling | Those fields; parts of a system; tooling as a kind of asset | High | O G | now | D A U |
| 4 | Assets | Text for the location | No hierarchy | Register of areas: site, building, floor, room; moving a qualified asset asks for an assessment | High | G O | now | D A U |
| 5 | Assets | Retired | No controlled decommissioning, no replacement planning | Retired only without open work; planned replacement date and assets past it | Medium | O | now | D A U |
| 6 | Assets | None | No labels or scanning for technicians | Printed label with QR code; one box that finds an asset, order, point, station or area | High | O G | now | A U |
| 7 | Impact | None | No assessment after work, change, move or calibration failure | Impact assessment: raised by the system, assessed by validation, closed by QA with a signature; ends in no effect, recalibration or requalification, and the asset stays blocked until that is done | Critical | G | now | D A U |
| 8 | Calibration | Text for the standard | No register of standards, certificates or their validity | Standards with every certificate; a calibration names a standard valid on that day | High | G | now | D A I U |
| 9 | Calibration | Deviation for out of tolerance | The affected period is not worked out | The assessment shows the period since the last good calibration and the batches made in it | High | G | now | A I U |
| 10 | Calibration | Technician | No outside provider, method or certificate number | Provider from the approved supplier register, method and certificate number. The certificate alone never approves: readings and review stay needed | High | G | now | D A I U |
| 11 | Qualification | Summary | No user requirements, tests, results or traceability | Requirements for each asset; tests with criterion, result, evidence and deviation; a matrix that shows what is not covered. A failed test without a deviation stops approval | High | G | now | D A U |
| 12 | Maintenance | Request, start, done, verify | No review, planning, assignment or due date | Planning step: accepted, assigned, planned and due dates; board, list and calendar | High | O | now | D A U |
| 13 | Maintenance | Text for the parts | No link with stock | Material requested from the warehouse with the work order's number, and what was issued; spare parts of an asset with the stock the warehouse has. No second inventory | High | O | now | D A I U |
| 14 | Maintenance | None | No labour, contractor, or waiting state | Hours for each person or contractor; on hold with the reason | High | O | now | D A U |
| 15 | Maintenance | Task text | No checklist, procedure or inspection | Checklist on the plan, answered on the order; inspections as a kind of plan; controlled procedure linked | High | G O | now | D A I U |
| 16 | Maintenance | None | No permit to work or isolation (lockout, tagout) | Permits with isolation points, issued by someone other than the worker; an order that needs one cannot start without it, nor be finished while a lock is on | High | S | now | D A U |
| 17 | Maintenance | Plans on the asset | No list of all plans, no change of a plan | Plans changed with a reason; all of them in a report and in the calendar | High | O | now | D A U |
| 18 | Utilities | Points with an asset | No view of a utility | Utilities page: state, latest reading of each point, limits, excursions, and whether a reading was typed or imported. Nothing is called live, because nothing is | High | G O | now | D A U |
| 19 | Monitoring | Excursion steps | An excursion nobody assesses is not escalated | Shown as late after two days on the overview, and as a warning on the utility | High | G | now | A U |
| 20 | Cleaning | Record | No schedule, missed cleaning not seen | Schedule for each asset; due, overdue and missed cleaning | High | G | now | D A U |
| 21 | Pest control | Checks | No interval, contractor or trend | Interval for each station, overdue checks, contractor and report number, activity by month | Medium | G | now | D A I U |
| 22 | Waste | Text for the contractor | Not checked; missing certificates not seen | Contractor from the supplier register; certificate late after 30 days; waste by category | High | G | now | D A I U |
| 23 | Documents | None | Manuals, drawings and procedures not reachable from the work | Links to controlled documents, always the version in force | High | G | now | D A I U |
| 24 | Quality | Numbers typed | Quality events not on the asset | Deviations and changes that name the asset, on its page; deviation and change numbers checked while Quality is on | High | G | now | A I U |
| 25 | Reliability | Means and Weibull | No uncertainty, no recurring failures | 90 per cent range for the MTBF; recurring causes; a chance of failure only from five breakdowns, with its basis | Medium | O | now | A U |
| 26 | Overview | None | No entry point | Overview by role, with figures that open their records; engineering calendar | High | O | now | A U |
| 27 | Reports | None | No operational reports | Reports with CSV export, recorded in the audit trail | Medium | O | now | A U |
| 28 | Menu | Three groups | New screens need places | Seven groups by kind of work; the menu's search and folding stay as they are | Medium | O | now | U |
| 29 | Production | Batch record | A batch record does not name the equipment used, so unfit equipment is not refused there | Equipment on batch steps, refused when not fit. It changes the batch record and needs its own change control | High | G | later | D A I U |
| 30 | Utilities | Import of files | No live readings | Connection to a building management system or historian, once a named system and its owner are known | Medium | O | later | I |
| 31 | Utilities | None | Energy, water and running-hour meters; maintenance by running hours | Meters, once a company says which ones it reads | Medium | O | later | D A U |
| 32 | Maintenance | None | Costs of labour and services | Needs rates and a cost owner in finance | Low | O | later | D I |
| 33 | Qualification | Stages | Temperature mapping studies | A study with sensors and positions | Medium | G | later | D A U |
| 34 | Pest control | Stations | Site map with stations | Needs drawings that can carry positions | Low | O | later | D U |
| 35 | Mobile | Works on a phone, with a connection | Work without a connection | Needs its own design for conflicts and signatures | Medium | O | later | D A U |

### Why each is needed, and by whom

| # | Problem it solves in a medicines plant | Used by |
| --- | --- | --- |
| 1, F4 | People see "not fit" without knowing why, or "fit" while a mechanic is inside the machine (EU GMP 3.34 to 3.44) | Everyone |
| 2, 3, 5 | Effort goes to the loudest request, not to the equipment that decides product quality; end of life comes as a surprise | Planner, manager |
| 4 | Nobody can list what stands in a room under repair; a moved machine is used without a check | Planner, validation |
| 6 | Asset numbers mistyped at the machine; labels that contradict the system | Technician, operator |
| 7, F1 to F3, F5 | The commonest inspection finding of this kind: the machine was changed and nobody asked whether it is still qualified (EU GMP Annex 15) | Supervisor, validation, QA |
| 8, 10, F7 | Measurements that cannot be traced to a valid standard (EU GMP 3.41; ISO/IEC 17025 for providers) | Metrology, QA |
| 9 | Finding the affected batches after a failed calibration takes days | QA |
| 11 | A report says "pass" but the requirement behind a test cannot be found | Validation, QA |
| 12 to 15, 17 | Work planned in a spreadsheet, parts taken without a record, no idea of the backlog in hours | Planner, technician |
| 16 | Injury by energy that was not isolated | Technician, supervisor |
| 18, 19 | Water or air outside its limits while production continues (EU GMP Annex 1) | Engineering, QC, QA |
| 20 to 22, F9 | Missed cleaning, late pest checks and missing destruction certificates are found by the inspector first | Supervisor, QA |
| 23, 24, F6 | Work from an outdated manual; numbers that lead nowhere | Technician, QA |
| 25 to 27 | Decisions about repair or replacement without figures | Manager |

### Where qualification ends and validation begins

| Question | Record | Place |
| --- | --- | --- |
| Is this equipment, room or utility installed and working as required? | URS, DQ, IQ, OQ, PQ, requalification | This module |
| Is a computerised system fit for its use? | System register, periodic review, validation protocols | Data analytics, Validation and data integrity |
| Does the process make good product every time? | Process validation, planned in the validation master plan | Validation master plan; process trends |

A machine with a computer has a record in both of the first two. They are linked by the asset number.

## 4. Considered and not recommended

| Idea | Why not |
| --- | --- |
| A spare part store in this module | The warehouse holds stock. This module only names which of its materials are an asset's parts |
| A document library here | Document management holds documents. This module links to them |
| Deviations, CAPA and change control here | Quality management is their only place |
| A contractor register | The supplier register in Quality management has approval, audits and status |
| A new shift handover record | The logbook library has a shift handover log |
| Engineering projects | A project with GMP effect is a change request with actions; a planning tool would be a second one |
| Failure prediction by machine learning | A site has too few failures of one machine. A stated range from its own history is honest and can be checked |
| Work orders created without a person | A person confirms that the asset can be taken out of use |
| Blocking use when preventive maintenance is late | The effect depends on the task. It is a clear warning; the decision is a person's |

## 5. Changes with consequences

| Change | Consequence |
| --- | --- |
| F1 | A planner can still take a GMP-critical asset out of service, but its return is signed by a supervisor or QA who did not take it out |
| F2, F4 | Some assets shown as "fit" today will be shown as not fit, with the reason. The figure on Home rises on the day of the change |
| F3 | GMP-impact work and modifications verified after the change open an assessment. Earlier records are left alone |
| F6 | Checked only while Quality management is on, and only for new entries |
| F7 | A calibration without a registered standard is still accepted until the company has registered its first standard |
| F9 | Text is still accepted for a contractor who is not in the register, and marked as such |
| New permissions | "Plan work" and "Issue permits" go to existing roles. Existing companies take them over with Roles, "Updates to standard roles" |
