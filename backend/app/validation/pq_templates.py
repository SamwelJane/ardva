"""Performance qualification templates of the client pack.

Each template is a protocol the client's validation lead copies into its own company, adapts if needed while it is
a draft, has approved by its QA, and executes at its site with its own procedures, people and data. A script lists
the requirements it shows in use (validation/requirements.csv), its risk and its steps, each with the expected
result. The templates are generic: they name no client, product or person.
"""

from __future__ import annotations

from typing import Any

VERSION = "1.0"


def s(title: str, objective: str, refs: list[str], risk: str, prerequisites: str, steps: list[tuple[str, str]]) -> dict[str, Any]:
    return {"title": title, "objective": objective, "requirement_refs": refs, "risk": risk, "prerequisites": prerequisites,
            "steps": [{"seq": i, "action": a, "expected": e} for i, (a, e) in enumerate(steps, 1)]}


TEMPLATES: dict[str, dict[str, Any]] = {
    "PQ-ACCESS": {
        "title": "Access, signatures and audit trail in daily use",
        "purpose": "Show that the site's people sign in, sign and are traced as the site's procedures require.",
        "scope": "Sign-in with the second factor, role-based access, electronic signatures, audit trail review.",
        "acceptance": "Every step meets its expected result; any failure is recorded as a test deviation and closed.",
        "scripts": [
            s("Sign-in and access by role", "People reach only what their role allows.", ["URS-003", "URS-005", "URS-006", "URS-018"], "H",
              "Two test accounts with different roles, set up by the company administrator.",
              [("Sign in as the first test user with the password and the authenticator code.", "The home page opens with the user's tasks."),
               ("Open a module the role does not include, by its address.", "The page says the role does not allow it; nothing is shown."),
               ("Sign out and enter a wrong password five times for the second user.", "The account is locked; the administrator sees the attempts."),
               ("As the company administrator, try to change your own roles.", "The change is refused.")]),
            s("Electronic signature on an approval", "A signature carries the signer, time and meaning and needs fresh credentials.",
              ["URS-012", "URS-014", "URS-015", "URS-016"], "H", "A draft record prepared by another user.",
              [("Approve the record and enter a wrong password in the signature box.", "Nothing is signed; the failure is recorded."),
               ("Approve again with the correct password.", "The record shows 'Approved by', the full name, user name, date and time."),
               ("As the person who prepared the record, try to approve it.", "The approval is refused."),
               ("Print the record.", "The print shows the signature with its meaning, name, date and time.")]),
            s("Audit trail review", "Changes are traced with old and new values, who, when and why.", ["URS-008", "URS-011", "URS-017", "URS-096"], "H",
              "A record changed during the steps above.",
              [("Open the audit trail of the record changed above.", "Each change shows who, when, the reason and the old and new values."),
               ("Export the audit trail for the period.", "The export downloads with its SHA-256 shown."),
               ("Record the periodic audit trail review in Computerised systems.", "The review is saved and signed by the reviewer.")]),
        ]},
    "PQ-DOCS": {
        "title": "Document control and training",
        "purpose": "Show that procedures are approved, issued and trained on as the site's document control SOP requires.",
        "scope": "Document versions, review and approval, effective dates, training assignment, read-and-understood signature.",
        "acceptance": "Every step meets its expected result; any failure is recorded as a test deviation and closed.",
        "scripts": [
            s("Approve and issue a procedure", "A procedure goes through review and approval by different people before use.",
              ["URS-025", "URS-026", "URS-027", "URS-028"], "H", "A test procedure drafted in the site's template.",
              [("Submit the draft for review.", "The draft can no longer be edited; the reviewer has a task."),
               ("Review and approve it as two other people.", "Each step is signed by a different person."),
               ("Set the effective date to today and wait for the scheduled job, or check after it ran.", "The version is effective; the previous one is superseded."),
               ("Print a controlled copy.", "The copy is numbered and shows 'Controlled copy'.")]),
            s("Training on the new version", "People who use the procedure are trained before use.", ["URS-038", "URS-039", "URS-042"], "H",
              "The procedure above assigned to a role with at least one person.",
              [("Open the trainee's tasks.", "A training assignment for the new version is listed with its due date."),
               ("Read the procedure and sign read and understood.", "The training record shows the signature and the date."),
               ("Open the training matrix.", "The trainee shows as trained on the current version.")]),
        ]},
    "PQ-QMS": {
        "title": "Deviations, CAPA and change control",
        "purpose": "Show the site's quality events handled end to end as its SOPs require.",
        "scope": "Deviation reporting, classification, investigation, CAPA with effectiveness check, change request.",
        "acceptance": "Every step meets its expected result; any failure is recorded as a test deviation and closed.",
        "scripts": [
            s("Deviation to closure", "A deviation is reported, investigated and closed with independent approval.",
              ["URS-058", "URS-059", "URS-060", "URS-061"], "H", "Test users for reporter, QA and investigator.",
              [("Report a deviation with what happened and the immediate action.", "It gets a number; what was reported cannot be edited."),
               ("Classify it as major as QA.", "An investigator and a due date are required."),
               ("Record the root cause and raise a CAPA.", "The CAPA is linked to the deviation."),
               ("Close the investigation as QA with a signature.", "The deviation is closed; the investigator cannot approve it.")]),
            s("CAPA effectiveness", "A CAPA is implemented and its effectiveness checked.", ["URS-062"], "M", "The CAPA from the script above.",
              [("Record the implementation of the CAPA.", "The CAPA shows implemented with the date."),
               ("Record the effectiveness check as another person.", "The CAPA is closed as effective, signed.")]),
            s("Change request", "A change is assessed and approved before it is implemented.", ["URS-063"], "H", "A test change.",
              [("Propose a change with its justification.", "It gets a number."), ("Record the impact assessment and approve it.", "Approval is signed by another person."),
               ("Record the implementation and the review after it.", "The change is closed.")]),
        ]},
    "PQ-PROD": {
        "title": "Batch record, laboratory and release",
        "purpose": "Show a batch made, tested and released as the site's production and QC SOPs require.",
        "scope": "Master batch record, executed batch record with second-person checks, QC sample and results, QA release.",
        "acceptance": "Every step meets its expected result; any failure is recorded as a test deviation and closed.",
        "scripts": [
            s("Execute a batch record", "A batch is made to an approved master record with critical steps checked.", ["URS-074", "URS-034", "URS-035"], "H",
              "An approved test master batch record and released test materials.",
              [("Start a batch from the approved master record.", "The batch copies the master record's steps."),
               ("Record a step outside its limit.", "The value is kept and flagged; a deviation is proposed."),
               ("Have a critical step checked by a second person.", "The check is signed by a different person."),
               ("Complete the batch.", "The batch waits for QA.")]),
            s("Test and release", "The batch is tested against the approved specification and certified by QA.", ["URS-075", "URS-076", "URS-077"], "H",
              "The batch above and an approved specification.",
              [("Log the release sample and enter results within limits.", "The results are accepted and reviewed by a second analyst."),
               ("Enter one result outside the specification on a test copy.", "An OOS investigation opens."),
               ("Release the batch as QA with open deviations closed.", "The release is signed; the batch can be dispatched.")]),
        ]},
    "PQ-WH": {
        "title": "Receipt, quarantine and dispatch",
        "purpose": "Show materials and product moved as the site's warehouse SOPs require.",
        "scope": "Goods receipt into quarantine, QA release, stock movements, dispatch and the recall trace.",
        "acceptance": "Every step meets its expected result; any failure is recorded as a test deviation and closed.",
        "scripts": [
            s("Receipt to release", "Received materials stay in quarantine until QA releases them.", ["URS-070", "URS-071"], "H", "A test material and supplier.",
              [("Receive a lot.", "The lot is in quarantine and cannot be issued."), ("Release the lot as QA.", "The lot can be issued; the stock balance is shown."),
               ("Correct a stock movement.", "The correction is a new movement; the original stays.")]),
            s("Dispatch and recall trace", "Distribution records let a recall reach every customer.", ["URS-073", "URS-083"], "H", "A released batch.",
              [("Dispatch part of the batch to two customers.", "Each dispatch is recorded with the customer and quantity."),
               ("Open a test recall for the batch and add the customers from shipments.", "Both customers are listed.")]),
        ]},
    "PQ-ENG": {
        "title": "Equipment, calibration, maintenance and monitoring",
        "purpose": "Show equipment kept fit for use as the site's engineering SOPs require.",
        "scope": "Calibration, qualification status, breakdown work orders, environmental monitoring with limits.",
        "acceptance": "Every step meets its expected result; any failure is recorded as a test deviation and closed.",
        "scripts": [
            s("Calibration and fitness for use", "Equipment out of calibration cannot be used.", ["URS-084", "URS-085"], "H", "A test instrument with a calibration interval.",
              [("Record a calibration that passes.", "The next due date is worked out from the interval."),
               ("Record a calibration out of tolerance.", "The instrument shows not fit for use; a deviation reference is asked for.")]),
            s("Breakdown and verification", "A breakdown is repaired and verified by a second person.", ["URS-087"], "M", "A test asset.",
              [("Raise a breakdown work order.", "It gets a number and the failure time."), ("Complete it and verify it as another person.", "The verification is recorded.")]),
            s("Monitoring limits", "Readings beyond limits are classed and followed up.", ["URS-088"], "H", "A monitoring point with alert and action limits.",
              [("Enter a reading above the action limit.", "The system classes it at action level and asks for an excursion assessment."),
               ("Assess the excursion and link its deviation.", "QA closes it with a signature.")]),
        ]},
    "PQ-DATA": {
        "title": "Dashboards, KPIs and numbered reports",
        "purpose": "Show management figures are traceable to records and reports are controlled.",
        "scope": "KPI tiles and their records, dashboard filters, the monthly QMS report with its signatures.",
        "acceptance": "Every step meets its expected result; any failure is recorded as a test deviation and closed.",
        "scripts": [
            s("A figure opens its records", "Every figure can be traced to the records it counts.", ["URS-092", "URS-101", "URS-103"], "M", "Records from the steps above.",
              [("Open the quality dashboard for last month.", "Each tile shows its value, target, state and 'x of y'."),
               ("Open a tile.", "The KPI page lists exactly the y records, x of them counted."),
               ("Choose a department.", "Figures whose records carry a department change; the others say 'Site figure'.")]),
            s("Monthly QMS performance report", "The report holds the dashboard figures and is signed by three people.", ["URS-102"], "M", "Three test users.",
              [("Prepare RPT-512 for last month.", "The report's figures equal the KPI pages."),
               ("Sign it as prepared, reviewed and approved by three people.", "Each signature is shown; the PDF/A prints with them.")]),
        ]},
}
