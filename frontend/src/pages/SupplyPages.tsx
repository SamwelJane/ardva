// The warehouse pages that are not lists of one kind of record: overview, stock register, traceability, reports, scanning,
// and procedures with settings. Every figure is counted by the server and opens the records behind it.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { DataTable, type Column } from "../components/DataTable";
import { PanelChart } from "../components/PanelChart";
import { ProceduresPage, ReportsPage, openRecord as open } from "../components/ModuleTools";
import { useListAddress } from "../components/RecordFilters";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { RECORD_KINDS } from "../lib/recordLinks";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { Figure } from "./Home";
import type { Rec } from "./qualitySpecs";
import { cash, n, w } from "./supplySpecs";

const API = "/api/v1/warehouse", LIST = "/modules/warehouse";
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const STATUS_TONE: Record<string, "good" | "warn" | "bad" | "neutral"> = { released: "good", quarantine: "warn", rejected: "bad", blocked: "bad" };

// ---- overview --------------------------------------------------------------------------------------------------------
type Overview = { counts: Record<string, number>; low_stock: Rec[]; expiring: Rec[]; months: Rec[]; set_up: { locations: boolean; currency: boolean; levels: boolean };
                  stock_value?: { value: string | number; unpriced: number; currency: string | null } };

export function WarehouseOverview() {
  const can = useCan();
  const data = useApi<Overview>(`${API}/overview`);
  const any = (...ps: string[]) => ps.some(can);
  const actions = ([
    ["stock.receive", `${LIST}/receipts?new=1`, "Receive a delivery"], ["requisition.create", `${LIST}/requisitions?new=1`, "Request material"],
    ["purchase.request", `${LIST}/purchase_requests?new=1`, "Ask for a purchase"], ["sales.manage", `${LIST}/orders?new=1`, "Enter a sales order"], ["stock.read", `${LIST}/scan`, "Scan a code"],
  ] as const).filter(([p]) => can(p));
  const head = <PageHeader title="Warehouse overview" intro="Where the stock stands and what is open, counted from the records at this moment. Each figure opens the records behind it." />;
  if (data.error) return <>{head}<ErrorBanner error={data.error} /></>;
  if (!data.data) return <>{head}<Loading /></>;
  const { counts: c, low_stock, expiring, months, set_up, stock_value } = data.data;
  const mark = (count: number, bad: string, good = "none") => (count > 0 ? <Chip tone="bad">{bad}</Chip> : <Chip tone="good">{good}</Chip>);
  const todo = [
    !set_up.locations && can("location.manage") && <li key="l"><Link to={`${LIST}/locations?new=1`}>Register the storage locations</Link>, so that lots are kept only where their status and storage conditions allow.</li>,
    !set_up.levels && can("material.manage") && <li key="m"><Link to={`${LIST}/materials`}>Set stock levels on the materials</Link>, so that low stock is noticed.</li>,
    !set_up.currency && can("supply.settings") && <li key="c"><Link to={`${LIST}/procedures`}>Choose the currency</Link>, before the first purchase order, price or sales order.</li>,
  ].filter(Boolean);
  // [who sees it, address, label, count, late or wrong]
  const flow = ([
    [any("stock.receive", "lot.release"), `${LIST}/receipts?status=received`, "Deliveries to inspect", c.to_inspect],
    [any("requisition.approve", "requisition.create", "stock.move"), `${LIST}/requisitions?status=requested`, "Requisitions to approve", c.requisitions_waiting],
    [any("requisition.create", "stock.move"), `${LIST}/requisitions?status=approved`, "Requisitions to issue", c.requisitions_open],
    [any("purchase.approve", "purchase.request", "purchase.manage"), `${LIST}/purchase_requests?status=requested`, "Purchase requests to decide", c.purchase_requests],
    [any("purchase.approve", "purchase.manage"), `${LIST}/purchase_orders?status=submitted`, "Purchase orders to approve", c.purchase_waiting],
    [any("purchase.manage", "purchase.approve", "stock.receive"), `${LIST}/purchase_orders?status=approved`, "Purchase orders to receive", c.purchase_open, c.purchase_late, `${LIST}/purchase_orders?view=late`],
    [any("customer.approve", "customer.manage"), `${LIST}/customers?status=proposed`, "Customers to approve", c.customers_waiting],
    [any("sales.approve", "sales.manage"), `${LIST}/orders?status=submitted`, "Sales orders to approve", c.sales_waiting],
    [any("sales.manage", "sales.approve", "dispatch.manage"), `${LIST}/orders?status=approved`, "Sales orders to deliver", c.sales_open, c.sales_late, `${LIST}/orders?view=late`],
    [any("dispatch.manage", "sales.manage"), `${LIST}/dispatches?status=open`, "Dispatches to ship", c.dispatches_open],
    [any("dispatch.manage", "sales.manage"), `${LIST}/dispatches?all=1&view=in_transit`, "Shipments not confirmed as delivered", c.in_transit],
    [can("trade.read") && c.invoices_open !== undefined, `${LIST}/invoices?status=issued`, "Invoices to be paid", c.invoices_open, c.invoices_late, `${LIST}/invoices?view=late`],
    [can("stock.count"), `${LIST}/lots?all=1&view=count_open`, "Lots with a count difference", c.count_differences],
    [any("controlled.witness", "stock.move"), `${LIST}/lots?all=1&view=unwitnessed`, "Lots with a movement to witness", c.to_witness],
  ] as [boolean, string, string, number, number?, string?][]).filter(([shown]) => shown);
  return (
    <>
      {head}
      {actions.length > 0 && <div className="quick" role="group" aria-label="Quick actions">{actions.map(([, to, label]) => <Link key={to} to={to} className="btn btn-secondary">{label}</Link>)}</div>}
      {todo.length > 0 && <Banner><strong>To finish setting up the warehouse</strong><ul>{todo}</ul></Banner>}
      <h2>Stock</h2>
      <section className="figures" aria-label="Stock">
        <Figure to={`${LIST}/stock?level=low`} label="Materials low on stock" value={c.low_stock} note={`of ${c.materials} in use`} mark={set_up.levels ? mark(c.low_stock, "reorder") : undefined} />
        <Figure to={`${LIST}/lots?status=quarantine`} label="Lots in quarantine" value={c.quarantine} note={`of ${c.lots} lots in stock`} mark={c.quarantine > 0 ? <Chip tone="warn">awaiting QA</Chip> : undefined} />
        <Figure to={`${LIST}/lots?view=expired`} label="Expired lots in stock" value={c.expired} mark={mark(c.expired, "remove")} />
        <Figure to={`${LIST}/lots?view=expiring`} label="Lots expiring within 90 days" value={c.expiring} mark={c.expiring > 0 ? <Chip tone="warn">use first</Chip> : undefined} />
        <Figure to={`${LIST}/lots?view=retest`} label="Retest due within 30 days" value={c.retest} mark={c.retest > 0 ? <Chip tone="warn">coming up</Chip> : undefined} />
        <Figure to={`${LIST}/lots?view=held`} label="Rejected or blocked lots in stock" value={c.rejected} />
        <Figure to={`${LIST}/locations?view=excursion`} label="Locations outside their conditions" value={c.excursions} note="by the latest reading" mark={mark(c.excursions, "check stock")} />
        {stock_value && <Figure to={`${LIST}/reports?report=stock`} label={`Stock value${stock_value.currency ? ` (${stock_value.currency})` : ""}`} value={Number(stock_value.value) === 0 && stock_value.unpriced > 0 ? "not known" : Number(stock_value.value).toLocaleString("en-GB", { maximumFractionDigits: 0 })}
                                note={stock_value.unpriced > 0 ? `at purchase cost; ${stock_value.unpriced} lots have no cost` : "at purchase cost"} />}
      </section>
      {flow.length > 0 && <><h2>Open work</h2>
        <section className="figures" aria-label="Open work">{flow.map(([, to, label, count, late, lateTo]) =>
          <Figure key={label} to={late ? lateTo! : to} label={label} value={count} mark={late ? <Chip tone="bad">{late} overdue</Chip> : undefined} />)}</section></>}
      <div className="chart-grid">
        <section className="card"><div className="card-head"><h2>Low stock</h2><Link to={`${LIST}/reports?report=reorder`}>What to reorder</Link></div>
          {low_stock.length === 0 ? <p className="hint">{set_up.levels ? "Every material is above its reorder level." : "No material has a reorder level yet."}</p>
            : <DataTable quiet label="Low stock" rows={low_stock} rowKey={(r) => String(r.id)} columns={[
                { key: "m", label: "Material", cell: (r) => <>{open("materials", r.id, r.code)}<div className="hint">{r.name}</div></> },
                { key: "a", label: "Available", cell: (r) => `${n(r.available)} ${r.unit}` }, { key: "l", label: "Reorder level", cell: (r) => n(r.reorder_level) || "—" },
                { key: "s", label: "Status", cell: (r) => <LevelChip level={r.level} /> }]} />}</section>
        <section className="card"><div className="card-head"><h2>Next to expire</h2><Link to={`${LIST}/reports?report=expiry`}>All dates</Link></div>
          {expiring.length === 0 ? <p className="hint">Nothing in stock expires within 180 days.</p>
            : <DataTable quiet label="Next to expire" rows={expiring} rowKey={(r) => String(r._id)} columns={[
                { key: "l", label: "Lot", cell: (r) => <>{open("lots", r._id, r.lot)}<div className="hint">{r.name}</div></> }, { key: "q", label: "In stock", cell: (r) => `${n(r.physical)} ${r.unit}` },
                { key: "e", label: "Expiry", cell: (r) => <>{formatDate(r.expiry_date)}{Number(r.days_left) < 0 && <span className="chip chip-bad">expired</span>}</> },
                { key: "s", label: "Status", cell: (r) => <Chip tone={STATUS_TONE[r.status]}>{r.status}</Chip> }]} />}</section>
        <PanelChart p={{ name: "warehouse_months", kind: "grouped", title: "Stock movements by month", unit: "movements", period: "last 12 months", note: "Number of movements recorded, not quantities", months: true,
          categories: months.map((m) => String(m.month)), series: [["Receipts", "receipts"], ["Issues", "issues"], ["Dispatches", "dispatches"]].map(([name, key]) => ({ name, values: months.map((m) => Number(m[key])) })) }} />
      </div>
    </>
  );
}

