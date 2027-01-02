# Client validation pack

What Ardva gives each client for its own validation of Ardva Solutions (GAMP 5, second edition; risk-based
computer software assurance):

| Document | Where |
| --- | --- |
| User requirements with risk ratings and test depth | `docs/validation/generated/requirements-and-risk.md` (source: `validation/requirements.csv`) |
| Functional and design specification | `README.md` per module, `docs/adr/0001-foundation-decisions.md`, the database guards in `db/sql` |
| 21 CFR Part 11 and EU GMP Annex 11 matrix | `docs/validation/generated/part11-annex11-matrix.md` |
| Traceability matrix | `docs/validation/generated/traceability-matrix.md` |
| Ardva's OQ report and validation summary | `docs/validation/generated/oq-report.pdf`, `validation-summary.pdf` (signed copies in the release record) |
| Installation qualification | the IQ report printed by `deploy/onprem/install.sh` (on-premise) |
| PQ templates | in the system: Data analytics → Validation protocols → Prepare a protocol → Start from (`backend/app/validation/pq_templates.py`) |

## The PQ templates

| Code | Protocol | Scripts | Requirements shown in use |
| --- | --- | --- | --- |
| PQ-ACCESS | Access, signatures and audit trail in daily use | 3 | URS-003, 005, 006, 008, 011, 012, 014–018, 096 |
| PQ-DOCS | Document control and training | 2 | URS-025–028, 038, 039, 042 |
| PQ-QMS | Deviations, CAPA and change control | 3 | URS-058–063 |
| PQ-PROD | Batch record, laboratory and release | 2 | URS-034, 035, 074–077 |
| PQ-WH | Receipt, quarantine and dispatch | 2 | URS-070, 071, 073, 083 |
| PQ-ENG | Equipment, calibration, maintenance and monitoring | 3 | URS-084, 085, 087, 088 |
| PQ-DATA | Dashboards, KPIs and numbered reports | 2 | URS-092, 101–103 |

A template is a starting point: while the protocol is a draft the client's validation lead changes the scripts
to the site's SOPs and adds its own; once QA approves it, it is fixed. The templates name no client, product or
person.
