# Modules and sub-modules

How Ad Solutions is classified, generated from `frontend/src/lib/modules.ts` (the list the sidebar is made from).
Seven modules, in this order, each with the numbered sub-modules of the approved design. The platform foundation
(sign-in, users and roles, signatures, audit trail, company set-up) is part of the system, not a module: it sits
under Administration and Audit trail in the menu.

A screen whose records belong to another module needs that module on too; if the module it is listed in is off,
it appears under its own module (Other screens).

Sub-modules with a screen: 64 of 101. The others are listed as "No screen yet" below.

## 1. Document management

Controlled documents, templates, e-logbooks, batch record masters, issuance and SOP coverage.

| Sub-module | Menu group: screen |
| --- | --- |
| 1.1 SOPs and controlled documents | SOPs and batch records: SOPs and controlled documents; Protocols and specifications: Protocols and test procedures; Protocols and specifications: Specifications (records in Production and QC laboratory) |
| 1.2 Templates and forms library | Logbooks and records: Logbook templates; Logbooks and records: Records and forms |
| 1.3 eLogbooks | Logbooks and records: Logbooks |
| 1.4 Historical paper logbooks | Logbooks and records: Logbooks |
| 1.5 Master batch records | SOPs and batch records: Master batch records (records in Production and QC laboratory) |
| 1.6 Issuance and reconciliation | SOPs and batch records: SOPs and controlled documents |
| 1.7 Distribution and read-and-understood | SOPs and batch records: SOPs and controlled documents |
| 1.8 Revision history | SOPs and batch records: SOPs and controlled documents |
| 1.9 Quality manual and site master file | Site documents: Quality manual and site master file |
| 1.10 Artwork and labels | No screen yet |
| 1.11 SOP coverage register | No screen yet |

Menu: **Site documents** (Quality manual and site master file); **SOPs and batch records** (SOPs and controlled documents, Master batch records); **Protocols and specifications** (Protocols and test procedures, Specifications); **Logbooks and records** (Logbooks, Logbook templates, Records and forms).

## 2. Quality management

Deviations, CAPA, change control, risk, audits, market complaints, returns, recalls and notifications.

| Sub-module | Menu group: screen |
| --- | --- |
| 2.1 Deviations | Events and change: Deviations |
| 2.2 Data integrity incidents | No screen yet |
| 2.3 CAPA | Events and change: CAPAs |
| 2.4 Change control | Events and change: Change control |
| 2.5 Risk assessment | No screen yet |
| 2.6 Audits and inspections | Events and change: Audits and inspections |
| 2.7 Market complaints | Market and product: Complaints |
| 2.8 Product returns | Market and product: Returned product |
| 2.9 Recalls | Market and product: Recalls |
| 2.10 Market and regulatory notifications | No screen yet |
| 2.11 Lessons learned | No screen yet |
| 2.12 Product registrations and variations | No screen yet |
| 2.13 Pharmacovigilance | No screen yet |

Menu: **Events and change** (Deviations, CAPAs, Change control, Audits and inspections); **Market and product** (Complaints, Returned product, Recalls).

## 3. Warehouse, materials and sales

Suppliers, receipt, sampling, release, stock, dispensing, sales and distribution with lot traceability.

| Sub-module | Menu group: screen |
| --- | --- |
| 3.1 Vendor and contractor management | Inbound: Suppliers and contractors (records in Quality management) |
| 3.2 Material master | Inbound: Material master |
| 3.3 Goods receipt | Lots and stock: Lots: receipt, quarantine, sampling and release |
| 3.4 Quarantine and status labels | Lots and stock: Lots: receipt, quarantine, sampling and release |
| 3.5 Sampling | Lots and stock: Lots: receipt, quarantine, sampling and release |
| 3.6 Approval, rejection and release | Lots and stock: Lots: receipt, quarantine, sampling and release |
| 3.7 Stock and storage | Lots and stock: Lots: receipt, quarantine, sampling and release |
| 3.8 Dispensing and issue to production | No screen yet |
| 3.9 Finished goods | Lots and stock: Lots: receipt, quarantine, sampling and release |
| 3.10 Customers | No screen yet |
| 3.11 Sales orders and invoices | No screen yet |
| 3.12 Dispatch and distribution records | Sales and distribution: Dispatches |
| 3.13 Customer returns | No screen yet |
| 3.14 Rejected materials and destruction | No screen yet |
| 3.15 Controlled substances | Lots and stock: Lots: receipt, quarantine, sampling and release |
| 3.16 Serialisation and track and trace | Sales and distribution: Serialisation: check a pack |

Menu: **Inbound** (Suppliers and contractors, Material master); **Lots and stock** (Lots: receipt, quarantine, sampling and release); **Sales and distribution** (Dispatches, Serialisation: check a pack).

## 4. Production and QC laboratory

Batch planning and execution, QC testing, release, and process, cleaning and method validation.

| Sub-module | Menu group: screen |
| --- | --- |
| 4.1 Production planning | No screen yet |
| 4.2 Batch record execution | Manufacturing: Batch records and release |
| 4.3 Line clearance and in-process checks | Manufacturing: Batch records and release |
| 4.4 Room and equipment status | No screen yet |
| 4.5 QC samples and tests | QC laboratory: QC samples and results |
| 4.6 QC results and review | QC laboratory: QC samples and results |
| 4.7 OOS and OOT | QC laboratory: OOS investigations; QC laboratory: Out-of-trend results |
| 4.8 Stability studies | QC laboratory: Stability studies |
| 4.9 Reference standards, reagents and glassware | No screen yet |
| 4.10 Retention samples | No screen yet |
| 4.11 Batch release | Manufacturing: Batch records and release |
| 4.12 Rework, reprocessing and recovery | No screen yet |
| 4.13 Process and packaging validation | No screen yet |
| 4.14 Cleaning validation | No screen yet |
| 4.15 Hold-time studies | No screen yet |
| 4.16 Technology transfer and new products | No screen yet |
| 4.17 Microbiology laboratory | No screen yet |
| 4.18 Analytical method validation and transfer | Validation: Analytical methods |
| 4.19 Contamination control strategy | No screen yet |
| 4.20 Aseptic process simulation | No screen yet |
| 4.21 Sterilisation and filter integrity | No screen yet |
| 4.22 Closure integrity and visual inspection | No screen yet |

