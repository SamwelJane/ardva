# Production and QC laboratory: assessment and gap analysis (before the change)

Made on 31 December 2026 from commit 8c1fb64 with the warehouse and analytics work that followed it, by reading the
module's schema (`db/sql/0017`, `0018`), services, API, screens, tests and the Pharm Dawa demo data. The result is in
`11-production-lab-result.md`.

Regulations are named as the source of an idea. Whether one applies depends on the company's licence, market and use of
the system; that decision belongs to the company's quality unit. Nothing here is a claim of compliance.

## 1. What exists

State: **works**, **partly**, **missing**. Nothing in the module was a static page or a button without a function.

| Part | What it does | State |
| --- | --- | --- |
| Master batch records | Versions with steps (check, value with limits, dispensing); approved with a signature by someone else; one approved version | Works. No stages, yield limits, in-process readings, equipment or packaging |
| Batches | Copied from the approved master record; line clearance by two people; steps in order; critical steps verified; released by QA, who took no part | Works. No plan, hold, correction or reconciliation |
| Dispensing | One lot for each step, checked and taken from stock | Partly: one lot, no weights, no comparison with the target |
| Planning | None. A batch exists from the moment it is started | Missing |
| Specifications | Versions with limits or a description; signed | Works. Not tied to a material or product |
| Samples and results | Registered, tested, reviewed by someone who entered no result; results are never changed | Works. No receipt, assignment, due day, retention or disposal |
| OOS | Phase I and II, approved by a third person; opens by itself | Works, well enforced in the database |
| Out of trend, process trends | Nelson rules, control chart, capability | Works |
| Methods, stability | Versions with review dates; protocols, pulls, out-of-trend limits | Works. No schedule across studies |
| Instruments | Kept in Engineering | Partly: a result does not say which one was used |
| Reagents, reference standards | None | Missing |
| Reports, prints | None in the module. KPIs in Data analytics | Missing |
| Overview | Six figures on Home | Missing in the module |

Roles: production operator, production supervisor, QC analyst, QC reviewer, QA batch release.

What must stay: every rule above, signatures, the audit trail, numbering, results and steps that are never changed,
existing addresses and API paths, and the links to the warehouse, quality, engineering, documents and analytics.

## 2. Faults found in existing controls

These are ways around a control that exists, not missing features. They come first.

| # | Finding | Effect | Priority |
| --- | --- | --- | --- |
| P1 | Release looked for one approved sample. Another sample of the batch could still be in testing, or an OOS or out-of-trend record open. The check was in the program only, not in the database | Release with an open laboratory question | Critical |
| P2 | A deviation number was any text | A value outside its limits could go on with a number that does not exist | High |
| P3 | The dispensed quantity was not compared with the quantity asked for | A wrong weight is not noticed | High |
| P4 | Material quantities were copied unchanged when the batch was smaller or larger than the master record | The batch record asked for the wrong quantity | High |
| P5 | A wrong entry could not be corrected | People write around it in comments; the wrong figure goes into trends | High |
| P6 | Nothing recorded which equipment, balance, instrument or standard was used | A failed calibration cannot be traced to batches and results | High |
| P7 | A batch could be released on a sample tested to another product's specification, and a lot sampled against another material's | Wrong specification | Critical |
| P8 | A specification replaced during testing was not visible to the reviewer | Decision on old limits without knowing it | Medium |

## 3. Gap analysis

Kind: **G** GMP or data integrity control, **O** operation, **B** business information. When: **now** or **later**.
"Asked" is the request; "found" was not in the request and is added because of the reason given.

