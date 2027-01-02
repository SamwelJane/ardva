# Codes, labels, scanning and traceability

How records of this system get a code, how a label is made, what a scan answers, and how a batch is followed from the
supplier to the customer. Written for the people who develop, validate and run the system. Migration 0042, requirements
URS-247 to URS-260, security note SEC-014.

Three sentences decide most of what follows:

1. **A code only says which record is meant.** Everything else is read from the record when somebody scans.
2. **A scan never proves that something is genuine.** A code can be copied. No screen, message or public page says otherwise.
3. **A code does not make a product compliant.** What must stand on a pack is decided by the market's authority and by GS1.

## 1. What was there before, and what was missing

| Module | Had | Lacked |
| --- | --- | --- |
| Warehouse | Lot label (PDF, QR with the lot number), pack serial numbers, check of one pack, scan page for handheld readers, tracing in both directions | Camera, GS1 symbols, label history, control of a second print |
| Production and laboratory | Batch record, steps, dispensing and readings with the equipment used | Labels for batches, samples and reagents; equipment in the tracing |
| Engineering | Asset label (PDF, QR with the asset number), scan page | Camera, label history, rooms and standards |
| Documents | Versions, controlled copies, access rules for each document | A code that always leads to the version in force |
| Platform | Row-level security, audit hash chain, roles, files, branding, PDF/A | One place that knows every code |

The old scan pages worked on numbers. They are now one page with more behind it; their addresses still work.

## 2. Integration map

Nothing is stored twice. `ident` holds codes, label layouts, print and scan records. What a thing *is* stays in its module.

```mermaid
flowchart LR
  subgraph modules [Modules, the owners of the records]
    W[Warehouse<br/>materials, lots, locations, dispatches, serials]
    P[Production and laboratory<br/>batches, samples, reagents]
    E[Engineering<br/>assets, areas, standards]
    D[Documents<br/>documents]
    Q[Quality<br/>recalls, deviations]
  end
  I[(ident<br/>code, template, print_job, scan, setting)]
  W & P & E & D -- "number, title, status (view ident.record)" --> I
  W & P & E & D & Q -- "facts at the moment of the scan" --> S[Scan]
  I --> S
  I --> L[Labels<br/>PDF, ZPL, PNG, SVG]
  S --> A[Answer with the actions<br/>of the module]
  I & S --> T[Audit trail]
```

| Kind of record | Module and right needed | Codes it can carry |
| --- | --- | --- |
| Material or finished product | Warehouse, `stock.read` | all seven |
| Lot | Warehouse, `stock.read` | QR, GS1 DataMatrix, GS1 Digital Link, GS1-128, Code 128 |
| Location, dispatch | Warehouse, `stock.read` | QR, Code 128 |
| Batch, sample, reagent or laboratory standard | Production, `production.read` | QR, Code 128 |
| Asset, area, reference standard | Engineering, `eng.read` | QR, Code 128 |
| Controlled document | Documents, `docs.read` and the access list of the document | QR, Code 128 |

Other records (receipts, requisitions, purchase and sales orders, stocktakes, work orders, permits, waste) have no codes of their
own; their **number** is understood when it is scanned or typed.

## 3. Standards

| Code | Use it for | Do not use it for | Smallest module here |
| --- | --- | --- | --- |
| QR code | Everything inside the company: equipment, rooms, lots, samples, documents | Packs that other companies scan | 0.33 mm |
| QR code with GS1 Digital Link | Packs that customers read with a telephone | The only code on a prescription medicine, unless the market's rules allow it | 0.396 mm |
| GS1 DataMatrix | Medicine packs: GTIN, expiry, batch, serial number | Opening a web page | 0.25 mm |
| GS1-128 | Cartons: GTIN, expiry, batch | Small packs | 0.25 mm |
| Code 128 | Numbers of our own, for readers that read no 2D codes | Trade with others | 0.19 mm |
| EAN-13 (a UPC-A is an EAN-13 with a leading 0) | The till | Batch or serial number: it has none | 0.264 mm |
| ITF-14 | Shipping cartons, GTIN only | Batch or serial number | 0.25 mm |