Menu: **Manufacturing** (Batch records and release); **QC laboratory** (QC samples and results, OOS investigations, Out-of-trend results, Stability studies); **Validation** (Analytical methods).

## 5. Facility and engineering

Assets, calibration, qualification, maintenance, reliability, utilities, cleanroom monitoring and premises.

| Sub-module | Menu group: screen |
| --- | --- |
| 5.1 Asset management | Equipment: Assets and status labels |
| 5.2 Tagging and status labels | Equipment: Assets and status labels |
| 5.3 Calibration | Equipment: Calibration |
| 5.4 Equipment qualification | Equipment: Qualification |
| 5.5 Preventive maintenance and inspections | Maintenance: Work orders |
| 5.6 Breakdowns and corrective maintenance | Maintenance: Work orders |
| 5.7 Equipment performance | Maintenance: Equipment performance |
| 5.8 Batch failures linked to equipment | No screen yet |
| 5.9 Commissioning and decommissioning | No screen yet |
| 5.10 Critical utilities | Facilities and utilities: Utilities and environmental monitoring |
| 5.11 Cleanroom environmental monitoring | Facilities and utilities: Utilities and environmental monitoring |
| 5.12 Cleaning and disinfection of premises | Facilities and utilities: Cleaning and disinfection |
| 5.13 Pest control | Facilities and utilities: Pest control |
| 5.14 Waste management | Facilities and utilities: Waste |
| 5.15 Tooling and change parts | No screen yet |
| 5.16 Temperature mapping and transport validation | No screen yet |

Menu: **Equipment** (Assets and status labels, Calibration, Qualification); **Maintenance** (Work orders, Equipment performance); **Facilities and utilities** (Utilities and environmental monitoring, Cleaning and disinfection, Pest control, Waste).

## 6. Data analytics

Dashboards, KPIs, reports, product reviews, system validation, data integrity, AI governance and integrations.

| Sub-module | Menu group: screen |
| --- | --- |
| 6.1 Dashboards | Dashboards: Executive; Dashboards: Quality assurance; Dashboards: Manufacturing; Dashboards: Laboratory and QC; Dashboards: Engineering and assets; Dashboards: Maintenance; Dashboards: Reliability; Dashboards: Validation and compliance; Dashboards: Warehouse and supply; Dashboards: AI and models |
| 6.2 Quality KPIs and management review (QSR) | Quality performance: KPI catalogue; Quality performance: Management reviews (records in Quality management) |
| 6.3 CQA and process trends | Quality performance: Process trends (records in Production and QC laboratory) |
| 6.4 Product quality review | No screen yet |
| 6.5 Computerised system validation | Validation and data integrity: Computerised systems and data integrity; Validation and data integrity: Validation protocols; Validation and data integrity: Test deviations |
| 6.6 Data integrity programme | Validation and data integrity: Computerised systems and data integrity |
| 6.7 AI and model governance | Validation and data integrity: AI register |
| 6.8 Reports and reporting framework | Quality performance: Numbered reports |
| 6.9 Integrations | Integrations and data: Integrations; Integrations and data: Imports; Integrations and data: Migration loads |
| 6.10 Validation master plan and status | Validation and data integrity: Validation master plan |
| 6.11 KPI dictionary | Quality performance: KPI catalogue |
| 6.12 Data refresh, quality and access | No screen yet |

Menu: **Dashboards** (Executive, Quality assurance, Manufacturing, Laboratory and QC, Engineering and assets, Maintenance, Reliability, Validation and compliance, Warehouse and supply, AI and models); **Quality performance** (KPI catalogue, Management reviews, Process trends, Numbered reports); **Validation and data integrity** (Computerised systems and data integrity, Validation master plan, Validation protocols, Test deviations, AI register); **Integrations and data** (Integrations, Imports, Migration loads).

## 7. Training and personnel

Training topics, material, schedules, assessments, qualification, and personnel hygiene, gowning and visitors.

| Sub-module | Menu group: screen |
| --- | --- |
| 7.1 Training topics from SOPs | Training programme: My training |
| 7.2 Training material | No screen yet |
| 7.3 Training schedule | No screen yet |
| 7.4 Question banks | Training programme: My training |
| 7.5 Assessments and automatic marking | Training programme: My training |
| 7.6 Curricula and qualification by role | Training programme: Curricula by role; Training programme: Qualifications |
| 7.7 Training records and certificates | Records and effectiveness: Training records |
| 7.8 Effectiveness and retraining | Records and effectiveness: Effectiveness checks |
| 7.9 Organisation, job descriptions and delegation | No screen yet |
| 7.10 Personnel hygiene, health and gowning | No screen yet |
| 7.11 Visitors, contractors and site access | People and site: Visitors and contractors |

Menu: **Training programme** (My training, Curricula by role, Qualifications); **Records and effectiveness** (Training records, Effectiveness checks); **People and site** (Visitors and contractors).