| # | Area | Gap | Recommended | Source | Priority | Kind | When |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Planning | No order | Production order: product, quantity, day, priority; approved by someone else; its batches and what was released | Asked | High | O G | now |
| 2 | Planning | No schedule | Lines and days, plan against actual, double booking shown, moved only with a reason, first plan kept | Asked | High | O | now |
| 3 | Planning | Material found missing at dispensing | What each open batch needs against released and reserved stock | Asked | High | O | now |
| 4 | Batch record | Everything in one flat list | Stages; required and recorded side by side; checks before the next decision; order, materials, samples, quality records and files on one page | Asked | High | O G | now |
| 5 | Dispensing | P3, P4, one lot | Several lots, gross and tare, balance, tolerance, scaled quantity | Asked, found | Critical | G | now |
| 6 | In-process control | One value for each step | Repeated readings with their interval; the mean is worked out; an action when outside | Asked | High | G | now |
| 7 | Yield | A number without a judgement | Limits from the master record, formula shown, a deviation outside them | Asked | High | G | now |
| 8 | Reconciliation | None | Issued against used, sampled, returned and destroyed, for bulk and printed materials; second person | Asked | High | G | now |
| 9 | Packaging | None | A packaging master record and batch that name their bulk batch | Asked | High | G | now |
| 10 | Hold | A batch cannot be stopped | Hold by a supervisor or QA; lifted by someone else in QA | Found: a problem in the room must stop work at once, not at release | High | G | now |
| 11 | Corrections | P5 | Request with a reason, decided and signed by a second person, both values kept. Never for an OOS result | Found | Critical | G | now |
| 12 | Review | Production does not review before QA | Signed review by someone who did not complete the batch; a company can make it compulsory | Asked | High | G | now |
| 13 | Release | P1, P7 | The database refuses release while anything is open | Found | Critical | G | now |
| 14 | Samples | No receipt, analyst, due day | Receipt with condition, tests assigned with a day, priority, label with QR code | Asked | High | O G | now |
| 15 | Samples | No retention | Kept until, quantity, place; disposal recorded | Asked | Medium | G | now |
| 16 | Results | Typed result only | Replicates with mean and RSD, assay against a standard, titration and loss on drying worked out from the raw figures, rounded as the specification says | Asked | High | G | now |
| 17 | Results | P6 | Instrument, reagents and method version with each result; unfit or expired ones refused | Asked | Critical | G | now |
| 18 | Reagents and standards | None | Register with second person, dates, opening, preparation, strength, use in results | Asked | Critical | G | now |
| 19 | Stability | Pulls are seen study by study | One schedule | Asked | Medium | O | now |
| 20 | Instruments | No view from the laboratory | View of the engineering register. No second register | Asked | High | O | now |
| 21 | Overview | None | Production, laboratory and shared areas; each figure opens its records | Asked | High | O B | now |
| 22 | Reports, prints | None | 13 reports with a file; batch record and certificate of analysis as PDF | Asked | High | B G | now |
| 23 | Procedures | Not reachable from the work | Controlled documents linked to kinds of work, master records, specifications and methods | Asked | Medium | G | now |
| 24 | Rules | One rule for every company | Three switches, off at first: production review, sample receipt, instrument named | Found: a company switches a rule on when its procedure is ready | Medium | G | now |
| 25 | Files | None | Printouts and chromatograms on batches, samples and reagents, never removed | Asked | High | G | now |
| 26 | Search, tasks | Orders and reagents unknown | Search and My tasks cover them | Found | Medium | O | now |
| 27 | Connected instruments and scales | None | Needs named devices and their own validation. Nothing is simulated | Asked | Medium | I | later |
| 28 | Schedule that plans itself | None | Needs run rates and cleaning times the company does not record yet | Found | Low | O | later |
| 29 | Qualified people only | Skills are in Training | Offer only people qualified for the step. Needs a link between steps and qualifications | Found | Medium | G | later |
| 30 | Rework and reprocessing | None | A batch type of its own with QA approval beforehand; own change control | Found | Medium | G | later |
| 31 | Laboratory notebook, microbiology plates, media | None | Own projects | Found | Medium | O | later |
| 32 | AI | None | At most suggestions a person checks. Never a decision, approval or release | Asked | Low | B | later |

### Why each is needed

| # | Problem it solves in a medicines plant |
| --- | --- |
| 1 to 3 | Batches started for lack of a plan, two on one line, material missing when the room is ready |
| 4, 12 | QA reads a record page by page to find what is open; mistakes are found after release |
| 5, 6 | Wrong weights, and tablets made out of limits between two checks (EU GMP chapter 5) |
| 7, 8, 9 | Losses nobody explains; wrong cartons or leaflets (EU GMP chapter 5) |
| 10, 13 | Work goes on, or a batch leaves, with an open question (EU GMP chapter 1; annex 16) |
| 11, 16, 25 | Records that cannot be trusted: changed figures, results without their raw data (EU GMP chapter 4 and 6; annex 11; 21 CFR part 11) |
| 14, 15, 19 | Samples lost, late, or thrown away before their time (EU GMP chapter 6; annex 19) |
| 17, 18 | Results from an instrument out of calibration or an expired standard (EU GMP chapter 6) |

## 4. Points of the request that were changed

| Asked | Done instead | Why |
| --- | --- | --- |
| Equipment, stock and documents in this module | Views and links | The records exist in Engineering, Warehouse and Document management; a copy would be a second source of truth |
| Deviations and CAPA in this module | The numbers are checked, and records that name the batch are listed | Quality management keeps them |
| Charts of every kind | Two charts, and links to the control charts | Data analytics has the rest |
| "Repeat test" | Only through an OOS investigation | Testing until a result passes is not allowed to be easy |
| Drag and drop on the schedule | A form with dates and a reason | Works with a keyboard and on a phone, and a move is a recorded decision |
| Approve several records at once | Not offered | Each signature belongs to one record that was read |

## 5. Changes with consequences

| Change | Consequence |
| --- | --- |
| P1, P7 are refused by the database | Batches with an open sample, OOS or out-of-trend record wait. This is intended |
| **P4 changes a calculation** | Material quantities of **new** batches follow the planned quantity: `quantity × planned ÷ master size`, to three decimals. Existing batches keep their figures. Before, a batch of another size asked for the quantity of the master size |
| Rounding | Only when the specification names the decimals: half away from zero, before the comparison with the limits. The typed figure is kept. Without decimals, as before |
| P2 | A deviation has to be reported before its number is used, while Quality management is on |
| New roles | Production planner, production manager, QC manager. Existing companies take them over with Roles, "Role sync" |
