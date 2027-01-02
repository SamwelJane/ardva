# User guides by role

Short guides for the training sessions. Each section lists the tasks of the role, in the order they are done
in the system, and the rules the system holds you to. Words in bold are the names on the screen.

## Everyone: signing in and signing

- Sign in with the **company code**, your user name and password, then the code from your authenticator app.
  Five wrong passwords lock the account; the administrator unlocks it.
- The session ends after the idle time your company set. Sign in again; nothing you saved is lost.
- A **signature** always asks for your password (and the code if your company requires it), says what you are
  signing and its meaning (for example **Approved by**), and is shown with your name, date and time on the record
  and on prints. You never sign for someone else, and you cannot approve what you prepared.
- Every change to a record asks for a **reason** and is kept in the audit trail with the old and new values.
- **Waiting for you** on the home page lists what needs your action.
- The menu lists each module your company uses, in order: Document management, Quality management, Warehouse,
  materials and sales, Production and QC laboratory, Facility and engineering, Data analytics, Training and
  personnel; then Administration and Audit trail. Open a module to see its screens under their headings; point at a
  screen to see the sub-modules it covers (for example 2.7 Market complaints). The full list is in `docs/modules.md`.

## Administrators

1. **Administration → People**: add a person with their roles; give the temporary password by a separate
   channel. They change it at first sign-in.
2. **Administration → Roles**: roles of each module come ready; **Updates to standard roles** adds what a new
   release brings (only adds; needs a reason).
3. **Administration → Modules**: switch a module on with a signature, after its validation.
4. **Administration → Settings**: password rules, idle time, authenticator required.
5. Audit trail: search, review, export with its SHA-256 for an inspector.

## Operators

1. Open the logbook for your equipment or room; the header (equipment, location) is fixed.
2. Make the entry at the time. Values outside limits are kept and flagged, never hidden; a critical entry waits
   for a second person.
3. To correct an entry, give the new value and the reason; the original stays visible.
4. **Report a deviation** when something is not as the SOP says: what happened, when, the immediate action.

## QA

1. **Deviations**: classify (minor, major, critical), name the investigator and due date; approve the
   investigation with a signature; CAPA from major and critical deviations; effectiveness checks.
2. **Change control**, **complaints**, **returns**, **recalls**, **audits**, **suppliers**: each record moves
   through its steps with signatures by different people.
3. **Batch release**: open deviations closed, results reviewed, then release with a signature.
4. **Validation protocols** (QA governance): approve protocols, close test deviations, close the protocol with
   its result.

## Documents

### Writing and approving

1. **SOPs and controlled documents → New document**: title, type, owning department, layout, and who may read it. On the next page you
   write section by section, with the printed page beside you. Add annexures: a text, a file, a standard form or a logbook format.
2. **Submit for review**. The steps and the people come from your company's approval chain. You sign none of them, and nobody signs two.
3. After the last signature the document is released, and the previous version is withdrawn on that day. The version in use is
   read and printed as PDF. Word is offered for a draft only.
4. Training is assigned to the roles that use the procedure; trainees sign **read and understood**.

### Who may read it

On the document's page, **Who may read it**: by role and department, everybody on the site, or only its department. **Share** gives
one department, site, role or person the right to read, with the reason. It never lets them change, sign or copy.

### Copies, reviews and the index

1. **Ask for copies** on the document's page. Document control issues them by number and holder in **Controlled copies**, and records
   receipt, return and destruction. A lost copy needs the number of its deviation.
2. **Periodic reviews** lists what is due. Record what you checked and found, and sign. Until the review window opens, a review can only end
   in a new edition or a retirement. More time is asked for once, or as often as your QMS settings say, and an approver decides.
3. **Index of documents**: open the review for the period, mark each line, write the conclusion and sign.
4. **Signatures and initials**: give your specimen; somebody else confirms it.

### Which SOPs you need, and what covers them

1. **SOP coverage register → Take from the library**: say what your company does and take the SOPs. Those for work you do not do come in as not
   applicable, and you sign for that. Add your own with **Add a required SOP**.
