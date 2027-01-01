# Warehouse, materials and sales: assessment and gap analysis (before the change)

Made on 31 December 2026 from commit 8c1fb64, by reading the module's schema (`db/sql/0016`, `0018`), services, API,
screens, tests and the Pharm Dawa demo data. The result is in `05-warehouse-result.md`.

Regulations are named by document and chapter as the source of an idea. Whether one applies depends on the company's
licence, market and use of the system; that decision belongs to the company's quality unit. Nothing here is a claim of
compliance.

## 1. What exists

| Part | What it does | State |
| --- | --- | --- |
| Materials | Code, name, kind, unit, shelf life, storage text, controlled flag, GTIN | Works. No stock levels, category, approved suppliers or documents |
| Lots | Received into quarantine; released, rejected or blocked by QA with a signature, never by the receiver; with the laboratory on, only on an approved QC sample or released batch | Works, well enforced in the database |
| Movements | Receipt, issue, return, transfer, adjustment, dispatch, destruction; append-only; stock is their sum and never below zero; controlled substances witnessed | Works |
| Counts | One lot at a time; a second person resolves a difference | Works. No stocktake over an area |
| Dispatches | One product for one customer typed as free text; picked first expiry, first out (FEFO); shipped only from released, unexpired lots | Works. No customer, order, packing or delivery record |
| Serial numbers | One per pack, commissioned, shipped, decommissioned; pack check | Works |
| Suppliers, returns, recalls, complaints | In Quality management, with signatures; recalls take customers from shipments | Works. Not connected to receiving or stock |
| Batch records | A dispensing step issues the lot | Works |
| Dashboards | Warehouse KPIs in Data analytics; four figures on Home | Works. No operational dashboard |
| Integrations | `lots.read` for outside systems | Works |
| Screens | Three lists and their record pages, and the pack check | Few, clear, consistent. Material, supplier and location are typed by hand |

Roles: warehouse operator, material controller, QA lot release, controlled substance witness.

What must stay: the QA release rules, FEFO, the append-only movements, the signatures, the audit trail, the numbering, the
recall link, all existing addresses and API paths, and every existing test.

## 2. Faults found in existing controls

These are not missing features but ways around a control that exists. They come first.

| # | Finding | Effect | Priority |
| --- | --- | --- | --- |
| F1 | "Return to stock" adds any quantity to any lot, also more than was ever issued, and also product back from a customer | Stock can be created, and returned product can re-enter released stock without assessment | Critical |
| F2 | "Issue" checks the whole balance and ignores stock already picked for orders | Picked stock can be issued away; the order then fails at shipping | High |
| F3 | Two people moving the same lot at the same moment are each checked against the old balance | Stock could go below zero | High |
| F4 | A delivery can be received from a supplier that the supplier register shows as disqualified or not yet approved | Unapproved source | Critical |
| F5 | A retest date cannot be recorded apart from the expiry date | Material past its retest date can be issued | High |
| F6 | A finished lot is released on a batch number typed at receipt; neither the product nor the quantity is compared with the batch | A typing error could support a wrong release | High |

## 3. Gap analysis

Kind: **G** GMP or regulatory control, **O** operational efficiency, **B** business information. When: **now** (this
change) or **later**. Needs: D database, A API, I integration, U screens.

