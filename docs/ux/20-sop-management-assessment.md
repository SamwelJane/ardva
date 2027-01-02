# SOP management: assessment and design (before the change)

Made on 1 January 2027 from the documentation programme's work (commit f24672c, schema 0001 to 0039), by reading the schema,
services, API, screens and tests, and by running them. The result is in `21-sop-management-result.md`.

Regulations are named as the source of an idea. Whether one applies is for the company's quality unit to decide. Nothing
here is a claim of compliance.

## 1. What the brief describes and what was there

The brief describes some parts as existing that were in no branch, database or file we could find. They were built, and the
existing parts were kept.

| Named in the brief | Found |
| --- | --- |
| 51 regulatory references, 354 citations, with status | Not found. The basis of each topic and SOP was free text, such as "WHO TRS 986 §16". The text itself names 55 references; counted from it, the SOPs cite them 357 times and the topics 185 times |
| Signed coverage decisions that are ended and not edited | Not found. Applicability was a tick box that one person changed, with a reason and without a signature |
| One open coverage decision for each required SOP | Not found. There was one field for the document, which could be overwritten |
| Required topics, 10 departments, the library of SOPs | Found: 163 topics, 269 SOPs, 10 departments |
| Eight sections of an SOP, authoring, signed life cycle, controlled copies | Found and working |

## 2. Feature inventory

Classes: **W** works, **U** works but is hard to use, **P** partial, **N** not connected, **M** missing, **A** needs a change of structure.

| Part | Class | What exists and works | What was confusing or missing | Decision |
| --- | --- | --- | --- | --- |
| Coverage register | U, A | Lines from the library and the company's own, department, person, date, status from the document | One long page; counts and list mixed; no search by reference; nothing opens beside a line; the topics of the library were not shown | Overview and register apart; panel for a line |
| Applicability | A | A tick box with a reason | No signature, no history, could be switched back and forth | Signed decision that is ended, not edited |
| What covers a line | A | A document field | A document counted as soon as it was named and effective; nobody decided that it covers | Signed decision naming the document |
| Regulatory references | M | Free text | No list, no versions, no place to say "I looked and it is still in force" | List, checks, detail page |
| Change of a regulation | M | Change control exists in Quality management | Nothing led from a new guideline to the SOPs it concerns | Impact assessment that hands over to change control |
| SOPs of a department | P | The list of documents, with a department filter | Did not say who acts next, what is shared or which required SOP a document answers | A page of its own over the same documents |
| Writing an SOP | W, U | Sections by template, annexures, print preview, save with reason | No overview of sections, required ones not marked, the regulations of the topic not in sight | Improve the same editor |
| New document | W, P | Three steps, template, reach | Could only be tied to a required SOP from the register | Choose the required SOP in the form; warn about a title in use |
| Life cycle | W | Draft, review, approval, release, effective, with a signature at each step by another person, chain of the company, due dates, sent back with reason | "Approved" and "effective" stood apart only in the steps | Show the approval and the effective date side by side |
| Periodic review, extensions, copies, index, specimens | W | Complete | | Keep |
| Training on an SOP | N | Assignments, practicals and authorisations in the training module | Not visible on the SOP | Show and link, four levels apart |
| Deviations, CAPA, changes on an SOP | N | Complete in Quality management | Could not be seen from the SOP | Link, show, and a way to report |
| Audit trail | W | Every change, with checksums | | Keep; link from the line |
| Separation of companies, department access | W | Row-level security, access rules | | Keep; the register hides the number of a document the reader may not open |

## 3. Gaps by role

| Role | Hard or impossible before |
| --- | --- |
| QA manager | See at once which required topics have no SOP, and prove who decided that something does not apply |
| QA officer | Find SOPs in use that nobody has confirmed as covering their topic |
| Department head | See the department's SOPs, what is late and who holds a version up |
| SOP author | Know which requirement and regulation a draft has to answer, and what is still empty |
| SOP reviewer | See the regulatory basis beside the text |
| Regulatory affairs | Record that a guideline was checked, and find the SOPs a new edition concerns |
| Production and QC manager | See who still has to read a version, and who is authorised, without mixing the two |
| Reader | Nothing missing: the version in use is found and read as before |
| Senior management | One figure with its meaning: what is counted, out of what, and what is left out |

## 4. Target design

**Navigation.** Everything stays under Document management, "SOPs and batch records". Two entries are new. No screen moves.

| Menu entry | Address | Change |
| --- | --- | --- |
| SOPs and controlled documents | `/modules/documents` | kept |
| SOP coverage register | `/modules/documents/coverage` | replaced: Overview and Register |
| Regulatory references | `/modules/documents/references`, `…/references/CODE`, `…/impacts/ID` | new |
| SOPs by department | `/modules/documents/departments` | new |
| Periodic reviews, Controlled copies, Index, Signatures, Master batch records | as before | kept |
| A document, its writer, New document | `/documents/ID` | improved |

**States of a required SOP.** One of four, worked out from the records each time and never typed in:

| State | When | Colour |
| --- | --- | --- |
| Covered | An open signed decision names a document **and** a version of it is in use today | green |
| Being written | A version is drafted, in review, approved or released for later; or a version is in use and nobody has confirmed it yet | amber |
| No SOP yet | No document, or only a retired one | red |
| Not applicable | An open decision says so | grey |

A topic is as far as the least advanced of its SOPs that apply. The percentage is covered out of those that apply, rounded
down, so 100% appears only when everything is covered. Colour always comes with a word and a number.

**Screens.**

| Screen | Contents | Actions |
| --- | --- | --- |
| Coverage, Overview | Percentage with its denominator; bar; five tiles; needs attention; recent decisions; departments | Every figure opens the records it counts; count by topic or by SOP |
| Coverage, Register | Topics or SOPs; search over code, title and reference; filters for status, department, area, reference, open point; columns to choose; sorting; pages | Open a line; export (documentation office, recorded in the audit trail) |
| Panel of a line | State and its meaning; to do; what covers it; what is required; regulatory basis; impact; decision history | Name the SOP, Does not apply, End the decision (signed); change details (reason); write it |
| References | Status line, search, kind; version, dates, last check, number of citing topics and SOPs | Open one |
| A reference | Facts, checks and versions, assessments, SOPs that cite it | Record a check |
| Impact assessment | What was found, affected SOPs and departments, progress | Decide for several at once; raise or name a change request; close with a signature |
| SOPs by department | Figures, kinds (library, own, shared, site-wide, retired), status, who it waits for | Open; new SOP |
| Document | As before, with approval beside effectiveness, and cards for coverage, training and quality events | Link an event; report a deviation |
| Writer | As before, with a list of sections and their state, required marks, and the regulations of the topic | Put the regulations in the References section |

**When a regulation changes.** A person records what they found at the issuer. A newer version opens an assessment over every
SOP that cites it. Quality assurance decides for each: no change, or revise. A revision goes to change control in Quality
management, and from there through the normal life cycle. No SOP is changed or approved by the system.

**Small screens.** Tables become one card for each record, filters fold away, and the panel takes the whole width.

## 5. Plan

1. Database 0041: references, citations, decisions, checks, impact, event links; rules in the database as well as the service.
2. Service and API; the old register code is taken out, so there is one way to do each thing.
3. Screens; then training and quality on the document page.
4. Tests of the rules, in the browser and by role; documents.
