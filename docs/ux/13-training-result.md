# Training and personnel: result and test report

1 January 2027, branch `ux/eqms-transformation`. The assessment and gap analysis, written before the change, are in
`12-training-assessment.md`; the numbers below (F1, 7 and so on) are from there.

This is a development test report, not a validation, and no statement of compliance. The change needs change control, an
impact assessment and an OQ run by the validation lead before a client uses it.

## 1. What there is now

### Preserved

Training on controlled documents with "read and understood", its assessment, curricula by role, qualifications, effectiveness
checks, visitors, the PDF record, My tasks, KPI-05, every signature and audit entry. No record, address, API path or
approval was removed. A curriculum is now called a programme on the screens; the records and the API keep their name.

### Improved

| Part | Change |
| --- | --- |
| Roles that start later (F1) | A daily round compares what each person must hold with what they have, and assigns what is missing |
| People who left (F2) | Disabled accounts no longer count in the matrix and the figures |
| New versions (F3) | QA decides, signed, whether people read the new version again. Without a decision everybody does, as before |
| Attached files (F8) | The file of a document can be opened before signing |
| Retired documents (F10) | Their open training is cancelled with the reason |
| Permission for one department (F11) | Works, in lists, matrices, files and reports |
| Training for a need or given by hand | Open training on an old version used to be cancelled without a replacement when a new version came. It now moves to the new version |
| My training | Says why, what to do and by when; what the person may do alone; their record with certificates |
| Matrix | Filters by state, job title, topic, department, programme and site; opened by the figures it explains |
| Effectiveness | Also after courses, with what to look for written beforehand |

### New

| Part | What it does |
| --- | --- |
| Programmes | Also by department and job title, and with courses and activities; refresher interval; where each person stands |
| Employee files | One page for each account: supervisor, job description, requirements, authorisations, qualifications, history. No second list of people |
| My team | For the recorded supervisor, without a wider permission |
| Courses | Versions approved by somebody else; material, question bank, pass mark, attempts, random draw, courses needed first |
| Assessments | One right answer, true or false, and written answers marked by a named person. An attempt is set aside with a reason, never erased |
| Certificates | Numbered; a page tells whether a number is real and still current |
| Sessions, calendar | Place, trainer, capacity, attendance signed by the trainer, feedback |
| Practical training | Supervised runs, the trainee's confirmation, the assessor's checklist and decision |
| Authorisations | For one activity, with an end date and conditions; suspended at once, lifted only with a signature |
| Effect on the work (F7) | An approved activity can be tied to an operation in production, the laboratory, engineering or the warehouse. The database then refuses it to people without the authorisation |
| Exceptions, training needs | Asked for by one person, decided by another. A deviation never starts retraining by itself |
| Overview, reports | Figures counted from the records, by department, programme, job title, topic and site |

### Later

Personal e-mail reminders (20), contractors without an account (21), a yearly plan with a budget (22), work without a
connection (23). Each needs a decision or its own change control.

## 2. Five states that are never mixed

Assigned, completed, knowledge passed, competent, authorised. Each has its own record and its own person. A completed course
says on its page that it authorises nobody. Overdue training stops only the activities that need it, never the account.

## 3. Screens

| Group | Screens |
| --- | --- |
| Overview | Training overview, My training, My team, Training calendar |
| Training management | Programmes, Training matrix, Assign training, Training needs, Exceptions |
| GMP training | SOP training, Courses, Sessions |
| Competency management | Competency matrix, Practical training, Authorisations, Activities, Qualifications |
| Assessments and effectiveness | Answers to mark, Effectiveness checks |
| Employee training records | Employees, Check a certificate |
| Reports and analytics | Training reports |
| People on site | Visitors and contractors |

Somebody without a part in training sees My training, the calendar and the certificate check. The look is that of the rest of the
system: the shared tables, forms, record pages and chips, with words beside every colour. Percentages always carry their
count. No target is shown, because the company has not approved one for these figures.

## 4. Database, API and integration changes

| Change | Detail |
| --- | --- |
| Migration | `0035_training_management.sql` (Alembic `0029_training_management`). New tables, columns, guards and indexes. No table or column is renamed or removed |
| Security | Every new table has row security per company, the audit trigger and no deletion |
| API | New: `/api/v1/training-records/...`. Existing paths under `/api/v1/training`, `/qualifications` and `/effectiveness-checks` are unchanged |
| Roles | New standard roles: trainer and training approver. Eight now come with the module |
| Document management | Courses and programmes point to the controlled document and show the version in force; nothing is copied |
| Quality management | Needs refer to deviations, CAPAs, audits, complaints and changes by number, and the number must exist |
| Production, laboratory, engineering, warehouse | Six operations ask for the authorisation, once an activity tied to them is approved |
| Notices | Two events: overdue training (one message for each company and day) and a new training need |
| Installation check | `approved-configuration.json` lists migration 0035 |