**A QR code is not a GS1 DataMatrix.** They are different symbols. A DataMatrix is a GS1 DataMatrix only when it starts with the
FNC1 sign and separates its fields; a reader reports it as `]d2`. The system writes that sign, reads each symbol back, and refuses
what comes back differently.

Sizes. GS1 publishes 0.396 mm as the least for a Digital Link QR code and 0.264 mm for EAN-13 on consumer packs. For GS1-128 and
ITF-14 in general distribution it asks **0.495 mm and bars 31.75 mm high**, and allows less, never under 0.25 mm, only where the
item has no room. The system lets you print down to 0.25 mm and shows the size; it does not know where the carton will go. **Check
the sizes for your use against the General Specifications in force.** They were compared here with published GS1 pages
([GS1 UK, GS1-128](https://www.gs1uk.org/knowledge-hub/barcodes/how-big-should-a-gs1-128-barcode-used-in-general-distribution-be),
[GS1 UK, QR codes](https://www.gs1uk.org/standards-services/get-market-ready/qr-codes-powered-by-gs1/design-guidelines),
[GS1 Sweden, sizes](https://gs1.se/en/guides/how-to-guides/size-guide/)), not with the full specification, which Ardva should buy or download.

GTINs are never made up. They come from the material's record, where the company enters the number GS1 gave it.

**EPCIS 2.0** was weighed and not built. It is the format for *exchanging* events between companies, and there is no partner yet to
exchange with. The records already hold what its events need: serials commissioned and decommissioned (ObjectEvent), lots used in
batches and lots made (TransformationEvent), goods received and shipped (ObjectEvent). Missing are location numbers (GLN) for
sites and partners and pallet numbers (SSCC). Add those first, then an export.

## 4. Architecture

| Part | File | Does |
| --- | --- | --- |
| GS1 rules | `backend/app/domain/gs1.py` | Reads and writes GS1 content; check digits, dates, field lengths. No database |
| What a scan says | `backend/app/domain/identification.py` | Kinds of record, label fields, and the rules that turn facts into "stop" or "take note" |
| Symbols | `backend/app/output/symbols.py` | Draws a symbol with zxing-cpp and reads it back |
| Labels | `backend/app/output/code_label.py` | Places symbol and text; PDF, ZPL, PNG, SVG |
| Codes | `backend/app/services/identification.py` | Make, look after, print, templates, public settings, figures |
| Scans | `backend/app/services/scanning.py` | Resolves a scan for staff and for the public |
| API | `backend/app/api/v1/codes.py` | `/api/v1/codes…` and `/api/v1/public/code` |
| Screens | `frontend/src/pages/Codes.tsx`, `Scan.tsx`, `PublicCode.tsx`; `components/Camera.tsx`, `PrintLabels.tsx` | |
| Camera reader | `frontend/src/scanner.ts` | Runs in the browser, in a worker, when the browser has no reader of its own |

## 5. Data

```mermaid
erDiagram
  TENANT ||--o{ CODE : has
  CODE ||--o{ PRINT_JOB : "labels made"
  CODE ||--o{ SCAN : "scans"
  CODE |o--o| CODE : "replaced by"
  TEMPLATE |o--o{ PRINT_JOB : "laid out"
  TENANT ||--o| SETTING : "public page"
  CODE }o--|| RECORD : "stands for (view over the modules)"
  CODE { uuid record_id  text kind  text symbology  text token  text content  text lookup  text status  bool public }
  PRINT_JOB { text format  int copies  text serials  bool again  text reason  text sha256 }
  SCAN { text text  text outcome  text finding  text method  uuid scanned_by }
```

* `code`: one code in use for each record and symbology. Content never changes. Nothing is deleted.
* `print_job` and `scan`: rows are only added. The database refuses changes and deletion.
* All five tables have forced row-level security; changes to codes, templates and settings, and every print, are in the audit trail.

## 6. How a code is made and resolved

Our own codes hold `https://<system>/c/<16 characters>`. The characters are random (80 bits), without I, L, O and U, and mean
nothing: no number, name, status, token or password stands in the code. Without a public address set (`ARDVA_PUBLIC_URL`) they hold
`ADS:<16 characters>` and work on the scan page only. **Changing the address later makes old labels lead nowhere for telephones;
the scan page still reads them.** Choose the address before you print.

GS1 codes hold the GS1 fields, and are found again by GTIN and batch.

| Status | A scan says | How it is reached |
| --- | --- | --- |
| In use | what the record says | made, or reinstated |
| Suspended | stop | with a reason; can be reinstated |
| Revoked | stop | with a reason; final. A revoked GS1 identity is not issued again |
| Replaced | the label is old, scan the new one | with a reason; the record gets a new code |

## 7. Labels

Choose the size (15 to 210 mm wide), 203, 300 or 600 dpi, fields, company name and logo, directly or as a template. Symbols are drawn
on whole printer dots, with their quiet zone. What does not fit is **refused, never shortened**: half a batch number is a wrong
batch number. Fields that can change after printing, such as a calibration date, are marked, and the label then says of which day it is.

* Formats: PDF (one label a page, or several on A4), ZPL for Zebra and compatible printers, PNG, SVG for artwork.
* Each file holds up to 250 labels; the screen splits more. Codes are made in parts of 100, and every record gets its answer.
* Making a label again needs a reason. The record holds person, time, layout, copies and the checksum of the file.
* Pack labels carry only serial numbers that the warehouse commissioned, each once unless a reason is given.
* **The system makes files. It does not send them to a printer and does not know whether one printed them.**

## 8. Scanning

```mermaid
flowchart TD
  A[Camera, handheld reader, or typed] --> B{Connection?}
  B -- no --> N[Not checked. Nothing is claimed. Kept in this window to check later]
  B -- yes --> C[Server reads the code]
  C --> D{Known in this company?}
  D -- no --> U[Not known]
  D -- yes --> E{May this person open it?}
  E -- no --> X[No access]
  E -- yes --> F[Facts from the records, now]
  F --> G[Nothing against it / Take note / Stop]
  N & U & X & G --> H[(Scan record)]
```

* Stop: recalled, blocked, rejected, not released, expired, decommissioned pack, equipment not fit for use, code withdrawn, or a
  expiry date on the label that differs from the record.
* The camera needs https. Pictures never leave the device. Light and choice of camera appear where the device offers them.
* Handheld readers that work as a keyboard need no set-up; the separator of GS1 codes may come as Ctrl+].
* No record is kept on the device. An old answer that looks current is more dangerous than none.

## 9. Following a batch

*Warehouse, Traceability* starts from a lot, batch, supplier's lot, delivery, dispatch or pack serial and shows: suppliers → material
lots → batches → product lots → customers, then the equipment used, the tests, and the quality records. Each item opens its
record. What a person may not read, or what a switched-off module would hold, is **named as left out**. Nothing is guessed.

A recall reaches every later scan of the batch, its lots and its packs. While it is **proposed** a scan inside says "take note"; from
its start on, inside and on the public page, "stop", and this stays after the recall is closed. Recalls for practice do not count.

## 10. Equipment

A scan shows condition, calibration, qualification, maintenance and open work, and offers only what the person may do: open the
asset, report a breakdown. It starts nothing and approves nothing.

## 11. Documents

A scan shows the **version in force**, its date and the next review, never a draft. The code stays the same when a version follows.
A document the person may not read answers "no access" without its title. Approval, training and controlled copies are
unchanged. Controlled copies do not carry such a code yet (section 15).

## 12. Companies, rights and the public page

| Right | For | Roles that have it |
| --- | --- | --- |
| (none; signed in) | Scan. What is shown follows the rights of the module | everybody |
| `code.read` | Register, figures, prints, scans of everybody | label officer, company administrator, auditor |
| `code.generate` | Make codes and labels | label officer |
| `code.control` | Suspend, reinstate, revoke, replace | label officer |
| `code.settings` | Templates, public page, which codes are public | company administrator |

To work with a code a person also needs the right to open its record. So **publishing a product's code takes two roles in one person**:
company administrator and one that reads the warehouse, such as material controller. Nobody publishes what they cannot see.

Companies that existed before migration 0042 do not get the role by themselves. An administrator opens *Roles*, *Updates to standard
roles*, and adds the rights of *Foundation* with a reason; then people get the role label officer. Until then only scanning is
there for everybody.

Rights are checked on the server and by the database, for every call. One company's codes do not exist for another.

The **public page** is off until the company switches it on, and then answers only for products and lots marked public one by one.
It shows product, GTIN, batch, expiry date, and a plain answer. Stock, customers, reasons, people and equipment never
appear. Unknown, private and switched-off codes get the same answer. One address may ask 30 times a minute.

## 13. Screens

*Codes and labels* in the menu: Scan, Overview (coverage, 30 days of scans, last stops), Make codes, Register, Labels made, Scans,
Label templates, What the public sees. A scan button stands at the top of every page, and a *Codes* button on each record
that can have one. Green, yellow and red always come with an icon and a word. Every chart has a table.

## 14. Tests

Results on 1 January 2027, on a development computer with PostgreSQL 16 in a container. This is the developers' testing. It
does not replace the company's own OQ and PQ.

| What | Result |
| --- | --- |
| Codes and GS1 symbols (`test_identification.py`, `test_gs1_labels.py`) | 89 passed |
| Whole backend suite | Passed in parts. Four tests failed on the first run and passed when repeated: one wrong expectation in a new test (corrected), one time limit under load, two that missed a file or a program in the test container. One test is skipped |
| Database suites, with tenant isolation of `ident` (`test_identification.sql`) | 32 of 32 |
| Migrations on an empty database, 0035 and then 0036 | Passed |
| Browser suites, desktop and telephone size | 29 of 29. The menu test was changed because the menu has a new group |
| Camera (`test_codes_ui.py`, part `camera`) | QR, GS1 DataMatrix and GS1-128 read by Chromium from a filmed picture, under the real content security policy |
| Bar code reading with turned, blurred, noisy and striped pictures | 35 of 36 read; one ITF-14 turned by 272° was not read. No wrong reading |
| Whole printed labels at 150 to 350 dpi, some turned (pictures made from the PDF) | QR: 995 of 995, in 7 label sizes. GS1 DataMatrix: 66 of 70; the four not read were turned by 45°. No wrong reading. Before the correction below, 12 QR pictures and all 70 DataMatrix pictures were missed |
| Real server and database (`live_journeys.py`, `codes`) | Passed: made on screen, printed to PDF, read back from the printed page, followed, refused without access, suspended, public page |

Two faults of the reader were found after the first results and corrected in `frontend/src/scanner.ts`: data in a QR code that looks
like a fourth corner mark, and a DataMatrix that is not in the middle of the picture. `test_codes_ui.py` keeps a label of each.

**Not tried:** label printers and labels on paper, handheld readers, real telephones, a bar code verifier. Nothing here says that
they work; section 15 says what to do before go-live.

## 15. What is not built, and what comes next

| | Why, or what it needs |
| --- | --- |
| **1. Try it on real devices** | Before go-live: the company's printers, labels, handheld readers, and telephones (Android and iPhone), in store light. A verifier (ISO/IEC 15415, 15416) for packs sold |
| 2. QR code on controlled copies and blank logbook pages | Belongs in the document prints; needs a decision what a scan of an outdated copy says |
| 3. Pallets and cartons (SSCC), what is packed in what | New records in Warehouse: needs the company's GS1 prefix and a packing step |
| 4. Codes on quality records | Deviations, CAPA and recalls are found by search; a label on them was given lower value |
| 5. Direct printing | A print agent on the company's network |
| 6. Warnings for odd scans | The same serial in two places within an hour, for example. Needs data of a few months |
| 7. Exchange with partners (EPCIS 2.0), national medicines systems | Partner, GLN and SSCC first |
| 8. Scans while offline that give an answer | Deliberately not: see section 8 |
