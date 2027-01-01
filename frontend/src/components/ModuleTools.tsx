// Pages that more than one module has, each over its own part of the API: reports with their file, finding a record by a
// scanned code, and the controlled procedures for the work of the module.
import { useState } from "react";
import type React from "react";
import { ApiError, api } from "../api/client";
import { formatDate } from "../lib/dates";
import { RECORD_KINDS } from "../lib/recordLinks";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import type { Rec } from "../pages/qualitySpecs";
import { cash, n, w } from "../pages/supplySpecs";
import { DataTable, type Column } from "./DataTable";
import { useListAddress } from "./RecordFilters";
import { Icon } from "./icons";
import { Banner, Button, Chip, Dialog, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "./ui";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
/** The number of a record as a link to it, when the kind has a page. */
export const openRecord = (kind: string, id: unknown, text: unknown) => (RECORD_KINDS[kind] ? <Link to={RECORD_KINDS[kind].to(String(id))}>{String(text)}</Link> : String(text));

// ---- reports ----------------------------------------------------------------------------------------------------------------------
type ReportInfo = { code: string; title: string; area?: string; basis: "current" | "past" | "forecast"; period: boolean };
type Report = { title: string; basis: ReportInfo["basis"]; basis_text: string; date_from: string | null; date_to: string | null; rows: Rec[] };
const BASIS: Record<ReportInfo["basis"], [string, "info" | "neutral" | "warn"]> = { current: ["as it stands now", "info"], past: ["what was recorded", "neutral"], forecast: ["forecast", "warn"] };
const HEADINGS: Record<string, string> = { physical: "In the building", at: "When", code: "Code", name: "Name", deliveries_not_in_order: "Deliveries not in order", unit_price: "Price per unit", unit_cost: "Cost per unit",
  line_value: "Value", stock_value: "Value", delivery_ok: "In good order", left_at_expiry: "Left at expiry", days_still: "Days without movement", last_out: "Last taken out", use_per_day: "Use a day", counted_qty: "Counted", system_qty: "System" };

/** headings: names of columns that do not follow from their code; cell: how a column is shown, or undefined for the usual way. */
export function ReportsPage({ apiBase, first, title = "Reports and forecasts", headings = {}, cell }: { apiBase: string; first: string; title?: string; headings?: Record<string, string>; cell?: (key: string, value: unknown) => React.ReactNode | undefined }) {
  const address = useListAddress();
  const { me } = useSession();
  const list = useApi<ReportInfo[]>(`${apiBase}/reports`);
  const code = address.get("report") || first, from = address.get("from"), to = address.get("to");
  const info = list.data?.find((r) => r.code === code);
  const query = [from && `date_from=${from}`, to && `date_to=${to}`].filter(Boolean).join("&");
  const path = `${apiBase}/reports/${encodeURIComponent(code)}`;
  const report = useApi<Report>(info ? `${path}${info.period && query ? `?${query}` : ""}` : null);
  const r = report.data;
  const value = (k: string, v: unknown): React.ReactNode => {
    if (v === null || v === undefined || v === "") return "—";
    const own = cell?.(k, v);
    if (own !== undefined) return own;
    if (typeof v === "boolean") return v ? "Yes" : "No";
    if (/(_price|_cost|_value)$/.test(k)) return cash(v);
    if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T/.test(v)) return formatDateTime(v, me.tenant.time_zone);
    if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v)) return formatDate(v);
    if (k === "status" || k === "kind") return w(v);
    if (k === "advice") return <Chip tone={v === "order now" ? "bad" : "warn"}>{String(v)}</Chip>;
    return typeof v === "number" || (typeof v === "string" && /^-?\d+\.\d+$/.test(v)) ? n(v) : String(v);
  };
  const plain = (v: unknown) => (typeof v === "string" && /^-?\d+(\.\d+)?$/.test(v) ? Number(v) : v as string | number | null);
  const columns: Column<Rec>[] = r && r.rows.length ? Object.keys(r.rows[0]).filter((k) => !k.startsWith("_")).map((k, i) => ({
    key: k, label: headings[k] ?? HEADINGS[k] ?? cap(w(k)), className: ["code", "number", "lot", "order", "dispatch", "batch", "sample", "record", "reagent"].includes(k) ? "col-id" : undefined, sort: (x: Rec) => (typeof x[k] === "boolean" ? Number(x[k]) : plain(x[k])),
    cell: (x: Rec) => (i === 0 && x._id && k !== "at" && k !== "counted_at" ? openRecord(x._kind, x._id, x[k]) : k === "lot" && x._kind === "lots" ? openRecord("lots", x._id, x[k]) : value(k, x[k])) })) : [];
  return (
    <>
      <PageHeader title={title} intro="Worked out from the records when you open them. The file holds every line shown here; taking it out is recorded in the audit trail."
                  actions={r && r.rows.length > 0 && <a className="btn btn-secondary" href={`${path}?format=csv${query && info?.period ? `&${query}` : ""}`}><Icon name="download" size={18} />Download for a spreadsheet</a>} />
      <ErrorBanner error={list.error ?? report.error} />
      {!list.data ? !list.error && <Loading /> : <div className="filters">
        <SelectField label="Report" value={code} onChange={(v) => address.set({ report: v })} options={list.data.map((x) => ({ value: x.code, label: x.basis === "forecast" ? `${x.title} (forecast)` : x.area && x.area !== "both" ? `${cap(x.area)}: ${x.title.charAt(0).toLowerCase()}${x.title.slice(1)}` : x.title }))} />
        {info?.period && <><TextField label="From" type="date" value={from || r?.date_from || ""} onChange={(v) => address.set({ from: v })} /><TextField label="To" type="date" value={to || r?.date_to || ""} onChange={(v) => address.set({ to: v })} /></>}
      </div>}
      {info && !r && !report.error && <Loading />}
      {r && !report.error && <section className="card" aria-busy={report.loading || undefined}>
        <div className="card-head"><h2>{r.title}</h2><Chip tone={BASIS[r.basis][1]}>{BASIS[r.basis][0]}</Chip></div>
        {r.basis === "forecast" ? <Banner tone="warning">{r.basis_text}</Banner> : <p className="hint">{r.basis_text}{r.date_from && r.date_to ? ` ${formatDate(r.date_from)} to ${formatDate(r.date_to)}.` : ""}</p>}
        {r.rows.length === 0 ? <p>Nothing to report.</p> : <DataTable label={r.title} rows={r.rows} rowKey={(x) => String(r.rows.indexOf(x))} columns={columns} />}</section>}
    </>
  );
}