2. Name a department, a person and a date with **Change details**. An author writes the SOP from the line, or chooses the required SOP in **New document**.
3. When a version is in use, the line says "In use, to be confirmed". Quality assurance opens it, checks that the document answers the
   requirement, and signs **Confirm the SOP**. Only then does it count as covered.
4. A decision is not edited or deleted. **End the decision** with the reason, and decide again.
5. **Overview** shows the percentage and what it is a percentage of, what needs attention, and each department. Every figure opens the records it
   counts. It counts documents; it does not show that you comply with GMP.
6. **Regulatory references → a reference → Record a check**: look at the issuer's own page, then record the edition, where you found it and what you
   looked at. Until somebody does, it says "Pending verification". Ardva does not follow the issuers for you.
7. A newer version opens an **impact assessment**. Decide for each SOP, several at a time if the reason is the same: no change needed, or to be
   revised. Raise the change request from there. Close the assessment with a signature when every SOP is decided.
8. **SOPs by department** shows what a department owns or shares, where each version stands and who it waits for.
9. On the page of an SOP: what it covers, its regulations, training, and quality events. Link a deviation, CAPA or change by its number.

## Logbooks

1. **Logbook templates → New template**: draw the page, its columns and header; choose the SOP it belongs to and its form number. Somebody
   else approves it. The format number comes from the SOP.
2. **Logbooks → Open a logbook**: choose the template, the department and how it is kept: on screen, on paper, or both.
3. A book on paper: **Print blank pages** prints numbered pages. Printing one again needs the reason.
4. **Upload a page** when it is full. The system compares it with the approved format. A page that is another form, an old revision, changed, cut or
   unreadable goes to **Scanned pages set aside**, where somebody other than the person who uploaded it compares and decides. Until then it cannot be typed in.
5. **Move to electronic**: give the last paper page and how you compared the two. Quality assurance decides with a signature. The pages go on
   without a gap, and the paper book and its scans are kept.
6. When a new version of the SOP comes into use, its formats appear under **Formats to review**. Nothing changes by itself.
7. **Requests to Ardva**: ask for a new or changed logbook and follow the steps. What Ardva prepares becomes a draft in your register when you
   take it over. It is used only after your own approval.

## Company identity and QMS settings

1. **Administration → Company identity**: propose a change of name, address, licence, logo, site or department, with its reason and impact. One person
   reviews and one approves, both with a signature; then it is put into effect. Pages and documents already issued keep the old identity.
2. **Administration → QMS settings**: numbering, classes and target times, approval chains, the risk scale, reviews and copy marks, in one version that is
   approved as a whole. The first proposal is a starting point, not a recommendation for your company.
3. **Document management → Document templates**: the layout of your SOPs and reports. It is approved in the steps your settings name, and the PDF and the Word
   file are both made from it.
4. **Administration → Deputies**: name who signs while you are away, for which rights and which days. They have to accept.
5. **Administration → Refused attempts**: who tried to open or do what they may not.

## Ardva staff: the console

The console is at `/console`, with its own accounts and an authenticator. It shows no controlled record of a company.

1. **Companies**: the set-up, sites, modules, agreements and activity of each company, in numbers. Consultants see only the companies they are assigned to.
2. **Logbook requests**: confirm receipt, review, ask for more, accept, and start the work. An internal note is not shown to the company.
3. **Prepare the logbook**: start from the library or from the company's format, change it, and **Send to the company**. You cannot change it while the company has it, and you
   cannot approve it.
4. **Logbook library**: a new version is published by somebody other than its author. Companies that took an earlier version keep it.
5. **People** (super administrators): accounts and roles. Nobody changes their own role.

## Training and competence

Five things are recorded apart: a training is **assigned**, **completed**, its **knowledge passed**, the person is **competent**, and
**authorised**. Only the last one allows somebody to do the activity alone.

1. **Everybody**: *My training* lists what to do, why and by when. Read or attend, pass the assessment if there is one, then sign.
   *What I may do* shows your authorisations and what stands in the way of one.