// ---- stock register ------------------------------------------------------------------------------------------------------
const LEVEL: Record<string, [string, "bad" | "warn" | "info"]> = { below_minimum: ["below minimum", "bad"], reorder: ["reorder", "warn"], above_maximum: ["above maximum", "info"] };
function LevelChip({ level }: { level: string | null }) {
  if (!level) return <>—</>;
  const [label, tone] = LEVEL[level] ?? [w(level), "info"];
  return <Chip tone={tone}>{label}</Chip>;
}

export function StockRegister() {
  const address = useListAddress();
  const data = useApi<Rec[]>(`${API}/stock`);
  const [text, setText] = useState("");
  const kind = address.get("kind"), level = address.get("level");
  const all = data.data ?? [];
  const words = text.trim().toLowerCase();
  const rows = all.filter((r) => (!kind || r.kind === kind) && (!words || `${r.code} ${r.name} ${r.category ?? ""}`.toLowerCase().includes(words))
    && (!level || (level === "low" ? ["below_minimum", "reorder"].includes(r.level) : r.level === level)));
  const money = all.some((r) => r.stock_value !== undefined);
  const amount = (key: string, label: string): Column<Rec> => ({ key, label, sort: (r) => Number(r[key]), cell: (r) => (Number(r[key]) === 0 ? "—" : n(r[key])) });
  return (
    <>
      <PageHeader title="Stock register" intro="One line a material. What is in the building is split into parts that do not overlap: available, reserved, quarantine, rejected or blocked, and expired or past retest. Value is at purchase cost; “part” means some lots have no cost."
                  actions={<Link className="btn btn-secondary" to={`${LIST}/reports?report=stock`}>Stock by lot</Link>} />
      <ErrorBanner error={data.error} />
      {!data.data ? !data.error && <Loading /> : all.length === 0 ? <Empty title="No materials yet"><Link to={`${LIST}/materials`}>Add the first material</Link></Empty> : <>
        <div className="filters">
          <TextField label="Search" type="search" value={text} onChange={setText} placeholder="Code, name or category" />
          <SelectField label="Kind" value={kind} onChange={(v) => address.set({ kind: v })} options={[{ value: "", label: "All" }, ...[...new Set(all.map((r) => String(r.kind)))].sort().map((k) => ({ value: k, label: cap(w(k)) }))]} />
          <SelectField label="Stock level" value={level} onChange={(v) => address.set({ level: v })} options={[{ value: "", label: "All" }, { value: "low", label: "Low: reorder or below minimum" }, { value: "below_minimum", label: "Below minimum" }, { value: "above_maximum", label: "Above maximum" }]} />
        </div>
        {rows.length === 0 ? <Empty title="No materials match these filters"><Button onClick={() => { setText(""); address.set({ kind: "", level: "" }); }}>Clear filters</Button></Empty>
          : <DataTable label="Stock register" rows={rows} rowKey={(r) => String(r.id)} rowClass={(r) => (r.level === "below_minimum" ? "row-late" : undefined)} columns={[
              { key: "code", label: "Material", className: "col-title", sort: (r) => r.code, cell: (r) => <>{open("materials", r.id, r.code)}<div className="hint">{r.name}{r.controlled ? " · controlled" : ""}</div></> },
              { key: "level", label: "Level", sort: (r) => r.level, cell: (r) => <LevelChip level={r.level} /> },
              { key: "unit", label: "Unit", cell: (r) => r.unit }, amount("physical", "In the building"), amount("available", "Available"), amount("reserved", "Reserved"), amount("quarantine", "Quarantine"),
              amount("rejected", "Rejected or blocked"), amount("expired", "Expired or past retest"), amount("issued_30", "Used in 30 days"),
              { key: "next_expiry", label: "Next expiry", className: "col-date", sort: (r) => r.next_expiry, cell: (r) => (r.next_expiry ? formatDate(r.next_expiry) : "—") },
              ...(money ? [{ key: "stock_value", label: "Value", sort: (r: Rec) => Number(r.stock_value ?? 0), cell: (r: Rec) => (r.stock_value === null ? "—" : `${cash(r.stock_value)}${Number(r.unpriced) > 0 ? " (part)" : ""}`) }] : [])]} />}
      </>}
    </>
  );
}

