// Statistical analysis of one series (a KPI by month, a laboratory test, batch yield or a monitoring point) and Pareto charts.
// Each part shows its reading in words, what it assumes, or what is missing when there is too little data.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { Histogram, ParetoChart, Scatter, short } from "../components/AnalysisCharts";
import { monthLabel } from "../components/MonthChart";
import { TrendChart } from "../components/TrendChart";
import { Banner, Button, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { type Dept, lastMonth, query, RecordLink } from "../lib/analytics";
import { Link, useRouter } from "../lib/router";
import { useApi } from "../lib/useApi";

type Opt = { value: string; label: string };
type Options = { groups: { label: string; items: Opt[] }[]; pareto: Opt[]; departments: Dept[] };
type Part = { ok: boolean; why?: string; reading?: string; assumes?: string[] };
type Point = { label: string; value: number; rid: string | null; kind: string | null };
type Describe = { n: number; mean: number; sd: number | null; median: number; min: number; max: number; q1: number; q3: number };
type Analysis = {
  title: string; unit: string; by: "month" | "batch" | "reading"; lsl: number | null; usl: number | null; target: number | null; link: string | null; missing: { month: string; why: string }[]; points: Point[]; month: string; months: number;
  summary: Describe | null; control: Part & { centre?: number; ucl?: number; lcl?: number; flags?: { index: number; rules: string[] }[] }; shape: Part & { bins?: { from: number; to: number; n: number }[] };
  capability: Part & { cpk?: number; ppk?: number; warnings?: string[] }; trend: Part & { slope?: number; line?: { slope: number; low: number; high: number; r2: number | null } | null };
  outliers: Part & { points?: { label: string; value: number; rid: string | null; kind: string | null; far: boolean }[] }; periods: Part & { split?: string; choices?: string[]; before?: Describe; after?: Describe };
  relation: (Part & { with?: string; with_unit?: string; pairs?: { label: string; x: number; y: number }[] }) | null };
type Pareto = { title: string; unit: string; month: string; months: number; rows: { label: string; value: number; share: number; cumulative: number }[]; total: number; note: string | null; reading: string; assumes: string[] };

const NOUN = { month: "Months", batch: "Batches", reading: "Readings" };

function Card({ title, part, children }: { title: string; part: Part; children?: React.ReactNode }) {
  return <section className="card analysis-card"><h2>{title}</h2>
    {part.ok ? <><p className="reading">{part.reading}</p>{children}{part.assumes && <details><summary>What this assumes</summary><ul>{part.assumes.map((a) => <li key={a}>{a}</li>)}</ul></details>}</>
      : <p className="hint withheld">Not worked out. {part.why}</p>}{!part.ok && children}</section>;
}

export function StatisticsPage() {
  const { path, navigate } = useRouter();
  const q = new URLSearchParams(path.split("?")[1] ?? "");
  const f = { view: q.get("view") ?? "series", series: q.get("series") ?? "", months: q.get("months") ?? "24", split: q.get("split") ?? "", other: q.get("other") ?? "", by: q.get("by") ?? "deviation_category", department: q.get("department") ?? "", month: q.get("month") ?? lastMonth() };
  const set = (x: Partial<typeof f>) => { const n = { ...f, ...x }; navigate(`/modules/analytics/statistics?${query(n.view === "pareto" ? { view: "pareto", by: n.by, months: n.months, department: n.department, month: q.get("month") } : { series: n.series, months: n.months, split: n.split, other: n.other, month: q.get("month") })}`); };
  const options = useApi<Options>("/api/v1/analytics/analysis/options");
  const [saving, setSaving] = useState(false);
  const [label, setLabel] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState<ApiError | null>(null);
  const save = async () => { try { await api.post("/api/v1/analytics/views", { kind: "view", target: path, label }); setSaving(false); setNotice("Saved. You find it on the Intelligence home page."); } catch (e) { setError(e as ApiError); } };
  const pareto = f.view === "pareto";
  const ready = pareto || f.series;
  return <>
    <PageHeader title="Statistical analysis" intro="Look for trends, changes and unusual values in one series, or find the few causes behind most records. A statistic supports a judgement; it does not make one."
                actions={ready && <Button onClick={() => { setLabel(""); setError(null); setNotice(""); setSaving(true); }}>Save this view</Button>} />
    {notice && <Banner tone="success">{notice}</Banner>}
    <div className="tabs" role="tablist" aria-label="Kind of analysis"><button role="tab" aria-selected={!pareto} onClick={() => set({ view: "series" })}>One series</button><button role="tab" aria-selected={pareto} onClick={() => set({ view: "pareto", months: "12" })}>Pareto</button></div>
    <ErrorBanner error={options.error} />
    {!options.data ? !options.error && <Loading /> : pareto ? <ParetoView f={f} set={set} options={options.data} /> : <SeriesView f={f} set={set} options={options.data} />}
    <Dialog open={saving} title="Save this view" onClose={() => setSaving(false)} footer={<><Button onClick={() => setSaving(false)}>Cancel</Button><Button variant="primary" disabled={label.trim().length < 2} onClick={() => void save()}>Save</Button></>}>
      <ErrorBanner error={error} /><TextField label="Name" value={label} onChange={setLabel} maxLength={120} hint="The choices are saved, not the figures: they are worked out again each time." /></Dialog>
  </>;
}

type Filters = { series: string; months: string; split: string; other: string; by: string; department: string; month: string };
type ViewProps = { f: Filters; set: (x: Partial<Filters>) => void; options: Options };

function SeriesView({ f, set, options }: ViewProps) {
  const kind = f.series.split(":")[0];
  const at = Math.max(0, options.groups.findIndex((g) => g.items.some((i) => i.value.startsWith(`${kind}:`))));
  const [group, setGroup] = useState(String(at));
  const g = options.groups[Number(group)] ?? options.groups[0];
  const r = useApi<Analysis>(f.series ? `/api/v1/analytics/analysis?${query({ series: f.series, months: f.months, split: f.split, other: f.other, month: f.month })}` : null);
  const d = r.data;
  const flags: Record<number, string[]> = Object.fromEntries((d?.control.flags ?? []).map((x) => [x.index, x.rules]));
  const numbers: Record<string, number> = { "One point beyond 3σ": 1, "Nine points in a row on one side of the centre": 2, "Six points in a row steadily rising or falling": 3, "Fourteen points in a row alternating up and down": 4, "Two of three points beyond 2σ on one side": 5,
    "Four of five points beyond 1σ on one side": 6, "Fifteen points in a row within 1σ": 7, "Eight points in a row beyond 1σ on either side": 8 };
  const lab = (p: Point) => (d?.by === "month" ? monthLabel(p.label) : p.label);
  const u = !d?.unit ? "" : d.unit === "%" ? "%" : ` ${d.unit}`;
  return <>
    <div className="filters"><SelectField label="Kind of data" value={group} onChange={(x) => { setGroup(x); set({ series: "", split: "", other: "" }); }} options={options.groups.map((x, i) => ({ value: String(i), label: x.label }))} />
      <SelectField find label="Series" value={g?.items.some((i) => i.value === f.series) ? f.series : ""} onChange={(series) => set({ series, split: "", other: "" })} options={[{ value: "", label: "Choose" }, ...(g?.items ?? [])]} />
      <SelectField label="Months" value={f.months} onChange={(months) => set({ months, split: "" })} options={["6", "12", "24", "36"].map((m) => ({ value: m, label: `Last ${m} months` }))} />
      {kind === "kpi" && <SelectField find label="Compare with" value={f.other} onChange={(other) => set({ other })} options={[{ value: "", label: "Nothing" }, ...options.groups[0].items.filter((i) => i.value !== f.series)]} />}</div>
    {!f.series ? <Empty title="Choose a series"><p>Pick a kind of data and a series. You then see its control chart, spread, trend, unusual values and a comparison of two periods.</p></Empty>
      : <><ErrorBanner error={r.error} />{!d ? !r.error && <Loading /> : <div aria-busy={r.loading}>
        <h2>{d.title}</h2>
        {!d.summary ? <Empty title="No values in this period"><p>{d.missing[0]?.why ?? "Nothing has been recorded."} Choose a longer period.</p></Empty> : <>
          <dl className="stat-row">{([["Values", d.summary.n], ["Average", d.summary.mean], ["Middle value", d.summary.median], ["Standard deviation", d.summary.sd], ["Lowest", d.summary.min], ["Highest", d.summary.max]] as const).map(([t, v]) => <div key={t}><dt>{t}</dt><dd>{v === null ? "–" : t === "Values" ? v : `${short(v)}${u}`}</dd></div>)}</dl>
          {d.missing.length > 0 && <Banner tone="info">{d.missing.length === 1 ? "One month has" : `${d.missing.length} months have`} no figure and {d.missing.length === 1 ? "is" : "are"} left out, not counted as zero: {d.missing.map((m) => monthLabel(m.month)).join(", ")}.</Banner>}
          <div className="chart-grid analysis-grid">
            <Card title="Control chart" part={d.control}><div className="wide-chart"><TrendChart nonNegative={d.unit === "%"} top={d.unit === "%" && d.summary.max <= 100 ? 100 : undefined} flagWords={false} title={d.title} unit={d.unit} noun={NOUN[d.by].toLowerCase()} xTitle={d.by === "month" ? "Month" : d.by === "batch" ? "Batch, in the order made" : "Reading, in the order taken"}
              points={d.points.map((p, i) => ({ label: lab(p), value: p.value, rules: (flags[i] ?? []).map((x) => numbers[x] ?? 0) }))}
              lines={[...(d.usl !== null ? [{ y: d.usl, label: `Upper ${short(d.usl)}`, kind: "spec" as const }] : []), ...(d.lsl !== null ? [{ y: d.lsl, label: `Lower ${short(d.lsl)}`, kind: "spec" as const }] : []),
                ...(d.control.ok ? [{ y: d.control.ucl!, label: `UCL ${short(d.control.ucl!)}`, kind: "control" as const }, { y: d.control.centre!, label: `Mean ${short(d.control.centre!)}`, kind: "centre" as const }, { y: d.control.lcl!, label: `LCL ${short(d.control.lcl!)}`, kind: "control" as const }] : [])]}
              caption={d.control.ok ? `Dashed: centre and control limits${d.unit === "%" && (d.control.ucl! > 100 || d.control.lcl! < 0) ? "; a limit outside 0 to 100% is not drawn" : ""}. Diamonds break a run rule, named below.` : "The values in order, without limits."} /></div>
              {(d.control.flags ?? []).length > 0 && <details><summary>The {d.control.flags!.length} signals</summary><ul>{d.control.flags!.map((x) => { const p = d.points[x.index]; return <li key={x.index}>{p.rid && p.kind ? <RecordLink r={{ rid: p.rid, ref: lab(p), kind: p.kind }} /> : lab(p)}: {x.rules.join("; ")}</li>; })}</ul></details>}</Card>
            <Card title="Trend" part={d.trend}>{d.trend.line && <p className="hint">Straight line: {short(d.trend.line.slope)}{u} a {d.by}, 95% interval {short(d.trend.line.low)} to {short(d.trend.line.high)}{d.trend.line.r2 !== null && `; it explains ${(d.trend.line.r2 * 100).toFixed(0)}% of the variation`}.</p>}</Card>
            <Card title="Two periods compared" part={d.periods}>
              {(d.periods.choices ?? []).length > 0 && <SelectField label="Second period starts" value={d.periods.split ?? ""} onChange={(split) => set({ split })} options={d.periods.choices!.map((m) => ({ value: m, label: monthLabel(m) }))} />}
              {d.periods.before && d.periods.after && <table className="table"><thead><tr><th scope="col">Period</th><th scope="col">Values</th><th scope="col">Average</th><th scope="col">Standard deviation</th></tr></thead><tbody>
                {([[`Before ${monthLabel(d.periods.split!)}`, d.periods.before], [`From ${monthLabel(d.periods.split!)}`, d.periods.after]] as const).map(([t, x]) => <tr key={t}><th scope="row">{t}</th><td>{x.n}</td><td>{short(x.mean)}{u}</td><td>{x.sd === null ? "–" : short(x.sd)}</td></tr>)}</tbody></table>}</Card>
            <Card title="Spread of the values" part={d.shape}>{d.shape.bins && <Histogram bins={d.shape.bins} unit={d.unit} noun={NOUN[d.by]} />}</Card>
            <Card title="Unusual values" part={d.outliers}>{(d.outliers.points ?? []).length > 0 && <ul className="plain">{d.outliers.points!.map((p) => <li key={p.label}>{p.rid && p.kind ? <RecordLink r={{ rid: p.rid, ref: p.label, kind: p.kind }} /> : lab(p)}: {short(p.value)}{u}{p.far && ", very far"}</li>)}</ul>}</Card>
            {d.by !== "month" && <Card title="Capability" part={d.capability}>{d.capability.warnings?.map((x) => <Banner key={x} tone="warning">{x}</Banner>)}</Card>}
            {d.relation && <Card title={`Relation to ${d.relation.with ?? "the other KPI"}`} part={d.relation}>{d.relation.ok && <><Scatter pairs={d.relation.pairs!} xTitle={`${d.title.slice(0, 40)} (${d.unit})`} yTitle={`${(d.relation.with ?? "").slice(0, 40)} (${d.relation.with_unit})`} />
              <details><summary>The figures</summary><table className="table"><thead><tr><th scope="col">Month</th><th scope="col">{d.title}</th><th scope="col">{d.relation.with}</th></tr></thead><tbody>{d.relation.pairs!.map((p) => <tr key={p.label}><th scope="row">{monthLabel(p.label)}</th><td>{short(p.x)}</td><td>{short(p.y)}</td></tr>)}</tbody></table></details></>}</Card>}
          </div>
          <details className="card"><summary>All {d.points.length} values</summary><div className="table-scroll keep-scroll" tabIndex={0} role="region" aria-label="All values"><table className="table"><thead><tr><th scope="col">{d.by === "month" ? "Month" : d.by === "batch" ? "Batch" : "Reading"}</th><th scope="col">Value{d.unit && ` (${d.unit})`}</th></tr></thead>
            <tbody>{d.points.map((p, i) => <tr key={`${p.label}-${i}`}><td>{p.rid && p.kind ? <RecordLink r={{ rid: p.rid, ref: p.label, kind: p.kind }} /> : d.link ? <Link to={`${d.link}?month=${p.label}`}>{lab(p)}</Link> : lab(p)}</td><td>{p.value}</td></tr>)}</tbody></table></div></details></>}
      </div>}</>}
  </>;
}

function ParetoView({ f, set, options }: ViewProps) {
  const r = useApi<Pareto>(`/api/v1/analytics/analysis/pareto?${query({ by: f.by, months: f.months, department: f.department, month: f.month })}`);
  const d = r.data;
  return <>
    <div className="filters"><SelectField label="Count" value={f.by} onChange={(by) => set({ by })} options={options.pareto} />
      <SelectField label="Months" value={f.months} onChange={(months) => set({ months })} options={["3", "6", "12", "24"].map((m) => ({ value: m, label: `Last ${m} months` }))} />
      <SelectField label="Department" value={f.department} onChange={(department) => set({ department })} options={[{ value: "", label: "All departments" }, ...options.departments.map((x) => ({ value: x.id, label: x.name }))]} /></div>
    <ErrorBanner error={r.error} />
    {!d ? !r.error && <Loading /> : <section className="card" aria-busy={r.loading}><h2>{d.title}</h2><p className="reading">{d.reading}</p>{d.note && <p className="hint">{d.note}</p>}
      {d.rows.length > 0 && <><ParetoChart rows={d.rows} unit={d.unit} title={d.title} />
        <details><summary>The figures</summary><table className="table"><thead><tr><th scope="col">Group</th><th scope="col">Count</th><th scope="col">Share</th><th scope="col">Running share</th></tr></thead><tbody>{d.rows.map((x) => <tr key={x.label}><th scope="row">{x.label}</th><td>{x.value}</td><td>{x.share.toFixed(1)}%</td><td>{x.cumulative.toFixed(1)}%</td></tr>)}</tbody></table></details></>}
      <details><summary>What to keep in mind</summary><ul>{d.assumes.map((a) => <li key={a}>{a}</li>)}</ul></details></section>}
  </>;
}
