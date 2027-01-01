# Training and personnel: assessment and gap analysis (before the change)

Made on 1 January 2027 from commit 8c1fb64 plus the uncommitted warehouse, analytics and engineering work, by reading the
module's schema (`db/sql/0009`, `0012`), services, API, screens, tests and the modules that depend on trained people. The
result is in `13-training-result.md`.

Regulations are named by document and chapter as the source of an idea. Whether one applies depends on the company's
licence, market and use of the system; that decision belongs to the company's quality unit. Nothing here is a claim of
compliance.

## 1. What exists

| Part | What it does | State |
| --- | --- | --- |
| Curricula | Link roles to controlled documents; a new effective version is assigned to every holder | Works. Only roles and documents: no department, job title, course, practical skill or refresher |
| My training | The trainee reads the version, passes the assessment if there is one, and signs "read and understood" | Works, well enforced by the database |
| Assessment | Single-choice questions written with the draft version and locked with it; every attempt kept | Works. One pass mark in the code, the same questions each time, no limit on attempts |
| Matrix | People against documents | Works. One long table, no figures, no filter by department |
| Qualifications | Gowning, hygiene and similar, granted by an assessor with a signature, with an expiry date | Works. No other part of the system looks at them |
| Effectiveness | A check some days after training; "not effective" creates retraining | Works for documents |
| Visitors | Sign-in with health declaration and briefing, sign-out | Works |
| Training record | PDF of a completed training | Works |
| Tasks, KPI | Open training, expiring qualifications and due checks in My tasks; KPI-05 in Data analytics | Works |

Roles: training coordinator, training viewer, assessment author, qualification assessor, training supervisor, reception.

What must stay: the database rules and signatures, the audit trail, every existing address, API path, column and state,
the definition of KPI-05, demo data and every existing test.

## 2. Faults found in existing controls

| # | Finding | Effect | Priority |
| --- | --- | --- | --- |
| F1 | A role that starts on a later date never gets its training, because training is assigned only at the moment the role is added | A person starts work with no training assigned, and nothing shows it | Critical |
| F2 | The matrix and the overdue counts include people whose account is disabled | Figures are wrong, and real gaps are hidden among people who left | High |
| F3 | Every new version of a document retrains everybody. There is no assessment of whether the change needs it | People sign for spelling corrections, and signing loses its meaning | High |
| F4 | One pass mark for everything (80%), unlimited immediate retries and the same questions every time | An assessment can be passed by trying answers | High |
| F5 | Nothing separates "trained", "competent" and "authorised". A completed reading is the only state there is | Reading a procedure looks like permission to do the work | Critical |
| F6 | There is no record of who a person's supervisor is, so nobody in particular follows their training | Overdue training has no owner | High |
| F7 | Qualifications have no effect: the check exists in the code, but no module calls it | A person with an expired qualification can do the work | Critical |
| F8 | A document version whose content is an attached file shows an empty page to the trainee, who can still sign "read and understood" | A signature for something that was not shown | Critical |
| F9 | A failed attempt leaves no trace that anybody follows | Repeated failure is not seen by a trainer | Medium |
| F10 | Training stays open after its document is retired | People are asked to sign for procedures that no longer apply | Medium |
| F11 | A person whose permission to see training is limited to one department is refused everywhere in the module | A department head cannot follow their own department | High |

## 3. Five states that are kept apart

The whole design follows from this. Each state has its own record, its own evidence and its own person.

| State | Shown by | Recorded by |
| --- | --- | --- |
| Assigned | An assignment or enrolment with a due date and the reason for it | The system or a coordinator |
| Completed | The trainee's signature; and attendance where the course is given in a session | The trainee, after the trainer signed the attendance |
| Knowledge passed | An attempt at or above the pass mark | The system, or a marker who is not the trainee |
| Practical competence | An assessment against a checklist, signed | An assessor who is not the trainee |
| Authorised | A dated, signed authorisation for one activity | Someone who is neither the person nor the assessor |

## 4. Gap analysis

Kind: **G** GMP or regulatory control, **O** operational, **L** learning. Needs: D database, A API, I integration, U screens.