// ---- traceability -------------------------------------------------------------------------------------------------------------
type Trace = { ref: string; found: boolean; start: string[]; lots: Rec[]; uses: Rec[]; batches: string[]; shipments: Rec[]; quality: Rec[]; equipment: Rec[]; samples: Rec[]; left_out: string[]; cut_short: boolean };

/** The way of the goods as the records hold it, from left to right. A step without a record is left empty: nothing is guessed. */
function Flow({ t, inputs, made }: { t: Trace; inputs: Rec[]; made: Rec[] }) {
  type Item = { key: string; text: React.ReactNode; note?: string; bad?: boolean; asked?: boolean };
  const uniq = (items: Item[]) => [...new Map(items.map((i) => [i.key, i])).values()];
  const lot = (l: Rec): Item => ({ key: String(l.id), text: open("lots", l.id, l.number), note: `${l.material_name}, ${w(l.status)}`, bad: ["rejected", "blocked"].includes(l.status), asked: t.start.includes(String(l.id)) });
  const steps: [string, Item[]][] = [
    ["Suppliers", uniq(inputs.filter((l) => l.supplier_name).map((l) => ({ key: l.supplier_name, text: l.supplier_name })))], ["Material lots", inputs.map(lot)],
    ["Batches", t.batches.map((b) => { const u = t.uses.find((x) => x.batch === b && x.batch_id), l = made.find((x) => x.batch_number === b), id = u?.batch_id ?? l?.batch_id, status = u?.batch_status ?? l?.batch_status;
      return { key: b, text: id ? open("batches", id, b) : b, note: w(status), bad: status === "rejected", asked: b === t.ref }; })],
    ["Product lots", made.map(lot)], ["Customers", uniq(t.shipments.map((s) => ({ key: String(s.customer), text: s.customer_id ? open("customers", s.customer_id, s.customer) : s.customer })))]];
  return <section className="card" aria-label="The way of the goods"><h2>The way of the goods</h2><div className="flow">{steps.map(([name, items]) => <div key={name} className="flow-step"><h3>{name}</h3>
    {items.length === 0 ? <p className="hint">None recorded</p> : <ul>{items.slice(0, 8).map((i) => <li key={i.key} className={`${i.bad ? "bad" : ""}${i.asked ? " asked" : ""}`}>{i.text}{i.asked && <span className="sr-only"> (asked about)</span>}{i.note && <div className="hint">{i.note}</div>}</li>)}</ul>}
    {items.length > 8 && <p className="hint">and {items.length - 8} more, listed below</p>}</div>)}</div></section>;
}

