# Modules and sub-modules

How Ardva Solutions is classified, generated from `frontend/src/lib/modules.ts` (the list the sidebar is made from).
Seven modules, in this order, each with the numbered sub-modules of the approved design. The platform foundation
(sign-in, users and roles, signatures, audit trail, company set-up) is part of the system, not a module: it sits
under Administration and Audit trail in the menu.

A screen whose records belong to another module needs that module on too; if the module it is listed in is off,
it appears under its own module (Other screens).

Sub-modules with a screen: 82 of 101. The others are listed as "No screen yet" below.

## 1. Document management

Controlled documents, templates, e-logbooks, batch record masters, issuance and SOP coverage.

| Sub-module | Menu group: screen |
| --- | --- |
| 1.1 SOPs and controlled documents | SOPs and batch records: SOPs and controlled documents; SOPs and batch records: SOPs by department; SOPs and batch records: Index of documents; SOPs and batch records: Signatures and initials; Protocols and specifications: Protocols and test procedures; Protocols and specifications: Specifications (records in Production and QC laboratory) |
| 1.2 Templates and forms library | Logbooks and records: Logbook templates; Logbooks and records: Requests to Ardva; Logbooks and records: Formats to review; Logbooks and records: Document templates; Logbooks and records: Standard forms; Logbooks and records: Records and forms |
| 1.3 eLogbooks | Logbooks and records: Logbooks |
| 1.4 Historical paper logbooks | Logbooks and records: Logbooks; Logbooks and records: Scanned pages set aside |
| 1.5 Master batch records | SOPs and batch records: Master batch records (records in Production and QC laboratory) |
| 1.6 Issuance and reconciliation | SOPs and batch records: Controlled copies |
| 1.7 Distribution and read-and-understood | SOPs and batch records: SOPs and controlled documents |
| 1.8 Revision history | SOPs and batch records: SOPs and controlled documents; SOPs and batch records: Periodic reviews |
| 1.9 Quality manual and site master file | Site documents: Quality manual and site master file |
| 1.10 Artwork and labels | No screen yet |
| 1.11 SOP coverage register | SOPs and batch records: SOP coverage register; SOPs and batch records: Regulatory references |

Menu: **Site documents** (Quality manual and site master file); **SOPs and batch records** (SOPs and controlled documents, SOP coverage register, Regulatory references, SOPs by department, Periodic reviews, Controlled copies, Index of documents, Signatures and initials, Master batch records); **Protocols and specifications** (Protocols and test procedures, Specifications); **Logbooks and records** (Logbooks, Logbook templates, Requests to Ardva, Scanned pages set aside, Formats to review, Document templates, Standard forms, Records and forms).

## 2. Quality management

Deviations, CAPA, change control, risk, audits, market complaints, returns, recalls and notifications.

| Sub-module | Menu group: screen |
| --- | --- |
| 2.1 Deviations | Events and change: Deviations |
| 2.2 Data integrity incidents | No screen yet |
| 2.3 CAPA | Events and change: CAPAs |
| 2.4 Change control | Events and change: Change control |
| 2.5 Risk assessment | Events and change: Risk assessments |
| 2.6 Audits and inspections | Events and change: Audits and inspections |
| 2.7 Market complaints | Market and product: Complaints |
| 2.8 Product returns | Market and product: Returned product |
| 2.9 Recalls | Market and product: Recalls |
| 2.10 Market and regulatory notifications | No screen yet |
| 2.11 Lessons learned | No screen yet |
| 2.12 Product registrations and variations | No screen yet |
| 2.13 Pharmacovigilance | No screen yet |

Menu: **Events and change** (Deviations, CAPAs, Change control, Risk assessments, Audits and inspections); **Market and product** (Complaints, Returned product, Recalls).

## 3. Warehouse, materials and sales

Suppliers, receipt, sampling, release, stock, dispensing, sales and distribution with lot traceability.

| Sub-module | Menu group: screen |
| --- | --- |
| 3.1 Vendor and contractor management | Procurement and suppliers: Suppliers and contractors (records in Quality management) |
| 3.2 Material master | Materials: Material master |
| 3.3 Goods receipt | Warehouse: Goods receipts; Procurement and suppliers: Purchase requests; Procurement and suppliers: Purchase orders; Reports and settings: Procedures and settings |
| 3.4 Quarantine and status labels | Warehouse: Scan a code; Materials: Lots: quarantine, release and issue |
| 3.5 Sampling | Warehouse: Goods receipts |
| 3.6 Approval, rejection and release | Materials: Lots: quarantine, release and issue |
| 3.7 Stock and storage | Overview: Warehouse overview; Warehouse: Locations; Inventory: Stock register; Inventory: Stocktakes; Reports and settings: Reports and forecasts; Reports and settings: Procedures and settings |
| 3.8 Dispensing and issue to production | Warehouse: Material requisitions; Reports and settings: Procedures and settings |
| 3.9 Finished goods | Materials: Lots: quarantine, release and issue |
| 3.10 Customers | Sales: Customers |
| 3.11 Sales orders and invoices | Sales: Quotations; Sales: Sales orders; Sales: Invoices |
| 3.12 Dispatch and distribution records | Inventory: Traceability; Sales: Dispatches |
| 3.13 Customer returns | No screen yet |
| 3.14 Rejected materials and destruction | Materials: Lots: quarantine, release and issue |
| 3.15 Controlled substances | Materials: Lots: quarantine, release and issue |
| 3.16 Serialisation and track and trace | Inventory: Traceability; Inventory: Serialisation: check a pack |