| # | Area | Missing | Improvement | Priority | Kind | When | Needs |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Overview | No picture of the module | Figures counted from the records, each with its definition and a way to the records; compliance by department, role, programme and person; what comes next | High | O | now | A U |
| 2 | Employee file | Training is seen only per document | One page for each person: requirements, training, practical competence, authorisations, qualifications, certificates, history. The person stays the user account; there is no second employee register | High | G O | now | D A U |
| 3 | Supervisor | F6 | Supervisor on the file; "My team" for them, without a wider permission | High | O | now | D A U |
| 4 | Requirements | Only roles | Programmes also by department and job title; courses and activities beside documents | High | G | now | D A U |
| 5 | Courses | None | Courses with versions, learning objectives, material, assessment, prerequisites, refresher interval; approved by someone other than the author | High | G L | now | D A U |
| 6 | Document training | F3 | Training impact decided with a signature before the version is effective: retrain everybody, or no retraining with the reason. No decision means retraining, as today | High | G | now | D A U |
| 7 | Sessions | None | Sessions with trainer, place, capacity, attendance, change of date with a reason. Attendance alone never completes a course | High | O G | now | D A U |
| 8 | Assessments | F4 | Pass mark, number of attempts and random draw for each course; true or false and written answers; marking by someone else; an attempt is voided with a reason and stays on file | High | G L | now | D A U |
| 9 | Practical training | None | Practical training on an activity: supervised runs, checklist, assessor's decision | Critical | G | now | D A U |
| 10 | Authorisation | F5 | Authorisation for one activity, refused while something is missing; suspended, withdrawn, expiring | Critical | G | now | D A U |
| 11 | Effect on the work | F7 | An approved activity can be tied to an operation in Production, the laboratory, Engineering or the warehouse. The database then refuses the step to a person without the authorisation. Off until the company approves such an activity | Critical | G I | now | D I U |
| 12 | Exceptions | None | Waivers, equivalence and extensions, asked for with the reason and approved by someone else, with an end date | High | G | now | D A U |
| 13 | Training needs | None | Needs raised from a deviation, CAPA, audit, change or observation; a responsible person decides whether training is the answer. A change that needs training raises one by itself | High | G I | now | D A I U |
| 14 | Refresher | None | Interval on the programme or course; assigned 30 days before it is due | High | G | now | D A |
| 15 | Certificates | Training record only | Certificate for a completed course, with a number, and a page that says whether a number is real | Medium | G | now | D A U |
| 16 | Effectiveness | Documents only | The same check after a course, with the criteria written beforehand | Medium | G | now | D A U |
| 17 | Calendar, reports | None | Calendar of sessions and due dates; reports as tables and files, each export in the audit trail | High | O | now | A U |
| 18 | Reminders | My tasks | Late training in one message per company per day through the existing notification rules; the person sees it in My tasks | Medium | O | now | D A |
| 19 | Department scope | F11 | Lists, matrix, files and reports show the departments the permission covers | High | G | now | A |
| 20 | Personal e-mail reminders | None | Needs a decision about consent and about how often | Low | O | later | D A |
| 21 | Contractors and temporary staff | Visitor log | Contractors who work under GMP need an account like everybody else, and then all of this applies. A separate register would be a second list of people | Medium | G | later | D |
| 22 | Yearly training plan and budget | None | The calendar and the refresher report answer "what is coming". A plan with approval is worth building when a client asks for it | Low | O | later | D A U |
| 23 | Offline use on the shop floor | None | The pages work on a phone. Signing without a connection is a validation question first | Low | O | later | D A U |

## 5. Considered, and not recommended

- **Disabling accounts of people with overdue training.** It would stop work that has nothing to do with the training, and
  tempt people to share accounts. Only the activity itself is refused.
- **Retraining started automatically by a deviation.** "Operator retrained" is the weakest answer to a deviation. The
  system raises a question for a responsible person; it does not answer it.
- **Points, badges and leader boards.** Reading quickly is not a goal in GMP training.
- **A competence score calculated for a person.** Competence is decided by a person who watched the work, and signed.
- **A second copy of procedures as course material.** A course points to the controlled document and shows its effective
  version.
- **Artificial intelligence that marks, approves or authorises.** Written answers are marked by a named person.

## 6. Consequences to decide

- KPI-05 counts training on documents. Whether it should also count courses is a change of an approved definition. It is
  left as it is.
- Tying an activity to an operation stops people who are not authorised from the first minute. Approve such an activity
  after the authorisations are in place; the page shows how many people hold one before it is approved.
- An open training on a new version of a document does not stop work until its due date. Afterwards it does, for
  activities that need the document.
