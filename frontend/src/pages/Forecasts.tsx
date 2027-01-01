// Projections of KPIs and workload with their range and how well the method did on past months, and the chance that a failure
// or deviation comes back. Simple statistics, not machine learning, and not validated for GMP decisions.
import { type Ahead, ForecastChart, short } from "../components/AnalysisCharts";
import { monthLabel } from "../components/MonthChart";
import { Banner, Chip, ErrorBanner, Loading, PageHeader, SelectField } from "../components/ui";
import { query, RecordLink, type Target } from "../lib/analytics";
import { formatDate } from "../lib/dates";
import { Link, useRouter } from "../lib/router";
import { useSession } from "../lib/session";
import { useApi } from "../lib/useApi";

type Projection = { title: string; unit: string; ok: boolean; why?: string; history: { month: string; value: number }[]; points?: Ahead[]; method_name?: string; mae?: number; mae_naive?: number; beats_naive?: boolean; wide?: boolean; methods?: { name: string; mae: number; used: boolean }[] };
type Rate = { rid: string; ref: string; kind: string; name: string; last_at: string; events: number; chance: number; chance_low: number; chance_high: number; ok: boolean; critical?: boolean };
type Forecasts = { month: string; workload: Projection[]; kpi: (Projection & { id: string; target: Target }) | null; kpis: { value: string; label: string }[]; failures: Rate[]; recurrence: Rate[]; stock: boolean; counted_from: string;
                   register: { id: string; code: string; version: string; status: string } | null; register_code: string };

function Projected({ p, target }: { p: Projection; target?: Target }) {
  const fixed = target && (target.kind === "min" || target.kind === "max") ? target.value : null;
  if (!p.ok) return <section className="card chart-card"><h2>{p.title}</h2><p className="hint withheld">No projection. {p.why}</p></section>;
  const one = (v: number) => Number(v.toFixed(1));
  const unit = p.unit === "%" ? "%" : ` ${p.unit}`, next = p.points![0];
  return <section className="card chart-card"><h2>{p.title}</h2>
    <p className="reading">{monthLabel(next.month)}: about {one(next.value)}{unit}, likely between {one(next.low)} and {one(next.high)}{p.unit === "%" ? "%" : ""}.</p>
    {p.wide && <Banner tone="info">This range is as wide as everything seen so far, so the projection says little more than the history.</Banner>}
    <ForecastChart history={p.history} ahead={p.points!} unit={p.unit} target={fixed} title={p.title} />
    <details><summary>Method and figures</summary>
      <p>{p.method_name}. Each past month was projected from the months before it only: the average miss was {short(p.mae!)}{unit}, against {short(p.mae_naive!)}{unit} for repeating the last value.{!p.beats_naive && " No method did clearly better, so the last value is used."}</p>
      <table className="table"><thead><tr><th scope="col">Month</th><th scope="col">Projected</th><th scope="col">95% range</th><th scope="col">Past trials</th></tr></thead><tbody>{p.points!.map((x) => <tr key={x.month}><th scope="row">{monthLabel(x.month)}</th><td>{short(x.value)}</td><td>{short(x.low)} to {short(x.high)}</td><td>{x.trials}</td></tr>)}</tbody></table>
      <table className="table"><thead><tr><th scope="col">Method tried</th><th scope="col">Average miss</th></tr></thead><tbody>{p.methods!.map((m) => <tr key={m.name}><th scope="row">{m.name}{m.used && " (used)"}</th><td>{short(m.mae)}</td></tr>)}</tbody></table></details></section>;
}

function Rates({ title, rows, what, none }: { title: string; rows: Rate[]; what: string; none: string }) {
  const { me } = useSession();
  const pct = (v: number) => `${Math.round(v * 100)}%`;
  return <section className="card"><h2>{title}</h2>{rows.length === 0 ? <p className="hint">{none}</p> : <div className="table-scroll keep-scroll" tabIndex={0} role="region" aria-label={title}><table className="table"><thead><tr><th scope="col">{what}</th><th scope="col">In 12 months</th><th scope="col">Last</th><th scope="col">Chance of one in the next 30 days</th></tr></thead>
    <tbody>{rows.map((r) => <tr key={`${r.ref}-${r.name}`}><td><RecordLink r={r} /> {r.name} {r.critical && <Chip>GMP-critical</Chip>}</td><td>{r.events}</td><td>{formatDate(r.last_at, me.tenant.time_zone)}</td>
      <td>{r.ok ? <>{pct(r.chance)} <span className="hint">({pct(r.chance_low)} to {pct(r.chance_high)})</span></> : <span className="hint">Too few to say (at least 3 needed)</span>}</td></tr>)}</tbody></table></div>}</section>;
}

export function ForecastsPage() {
  const { path, navigate } = useRouter();
  const { me } = useSession();
  const kpi = new URLSearchParams(path.split("?")[1] ?? "").get("kpi") ?? "";
  const r = useApi<Forecasts>(`/api/v1/analytics/forecasts?${query({ kpi })}`);
  const d = r.data;
  return <>
    <PageHeader title="Forecasts" intro="What the next months may bring if the past continues. A projection knows nothing about a new product, a shutdown or a planned change." />
    <ErrorBanner error={r.error} />
    {!d ? !r.error && <Loading /> : <>
      <Banner tone="warning"><strong>For planning, not for GMP decisions.</strong> These are simple statistical methods. {d.register
        ? <>They are in the AI register as <Link to={`/governance/models/${d.register.id}`}>{d.register.code} version {d.register.version}</Link> ({d.register.status.replace("_", " ")}).</>
        : <>They are not in your <Link to="/modules/analytics/models">AI register</Link>. To use them for a GMP purpose, register them there as {d.register_code} and validate them first.</>}</Banner>
      <section aria-label="One KPI"><div className="filters"><SelectField find label="KPI" value={kpi} onChange={(k) => navigate(`/modules/analytics/forecasts?${query({ kpi: k })}`)} options={[{ value: "", label: "Choose a KPI" }, ...d.kpis]} /></div>
        {d.kpi && <div className="chart-grid"><Projected p={d.kpi} target={d.kpi.target} /></div>}</section>
      <h2>Workload</h2><div className="chart-grid">{d.workload.map((p) => <Projected key={p.title} p={p} />)}</div>
      <h2>What may come back</h2><p className="intro">Worked out from how often it happened since {formatDate(d.counted_from, me.tenant.time_zone)}, assuming the rate stays the same. A repair or CAPA that removed the cause makes it lower.</p>
      <Rates title="Equipment breakdowns" what="Equipment" rows={d.failures} none="No equipment broke down twice or more in the last 12 months." />
      <Rates title="Deviations at the same place" what="Latest deviation" rows={d.recurrence} none="No place had two or more deviations of the same kind in the last 12 months." />
      {d.stock && <section className="card"><h2>Stock</h2><p>Shortages and expiry risk are worked out in the warehouse module from actual use: <Link to="/modules/warehouse/reports?report=reorder">Reorder report</Link> · <Link to="/modules/warehouse/reports?report=expiry_risk">Expiry risk report</Link></p></section>}</>}
  </>;
}