// ---- scanning -------------------------------------------------------------------------------------------------------------------------
type Scan = { read: Record<string, string> | string; found: { kind: string; id: string; number: string; title?: string }[]; pack?: { verdict: string; message: string } | null };
const PARTS: Record<string, string> = { gtin: "GTIN", expiry: "Expiry", batch: "Batch", serial: "Serial number", made: "Made", number: "Number" };

export function ScanPage({ apiBase, intro, actions }: { apiBase: string; intro: string; actions?: (found: Scan["found"][number]) => React.ReactNode }) {
  const [code, setCode] = useState("");
  const [out, setOut] = useState<Scan | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const read = async () => {
    setError(null); setOut(null);
    try { setOut(await api.get<Scan>(`${apiBase}/scan?code=${encodeURIComponent(code)}`)); setCode(""); } catch (e) { setError(e as ApiError); }
  };
  return (
    <>
      <PageHeader title="Scan a code" intro={intro} />
      <section className="card">
        <form className="inline-form" onSubmit={(e) => { e.preventDefault(); if (code.trim().length > 1) void read(); }}>
          <TextField label="Code" value={code} onChange={setCode} maxLength={200} autoFocus autoComplete="off" />
          <Button variant="primary" type="submit" disabled={code.trim().length < 2}>Find</Button></form>
        <ErrorBanner error={error} />
        {out && <div role="status">
          <dl className="facts">{Object.entries(typeof out.read === "string" ? { number: out.read } : out.read).flatMap(([k, v]) => [<dt key={k}>{PARTS[k] ?? k}</dt>, <dd key={`${k}-v`}>{v}</dd>])}</dl>
          {out.pack && <Banner tone={out.pack.verdict === "ok" ? "success" : "danger"}>{out.pack.message}</Banner>}
          {out.found.length === 0 ? <p>No record has this number.</p>
            : <ul className="plain link-row">{out.found.map((f) => <li key={`${f.kind}-${f.id}`}>{RECORD_KINDS[f.kind]?.label ?? w(f.kind)} {openRecord(f.kind, f.id, f.number)}{f.title && ` ${f.title}`}{actions?.(f)}</li>)}</ul>}</div>}
      </section>
    </>
  );
}