2. **Supervisors**: *My team* shows who is late and who may do what. Raise a training need, or ask for an exception with its
   reason. You may suspend an authorisation at once; somebody else lifts it.
3. **Coordinators**: a **programme** says who must hold what. Roles, departments and job titles go on one side; documents, courses
   and activities on the other. New people and new versions follow by themselves. *Assign training* is for single cases. Decide on
   training needs: training is one possible answer, not the only one.
4. **Course authors** write the material and questions; somebody else approves the course. A change needs a new version.
5. **Trainers** plan sessions, mark who was present and sign. Record each supervised run of practical training. *Answers to mark*
   holds the written answers. After a failed last attempt, go through it with the person, then give another attempt.
6. **Assessors** watch the person against the checklist and sign. Then QA or production management **authorises**, with an end date.
7. **QA**: before a new version of a procedure takes effect, decide under *SOP training* whether people read it again.

An activity that is tied to an operation (for example recording a calibration) stops everybody without the authorisation as soon as
it is approved. Authorise the people first.

## Laboratory

Start at the **Overview** of Production and QC laboratory. Each figure opens the records behind it.

1. **Receive** the sample and note its condition. The manager gives the tests to analysts; yours are in My tasks.
2. **Enter result**: type what you read, or the raw figures when the specification says how the result is worked out. Name the instrument and the reagents. An instrument that is not fit for use, or a reagent past its date, is refused.
3. A value written down wrongly: press **Correct**, give the right value and the reason. A reviewer decides; both values stay on record. This is never the way to change a result out of specification.
4. A result outside the specification opens an **OOS investigation**; out-of-trend results are flagged against earlier batches on the **process trends** chart. There is no repeat test outside the investigation.
5. **Submit** when every test has a result. Someone who entered none of them reviews and signs. After that the certificate of analysis can be printed.
6. **Reagents and reference standards**: register what comes in or what you prepare; someone else approves it. Record the day you open it: the use-by date follows.
7. **Stability schedule** shows what to pull, over all studies.
8. **Keep a part** records a retained sample; when its day has passed, record how it was disposed of.

## Production

1. **Planners** write production orders; the production manager approves them. Add batches to the order and give each a line and days on the **Production schedule**. A plan that changes needs a reason, and the first plan stays visible.
2. **Operators**: My tasks shows your batches. Record the line clearance, then the steps in order. Material: weigh each lot with gross and tare; the last one closes the step. In-process checks: take each reading at its time. A value outside the limits needs the action taken, and a deviation number reported beforehand.
3. **Supervisors** verify line clearance, critical steps, corrections and reconciliations done by others. **Put on hold** stops all recording at once; QA lifts it.
4. Reconcile the items the master record names, then complete the batch with its yield. *Before the next decision* on the batch lists what is still open.
5. The production manager reviews the record and signs. QA releases or rejects. Release is refused while a sample, correction, deviation or investigation is open.

Set up once: yield limits, tolerances, stages, items to reconcile and the release specification are written in the master batch record; decimals, replicates and calculations in the specification. Both take effect with a new approved version. Three rules can be switched on under Procedures and settings.

## Warehouse

1. Receive lots into **quarantine**; QA releases them.
2. Stock movements are never edited; a correction is a new movement.
3. Dispatches record the customer and quantity; a recall lists every customer of the batch.

Start at **Warehouse overview**: each figure opens the records behind it.

- **Receiving.** Goods receipts, *Receive a delivery*, or *Receive a delivery* on the purchase order. Someone else inspects it; only then can QA release its lots.
- **Requesting material.** Material requisitions, *Request material*. Another person approves it with a signature. The store presses *Reserve stock*, then *Issue* on each reserved lot. What is left comes back with *Return material*; tick *Containers were opened* if they were, and the material goes to quarantine.
- **Counting.** Stocktakes. You see what the system expects only after you enter your count.
- **Buying.** Purchase request, purchase order, approval by someone else, receipt.
- **Selling.** The customer is approved by QA first. Enter a sales order, another person approves it, then *Dispatch* on each product line. Pick, pack, ship and confirm the delivery on the dispatch.
- **Tracing.** Traceability takes a lot, batch, supplier lot, delivery, dispatch or serial number.
- **Scanning.** Scan a code works with a handheld reader that types what it reads.