Menu: **Overview** (Warehouse overview); **Warehouse** (Goods receipts, Material requisitions, Locations, Scan a code); **Materials** (Material master, Lots: quarantine, release and issue); **Inventory** (Stock register, Stocktakes, Traceability, Serialisation: check a pack); **Procurement and suppliers** (Suppliers and contractors, Purchase requests, Purchase orders); **Sales** (Customers, Quotations, Sales orders, Dispatches, Invoices); **Reports and settings** (Reports and forecasts, Procedures and settings).

## 4. Production and QC laboratory

Batch planning and execution, QC testing, release, and process, cleaning and method validation.

| Sub-module | Menu group: screen |
| --- | --- |
| 4.1 Production planning | Overview: Overview; Production management: Production schedule; Production management: Production orders; Performance: Procedures and settings |
| 4.2 Batch record execution | Production management: Batch records and release; Production management: Master batch records; Performance: Reports |
| 4.3 Line clearance and in-process checks | Production management: Batch records and release; Performance: Process trends |
| 4.4 Room and equipment status | Laboratory resources: Laboratory instruments |
| 4.5 QC samples and tests | Overview: Overview; QC laboratory: QC samples and results; QC laboratory: Specifications; Performance: Procedures and settings |
| 4.6 QC results and review | QC laboratory: QC samples and results; Performance: Reports |
| 4.7 OOS and OOT | QC laboratory: OOS investigations; QC laboratory: Out-of-trend results |
| 4.8 Stability studies | QC laboratory: Stability schedule; QC laboratory: Stability studies |
| 4.9 Reference standards, reagents and glassware | Laboratory resources: Reagents and reference standards |
| 4.10 Retention samples | QC laboratory: QC samples and results |
| 4.11 Batch release | Production management: Batch records and release |
| 4.12 Rework, reprocessing and recovery | No screen yet |
| 4.13 Process and packaging validation | No screen yet |
| 4.14 Cleaning validation | No screen yet |
| 4.15 Hold-time studies | No screen yet |
| 4.16 Technology transfer and new products | No screen yet |
| 4.17 Microbiology laboratory | No screen yet |
| 4.18 Analytical method validation and transfer | Laboratory resources: Analytical methods |
| 4.19 Contamination control strategy | No screen yet |
| 4.20 Aseptic process simulation | No screen yet |
| 4.21 Sterilisation and filter integrity | No screen yet |
| 4.22 Closure integrity and visual inspection | No screen yet |

Menu: **Overview** (Overview); **Production management** (Production schedule, Production orders, Batch records and release, Master batch records); **QC laboratory** (QC samples and results, OOS investigations, Out-of-trend results, Specifications, Stability schedule, Stability studies); **Laboratory resources** (Analytical methods, Reagents and reference standards, Laboratory instruments); **Performance** (Process trends, Reports, Procedures and settings).

## 5. Facility and engineering

Assets, calibration, qualification, maintenance, permits, reliability, utilities, cleanroom monitoring and premises.

| Sub-module | Menu group: screen |
| --- | --- |
| 5.1 Asset management | Equipment: Assets and status labels |
| 5.2 Tagging and status labels | Overview: Scan a label; Equipment: Assets and status labels |
| 5.3 Calibration | Overview: Calendar; Calibration and qualification: Calibration; Calibration and qualification: Reference standards |
| 5.4 Equipment qualification | Equipment: Impact assessments; Calibration and qualification: Qualification |
| 5.5 Preventive maintenance and inspections | Overview: Calendar; Maintenance: Work board; Maintenance: Work orders; Reports and procedures: Procedures |
| 5.6 Breakdowns and corrective maintenance | Maintenance: Work board; Maintenance: Work orders; Maintenance: Permits to work |
| 5.7 Equipment performance | Overview: Overview; Equipment: Equipment performance; Reports and procedures: Reports and forecasts |
| 5.8 Batch failures linked to equipment | Equipment: Impact assessments |
| 5.9 Commissioning and decommissioning | Equipment: Assets and status labels; Equipment: Impact assessments |
| 5.10 Critical utilities | Facilities and utilities: Utilities; Facilities and utilities: Utility and environmental monitoring |
| 5.11 Cleanroom environmental monitoring | Facilities and utilities: Areas; Facilities and utilities: Utility and environmental monitoring |
| 5.12 Cleaning and disinfection of premises | Hygiene and waste: Cleaning and disinfection |
| 5.13 Pest control | Hygiene and waste: Pest control |
| 5.14 Waste management | Hygiene and waste: Waste |
| 5.15 Tooling and change parts | Equipment: Assets and status labels |
| 5.16 Temperature mapping and transport validation | No screen yet |

