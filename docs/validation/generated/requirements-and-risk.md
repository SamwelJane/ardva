# User requirements and risk assessment

Written from the prototype and the regulations it meets. Ratings are proposed by the build team and reviewed by the validation lead and the GMP expert; the highest of the three sets the test depth.

| Id | Module | Requirement | Patient safety | Product quality | Data integrity | Risk | Test depth |
| --- | --- | --- | --- | --- | --- | --- | --- |
| URS-001 | Platform | Records of one company are never visible to another | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-002 | Platform | Ardva staff configure but do not see company records | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-003 | Platform | Unique accounts, no shared sign-in | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-004 | Platform | Passwords: length, no reuse, not the user's name, expiry | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-005 | Platform | Second factor at sign-in | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-006 | Platform | Lock-out after repeated failures; attempts recorded | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-007 | Platform | Sessions end after inactivity | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-008 | Platform | Audit trail of create, change and delete with old and new values, who, when, why | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-009 | Platform | Audit trail cannot be changed or deleted | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-010 | Platform | Changes to the audit trail are detectable | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-011 | Platform | Audit trail available for review and copy for inspection | M | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-012 | Platform | Signature shows printed name, date and time, meaning | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-013 | Platform | Signature linked to its record, cannot be copied or removed | M | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-014 | Platform | Fresh credentials for every signature; failures recorded | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-015 | Platform | Only the signed-in person can sign | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-016 | Platform | The author does not approve their own record | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-017 | Platform | A changed record needs a reason | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-018 | Platform | Nobody changes their own roles or account status | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-019 | Platform | Two people cannot overwrite each other's change | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-020 | Platform | Stored files keep their content | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-021 | Platform | Accurate time stamps | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-022 | Platform | Record numbers never repeat | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-023 | Platform | Modules switched on only by an approved, signed change | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-024 | Platform | Requests come from the Ad Solutions app | L | L | M | M | Automated tests of the rule |
| URS-025 | Documents and logbooks | Documents are approved by appropriate people before use | H | H | M | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-026 | Documents and logbooks | Each step of a version is signed by a different person | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-027 | Documents and logbooks | A submitted or effective document cannot be changed | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-028 | Documents and logbooks | Only the current version is in use; superseded versions withdrawn | L | M | M | M | Automated tests of the rule |
| URS-029 | Documents and logbooks | Changes to documents are reviewed and recorded, with the reason | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-030 | Documents and logbooks | Documents are reviewed periodically | L | M | M | M | Automated tests of the rule |
| URS-031 | Documents and logbooks | Controlled copies are traceable and withdrawn | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-032 | Documents and logbooks | Records are made at the time, by the person, and never changed | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-033 | Documents and logbooks | Corrections keep the original visible, with the reason | L | L | M | M | Automated tests of the rule |
| URS-034 | Documents and logbooks | Critical entries are checked by a second person | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-035 | Documents and logbooks | Results outside limits are recorded, never hidden | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-036 | Documents and logbooks | Forms are approved and version-controlled before use | L | M | M | M | Automated tests of the rule |
| URS-037 | Documents and logbooks | Logbook header facts (equipment, location) fixed for the life of the book | M | M | M | M | Automated tests of the rule |
| URS-038 | Training and personnel | Personnel are trained on the procedures they use before use, and on each new version | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-039 | Training and personnel | Training is recorded and attributable to the trainee | M | M | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-040 | Training and personnel | Effectiveness of training is assessed | M | M | M | M | Automated tests of the rule |
| URS-041 | Training and personnel | Training records are kept and not changed | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-042 | Training and personnel | Training status is visible to management | M | M | M | M | Automated tests of the rule |
| URS-043 | Training and personnel | Practical effectiveness of training is checked, with retraining when it failed | M | M | M | M | Automated tests of the rule |
| URS-044 | Training and personnel | People working in clean areas are qualified, and qualification lapses | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-045 | Training and personnel | Visitors are supervised, declare their health and are briefed before entering GMP areas | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-046 | Documents and logbooks | Calculations on records are checked and not typed by hand | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-047 | Platform | Printed copies show their status; only the current version is printed as controlled | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-048 | Platform | Printed signed records show the signature manifestation | M | M | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-049 | Platform | Prints and exports are traceable | M | M | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-050 | Platform | Scheduled jobs work within one company at a time and leave a trail | M | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-051 | Documents and logbooks | A scan kept as a true copy of the paper record | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-052 | Documents and logbooks | Data transcribed from paper is checked by a second person | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-053 | Documents and logbooks | The original writer and date are kept with transcribed data | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-054 | Documents and logbooks | Machine-read values are not taken without review | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-055 | Documents and logbooks | Corrections to transcribed data keep the original | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-056 | Platform | Printed records stay readable for the retention period | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-057 | Platform | A print can be traced to the record and the moment it came from | M | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-058 | Quality management | Deviations are reported, recorded and investigated to the root cause | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-059 | Quality management | What was reported is kept as reported | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-060 | Quality management | Investigations are approved independently, with a signature | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-061 | Quality management | Significant deviations lead to CAPA | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-062 | Quality management | The effectiveness of CAPAs is checked | M | H | M | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-063 | Quality management | Changes are assessed, approved before implementation and reviewed after | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-064 | Quality management | Complaints are recorded, investigated and answered; adverse events reach pharmacovigilance | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-065 | Quality management | Returned product is quarantined and only restocked when safe | H | H | M | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-066 | Quality management | Recalls are decided, notified, executed and reconciled | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-067 | Quality management | Suppliers are qualified and approved, and reviewed | M | H | M | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-068 | Quality management | Self-inspections are independent and findings are followed up | M | H | M | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-069 | Quality management | Management reviews the quality system | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-070 | Production, laboratory and warehouse | Materials are received into quarantine and released by QA | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-071 | Production, laboratory and warehouse | Stock is accounted for and never altered | M | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-072 | Production, laboratory and warehouse | Controlled substances are handled under witness | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-073 | Production, laboratory and warehouse | Distribution records allow a recall | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-074 | Production, laboratory and warehouse | Batches are made to an approved master record | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-075 | Production, laboratory and warehouse | Batch certification by QA | H | H | M | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-076 | Production, laboratory and warehouse | Testing against approved specifications | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-077 | Production, laboratory and warehouse | Out-of-specification results are investigated | H | H | M | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-078 | Production, laboratory and warehouse | Analytical methods are validated or verified and controlled | H | H | M | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-079 | Production, laboratory and warehouse | Stability is followed by an approved protocol | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-080 | Production, laboratory and warehouse | Out-of-trend results are identified and assessed | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-081 | Production, laboratory and warehouse | Process performance is monitored | L | L | M | M | Automated tests of the rule |
| URS-082 | Production, laboratory and warehouse | Each pack carries a unique identifier | H | H | M | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-083 | Production, laboratory and warehouse | Recall reaches every customer who received the batch | H | H | M | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-084 | Facility and engineering | Equipment is fit for its intended use | H | H | M | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-085 | Facility and engineering | Measuring equipment is calibrated against traceable standards | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-086 | Facility and engineering | Qualification in sequence with approved protocols and reports | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-087 | Facility and engineering | Maintenance is planned, recorded and does not affect product quality | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-088 | Facility and engineering | Environmental and utility monitoring with alert and action limits | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-089 | Facility and engineering | Equipment and premises are cleaned to validated procedures | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-090 | Facility and engineering | Pest control | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-091 | Facility and engineering | Waste is controlled to disposal | M | L | M | M | Automated tests of the rule |
| URS-092 | Data analytics | Quality performance is monitored with defined indicators | L | M | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-093 | Data analytics | Indicator targets are controlled | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-094 | Data analytics | Reported past figures do not change | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-095 | Data analytics | Computerised systems are validated and periodically reviewed | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-096 | Data analytics | Audit trails are reviewed | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-097 | Data analytics | Data integrity is assessed against ALCOA+ | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-098 | Data analytics | Validation is planned | L | M | M | M | Automated tests of the rule |
| URS-099 | Data analytics | AI models in GMP use are controlled | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-100 | Data analytics | Data transferred between systems is checked | L | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-101 | Data analytics | Management sees where quality is not met, by record | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-102 | Data analytics | Periodic quality reports are controlled documents | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-103 | Data analytics | One figure is the same everywhere | L | M | M | M | Automated tests of the rule |
| URS-104 | Integrations and migration | Data migration is verified | M | M | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-105 | Platform | Access rights stay as approved after an upgrade | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-106 | Integrations and migration | Data sent to other systems is controlled | H | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-107 | Platform | Companies' data are separated | L | M | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-108 | Platform | Data are backed up and can be restored | M | L | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-109 | Platform | The installed system is as approved | L | M | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-110 | Platform | Performance is adequate for use | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-111 | Validation | Validation tests are executed against a protocol approved by QA, and each step's actual result is recorded at the time by the tester | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-112 | Validation | Deviations found in validation are recorded, assessed and closed by QA, and a protocol is accepted only when they are resolved | M | H | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-113 | Validation | The validation package (requirements, risk, traceability, Part 11 and Annex 11 matrix, OQ report, summary) is generated from the register and the executed tests | L | M | H | H | Scripted tests of the rule and its refusals, with evidence; independent review |
| URS-114 | Platform | The system is classified into the seven modules and their numbered sub-modules of the approved design; each module's screens are listed under it, in the design's order and menu groups, and a screen stays reachable when another module is off | L | L | L | L | Automated or unscripted testing |
