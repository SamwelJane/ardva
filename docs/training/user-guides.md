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

## Documents and training

1. Draft a procedure in the company template; submit; review and approval by two other people; set the
   effective date. The previous version is withdrawn on that date.
2. Training is assigned to the roles that use the procedure; trainees sign **read and understood**.
3. **Controlled copies** are numbered and retrieved when superseded.

## Laboratory

1. Log the sample against the approved specification; enter results; a second analyst reviews.
2. A result outside the specification opens an **OOS investigation**; out-of-trend results are flagged
   against earlier batches on the **process trends** chart.

## Production

1. Start the batch from the approved master batch record.
2. Record each step; critical steps are checked by a second person; values outside limits propose a deviation.
3. Complete the batch; QA releases it.

## Warehouse

1. Receive lots into **quarantine**; QA releases them.
2. Stock movements are never edited; a correction is a new movement.
3. Dispatches record the customer and quantity; a recall lists every customer of the batch.

## Engineering

1. Calibrations: a result out of tolerance makes the instrument not fit for use until it is assessed.
2. Breakdowns: raise, repair, verify by a second person.
3. Monitoring: readings at alert or action level ask for an excursion assessment; QA closes action-level ones.

## Dashboards and reports

1. Each tile shows the value, target, state and **x of y**; open it to see the y records.
2. Choose a **department** to limit figures whose records carry one; the others say **Site figure**.
3. **Numbered reports**: prepare RPT-512 for the last month; it is reviewed and approved by two other people
   and prints as PDF/A with the three signatures.

## Validation

1. **Validation protocols → Prepare a protocol**, start from a client pack template, adapt the scripts while
   it is a draft; QA approves it.
2. Testers **Start a run**, record each step's actual result in order (pass, fail, or not applicable with the
   reason), raise a **test deviation** for each failure, and **sign the run as executed**.
3. QA closes the test deviations and the protocol; download the report.