## 5. Before using it

1. Back up, then apply the migration. The new pages do not work before it.
2. A company that already uses training opens Administration, Roles, "Updates to standard roles" and takes the changes.
3. The first daily round may assign training that was missed before (F1). Expect more open training on the first day.
4. Record supervisors, departments and job titles. Without them My team is empty and programmes by department reach nobody.
5. Authorise people first, then approve an activity that is tied to an operation. From its approval on, everybody else is stopped.

## 6. Tests

| What | Result |
| --- | --- |
| Database, 26 files | 727 checks passed, 0 failed |
| Backend | 1,798 tests passed, 1 failed (below), 2 skipped. Every named query of the system is run |
| Browser, 25 suites, desktop and phone width | 1,419 checks passed, 0 failed. They use a stand-in for the API |
| Against the real API, by browser, five accounts | Every training page opened. A course from draft to authorisation, a session, an exception, a training need and a programme were carried through |
| Migration on an empty database | From the first to `0029_training_management` |
| Migration on a copy of the demo company's data | 311 trainings, 37 effectiveness checks, 67 visits, 8 curricula, 7 signatures and 8,708 audit entries: number unchanged, and the content of the training records too. The first daily round assigned nothing, because nothing was missing |
| Type checks | Frontend: none open. Backend: 31 findings in 3 files that this change did not write |

The failed test is `test_kpi.py::test_02_engineering_figures_by_hand`. It expects availability above 99 % for the month so far after a
breakdown of 4 hours on one of two presses. It ran in the first hours of 1 January, when one press had been down for the whole month,
so 50 % was right. It can only pass from about the ninth day of a month. The test was not changed.

The browser suites ran before the last correction of the SQL (the speed of the matrix), which they do not use; the database and backend
tests ran after it.

New: `test_training_management.py` (16 tests of the service, also by the wrong person and out of turn),
`db/tests/test_training_management.sql` (81 checks that the database refuses what a program must not do),
`test_training_management_ui.py`. All run in CI.

### Changes to existing tests

| Test | Change | Why |
| --- | --- | --- |
| `test_training_library`, `test_personnel.sql` | Eight training roles instead of six | Two new roles |
| `test_output_tasks_worker` | The daily round also reports how many trainings it assigned | F1 |
| `test_training_ui` | The new My training and programme page. Its checks of the matrix moved to the new suite | The screens were replaced |
| `test_modules_ui` | Names of the training menu groups | The menu changed |
| `test_queries_run` | Values for the new queries | It runs every query of the system |

### Found by testing on the real server and corrected

| Finding | Correction |
| --- | --- |
| "Raise a training need" on My team opened no form for a supervisor without a training role | Supervisors get the form |
| A coordinator could not choose a role for a programme: the form used a list for administrators | It uses the list of the training module |
| Links on a trainee's own records led to pages closed to them | Shown as text |
| The list of courses opened empty when every course was approved | It starts with all courses |
| Screens closed to a person showed a refusal by the server | "This screen is not open to you", as elsewhere |
| A need answered with "no training" still showed a step to come | It ends there |
| On the demo company's data the matrix took 3 seconds for 309 rows, and would have grown with the square of the number of document versions | The rule was rewritten to use the indexes: the same answers, under 1 second |

## 7. Limits and open points

1. The system does not make a person competent. It keeps what a named person observed and decided.
2. Only six operations check an authorisation. Everywhere else it is shown, not enforced.
3. KPI-05 still counts training on documents only. Counting courses as well would change an approved definition: a decision for the
   company.
4. Opening a file or a link is not proof that it was read. The signature and the assessment are the evidence.
5. The questions of an assessment come in the order in which they were written; only which questions are asked is drawn at random.
6. The demo company has no courses, activities or supervisors yet; those lists start empty.
7. The migration was not applied to the development database, which stands at `0028_production_lab_management`. It was tried on a
   copy of its data (section 6).
8. Only Chromium was used. Other browsers, real phones and screen readers were not tried.
9. The matrix is worked out from the records each time it is opened. With 490 people and 3,090 required trainings that took 2 to
   4 seconds on the test computer, and 6 for the first opening of the overview. A much larger company needs a measurement of its own.
10. Requirements URS-200 to URS-213 have proposed risk ratings, for the validation lead to review.