// ---- procedures -------------------------------------------------------------------------------------------------------------

/** may: the permission to link and unlink; children: what else the page of this module holds. */
export function ProceduresPage({ apiBase, subjects, may, title, intro, children }: { apiBase: string; subjects: [string, string][]; may: string; title: string; intro: string; children?: React.ReactNode }) {
  const can = useCan();
  const { me } = useSession();
  const docsOn = me.modules.some((m) => m.code === "documents");
  const links = useApi<Rec[]>(docsOn ? `${apiBase}/procedures` : null);
  const choices = useApi<Rec[]>(docsOn && can(may) ? `${apiBase}/lookups/documents` : null);
  const [subject, setSubject] = useState(subjects[0][0]);
  const [doc, setDoc] = useState("");
  const [ending, setEnding] = useState<Rec | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<ApiError | null>(null);
  const run = async (work: () => Promise<unknown>) => { setError(null); try { await work(); await links.reload(); } catch (e) { setError(e as ApiError); } };
  return (
    <>
      <PageHeader title={title} intro={intro} />
      <ErrorBanner error={ending ? null : error} />
      {!docsOn && !children && <p>Procedures are controlled documents, and the document management module is off.</p>}
      {docsOn && <section className="card"><h2>Procedures</h2>
        <ErrorBanner error={links.error} />
        {!links.data ? !links.error && <Loading /> : <DataTable quiet label="Procedures" rows={subjects.map(([code, label]) => ({ code, label, docs: links.data!.filter((d) => d.subject === code) }))} rowKey={(r) => r.code} columns={[
          { key: "s", label: "Work", cell: (r) => r.label },
          { key: "d", label: "Procedure", cell: (r) => (r.docs.length === 0 ? <span className="hint">none linked</span> : <ul className="plain">{r.docs.map((d) => <li key={String(d.id)}><Link to={`/documents/${d.document_id}`}>{d.number} {d.title}</Link>{" "}
            {d.version_no ? <span className="hint">version {d.version_no}</span> : <Chip tone="bad">no version in force</Chip>}
            {can(may) && <> <Button variant="ghost" onClick={() => { setError(null); setReason(""); setEnding(d); }} aria-label={`Unlink ${d.number}`}>Unlink</Button></>}</li>)}</ul>) }]} />}
        {can(may) && <form className="inline-form" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api.post(`${apiBase}/procedures`, { subject, document_id: doc }); setDoc(""); }); }}>
          <SelectField label="Work" value={subject} onChange={setSubject} options={subjects.map(([value, label]) => ({ value, label }))} />
          <SelectField label="Procedure" find value={doc} onChange={setDoc} options={[{ value: "", label: "Choose" }, ...(choices.data ?? []).map((d) => ({ value: String(d.value), label: String(d.label) }))]} />
          <Button type="submit" disabled={!doc}>Link</Button></form>}
      </section>}
      {children}
      <Dialog open={ending !== null} title={`Unlink ${ending?.number ?? ""}`} onClose={() => setEnding(null)} footer={<><Button onClick={() => setEnding(null)}>Cancel</Button>
        <Button variant="primary" disabled={reason.trim().length < 3} onClick={() => void run(async () => { await api.post(`${apiBase}/procedures/${ending!.id}/end`, { reason }); setEnding(null); })}>Unlink</Button></>}>
        <ErrorBanner error={error} /><p>The document itself does not change.</p><TextArea label="Reason" value={reason} onChange={setReason} /></Dialog>
    </>
  );
}