Menu: **Overview** (Overview, Calendar, Scan a label); **Equipment** (Assets and status labels, Impact assessments, Equipment performance); **Calibration and qualification** (Calibration, Reference standards, Qualification); **Maintenance** (Work board, Work orders, Permits to work); **Facilities and utilities** (Areas, Utilities, Utility and environmental monitoring); **Hygiene and waste** (Cleaning and disinfection, Pest control, Waste); **Reports and procedures** (Reports and forecasts, Procedures).

## 6. Data analytics

Intelligence home, dashboards, KPIs, statistics, forecasts, reports, product reviews, system validation, data integrity, AI governance and integrations.

| Sub-module | Menu group: screen |
| --- | --- |
| 6.1 Dashboards | Intelligence: Intelligence home; Intelligence: Findings; Intelligence: Ask a question; Operational analytics: Executive; Operational analytics: Quality assurance; Operational analytics: Manufacturing; Operational analytics: Laboratory and QC; Operational analytics: Engineering and assets; Operational analytics: Maintenance; Operational analytics: Reliability; Operational analytics: Validation and compliance; Operational analytics: Warehouse and supply; Operational analytics: AI and models |
| 6.2 Quality KPIs and management review (QSR) | Intelligence: Intelligence home; Performance management: KPI catalogue; Performance management: Management reviews (records in Quality management) |
| 6.3 CQA and process trends | AI and advanced analytics: Statistical analysis; AI and advanced analytics: Process trends (records in Production and QC laboratory) |
| 6.4 Product quality review | No screen yet |
| 6.5 Computerised system validation | Validation and data integrity: Computerised systems and data integrity; Validation and data integrity: Validation protocols; Validation and data integrity: Test deviations |
| 6.6 Data integrity programme | Validation and data integrity: Computerised systems and data integrity |
| 6.7 AI and model governance | AI and advanced analytics: Forecasts; AI and advanced analytics: AI register |
| 6.8 Reports and reporting framework | Performance management: Numbered reports |
| 6.9 Integrations | Data and integrations: Data operations; Data and integrations: Imports; Data and integrations: Migration loads; Data and integrations: Integrations |
| 6.10 Validation master plan and status | Validation and data integrity: Validation master plan |
| 6.11 KPI dictionary | Performance management: KPI catalogue |
| 6.12 Data refresh, quality and access | Data and integrations: Data quality and sources; Data and integrations: Data operations |

Menu: **Intelligence** (Intelligence home, Findings, Ask a question); **Operational analytics** (Executive, Quality assurance, Manufacturing, Laboratory and QC, Engineering and assets, Maintenance, Reliability, Validation and compliance, Warehouse and supply, AI and models); **Performance management** (KPI catalogue, Management reviews, Numbered reports); **AI and advanced analytics** (Statistical analysis, Process trends, Forecasts, AI register); **Validation and data integrity** (Computerised systems and data integrity, Validation master plan, Validation protocols, Test deviations); **Data and integrations** (Data quality and sources, Data operations, Imports, Migration loads, Integrations).

## 7. Training and personnel

Who must hold which training, courses and sessions, assessments, practical competence and authorisation, employee files, and visitors.

| Sub-module | Menu group: screen |
| --- | --- |
| 7.1 Training topics from SOPs | Overview: My training; GMP training: SOP training |
| 7.2 Training material | GMP training: Courses |
| 7.3 Training schedule | Overview: Training calendar; Training management: Assign training; GMP training: Sessions |
| 7.4 Question banks | Overview: My training; GMP training: Courses |
| 7.5 Assessments and automatic marking | Overview: My training; Assessments and effectiveness: Answers to mark |
| 7.6 Curricula and qualification by role | Training management: Programmes; Training management: Exceptions; Competency management: Competency matrix; Competency management: Practical training; Competency management: Authorisations; Competency management: Activities; Competency management: Qualifications |
| 7.7 Training records and certificates | Overview: Training overview; Overview: My team; Training management: Training matrix; Employee training records: Employees; Employee training records: Check a certificate; Reports and analytics: Training reports |
| 7.8 Effectiveness and retraining | Training management: Training needs; Assessments and effectiveness: Effectiveness checks |
| 7.9 Organisation, job descriptions and delegation | Overview: My team; Competency management: Authorisations; Employee training records: Employees |
| 7.10 Personnel hygiene, health and gowning | Competency management: Qualifications |
| 7.11 Visitors, contractors and site access | People on site: Visitors and contractors |

Menu: **Overview** (Training overview, My training, My team, Training calendar); **Training management** (Programmes, Training matrix, Assign training, Training needs, Exceptions); **GMP training** (SOP training, Courses, Sessions); **Competency management** (Competency matrix, Practical training, Authorisations, Activities, Qualifications); **Assessments and effectiveness** (Answers to mark, Effectiveness checks); **Employee training records** (Employees, Check a certificate); **Reports and analytics** (Training reports); **People on site** (Visitors and contractors).