export function Traceability() {
  const address = useListAddress();
  const { me } = useSession();
  const ref = address.get("ref");
  const [text, setText] = useState(ref);
  const data = useApi<Trace>(ref ? `${API}/trace?ref=${encodeURIComponent(ref)}` : null);
  const t = data.data;
  const product = (l: Rec) => ["finished", "intermediate"].includes(l.material_kind);
  const lotTable = (label: string, lots: Rec[]) => <DataTable quiet label={label} rows={lots} rowKey={(l) => String(l.id)} columns={[
    { key: "l", label: "Lot", cell: (l) => <>{open("lots", l.id, l.number)}{t!.start.includes(String(l.id)) && <span className="chip chip-info">asked about</span>}</> },
    { key: "m", label: "Material", cell: (l) => <>{l.material_name}<div className="hint">{l.material_code}</div></> },
    { key: "f", label: "Came from", cell: (l) => <>{product(l) && l.batch_number ? <>Batch {l.batch_id ? open("batches", l.batch_id, l.batch_number) : l.batch_number}</> : <>{l.supplier_name || "—"}{l.supplier_lot && <div className="hint">their lot {l.supplier_lot}</div>}</>}
      {l.receipt_id && <div>{open("receipts", l.receipt_id, l.receipt_number)}</div>}{l.parent_lot_id && <div className="hint">taken back from {l.parent_number}</div>}{l.return_number && <div className="hint">customer return {l.return_number}</div>}</> },
    { key: "s", label: "Status", cell: (l) => <Chip tone={STATUS_TONE[l.status]}>{l.status}</Chip> },
    { key: "b", label: "Still in stock", cell: (l) => (Number(l.balance) ? <>{n(l.balance)} {l.unit}<div className="hint">{l.location}</div></> : "none") }]} />;
  const inputs = t?.lots.filter((l) => !product(l)) ?? [], made = t?.lots.filter(product) ?? [];
  const numberOf = (id: unknown) => t?.lots.find((l) => l.id === id)?.number ?? "";
  return (
    <>
      <PageHeader title="Traceability" intro="From a lot, batch, supplier lot, delivery, dispatch or pack serial number: what went in, what was made from it, and who received it." />
      <form className="inline-form" onSubmit={(e) => { e.preventDefault(); address.set({ ref: text.trim() }); }}>
        <TextField label="Number" value={text} onChange={setText} maxLength={60} placeholder="e.g. LOT-2026-00012" />
        <Button variant="primary" type="submit" disabled={text.trim().length < 2}>Trace</Button></form>
      <ErrorBanner error={data.error} />
      {ref && !t && !data.error && <Loading />}
      {t && !data.error && (!t.found ? <Empty title={`Nothing is recorded under "${t.ref}"`}>Check the number on the label or the delivery note.</Empty> : <>
        {t.cut_short && <Banner tone="warning">There is more than can be shown here. Trace the lots of one batch at a time.</Banner>}
        <section className="figures" aria-label="What was found">
          {[["Material lots", inputs.length], ["Batches", t.batches.length], ["Product lots", made.length], ["Customers reached", new Set(t.shipments.map((s) => s.customer)).size]].map(([label, value]) =>
            <div key={label} className="figure"><span className="figure-label">{label}</span><span className="figure-value">{value}</span></div>)}</section>
        {t.left_out.length > 0 && <Banner>Not shown, because the module is switched off or you may not read it: {t.left_out.join(", ")}.</Banner>}
        <Flow t={t} inputs={inputs} made={made} />
        {inputs.length > 0 && <section className="card"><h2>Material received</h2>{lotTable("Material received", inputs)}</section>}
        {t.batches.length > 0 && <section className="card"><h2>Used in batches</h2>
          <DataTable quiet label="Used in batches" rows={t.batches.map((b) => ({ batch: b, uses: t.uses.filter((u) => u.batch === b) }))} rowKey={(r) => r.batch} columns={[
            { key: "b", label: "Batch", cell: (r) => { const id = r.uses.find((u) => u.batch_id)?.batch_id ?? made.find((l) => l.batch_number === r.batch)?.batch_id; return id ? open("batches", id, r.batch) : r.batch; } },
            { key: "p", label: "Product", cell: (r) => r.uses.find((u) => u.product)?.product ?? made.find((l) => l.batch_number === r.batch)?.material_name ?? "—" },
            { key: "s", label: "Status", cell: (r) => w(r.uses.find((u) => u.batch_status)?.batch_status ?? made.find((l) => l.batch_number === r.batch)?.batch_status) || "—" },
            { key: "l", label: "Material lots used", cell: (r) => (r.uses.length ? r.uses.map((u, i) => <span key={String(u.lot_id)}>{i > 0 && ", "}{open("lots", u.lot_id, numberOf(u.lot_id))}</span>) : "—") }]} /></section>}
        {made.length > 0 && <section className="card"><h2>Product made</h2>{lotTable("Product made", made)}</section>}
        <section className="card"><h2>Shipped to customers</h2>
          {t.shipments.length === 0 ? <p className="hint">Nothing of these lots has been shipped.</p>
            : <DataTable quiet label="Shipped to customers" rows={t.shipments} rowKey={(s) => `${s.dispatch_id}-${s.lot_id}`} columns={[
                { key: "c", label: "Customer", cell: (s) => <>{s.customer_id ? open("customers", s.customer_id, s.customer) : s.customer}{s.contact && <div className="hint">{s.contact}</div>}</> },
                { key: "l", label: "Lot", cell: (s) => open("lots", s.lot_id, s.lot_number) }, { key: "q", label: "Quantity", cell: (s) => `${n(s.quantity)} ${s.unit}` },
                { key: "d", label: "Dispatch", cell: (s) => <>{open("dispatches", s.dispatch_id, s.dispatch_number)}{s.sales_order && <div className="hint">{s.sales_order}</div>}</> },
                { key: "w", label: "Shipped", cell: (s) => formatDateTime(s.shipped_at, me.tenant.time_zone) }, { key: "r", label: "Delivered", cell: (s) => (s.delivered_on ? formatDate(s.delivered_on) : "—") }]} />}</section>
        {t.equipment.length > 0 && <section className="card"><h2>Equipment used</h2>
          <DataTable quiet label="Equipment used" rows={t.equipment} rowKey={(e) => `${e.batch}-${e.asset_id}`} columns={[{ key: "a", label: "Equipment", cell: (e) => <>{open("assets", e.asset_id, e.number)}<div className="hint">{e.name}</div></> },
            { key: "b", label: "Batch", cell: (e) => e.batch }, { key: "u", label: "Used for", cell: (e) => w(e.used_for) }, { key: "f", label: "First", cell: (e) => formatDateTime(e.first_at, me.tenant.time_zone) }, { key: "l", label: "Last", cell: (e) => formatDateTime(e.last_at, me.tenant.time_zone) }]} /></section>}
        {t.samples.length > 0 && <section className="card"><h2>Tests</h2>
          <DataTable quiet label="Tests" rows={t.samples} rowKey={(s) => String(s.id)} columns={[{ key: "n", label: "Sample", cell: (s) => open("samples", s.id, s.number) }, { key: "r", label: "Of", cell: (s) => s.source_ref },
            { key: "p", label: "Specification", cell: (s) => s.specification }, { key: "s", label: "Status", cell: (s) => w(s.status) }, { key: "d", label: "Sampled", cell: (s) => formatDateTime(s.sampled_at, me.tenant.time_zone) }]} /></section>}
        {t.quality.length > 0 && <section className="card"><h2>Quality records that name these lots or batches</h2>
          <DataTable quiet label="Quality records" rows={t.quality} rowKey={(q) => `${q.kind}-${q.id}`} columns={[{ key: "n", label: "Record", cell: (q) => open(q.kind, q.id, q.number) },
            { key: "k", label: "Kind", cell: (q) => RECORD_KINDS[q.kind]?.label ?? w(q.kind) }, { key: "t", label: "About", cell: (q) => q.title }, { key: "s", label: "Status", cell: (q) => w(q.status) }]} /></section>}
      </>)}
    </>
  );
}

