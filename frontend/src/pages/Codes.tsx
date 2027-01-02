// The centre for codes and labels: which records have a code, making codes for one or hundreds, printing, the life of a
// code, what was printed and scanned, label templates, and what people without an account see.
import { useEffect, useMemo, useState } from "react";
import { ApiError, api, query } from "../api/client";
import { DataTable } from "../components/DataTable";
import { Icon } from "../components/icons";
import { PrintLabels, type ToPrint } from "../components/PrintLabels";
import { ReasonDialog } from "../components/ReasonDialog";
import { useListAddress } from "../components/RecordFilters";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { type Catalogue, CODES, CODE_STATUS, type CodeDetail, type CodeRow, METHOD, OUTCOME, type PrintRow, type ScanRow, type Template } from "../lib/codes";
import { saveFile } from "../lib/downloads";
import { Link } from "../lib/router";
import { useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { recordPath } from "./Scan";

const useCatalogue = () => useApi<Catalogue>(`${CODES}/catalogue`);
const plain = (s: string | null | undefined) => (s ?? "").replace(/_/g, " ");
function useNames(c?: Catalogue) {
  return { kind: (k: string | null) => c?.kinds.find((x) => x.code === k)?.label ?? plain(k), symbol: (s: string) => c?.symbologies.find((x) => x.code === s)?.label ?? s };
}
const Status = ({ status }: { status: string }) => <Chip tone={CODE_STATUS[status]?.[1]}>{CODE_STATUS[status]?.[0] ?? status}</Chip>;
function RecordLink({ kind, id, number }: { kind: string | null; id: string | null; number: string | null }) {
  const to = kind && id ? recordPath(kind, id) : undefined;
  return to ? <Link to={to}>{number}</Link> : <>{number ?? "—"}</>;
}
const HOME = [{ label: "Codes and labels", to: "/codes" }];

// ---- overview ------------------------------------------------------------------------------------------------------------------
type Day = { day: string; ok: number; attention: number; stop: number; other: number };
type Overview = { counts: Record<string, number>; coverage: { kind: string; label: string; records: number; with_code: number }[]; days: Day[]; stops: ScanRow[] };

export function CodesOverview() {
  const { me } = useSession();
  const cat = useCatalogue(), d = useApi<Overview>(`${CODES}/overview`), can = cat.data?.can;
  const c = d.data?.counts;
  return <>
    <PageHeader title="Codes and labels" intro="Which records carry a code, what was printed, and what the scans of the last 30 days said."
      actions={<><Link className="btn btn-secondary" to="/scan"><Icon name="camera" size={18} />Scan a code</Link>{can?.generate && <Link className="btn btn-primary" to="/codes/make"><Icon name="plus" size={18} />Make codes</Link>}</>} />
    <ErrorBanner error={d.error ?? cat.error} />
    {!d.data || !c ? !d.error && <Loading /> : <>
      <section className="figures" aria-label="Figures">{([["Codes in use", c.active, "/codes/register?status=active"], ["Without a label yet", c.never_printed, "/codes/register?status=active"], ["Labels made", c.labels_30, "/codes/prints"], ["Made again", c.again_30, "/codes/prints"],
        ["Scans", c.scans_30, "/codes/scans"], ["Scans that said stop", c.stops_30, "/codes/scans?outcome=stop"], ["Codes not known", c.unknown_30, "/codes/scans?outcome=unknown"], ["Scans by the public", c.public_30, "/codes/scans"]] as const).map(([label, n, to]) =>
        <Link key={label} className="figure" to={to}><span className="figure-label">{label}</span><span className="figure-value">{Number(n).toLocaleString("en-GB")}</span></Link>)}</section>
      <p className="hint">Labels and scans are those of the last 30 days. A label counts when its file was made; whether a printer printed it is not known.</p>
      <div className="codes-two">
        <section className="card"><h2>Records with a code</h2>
          <ul className="plain code-coverage">{d.data.coverage.map((k) => { const part = k.records ? k.with_code / k.records : 0;
            return <li key={k.kind}><div><strong>{k.label}</strong><span className="hint">{k.with_code} of {k.records}</span></div>
              <div className="code-cover" aria-hidden="true"><span style={{ width: `${part * 100}%` }} /></div>
              {can?.generate && k.with_code < k.records && <Link to={`/codes/make?kind=${k.kind}`}>Make the missing ones</Link>}</li>; })}</ul></section>
        <section className="card"><h2>Scans by day</h2><ScanDays days={d.data.days} /></section></div>
      <section className="card"><h2>Last scans that said stop</h2>
        {d.data.stops.length === 0 ? <p className="hint">None in the records.</p> : <ScanTable rows={d.data.stops} zone={me.tenant.time_zone} cat={cat.data} quiet />}</section>
      {can && (can.settings || can.control) && <p className="link-row">{<Link to="/codes/templates">Label templates</Link>}<Link to="/codes/settings">What the public sees</Link></p>}
    </>}
  </>;
}

const SERIES: [keyof Omit<Day, "day">, string, string][] = [["ok", "Nothing against it", "var(--chart-good)"], ["attention", "Take note", "var(--chart-warn)"], ["stop", "Stop", "var(--chart-bad)"], ["other", "Not known or no access", "var(--chart-none)"]];
function ScanDays({ days }: { days: Day[] }) {
  const [table, setTable] = useState(false);
  const sums = days.map((d) => SERIES.reduce((n, [k]) => n + Number(d[k]), 0)), most = Math.max(...sums, 4), step = most <= 5 ? 1 : [2, 5, 10, 20, 50, 100, 200, 500, 1000, 5000].find((s) => most / s <= 5) ?? most, top = Math.ceil(most / step) * step;
  const W = 600, H = 220, L = 40, B = 28, wide = (W - L) / days.length, y = (v: number) => 8 + (1 - v / top) * (H - B - 8);
  const date = (s: string) => new Date(`${s}T12:00:00`).toLocaleDateString("en-GB", { day: "2-digit", month: "short" });
  if (sums.every((s) => s === 0)) return <p className="hint">Nobody has scanned anything in the last 30 days.</p>;
  return <div className="month-chart">
    <div className="chart-tools"><button type="button" className="link-btn" aria-pressed={table} onClick={() => setTable(!table)}>{table ? "Show as chart" : "Show as table"}</button></div>
    {table ? <DataTable label="Scans by day" rows={days.filter((_, i) => sums[i])} rowKey={(d) => d.day} columns={[{ key: "d", label: "Day", cell: (d) => date(d.day) }, ...SERIES.map(([k, label]) => ({ key: k, label, cell: (d: Day) => d[k] }))]} />
      : <><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Number of scans by day and answer; a table is available">
        {Array.from({ length: top / step + 1 }, (_, i) => i * step).map((v) => <g key={v}><line x1={L} x2={W} y1={y(v)} y2={y(v)} className="grid" /><text x={L - 6} y={y(v) + 4} textAnchor="end" className="tick">{v}</text></g>)}
        {days.map((d, i) => { let at = 0; return <g key={d.day}><title>{`${date(d.day)}: ${SERIES.filter(([k]) => Number(d[k])).map(([k, l]) => `${l} ${d[k]}`).join(", ") || "no scans"}`}</title>
          <rect x={L + i * wide} y={8} width={wide} height={H - B - 8} fill="transparent" />
          {SERIES.map(([k, , fill]) => { const v = Number(d[k]); if (!v) return null; at += v; return <rect key={k} x={L + i * wide + wide * .15} width={wide * .7} y={y(at)} height={Math.max(1, y(at - v) - y(at) - 1)} fill={fill} />; })}
          {i % 7 === 1 && i < 28 && <text x={L + (i + .5) * wide} y={H - 8} textAnchor="middle" className="tick">{date(d.day)}</text>}</g>; })}</svg>
        <ul className="plain scan-legend">{SERIES.map(([k, l, fill]) => <li key={k}><span style={{ background: fill }} aria-hidden="true" />{l}</li>)}</ul></>}
  </div>;
}

// ---- register --------------------------------------------------------------------------------------------------------------------------
export function CodeRegister() {
  const { me } = useSession();
  const address = useListAddress(), kind = address.get("kind"), status = address.get("status"), q = address.get("q");
  const [text, setText] = useState(q);
  const cat = useCatalogue(), names = useNames(cat.data), rows = useApi<CodeRow[]>(`${CODES}${query({ kind, status, q })}`);
  const [chosen, setChosen] = useState<string[]>([]), [printing, setPrinting] = useState<CodeRow[] | null>(null);
  useEffect(() => { setChosen([]); }, [kind, status, q]);
  const list = rows.data ?? [], picked = list.filter((r) => chosen.includes(r.id)), oneKind = new Set(picked.map((r) => r.kind)).size === 1;
  const mayPrint = cat.data?.can.generate;
  return <>
    <PageHeader title="Register of codes" crumbs={HOME} intro="Every code that was made, in use or not. The code stands for a record of a module; the record itself stays there." actions={mayPrint && <Link className="btn btn-primary" to="/codes/make"><Icon name="plus" size={18} />Make codes</Link>} />
    <form className="filters" onSubmit={(e) => { e.preventDefault(); address.set({ q: text.trim() }); }}>
      <TextField label="Number, name or content" type="search" value={text} onChange={setText} />
      <SelectField label="Kind of record" value={kind} onChange={(v) => address.set({ kind: v })} options={[{ value: "", label: "All" }, ...(cat.data?.kinds ?? []).map((k) => ({ value: k.code, label: k.plural }))]} />
      <SelectField label="Status" value={status} onChange={(v) => address.set({ status: v })} options={[{ value: "", label: "All" }, ...Object.entries(CODE_STATUS).map(([value, [label]]) => ({ value, label: label.charAt(0).toUpperCase() + label.slice(1) }))]} />
      <Button type="submit">Find</Button></form>
    <ErrorBanner error={rows.error ?? cat.error} />
    {picked.length > 0 && <div className="save-bar" role="group" aria-label="Chosen codes"><span className="hint" role="status">{picked.length} chosen{!oneKind && ". Choose codes of one kind of record to print them together."}</span>
      <Button onClick={() => setChosen([])}>Choose none</Button><Button variant="primary" disabled={!oneKind} onClick={() => setPrinting(picked)}>Make labels</Button></div>}
    {!rows.data ? !rows.error && <Loading /> : list.length === 0 ? <Empty title="No codes here">{q || kind || status ? "Nothing matches what you chose." : "No code has been made yet."}</Empty> : <>
      {list.length === 1000 && <Banner>The newest 1,000 are shown. Narrow the list to find older ones.</Banner>}
      <DataTable label="Codes" rows={list} busy={rows.loading} rowKey={(r) => r.id} columns={[
        ...(mayPrint ? [{ key: "c", label: "Choose", cell: (r: CodeRow) => <input type="checkbox" className="pick" aria-label={`Choose the ${names.symbol(r.symbology)} of ${r.number}`} disabled={r.status !== "active"} checked={chosen.includes(r.id)} onChange={(e) => setChosen(e.target.checked ? [...chosen, r.id] : chosen.filter((x) => x !== r.id))} /> }] : []),
        { key: "n", label: "Record", className: "col-id", sort: (r) => r.number, cell: (r) => <><Link to={`/codes/${r.id}`}>{r.number}</Link><div className="hint">{r.title}</div></> },
        { key: "k", label: "Kind", sort: (r) => names.kind(r.kind), cell: (r) => names.kind(r.kind) },
        { key: "s", label: "Code", sort: (r) => r.symbology, cell: (r) => <>{names.symbol(r.symbology)}{r.public && <div><Chip tone="info">public</Chip></div>}</> },
        { key: "t", label: "Status", sort: (r) => r.status, cell: (r) => <Status status={r.status} /> },
        { key: "l", label: "Labels", sort: (r) => Number(r.labels), cell: (r) => r.labels }, { key: "x", label: "Scans", sort: (r) => Number(r.scans), cell: (r) => r.scans },
        { key: "a", label: "Made", sort: (r) => r.created_at, cell: (r) => <>{formatDateTime(r.created_at, me.tenant.time_zone)}<div className="hint">{r.created_by_name}</div></> }]} /></>}
    {printing && cat.data && <PrintLabels codes={printing} catalogue={cat.data} onClose={() => setPrinting(null)} onDone={() => void rows.reload()} />}
  </>;
}

// ---- making codes ---------------------------------------------------------------------------------------------------------------------------
type Candidate = { id: string; number: string; title: string; status: string; gtin: string | null; batch: string | null; expiry_date: string | null; codes: string[] };
type Made = { record_id: string; number?: string; title?: string; result: "made" | "exists" | "refused"; message?: string; code_id?: string };
const WHAT: Record<string, string> = {
  qr: "Opens the record here when a phone or reader scans it. For labels inside the company. It holds only an address with a random number, nothing about the record.",
  gs1_link: "A web address with the GTIN, for packs that customers read with a phone.", gs1_datamatrix: "GTIN, batch, expiry and serial number for medicine packs. Small; read by pharmacies and wholesalers.",
  gs1_128: "GTIN, batch and expiry as a long bar code, for cartons and pallets.", code128: "The number of the record as a bar code, for readers that read no 2D codes.", ean13: "The GTIN for the till. It names the product only.", itf14: "The GTIN on shipping cartons." };

export function MakeCodes() {
  const address = useListAddress(), cat = useCatalogue();
  const kind = address.get("kind") || cat.data?.kinds[0]?.code || "", one = address.get("id");
  const info = cat.data?.kinds.find((k) => k.code === kind);
  const [symbology, setSymbology] = useState("qr"), [text, setText] = useState(""), [q, setQ] = useState(address.get("q")), [chosen, setChosen] = useState<Set<string>>(new Set()), [publish, setPublish] = useState(false);
  const symbol = info?.symbologies.includes(symbology) ? symbology : "qr";
  const rows = useApi<Candidate[]>(kind && cat.data ? `${CODES}/candidates${query({ kind, q, without: one ? "" : symbol })}` : null);
  const [results, setResults] = useState<Made[] | null>(null), [at, setAt] = useState<[number, number] | null>(null), [error, setError] = useState<ApiError | null>(null), [printing, setPrinting] = useState<ToPrint[] | null>(null);
  useEffect(() => { setChosen(new Set()); setPublish(false); }, [kind, symbol, q]);
  useEffect(() => { if (one && rows.data?.some((r) => r.id === one)) setChosen(new Set([one])); }, [one, rows.data]);
  const list = rows.data ?? [], name = (c: string) => cat.data?.symbologies.find((s) => s.code === c)?.label ?? c;
  const make = async () => {
    const ids = list.map((r) => r.id).filter((id) => chosen.has(id)), size = cat.data!.generate_at_once, all: Made[] = [];
    setError(null); setResults(null);
    for (let i = 0; i < ids.length; i += size) {
      setAt([i, ids.length]);
      try { all.push(...(await api.post<{ results: Made[] }>(`${CODES}/generate`, { kind, symbology: symbol, record_ids: ids.slice(i, i + size), public: publish })).results); }
      catch (e) { setError(e as ApiError); break; }  // what was made before stays made and is listed
    }
    setAt(null); setResults(all); setChosen(new Set()); void rows.reload();
  };
  const count = (r: Made["result"]) => results?.filter((x) => x.result === r).length ?? 0;
  const csv = () => saveFile("\ufeff" + [["Record", "Name", "Result", "Remark"], ...results!.map((r) => [r.number ?? r.record_id, r.title ?? "", r.result, r.message ?? ""])].map((l) => l.map((v) => `"${(/^[=+\-@\t]/.test(v) ? `'${v}` : v).replace(/"/g, '""')}"`).join(",")).join("\r\n"), "codes.csv", "text/csv");
  const toPrint = (results ?? []).filter((r) => r.code_id).map((r) => ({ id: r.code_id!, record_id: r.record_id, kind, symbology: symbol, number: r.number ?? "" }));
  return <>
    <PageHeader title="Make codes" crumbs={HOME} intro="Choose what the codes are for, the kind of code, and the records. One record, or hundreds at once." />
    <ErrorBanner error={cat.error ?? rows.error ?? error} />
    {!cat.data ? !cat.error && <Loading /> : cat.data.kinds.length === 0 ? <Empty title="No records you can open">A code is made for a record you may open. Ask your administrator for access to a module.</Empty> : <>
      {!cat.data.public_url && <Banner tone="warning">The public web address of this system is not set (ARDVA_PUBLIC_URL). QR codes then hold only a number: they work on the scan page here, but a phone's own camera does not open anything.</Banner>}
      <section className="card"><div className="form-grid">
        <SelectField label="Codes for" value={kind} onChange={(v) => { address.set({ kind: v, id: "", q: "" }); setText(""); setQ(""); }} options={cat.data.kinds.map((k) => ({ value: k.code, label: k.plural }))} />
        <SelectField label="Kind of code" value={symbol} onChange={setSymbology} options={(info?.symbologies ?? ["qr"]).map((s) => ({ value: s, label: name(s) }))} hint={WHAT[symbol]} /></div>
        {cat.data.symbologies.find((s) => s.code === symbol)?.gs1 && <p className="hint">The numbers come from the records: the GTIN that GS1 gave your company, the batch and the expiry date. A code does not make a product compliant; your authority decides what must be on a pack.</p>}
        {info?.public && cat.data.can.settings && <Checkbox label="Show it to people without an account" hint="finished products only, and only while the public page is switched on" checked={publish} onChange={setPublish} />}</section>
      {results && <section className="card" aria-label="Result"><div className="card-head"><h2>{count("made")} {count("made") === 1 ? "code" : "codes"} made</h2><span><Button icon="download" onClick={csv}>List of results</Button> {toPrint.length > 0 && <Button variant="primary" onClick={() => setPrinting(toPrint)}>Make the labels</Button>}</span></div>
        {count("exists") > 0 && <p>{count("exists")} had this kind of code already.</p>}
        {count("refused") > 0 && <><p>{count("refused")} could not be made:</p><DataTable quiet label="Not made" rows={results.filter((r) => r.result === "refused")} rowKey={(r) => r.record_id} columns={[{ key: "n", label: "Record", cell: (r) => <>{r.number ?? r.record_id} {r.title}</> }, { key: "m", label: "Why", cell: (r) => r.message }]} /></>}</section>}
      <form className="filters" onSubmit={(e) => { e.preventDefault(); setQ(text.trim()); }}><TextField label="Find records" type="search" value={text} onChange={setText} hint="Number or name. Without words: all in use that have no such code." /><Button type="submit">Find</Button></form>
      {!rows.data ? !rows.error && <Loading /> : list.length === 0 ? <Empty title="No record is without this kind of code">{q ? "Nothing matches the words you typed." : `Every ${info?.label.toLowerCase()} in use has one.`}</Empty> : <>
        <div className="save-bar" role="group" aria-label="Chosen records"><span className="hint" role="status">{at ? `Making ${at[0] + 1} to ${Math.min(at[0] + cat.data.generate_at_once, at[1])} of ${at[1]}…` : `${chosen.size} of ${list.length} chosen`}</span>
          {at && <progress max={at[1]} value={at[0]} aria-label="Progress" />}
          <Button disabled={Boolean(at)} onClick={() => setChosen(chosen.size === list.length ? new Set() : new Set(list.map((r) => r.id)))}>{chosen.size === list.length ? "Choose none" : `Choose all ${list.length}`}</Button>
          <Button variant="primary" busy={Boolean(at)} disabled={chosen.size === 0} onClick={() => void make()}>Make {chosen.size || ""} {chosen.size === 1 ? "code" : "codes"}</Button></div>
        {list.length === 500 && <Banner>The first 500 are shown. Make these, then the next ones appear.</Banner>}
        <DataTable label="Records" rows={list} rowKey={(r) => r.id} columns={[
          { key: "c", label: "Choose", cell: (r) => <input type="checkbox" className="pick" aria-label={`Choose ${r.number}`} disabled={Boolean(at)} checked={chosen.has(r.id)} onChange={(e) => setChosen((s) => { const n = new Set(s); if (e.target.checked) n.add(r.id); else n.delete(r.id); return n; })} /> },
          { key: "n", label: "Number", className: "col-id", sort: (r) => r.number, cell: (r) => r.number }, { key: "t", label: "Name", sort: (r) => r.title, cell: (r) => <>{r.title}{r.batch && <div className="hint">batch {r.batch}</div>}</> },
          { key: "s", label: "Status", sort: (r) => r.status, cell: (r) => plain(r.status) }, { key: "x", label: "Codes it has", cell: (r) => r.codes.map(name).join(", ") || "none" }]} /></>}
    </>}
    {printing && cat.data && <PrintLabels codes={printing} catalogue={cat.data} onClose={() => setPrinting(null)} onDone={() => undefined} />}
  </>;
}

// ---- one code ------------------------------------------------------------------------------------------------------------------------------------
type Step = "suspended" | "active" | "revoked" | "replace" | "public" | "private";
const STEPS: Record<Step, [string, string, string]> = {
  suspended: ["Suspend", "Suspend this code", "A scan then says stop, until the code is reinstated. Use it while lost or doubtful labels are looked for."],
  active: ["Reinstate", "Reinstate this code", "The labels are valid again."],
  revoked: ["Revoke", "Revoke this code for good", "Every label with this code is then refused, and this cannot be undone. A GS1 identity that was revoked is never issued again."],
  replace: ["Replace", "Replace this code", "The record gets a new code. Labels with the old one say that they were replaced."],
  public: ["Show to the public", "Show this to people without an account", "They see the product, GTIN, batch, expiry date and a plain answer. Nothing else."],
  private: ["Stop showing it", "Stop showing this to people without an account", "The public page then says that there is no information."] };

export function CodePage({ id }: { id: string }) {
  const { me } = useSession();
  const cat = useCatalogue(), names = useNames(cat.data), code = useApi<CodeDetail>(`${CODES}/${id}`), c = code.data, can = cat.data?.can;
  const [step, setStep] = useState<Step | null>(null), [printing, setPrinting] = useState<"label" | "packs" | null>(null), [fresh, setFresh] = useState("");
  if (!c) return <><PageHeader title="Code" crumbs={HOME} /><ErrorBanner error={code.error} />{!code.error && <Loading />}</>;
  const live = c.status === "active" || c.status === "suspended", open = c.status === "active";
  const info = cat.data?.kinds.find((k) => k.code === c.kind), left = c.serials ? Number(c.serials.commissioned) - Number(c.serials.printed) : 0;
  const act = async (reason: string) => {
    const base = { row_version: c.row_version, reason };
    if (step === "replace") setFresh((await api.post<CodeDetail>(`${CODES}/${id}/replace`, base)).id);
    else if (step === "public" || step === "private") await api.post(`${CODES}/${id}/public`, { ...base, public: step === "public" });
    else await api.post(`${CODES}/${id}/status`, { ...base, status: step });
    setStep(null); await code.reload();
  };
  const offers: Step[] = [...(can?.control && live ? [open ? "suspended" : "active", "replace", "revoked"] as Step[] : []), ...(can?.settings && info?.public && live ? [c.public ? "private" : "public"] as Step[] : [])];
  return <>
    <PageHeader title={`${c.number} ${c.symbology_name}`} crumbs={[...HOME, { label: "Register", to: "/codes/register" }]} status={<><Status status={c.status} /> {c.public && <Chip tone="info">public</Chip>}</>}
      intro={<>{names.kind(c.kind)} <RecordLink kind={c.kind} id={c.record_id} number={c.number} /> {c.title}</>}
      actions={open && can?.generate && <>{c.serials && left > 0 && <Button onClick={() => setPrinting("packs")}>Pack labels ({left})</Button>}<Button variant="primary" onClick={() => setPrinting("label")}>Make a label</Button></>} />
    {c.status_reason && <Banner tone={c.status === "active" ? "info" : "warning"}>{CODE_STATUS[c.status][0].charAt(0).toUpperCase() + CODE_STATUS[c.status][0].slice(1)} since {formatDateTime(c.status_at, me.tenant.time_zone)} by {c.status_by_name}: {c.status_reason}</Banner>}
    {(fresh || c.replaced_by) && <Banner><Link to={`/codes/${fresh || c.replaced_by}`}>Open the code that replaced it</Link></Banner>}
    {c.out_of_date && live && <Banner tone="warning">{c.out_of_date} Replace the code and print new labels.</Banner>}
    <div className="codes-two">
      <section className="card code-picture"><img src={`${CODES}/${id}/image.png`} alt={`${c.symbology_name} of ${c.number}`} />
        <p className="link-row"><a href={`${CODES}/${id}/image.svg`}>SVG for artwork</a><a href={`${CODES}/${id}/image.png`}>PNG</a></p></section>
      <section className="card"><h2>About this code</h2><dl className="facts">
        <dt>It holds</dt><dd><code>{c.content}</code></dd><dt>Size</dt><dd>{c.symbol.modules[1] > 1 ? `${c.symbol.modules[0]} × ${c.symbol.modules[1]} modules` : `${c.symbol.modules[0]} modules wide`}; at least {c.symbol.least_width_mm} mm wide with its quiet zone</dd>
        <dt>Made</dt><dd>{formatDateTime(c.created_at, me.tenant.time_zone)} by {c.created_by_name}</dd>
        {c.serials && <><dt>Pack serial numbers</dt><dd>{c.serials.commissioned} commissioned, {c.serials.printed} with a label</dd></>}</dl>
        <div className="scan-actions">{offers.map((s) => <Button key={s} variant={s === "revoked" ? "danger" : "secondary"} onClick={() => setStep(s)}>{STEPS[s][0]}</Button>)}</div></section></div>
    {c.prints && <section className="card"><h2>Labels made</h2>{c.prints.length === 0 ? <p className="hint">No label file was made yet.</p> : <PrintTable rows={c.prints} zone={me.tenant.time_zone} />}</section>}
    {c.prints && <section className="card"><h2>Scans</h2>{c.scans.length === 0 ? <p className="hint">Nobody has scanned it yet.</p> : <ScanTable rows={c.scans} zone={me.tenant.time_zone} cat={cat.data} quiet />}</section>}
    <ReasonDialog open={step !== null} title={step ? STEPS[step][1] : ""} action={step ? STEPS[step][0] : ""} tone={step === "revoked" ? "danger" : "primary"} onClose={() => setStep(null)} onConfirm={act}>{step && <p>{STEPS[step][2]}</p>}</ReasonDialog>
    {printing && cat.data && <PrintLabels codes={[c]} catalogue={cat.data} serials={printing === "packs" ? left : undefined} onClose={() => setPrinting(null)} onDone={() => void code.reload()} />}
  </>;
}

/** The codes of one record, reached from the record's own page. */
export function RecordCodes({ kind, id }: { kind: string; id: string }) {
  const { me } = useSession();
  const cat = useCatalogue(), names = useNames(cat.data), rows = useApi<CodeRow[]>(`${CODES}${query({ record_id: id })}`), mine = (rows.data ?? []).filter((r) => r.kind === kind);
  const number = mine[0]?.number, back = recordPath(kind, id);
  return <><PageHeader title={number ? `Codes of ${number}` : "Codes of this record"} crumbs={HOME} intro={back && <Link to={back}>Back to the record</Link>}
    actions={cat.data?.can.generate && <Link className="btn btn-primary" to={`/codes/make${query({ kind, id, q: number })}`}><Icon name="plus" size={18} />Make a code</Link>} />
    <ErrorBanner error={rows.error ?? cat.error} />
    {!rows.data ? !rows.error && <Loading /> : mine.length === 0 ? <Empty title="This record has no code yet">{cat.data?.can.generate ? "Make one, then print its label." : "Ask the people who look after the labels."}</Empty>
      : <DataTable quiet label="Codes" rows={mine} rowKey={(r) => r.id} columns={[{ key: "s", label: "Code", cell: (r) => <Link to={`/codes/${r.id}`}>{names.symbol(r.symbology)}</Link> }, { key: "t", label: "Status", cell: (r) => <Status status={r.status} /> },
        { key: "l", label: "Labels", cell: (r) => r.labels }, { key: "x", label: "Last scan", cell: (r) => (r.last_scan ? formatDateTime(r.last_scan, me.tenant.time_zone) : "never") }]} />}</>;
}

// ---- what was printed and scanned -----------------------------------------------------------------------------------------------------------------
function PrintTable({ rows, zone, cat }: { rows: PrintRow[]; zone: string; cat?: Catalogue }) {
  const names = useNames(cat);
  return <DataTable quiet={!cat} label="Labels made" rows={rows} rowKey={(r) => r.id} columns={[
    { key: "w", label: "When", sort: (r) => r.printed_at, cell: (r) => <>{formatDateTime(r.printed_at, zone)}<div className="hint">{r.printed_by_name}</div></> },
    ...(cat ? [{ key: "n", label: "Record", className: "col-id", sort: (r: PrintRow) => r.number, cell: (r: PrintRow) => <><Link to={`/codes/${r.code_id}`}>{r.number}</Link><div className="hint">{names.symbol(r.symbology)}</div></> }] : []),
    { key: "c", label: "Labels", sort: (r) => r.copies * Math.max(1, r.serials), cell: (r) => <>{r.copies * Math.max(1, r.serials)}{r.serials > 0 && <div className="hint">{r.serials} packs</div>}</> },
    { key: "f", label: "File", cell: (r) => <>{r.format.toUpperCase()}<div className="hint">{r.layout.width} × {r.layout.height} mm, {r.layout.dpi} dpi</div></> },
    { key: "a", label: "Made again", cell: (r) => (r.again ? <><Chip tone="warn">again</Chip><div>{r.reason}</div></> : r.reason || "—") }]} />;
}
export function PrintHistory() {
  const { me } = useSession(), cat = useCatalogue(), rows = useApi<PrintRow[]>(`${CODES}/prints`);
  return <><PageHeader title="Labels made" crumbs={HOME} intro="Every label file, by whom and for what printer. These lines cannot be changed. Whether the printer printed the file is not known here." /><ErrorBanner error={rows.error ?? cat.error} />
    {!rows.data || !cat.data ? !rows.error && !cat.error && <Loading /> : rows.data.length === 0 ? <Empty title="No labels have been made yet" /> : <PrintTable rows={rows.data} zone={me.tenant.time_zone} cat={cat.data} />}</>;
}
function ScanTable({ rows, zone, cat, quiet }: { rows: ScanRow[]; zone: string; cat?: Catalogue; quiet?: boolean }) {
  const names = useNames(cat);
  return <DataTable quiet={quiet} label="Scans" rows={rows} rowKey={(r) => r.id} columns={[
    { key: "w", label: "When", sort: (r) => r.scanned_at, cell: (r) => <>{formatDateTime(r.scanned_at, zone)}<div className="hint">{r.scanned_by_name ?? "without an account"}, {METHOD[r.method]}</div></> },
    { key: "n", label: "Record", className: "col-id", sort: (r) => r.number, cell: (r) => (r.number ? <><RecordLink kind={r.kind} id={r.record_id} number={r.number} /><div className="hint">{names.kind(r.kind)}</div></> : <code>{r.text}</code>) },
    { key: "o", label: "Answer", sort: (r) => r.outcome, cell: (r) => <><Chip tone={OUTCOME[r.outcome][1]}>{OUTCOME[r.outcome][0]}</Chip>{r.finding && !["unknown", "no_access"].includes(r.finding) && <div className="hint">{plain(r.finding)}</div>}</> }]} />;
}
export function ScanHistory() {
  const { me } = useSession(), address = useListAddress(), outcome = address.get("outcome"), cat = useCatalogue();
  const all = cat.data?.can.read, rows = useApi<ScanRow[]>(cat.data ? `${CODES}/scans${query({ outcome, mine: all ? "" : "true" })}` : null);
  return <><PageHeader title={all === false ? "My scans" : "Scans"} crumbs={HOME} intro="What was scanned and what the answer was at that time. These lines cannot be changed." />
    <div className="filters"><SelectField label="Answer" value={outcome} onChange={(v) => address.set({ outcome: v })} options={[{ value: "", label: "All" }, ...Object.entries(OUTCOME).map(([value, [label]]) => ({ value, label }))]} /></div>
    <ErrorBanner error={rows.error ?? cat.error} />
    {!rows.data ? !rows.error && !cat.error && <Loading /> : rows.data.length === 0 ? <Empty title="No scans here" /> : <ScanTable rows={rows.data} zone={me.tenant.time_zone} cat={cat.data} />}</>;
}

// ---- templates ------------------------------------------------------------------------------------------------------------------------------------------
type Draft = { name: string; kind: string; width_mm: string; height_mm: string; dpi: number; symbology: string; fields: string[]; show_company: boolean; show_logo: boolean; active: boolean };
export function LabelTemplates() {
  const cat = useCatalogue(), names = useNames(cat.data), rows = useApi<Template[]>(`${CODES}/templates`), may = cat.data?.can.settings;
  const [edit, setEdit] = useState<Template | "new" | null>(null);
  return <><PageHeader title="Label templates" crumbs={HOME} intro="The sizes and fields your labels have. A change counts for labels made from then on; what was printed keeps its record."
    actions={may && (cat.data?.kinds.length ?? 0) > 0 && <Button variant="primary" icon="plus" onClick={() => setEdit("new")}>New template</Button>} /><ErrorBanner error={rows.error ?? cat.error} />
    {!rows.data ? !rows.error && <Loading /> : rows.data.length === 0 ? <Empty title="No templates yet">Labels can be made without one. A template saves choosing size and fields each time.</Empty>
      : <DataTable label="Templates" rows={rows.data} rowKey={(r) => r.id} columns={[
        { key: "n", label: "Name", sort: (r) => r.name, cell: (r) => (may && cat.data?.kinds.some((k) => k.code === r.kind) ? <button type="button" className="link-btn" onClick={() => setEdit(r)}>{r.name}</button> : r.name) }, { key: "k", label: "For", sort: (r) => r.kind, cell: (r) => names.kind(r.kind) },
        { key: "s", label: "Size", cell: (r) => `${Number(r.width_mm)} × ${Number(r.height_mm)} mm, ${r.dpi} dpi` }, { key: "a", label: "Status", cell: (r) => <Chip tone={r.active ? "good" : "neutral"}>{r.active ? "in use" : "switched off"}</Chip> }]} />}
    {edit && cat.data && <TemplateDialog cat={cat.data} old={edit === "new" ? null : edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); void rows.reload(); }} />}</>;
}
function TemplateDialog({ cat, old, onClose, onSaved }: { cat: Catalogue; old: Template | null; onClose: () => void; onSaved: () => void }) {
  const [d, setD] = useState<Draft>(() => old ? { ...old, width_mm: String(Number(old.width_mm)), height_mm: String(Number(old.height_mm)) } : { name: "", kind: cat.kinds[0].code, width_mm: "100", height_mm: "50", dpi: 203, symbology: "qr", fields: cat.kinds[0].usual, show_company: true, show_logo: false, active: true });
  const [reason, setReason] = useState(""), [busy, setBusy] = useState(false), [error, setError] = useState<ApiError | null>(null);
  const kind = cat.kinds.find((k) => k.code === d.kind)!, set = (p: Partial<Draft>) => setD({ ...d, ...p });
  const save = async () => {
    setBusy(true); setError(null);
    const body = { name: d.name.trim(), kind: d.kind, width_mm: Number(d.width_mm), height_mm: Number(d.height_mm), dpi: d.dpi, symbology: d.symbology, fields: d.fields, show_company: d.show_company, show_logo: d.show_logo, active: d.active, row_version: old?.row_version ?? 0, reason: reason.trim() };
    try { await (old ? api.put(`${CODES}/templates/${old.id}`, body) : api.post(`${CODES}/templates`, body)); onSaved(); } catch (e) { setError(e as ApiError); } finally { setBusy(false); }
  };
  return <Dialog open wide title={old ? `Change ${old.name}` : "New label template"} onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy} disabled={d.name.trim().length < 3 || reason.trim().length < 3} onClick={() => void save()}>Save</Button></>}>
    <ErrorBanner error={error} />
    <div className="form-grid"><TextField label="Name" value={d.name} onChange={(v) => set({ name: v })} maxLength={80} />
      {!old && <SelectField label="For" value={d.kind} onChange={(v) => set({ kind: v, symbology: "qr", fields: cat.kinds.find((k) => k.code === v)!.usual })} options={cat.kinds.map((k) => ({ value: k.code, label: k.plural }))} />}
      <TextField label="Width (mm)" type="number" min={15} max={210} value={d.width_mm} onChange={(v) => set({ width_mm: v })} /><TextField label="Height (mm)" type="number" min={10} max={297} value={d.height_mm} onChange={(v) => set({ height_mm: v })} />
      <SelectField label="Printer resolution" value={String(d.dpi)} onChange={(v) => set({ dpi: Number(v) })} options={cat.dpi.map((x) => ({ value: String(x), label: `${x} dpi` }))} />
      <SelectField label="Meant for" value={d.symbology} onChange={(v) => set({ symbology: v })} options={kind.symbologies.map((s) => ({ value: s, label: cat.symbologies.find((x) => x.code === s)?.label ?? s }))} /></div>
    <fieldset className="checks"><legend>On the label</legend>{kind.fields.map((f) => <Checkbox key={f.code} label={f.label} hint={f.changes ? "can change after printing" : undefined} checked={d.fields.includes(f.code)} onChange={(v) => set({ fields: v ? kind.fields.map((x) => x.code).filter((x) => x === f.code || d.fields.includes(x)) : d.fields.filter((x) => x !== f.code) })} />)}
      <Checkbox label="Name of the company" checked={d.show_company} onChange={(v) => set({ show_company: v })} /><Checkbox label="Logo" hint="from the company identity" checked={d.show_logo} onChange={(v) => set({ show_logo: v })} /></fieldset>
    {old && <Checkbox label="In use" checked={d.active} onChange={(v) => set({ active: v })} />}
    <TextArea label="Reason" value={reason} onChange={setReason} maxLength={500} hint="Kept in the audit trail with this change." /></Dialog>;
}

// ---- what people without an account see ---------------------------------------------------------------------------------------------------------------------
type Setting = { public_enabled: boolean; public_note: string; public_contact: string; row_version: number; updated_at: string | null; updated_by_name: string | null };
export function CodeSettings() {
  const { me } = useSession(), cat = useCatalogue(), s = useApi<Setting>(`${CODES}/settings`), may = cat.data?.can.settings;
  const [d, setD] = useState<Setting | null>(null), [ask, setAsk] = useState(false), [saved, setSaved] = useState(false);
  useEffect(() => { if (s.data) setD(s.data); }, [s.data]);
  const changed = useMemo(() => Boolean(d && s.data && (["public_enabled", "public_note", "public_contact"] as const).some((k) => d[k] !== s.data![k])), [d, s.data]);
  return <><PageHeader title="What the public sees" crumbs={HOME} intro="A customer or pharmacist can read the code on a pack with a phone. What they then see is decided here and on each code."
    status={s.data?.updated_at && <p className="hint">Last changed {formatDateTime(s.data.updated_at, me.tenant.time_zone)} by {s.data.updated_by_name}.</p>} />
    <ErrorBanner error={s.error ?? cat.error} />{saved && <Banner tone="success">Saved.</Banner>}
    {!d ? !s.error && <Loading /> : <section className="card">
      <p>The page shows only codes of finished products and lots that were marked as public one by one: product, GTIN, batch, expiry date, and whether the batch is recalled, expired or cannot be confirmed. Stock, customers, reasons and names are never shown, and it always says that a code can be copied.</p>
      <Checkbox label="Answer people without an account" checked={d.public_enabled} onChange={(v) => { if (may) setD({ ...d, public_enabled: v }); }} />
      <TextField label="Contact" value={d.public_contact} onChange={(v) => setD({ ...d, public_contact: v })} maxLength={200} disabled={!may} hint="A telephone number or address for questions and complaints." />
      <TextArea label="Your own words" value={d.public_note} onChange={(v) => setD({ ...d, public_note: v })} maxLength={500} disabled={!may} />
      {may && <Button variant="primary" disabled={!changed} onClick={() => { setSaved(false); setAsk(true); }}>Save</Button>}</section>}
    <ReasonDialog open={ask} title="Change what the public sees" onClose={() => setAsk(false)} onConfirm={async (reason) => { await api.put(`${CODES}/settings`, { public_enabled: d!.public_enabled, public_note: d!.public_note, public_contact: d!.public_contact, row_version: d!.row_version, reason }); setAsk(false); await s.reload(); setSaved(true); }} /></>;
}