| # | Area | Existing | Gap | Recommended improvement | Priority | Kind | When | Needs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Warehouse | Location is free text | No register of locations; no segregation of rejected or quarantined stock; no storage class check | Location register with zone, storage class, restricted access and capacity; put-away checked against them once a company registers locations | Critical | G | now | D A U |
| 2 | Warehouse | A lot is received directly | No delivery record, checks on arrival or link to an order | Goods receipt with several lots; inspection by a second person; a lot is not released before it | Critical | G | now | D A U |
| 3 | Warehouse | Pick and ship | No packing, carrier or proof of delivery | Packing, transport and delivery on the dispatch | High | G O | now | D A U |
| 4 | Warehouse | Count of one lot | No stocktake of an area, no accuracy figure | Stocktake with blind counting, using the existing count and second-person rule | High | G O | now | D A U |
| 5 | Warehouse | Monitoring points in Engineering | Not connected to stock | A location names its monitoring point; readings and excursions show on it and on the dashboard | High | G | now | D A I U |
| 6 | Warehouse | None | No status labels or scanning | Printed lot label with QR code and status; one box that finds a lot, location, order or GS1 code | High | G O | now | A U |
| 7 | Warehouse | One location for each lot | A lot cannot be split over several locations | Stock by lot and location. It changes how every balance is worked out, so it needs its own change control | High | O | later | D A U |
| 8 | Materials | Material master | No category, stock levels or lead time | Planning data for each material | High | O | now | D A U |
| 9 | Materials | Supplier typed as text | No approved source for a material | Approved sources, proposed by stores and signed by QA; checked on orders and receipts | Critical | G | now | D A U |
| 10 | Materials | Issue typed on the lot | No request, approval, reservation, return or reconciliation | Requisition: requested, approved by another person, reserved FEFO, issued, returned, closed with the quantity used | Critical | G O | now | D A U |
| 11 | Materials | Return adds to the lot | Opened containers go back to released stock | Sealed: back to its lot. Opened: a new quarantined lot linked to the first | Critical | G | now | D A U |
| 12 | Materials | Expiry | Retest date | Retest date, blocked from use when passed, extended by QA with a signature and a new approved sample | High | G | now | D A U |
| 13 | Procurement | None | Requests, orders, approval, partial deliveries | Purchase requests; orders approved with a signature by someone else; received against lines with an over-delivery limit | High | O G | now | D A U |
| 14 | Procurement | Supplier register in Quality | No delivery performance | On-time, quantity and rejection figures from orders and receipts | Medium | B G | now | A U |
| 15 | Sales | Customer typed as text | No customer check | Customer register, approved with a signature on a recorded check of authorisation; orders refused when it lapses | Critical | G | now | D A U |
| 16 | Sales | Dispatch is the order | No order, approval, price, quotation or part delivery | Price list, quotations, sales orders approved by someone else; each order line fulfilled by the existing dispatches | High | O B | now | D A U |
| 17 | Sales | None | No invoice or payment state | Invoice from a shipped dispatch, payments and overdue state. Not a ledger: finance stays the source of the accounts | Medium | B | now | D A U |
| 18 | Sales | Returns in Quality | Decided returns have no way back into stock under control | Put back as a new quarantined lot, only after QA decided so and never more than was returned; QA releases it again | Critical | G | now | D A U |
| 19 | Inventory | Balance of a lot | Available, reserved, quarantined and rejected are not told apart | Stock register with physical, reserved and available quantity by lot, status and location | High | O G | now | A U |
| 20 | Inventory | Shipments of a lot | No full trace | Traceability in both directions: supplier, receipt, samples, batches, finished lots, customers | Critical | G | now | A U |
| 21 | Inventory | None | No value | Value from the order price of each lot; lots without a price are counted, not estimated | Medium | B | now | D A U |
| 22 | Compliance | Rules in the database | F1 to F6 | Corrected in the database, not only on screen | Critical | G | now | D A |
| 23 | Compliance | Optional steps | A company cannot insist on orders and requisitions | Three switches, off by default: purchase order needed, requisition needed, sales order needed | High | G | now | D A U |
| 24 | Compliance | Controlled documents in Document management | Not reachable from the work | Procedures linked to receiving, storage, stocktaking, dispensing, dispatch and returns, and to materials and locations | Medium | G | now | D A I U |
| 25 | Compliance | Deviations name batches | Not shown on the lot | Quality records that name the lot are listed on it; reporting a deviation starts from the lot | High | G | now | A I U |
| 26 | Analytics | KPIs | No operational dashboard | Module overview with figures that open their records | High | O B | now | A U |
| 27 | Analytics | Expiry dashboard | No forecast or reorder advice | Days of cover, reorder advice and stock likely to expire unused, marked as forecasts with their basis | Medium | B | now | A U |
| 28 | Analytics | None | No operational reports or export | Reports with CSV export, recorded in the audit trail | Medium | B O | now | A U |
| 29 | Integrations | `lots.read` | Finance, transport and purchase systems | Exchange with a named system, once its owner and format are known | Medium | O | later | I |
| 30 | Integrations | None | National medicines verification, carrier tracking, connected scales | Each needs an outside contract or device | Low | O | later | I |

### Why each is needed

| # | Problem it solves in a medicines plant |
| --- | --- |
| 1, 7 | Mix-ups. Rejected and quarantined stock must be kept apart, and cold goods must not stand at room temperature (EU GMP chapter 3 and 5; WHO good storage and distribution practices) |
| 2 | Wrong, damaged or unidentified goods found only during use. Each delivery is checked against the order, labels and seals (EU GMP chapter 5) |
| 3 | A dispute or recall with no proof of who received what, and how it travelled (EU guidelines on good distribution practice, 2013/C 343/01) |
| 4, 19 | Stock records that no longer match the shelves, found only when a batch cannot start |
| 5 | An excursion in a store that nobody links to the lots standing there |
| 6 | Typing errors in lot numbers, and containers without a visible status |
| 8, 27 | Production stops for lack of material; expired stock is destroyed |
| 9, 22 (F4) | Starting material from a source QA has not approved (EU GMP chapter 5) |
| 10, 11, 22 (F1) | Material leaves the store without a request, or comes back opened and is used in another product |
| 12, 22 (F5) | Active substance used after its retest date without a new test |
| 13, 14 | Orders placed without approval; late and rejected deliveries not visible in the supplier review |
| 15 | Medicines supplied to someone not entitled to receive them (good distribution practice) |
| 16, 17, 21, 26, 28 | Orders, prices and open amounts kept in spreadsheets, apart from the stock they concern |
| 18 | Returned product resold without assessment |
| 20 | A recall or investigation that takes days instead of minutes |
| 23 | Going around the approval by another screen. A company switches the rule on when its procedure is ready |
| 24, 25 | People work from memory, or QA does not see that a lot has an open deviation |

## 4. Considered and not recommended

| Idea | Why not |
| --- | --- |
| A second supplier, return, complaint or CAPA record in this module | The records exist in Quality management; a copy would be a second source of truth |
| Machine learning for demand | The data does not support it yet. A plain average with its basis shown can be checked by a reader |
| Automatic purchase orders | A person decides; the system advises |
| Changing the shelf life arithmetic (30 days a month) | It gives a slightly earlier date, on the safe side, and records depend on it |

## 5. Changes with consequences

| Change | Consequence |
| --- | --- |
| F1 to F5 are enforced in the database | A company that used "Return to stock" for customer returns must use the returned product record. Existing records are not touched |
| F6 | Release on a batch number is a regulated decision. This change shows the comparison to the person who releases; refusing a mismatch is proposed for change control, because product codes and batch record codes need not match today |
| Location rules | Apply only after the first location is registered |
| New roles and permissions | Existing companies take them over with Roles, "Role sync", as for earlier releases |
| Money | Orders, prices and invoices need the company's currency, which has no default. Without the permission to see prices, a person sees quantities only |
