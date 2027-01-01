# Warehouse, materials and sales: result and test report

31 December 2026, branch `ux/eqms-transformation`. The assessment and gap analysis are in `04-warehouse-assessment.md`;
the numbers below (F1, 7 and so on) are from there.

This is a development test report, not a validation, and no statement of compliance. The change needs change control, an
impact assessment and an OQ run by the validation lead before a client uses it.

## 1. What there is now

### Already available, and kept

Material master, lots, append-only movements, QA release with a signature, single lot counts, dispatches picked first expiry
first, serial numbers and pack check, controlled substance witness, batch dispensing. Suppliers, returns, complaints and
recalls stay in Quality management. No record, address, API path or signature rule was removed.

### Improved

| Part | Change |
| --- | --- |
| Return to stock (F1) | Never more than went out. Opened containers become a new quarantined lot |
| Issue and dispatch (F2, F3) | Picked and reserved stock is not available to others. Two people moving one lot take turns |
| Receiving (F4) | Refused when the supplier register shows the supplier as not approved |
| Retest date (F5) | Kept apart from expiry; blocks use; extended by QA on a new approved sample |
| Release of our own product (F6) | The batch's product and yield are shown to the person who releases. A mismatch is not refused; see section 6 |
| Dispatches | Customer record, packing, carrier, proof of delivery |
| Lot page | Reserved and available quantity, printed label, linked quality records, "report a deviation" with the lot filled in |
| Forms | Materials, suppliers and locations are chosen from a searchable list, not typed |
| Menu | Overview, Warehouse, Materials, Inventory, Procurement and suppliers, Sales, Reports and settings |

### New

| Part | What it does |
| --- | --- |
| Locations | Zones, storage class, restricted access, capacity, monitoring point with its readings |
| Approved sources | Which supplier may deliver which material, signed by QA |
| Purchasing | Requests, orders with approval, part deliveries, goods receipts with inspection by a second person, supplier performance |
| Requisitions | Request, approval, reservation, issue, return, closing with the quantity used |
| Stocktakes | An area or a material, counted blind |
| Sales | Customers approved on a recorded check, price list, quotations, orders, invoices and payments |
| Traceability | From any lot, batch, supplier lot, delivery, dispatch or pack to materials, product and customers |
| Overview, stock register, reports | Live figures that open their records; CSV; forecasts marked as such with their basis |
| Scanning and labels | Finds our numbers, supplier lots and GS1 codes; works with readers that type |
| Procedures and settings | Controlled documents per kind of work; three rules a company may switch on |

### Later

Stock split over several locations (7), exchange with finance, transport and purchasing systems (29), national medicines
verification, carrier tracking, connected scales and camera scanning (30). Each needs a named system, a contract, a device
or its own change control.

## 2. Mandatory, recommended, future

| Class | Parts |
| --- | --- |
| Always enforced | F1 to F5; signatures and second persons; approved suppliers; approved customers on orders; reservations |
| Enforced once set up | Locations and storage conditions; approved sources |
| Recommended, off at first | Purchase order, requisition and sales order required |
| Information only | Forecasts, reorder advice, stock value, supplier performance |

## 3. Database, API and integration changes

| Change | Detail |
| --- | --- |
| Migration | `0031_supply_chain.sql` (Alembic `0025_supply_chain`): new tables, columns, guards and indexes. Existing rows are not changed. It took 1.7 seconds on a copy of the demo database |
| Security | Every new table has row security per company, the audit trigger and no deletion. The platform console has no access |
| API | New kinds under `/api/v1/warehouse/{kind}`; `overview`, `stock`, `trace`, `reports`, `scan`, `settings`, `procedures`, `lookups` and labels. Existing paths are unchanged |
| Document management | Procedures, materials and locations link to controlled documents and show the version in force |
| Quality | Supplier status, returned products, deviations and other records that name a lot |
| Production, laboratory | Batch dispensing takes from the batch's reservation; release and retest depend on approved samples |
| Engineering | Monitoring point readings and excursions on the location |
| Installation check | `approved-configuration.json` now lists migration 0031 and nine warehouse roles |