Set up once, in this order: locations, stock levels on the materials, approved sources, the currency and the company's rules (Procedures and settings). Once the first location is registered, lots can be kept only in registered ones.

## Codes and labels

1. Scan: *Scan a code* in the menu or at the top of every page. Use the camera, a handheld reader, or type the number. Green means
   that nothing in the records speaks against the item, yellow that you must read the note first, red that you do not use or
   supply it. "Not checked" means that there was no connection: nothing is known about the item yet.
2. A scan never proves that something is genuine. A code can be copied; compare the item itself with the record.
3. Make codes: choose the kind of record and the kind of code, then the records, one or all. Records that cannot get a code are
   listed with the reason. Then make the labels.
4. Print the file at its real size (100 %, not "fit to page"). Scan one printed label before you use the others.
5. A label that is made again needs a reason. Destroy the damaged one.
6. Lost labels: the person who controls codes suspends or replaces the code, and every old label then says stop.
7. The public page is off until the company switches it on, and shows only the products and lots marked public one by one.

## Engineering

Start at the Overview. Each figure opens the records behind it, and the page of an asset says why it may not be used.

1. Technicians: My tasks lists your work. Open the work order, or scan the label on the machine. If the work needs a permit, ask for one there; the start button appears once it is issued. Answer the checklist, record your hours, and put the work on hold with the reason when you wait for something.
2. Planners: plan and assign the work, with a day, a due date, the hours and whether it needs a permit. The work board and the calendar show what is open. Maintenance and cleaning plans, spare parts and documents are on the asset.
3. Supervisors: check the place before you issue a permit, and close it when people, tools and locks are clear. Verify work that someone else did. Return a GMP-critical asset to service only if someone else took it out.
4. Calibration: name a registered standard whose certificate was valid that day. A result out of tolerance, or a rejected calibration, makes the instrument not fit for use until it is calibrated again.
5. Impact assessments open by themselves after a failed calibration, work that affects GMP, a modification or a move. Validation assesses, QA closes. Until then the asset is not fit for use.
6. Monitoring: readings at alert or action level ask for an excursion assessment; QA closes it. Readings are typed or imported, never live.
7. Breakdowns: report them from the asset or the scan page. Only a supervisor cancels a breakdown of a GMP-critical asset, and not their own.

Set up once, in this order: areas, the area and criticality of each asset, reference standards with their certificates, checklists on the maintenance plans, cleaning plans, procedures. Once the first standard is registered, a calibration has to name one.

## Dashboards and reports

1. Each tile shows the value, target, state and **x of y**; open it to see the y records.
2. Choose a **department** to limit figures whose records carry one; the others say **Site figure**.
3. **Intelligence home** shows what changed and what to look at first. Press **+** on an indicator to pin it for yourself. **No data** means nothing was recorded or due; it is not zero.
4. **Findings** gives the rule behind each finding. A calculated finding is a reason to look, not a conclusion.
5. **KPI catalogue**, open a KPI: the head of QA agrees its owner, purpose and warning values with a signature.
6. **Statistical analysis**: choose a series; read the sentence first, then the chart and *What this assumes*. *Save this view* puts it on your Intelligence home.
7. **Forecasts** are for planning, not for GMP decisions.
8. **Data quality and sources** lists records that weaken a figure. Correct them in their own module.
9. **Data operations**: after an import with rejected rows, press *Rejected rows*, correct the file and import it again.
10. **Numbered reports**: the calendar shows which months have none. Prepare RPT-512 for the last month; it is reviewed and approved by two other people
   and prints as PDF/A with the three signatures.

## Validation

1. **Validation protocols → Prepare a protocol**, start from a client pack template, adapt the scripts while
   it is a draft; QA approves it.
2. Testers **Start a run**, record each step's actual result in order (pass, fail, or not applicable with the
   reason), raise a **test deviation** for each failure, and **sign the run as executed**.
3. QA closes the test deviations and the protocol; download the report.