// ---- reports, scanning, procedures and settings ---------------------------------------------------------------------------
export const WarehouseReports = () => <ReportsPage apiBase={API} first="stock" />;

const SUBJECTS: [string, string][] = [["receiving", "Receiving and inspection"], ["storage", "Storage"], ["stocktaking", "Stocktaking"], ["dispensing", "Dispensing and issue"], ["dispatch", "Packing and dispatch"], ["returns", "Returns"]];
export const ProceduresAndSettings = () => <ProceduresPage apiBase={API} subjects={SUBJECTS} may="location.manage" title="Procedures and settings"
  intro="The controlled procedures for warehouse work, in the version now in force, and the rules the company has chosen."><Settings /></ProceduresPage>;

type Setting = { row_version: number; currency: string | null; require_purchase_order: boolean; require_requisition: boolean; require_sales_order: boolean; over_receipt_pct: string };

function Settings() {
  const can = useCan();
  const data = useApi<Setting>(`${API}/settings`);
  const [edit, setEdit] = useState<(Setting & { reason: string }) | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [saved, setSaved] = useState(false);
  const s = data.data;
  const RULES: [keyof Setting & `require_${string}`, string, string][] = [
    ["require_purchase_order", "Bought material is received only on an approved purchase order", "Closes receiving without an order. Our own product is still received by batch number."],
    ["require_requisition", "Material is issued only on an approved requisition or batch record", "Closes issuing straight from a lot."],
    ["require_sales_order", "Product is dispatched only on an approved sales order", "Closes dispatches to a customer who is only typed in."]];
  const save = async () => {
    setError(null);
    try { await api.post(`${API}/settings`, { ...edit, currency: edit!.currency || null }); setEdit(null); setSaved(true); await data.reload(); } catch (e) { setError(e as ApiError); }
  };
  const fields = (error?.details?.fields as Record<string, string> | undefined) ?? {};
  return (
    <section className="card"><div className="card-head"><h2>Rules</h2>{s && can("supply.settings") && <Button onClick={() => { setSaved(false); setError(null); setEdit({ ...s, reason: "" }); }}>Change</Button>}</div>
      {saved && <Banner tone="success">Settings saved.</Banner>}
      <ErrorBanner error={data.error} />
      {!s ? !data.error && <Loading /> : <dl className="facts facts-long">
        <dt>Currency of prices and orders</dt><dd>{s.currency ?? "not chosen yet"}</dd>
        {RULES.map(([k, label]) => [<dt key={k}>{label}</dt>, <dd key={`${k}-v`}>{s[k] ? "Yes" : "No"}</dd>])}
        <dt>Accepted above the quantity ordered</dt><dd>{n(s.over_receipt_pct)}%</dd></dl>}
      <Dialog open={edit !== null} title="Change the rules" onClose={() => setEdit(null)} footer={<><Button onClick={() => setEdit(null)}>Cancel</Button><Button variant="primary" disabled={(edit?.reason ?? "").trim().length < 3} onClick={() => void save()}>Save</Button></>}>
        <ErrorBanner error={error} />
        {edit && <><TextField label="Currency" value={edit.currency ?? ""} onChange={(v) => setEdit({ ...edit, currency: v.toUpperCase() })} maxLength={3} hint="Three letters, e.g. TZS or USD. Records that exist keep the currency they were made in." error={fields.currency} />
          {RULES.map(([k, label, hint]) => <Checkbox key={k} label={label} hint={hint} checked={edit[k]} onChange={(v) => setEdit({ ...edit, [k]: v })} />)}
          <TextField label="Accepted above the quantity ordered (%)" type="number" min={0} max={20} step="0.1" value={String(Number(edit.over_receipt_pct))} onChange={(v) => setEdit({ ...edit, over_receipt_pct: v })} error={fields.over_receipt_pct} />
          <TextArea label="Reason" value={edit.reason} onChange={(v) => setEdit({ ...edit, reason: v })} /></>}
      </Dialog>
    </section>
  );
}
