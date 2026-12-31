# Pilot runbook: installation, performance qualification, training

Phase P4 of the plan: operational qualification at Ardva, the pilot client's installation and performance
qualification (PQ), and training. Gate: the OQ report and the validation summary approved; the pilot client
accepts its PQ. Each step names who does it and the evidence it leaves.

## 1. Before the site visit (Ardva)

| Step | Who | Evidence |
| --- | --- | --- |
| Close or accept every open item in `validation/open-items.csv` (the CI-only checks first: push to GitHub and run CI) | Ardva QA | CI run records; the open items register |
| Run the OQ on the release candidate: `python3 validation/oq/run_oq.py --out validation/oq/run-<date> --with-dr` | Ardva QA | `results.json` with every log and its SHA-256 |
| Build the package: `python3 validation/build_docs.py --run validation/oq/run-<date>/results.json --out docs/validation/generated` | Validation lead | requirements and risk, traceability, Part 11 and Annex 11 matrix, OQ report, validation summary |
| Review and sign the OQ report and the validation summary (release decision) | Validation lead, GMP expert, Ardva QA | signed PDF/A reports |
| Agree the performance targets with the client (`docs/performance.md`) | Delivery manager | minutes or a signed note |
| Data protection: processing agreement, DPIA, the hosting region decision | Ardva and the client | signed agreement, DPIA |
| Site readiness: server or cloud tenancy, TLS certificate, Wi-Fi on the tablets, NTP, backups off the server | Client IT with Ardva operations | site readiness checklist |

## 2. Installation (on-premise) or provisioning (cloud)

On-premise: `deploy/onprem/install.sh` with the release's images and `iq/approved-configuration.json`; the IQ
report is printed at the end and kept (`deploy/onprem/iq-reports/`). Cloud: the environment is made once with
`deploy/cloud/README.md`, whose step 7 is the cloud's IQ (Ardva's); Ardva staff then provision the company in the
platform console.

Then, in the client's company: the administrator sets a password and the authenticator, completes the company
set-up (sites, departments, document layout, security settings), and switches on the modules of the pilot with a
signature each. Every step is in the audit trail.

## 3. Data migration (if the client brings records from an earlier system)

Data analytics → Migration loads: prepare each file, rehearse until it reconciles, have QA approve, load. The
rehearsal and load reports are the evidence (counts, checksums, every field, foreign keys).

## 4. Training (before anyone works in the production company)

1. Ardva staff provision the training company in the platform console (demo, named "... (training)").
2. Its administrator signs in, switches on the same modules, then runs
   `python -m app.cli training-accounts --tenant TRAIN --user <admin>` and
   `python -m app.cli demo-history --tenant TRAIN --user <admin>`.
3. Train each group with `docs/training/user-guides.md` on the training company, then record the training in the
   client's own Training module against its SOP for the use of the system (read and understood, and an
   assessment where the SOP asks for one). Production access is given only after that training is recorded.

## 5. Performance qualification (the client's)

1. The client's validation lead prepares the PQ protocols in Data analytics → Validation protocols from the
   client pack (`docs/validation/client-pack.md`), adapts the scripts to the site's SOPs while they are drafts,
   and has the client's QA approve each protocol with a signature.
2. Testers execute every script in the production company before go-live (or in a validated copy, as the
   client's validation plan says), recording each step's actual result. A failed step becomes a test deviation.
3. QA closes each test deviation (impact, cause, resolution, retest or not) and closes each protocol with its
   result. The PQ reports print as PDF/A with the signatures.
4. The client accepts its PQ: every protocol closed as accepted.

## 6. Exit from P4

| Gate item | Evidence |
| --- | --- |
| OQ report approved | signed OQ report |
| Validation summary approved | signed validation summary with no open item that blocks release |
| Pilot client accepts its PQ | every PQ protocol closed as accepted; PQ reports |
| Users trained | training records in the client's Training module |