## 4. Before using it

1. Back up, then apply the migration. The new pages do not work before it.
2. A company that already uses the warehouse opens Administration, Roles, "Updates to standard roles", takes the changes,
   and gives people the new roles. Until then the new steps are not offered.
3. Set up locations, stock levels, approved sources and the currency. Move existing lots to registered locations: once
   the first location is registered, a typed one is refused.
4. Switch on the three rules when the procedures are ready.

People who used "Return to stock" for customer returns must use the returned product record.

## 5. Tests

| Check | Result |
| --- | --- |
| Type check and build of the screens | Passed |
| Backend suite, all files | 1,277 passed, 0 failed, 2 skipped (they need `numpy` and an S3 server) |
| Database suites, 22 files | 503 passed, 0 failed |
| All 21 browser suites, desktop and phone | 974 passed, 0 failed; the same with every reply delayed by 200 ms |
| Work from purchase to payment on the real server, with a copy of the Pharm Dawa demo data | 47 passed, 0 failed: purchase, receipt, inspection, requisition, issue, return, customer, order, dispatch, delivery, invoice, payment, stocktake, tracing, scanning, label |
| All 23 warehouse pages on the same server, as supply manager on a desktop and operator on a phone | All open without sideways scrolling or script errors |
| Names of controls, order of headings (8 pages, stand-in replies); contrast and size of targets (8 pages, real server); desktop and phone widths | Nothing found but one: the tick box "Open only" above the lists is 18 pixels wide. It is a shared part, as before |

New: `test_supply_chain.py` (19 tests of the service), `db/tests/test_supply_chain.sql` (27 checks that the database refuses
what a program must not do), `test_supply_ui.py` (74 checks). All run in CI.

One backend run while other work kept the computer busy ended with 975 time-outs and 2 failures of page reading, also
through time. The run above was made afterwards with less at once.

### Changes to existing tests

| Test | Change | Why |
| --- | --- | --- |
| `test_stream_c` (service and database), `test_stream_c2` | Number of warehouse roles, 4 to 9 | Five new roles |
| `test_stream_c_ui`, `test_stream_c2_ui`, `test_modules_ui` | Labels, headings and the new lists | The menu and forms changed |
| `test_experience_ui` | Two waiting conditions written differently | They failed when the computer was busy |

### Found by testing and corrected

Tracing missed nearly every material lot of the demo company: 1,100 of its 1,101 issues name the batch only in the "for" field.
Tracing now reads that field too, so a recall finds them. It relies on the batch number being typed correctly. Requisitions
and batch dispensing store the link itself, which is the better way.

## 6. Limits and open points

1. A lot has one location.
2. Batch dispensing without a reservation does not insist on first expiry first; it accepts any released lot, as before.
3. Release of a finished lot shows a mismatch with its batch but does not refuse it (F6). Refusing is proposed for change
   control, because product codes and batch record codes need not match today.
4. Purchase orders need the supplier register, which belongs to Quality management.
5. Invoices are not a ledger. Finance stays the source of the accounts.
6. Forecasts are plain averages of recorded use. They know nothing of planned production.
7. The demo company has no receipts, requisitions, purchase orders or sales orders yet; those lists start empty.
8. Numbers of purchase requests, stocktakes, quotations and invoices are not turned into links inside free text, and the
   general search does not find them. The lists do.
9. Only Chromium was used. Other browsers, real phones, screen readers and a real handheld reader were not tried.
10. The Inter typeface is not bundled and the security policy allows no outside fonts; the system font is used.
11. Requirements URS-126 to URS-138 have proposed risk ratings, for the validation lead to review.
12. `ruff` and `mypy` report 1 and 29 findings in two demo data files (`backend/app/demo/pharm_dawa.py`,
    `pharm_dawa_more.py`) that were there before this change. CI will fail on them until they are corrected.
