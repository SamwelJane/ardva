// Dashboards, the KPI catalogue and one KPI with the records behind it. Every figure comes from the
// server's single calculation per KPI; this page only shows it.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { MonthChart, monthLabel, type MonthPoint } from "../components/MonthChart";
import { PanelChart, type Panel } from "../components/PanelChart";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { useApi } from "../lib/useApi";

type Target = { kind: "min" | "max" | "falling" | "rising"; value: number | null; reason: string | null; standard: boolean; set_by_name: string | null };
type KpiInfo = { id: string; name: string; calculation: string; unit: string; measured: string; chart: string; note: string | null;
                 not_measured: string | null; target: Target; dashboards: string[] };
type Value = MonthPoint & { kpi: string; state: string; note: string | null; source: string;
                            records?: { rid: string; ref: string; kind: string; in_num: boolean; in_den: boolean; amount: number | null }[] };
type Tile = KpiInfo & { value: Value; previous: Value; by_department?: boolean };
type Series = { kpi: KpiInfo; points: Value[] };
type Attention = { title: string; records: { rid: string; ref: string; kind: string; detail: string }[] };
type Dashboard = { code: string; title: string; month: string; department: string | null; tiles: Tile[]; charts: Series[];
                   panels: Panel[]; attention: Attention[]; departments: { id: string; name: string; site: string | null }[] };

const STATE: Record<string, [string, string, string]> = {
  met: ["✓", "Met", "good"], not_met: ["✕", "Not met", "bad"], nothing_due: ["–", "Nothing due", "neutral"],
  not_measured: ["?", "Not measured yet", "neutral"], no_baseline: ["~", "Nothing to compare yet", "neutral"],
};
export const DASHBOARD_LIST: [string, string][] = [["executive", "Executive"], ["quality", "Quality assurance"], ["manufacturing", "Manufacturing"],
  ["laboratory", "Laboratory and QC"], ["engineering", "Engineering and assets"], ["maintenance", "Maintenance"], ["reliability", "Reliability"],
  ["validation", "Validation and compliance"], ["warehouse", "Warehouse and supply"], ["ai", "AI and models"]];
const ROUTE: Record<string, (id: string) => string> = {
  deviations: (id) => `/deviations/${id}`, capas: () => "/modules/quality/capas", audits: (id) => `/quality/audits/${id}`,
  suppliers: (id) => `/quality/suppliers/${id}`, changes: (id) => `/quality/changes/${id}`, returns: (id) => `/quality/returns/${id}`,
  batches: (id) => `/production/batches/${id}`, samples: (id) => `/production/samples/${id}`, oot: (id) => `/production/oot/${id}`,
  oos: (id) => `/production/oos/${id}`, lots: (id) => `/warehouse/lots/${id}`, dispatches: (id) => `/warehouse/dispatches/${id}`,
  assets: (id) => `/engineering/assets/${id}`, work_orders: (id) => `/engineering/work_orders/${id}`, points: (id) => `/engineering/points/${id}`,
  users: () => "/admin/people", systems: (id) => `/governance/systems/${id}`, models: (id) => `/governance/models/${id}`,
};

const unitWord = (v: number, unit: string) => (v === 1 && unit.endsWith("s") ? unit.slice(0, -1) : unit);
export const fmtValue = (v: number | null, unit: string) => (v === null ? "–" : unit === "%" ? `${v}%` : `${Number.isInteger(v) ? v : v.toFixed(1)} ${unitWord(v, unit)}`);
export const targetText = (t: Target, unit: string) => (t.kind === "min" ? `at least ${fmtValue(t.value, unit)}` : t.kind === "max" ? `at most ${fmtValue(t.value, unit)}`
  : t.kind === "falling" ? "falling (below the last 6 months)" : "rising (above the last 6 months)");
// the chart's heading names the KPI; the axis says what is measured and in which unit
const yTitle = (k: KpiInfo) => (k.unit === "%" ? "Share of records (%)" : ["days", "hours"].includes(k.unit)
  ? `${k.unit[0].toUpperCase()}${k.unit.slice(1)}` : `${k.unit[0].toUpperCase()}${k.unit.slice(1)} (count)`);

function StateMark({ state }: { state: string }) {
  const [icon, word, tone] = STATE[state] ?? STATE.not_measured;
  return <span className={`chip chip-${tone} state-mark`}><span aria-hidden="true">{icon}</span> {word}</span>;
}

function lastMonths(n: number): string[] {
  const d = new Date(); const out: string[] = [];
  for (let i = 1; i <= n; i++) { const x = new Date(d.getFullYear(), d.getMonth() - i, 1); out.push(`${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}`); }
  return out;
}
function thisMonth() { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; }

function PeriodPicker({ month, onChange, departments, department, onDepartment }:
  { month: string; onChange: (m: string) => void; departments?: { id: string; name: string }[]; department?: string; onDepartment?: (d: string) => void }) {
  const opts = [{ value: thisMonth(), label: `${monthLabel(thisMonth())}, month to date (partial)` },
                ...lastMonths(12).map((m) => ({ value: m, label: monthLabel(m) }))];
  return <div className="filters"><SelectField label="Period" value={month} onChange={onChange} options={opts} />
    {departments && onDepartment
      ? <SelectField label="Department" value={department ?? ""} onChange={onDepartment}
                     options={[{ value: "", label: "All departments" }, ...departments.map((d) => ({ value: d.id, label: d.name }))]} />
      : <p className="hint filter-note">All sites and departments.</p>}</div>;
}

function TileCard({ t, month, department }: { t: Tile; month: string; department: string }) {
  const v = t.value, p = t.previous;
  const change = v.value !== null && p.value !== null ? v.value - p.value : null;
  return (
    <Link to={`/analytics/kpis/${t.id}?month=${month}${department ? `&department=${department}` : ""}`} className="tile kpi-tile">
      <span className="tile-id">{t.id}</span>
      <h3>{t.name}</h3>
      <p className="tile-value">{fmtValue(v.value, t.unit)}{v.partial && <span className="hint"> to date</span>}</p>
      {t.unit === "%" && v.denominator !== null && v.numerator !== null && <p className="hint">{v.numerator} of {v.denominator}</p>}
      <StateMark state={v.state} />
      <p className="hint">Target {targetText(t.target, t.unit)}</p>
      {change !== null && <p className="hint">{change === 0 ? "Same as" : change > 0 ? `Up ${fmtValue(Math.abs(Number(change.toFixed(2))), t.unit)} on` : `Down ${fmtValue(Math.abs(Number(change.toFixed(2))), t.unit)} on`} {monthLabel(p.month)}</p>}
      {v.value === null && v.state_note && <p className="hint">{v.state_note}</p>}
      {department && !t.by_department && <p className="hint">Site figure</p>}
    </Link>
  );
}

export function DashboardPage({ code }: { code: string }) {
  const { navigate, path } = useRouter();
  const q = new URLSearchParams(path.split("?")[1] ?? "");
  const [month, setMonth] = useState(q.get("month") ?? lastMonths(1)[0]);
  const [department, setDepartment] = useState(q.get("department") ?? "");
  const [control, setControl] = useState<[string, string] | null>(null);
  const query = `month=${month}${department ? `&department=${department}` : ""}`;
  const d = useApi<Dashboard>(`/api/v1/analytics/dashboards/${code}?${query}${control ? `&spec=${encodeURIComponent(control[0])}&test=${encodeURIComponent(control[1])}` : ""}`);
  const kpiLink = (id: string, m: string) => `/analytics/kpis/${id}?month=${m}${department ? `&department=${department}` : ""}`;
  return (
    <>
      <PageHeader title={d.data?.title ?? "Dashboard"} intro="Every figure is worked out from the company's records for complete months; open a tile or a month to see the records behind it." />
      <PeriodPicker month={month} onChange={setMonth} departments={d.data?.departments} department={department} onDepartment={setDepartment} />
      {department && <p className="hint dept-note">Figures whose records carry a department are for the chosen department; the rest are marked "Site figure".</p>}
      {d.error && <ErrorBanner error={d.error} />}
      {!d.data ? <Loading /> : <>
        <section aria-label="Headline KPIs" className="tiles kpi-tiles">{d.data.tiles.map((t) => <TileCard key={t.id} t={t} month={month} department={department} />)}</section>
        <div className="chart-grid">
          {d.data.panels.filter((p) => p.name === "scorecard").map((p) => <PanelChart key={p.name} p={p} />)}
          {d.data.charts.map((c) => (
          <section key={c.kpi.id} className="card chart-card">
            <h2><Link to={kpiLink(c.kpi.id, month)}>{c.kpi.name}</Link></h2>
            {c.kpi.not_measured ? <p className="hint">Not measured yet: {c.kpi.not_measured}</p>
              : <MonthChart points={c.points} unit={c.kpi.unit} kind={c.kpi.chart.includes("bars") ? "bars" : "line"}
                            target={c.kpi.target.kind === "min" || c.kpi.target.kind === "max" ? c.kpi.target.value : null}
                            yTitle={yTitle(c.kpi)} onOpen={(m) => navigate(kpiLink(c.kpi.id, m))} />}
          </section>))}
          {d.data.panels.filter((p) => p.name !== "scorecard").map((p) => <PanelChart key={p.name} p={p} onPick={(c, t) => setControl([c, t])} />)}
        </div>
        <section className="card"><h2>Needs attention</h2>
          <p className="hint">Records as they stand today, whatever the period chosen.</p>
          {d.data.attention.length === 0 ? <p className="hint">Nothing listed for the modules switched on.</p>
            : <div className="attention-grid">{d.data.attention.map((a) => <div key={a.title}>
                <h3>{a.title} <span className="hint">({a.records.length}{a.records.length === 10 ? "+" : ""})</span></h3>
                {a.records.length === 0 ? <p className="hint">None.</p>
                  : <ul className="plain task-list">{a.records.map((r) => <li key={`${r.kind}-${r.rid}-${r.ref}`}>
                      {ROUTE[r.kind] ? <Link to={ROUTE[r.kind](r.rid)}>{r.ref}</Link> : <strong>{r.ref}</strong>}
                      <span className="hint"> {r.detail}</span></li>)}</ul>}
              </div>)}</div>}
        </section>
      </>}
    </>
  );
}

type KpiPage = { kpi: KpiInfo; value: Value & { previous: { month: string; value: number | null } }; series: Value[]; by_department?: boolean;
                 history: { id: string; kind: string; value: number | null; reason: string; set_at: string; set_by_name: string }[] };

export function KpiDetail({ id }: { id: string }) {
  const { navigate, path } = useRouter();
  const { me } = useSession();
  const can = useCan();
  const q = new URLSearchParams(path.split("?")[1] ?? "");
  const month = q.get("month") ?? lastMonths(1)[0];
  const department = q.get("department") ?? "";
  const data = useApi<KpiPage>(`/api/v1/analytics/kpis/${id}?month=${month}${department ? `&department=${department}` : ""}`);
  const [open, setOpen] = useState(false);
  const [signing, setSigning] = useState(false);
  const [form, setForm] = useState({ kind: "min", value: "", reason: "" });
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  if (!data.data) return data.error ? <ErrorBanner error={data.error} /> : <Loading />;
  const { kpi, value: v, series, history } = data.data;
  const counted = (v.records ?? []).filter((r) => r.in_num && r.in_den);
  return (
    <>
      <PageHeader title={`${kpi.id} ${kpi.name}`} intro={kpi.calculation}
                  actions={<Link to="/modules/analytics/kpis" className="btn btn-secondary">All KPIs</Link>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      <div className="filters"><SelectField label="Period" value={month} onChange={(m) => navigate(`/analytics/kpis/${id}?month=${m}${department ? `&department=${department}` : ""}`)}
        options={[{ value: thisMonth(), label: `${monthLabel(thisMonth())}, month to date (partial)` }, ...lastMonths(12).map((m) => ({ value: m, label: monthLabel(m) }))]} />
        {department && <p className="hint filter-note">{data.data.by_department ? "One department" : "Site figure: these records carry no department."}
          {" "}<Link to={`/analytics/kpis/${id}?month=${month}`}>Show all departments</Link></p>}</div>
      <section className="card kpi-summary">
        <p className="tile-value">{fmtValue(v.value, kpi.unit)}{v.partial && <span className="hint"> to date</span>}</p>
        {kpi.unit === "%" && v.denominator !== null && v.numerator !== null && <p>{v.numerator} of {v.denominator}</p>}
        <StateMark state={v.state} />
        {v.state_note && <p className="hint">{v.state_note}</p>}
        {v.note && <p className="hint">{v.note}</p>}
      </section>
      <section className="card"><h2>How it's calculated</h2>
        <dl className="facts">
          <dt>Calculation</dt><dd>{kpi.calculation}</dd><dt>Unit</dt><dd>{kpi.unit}</dd><dt>Measured</dt><dd>{kpi.measured}</dd>
          <dt>Target</dt><dd>{targetText(kpi.target, kpi.unit)}{kpi.target.standard ? " (standard)" : ` (set by ${kpi.target.set_by_name}: ${kpi.target.reason})`}</dd>
          {kpi.note && <><dt>In this system</dt><dd>{kpi.note}</dd></>}
        </dl>
        {can("kpi.target") && <Button onClick={() => { setForm({ kind: kpi.target.kind, value: kpi.target.value === null ? "" : String(kpi.target.value), reason: "" }); setOpen(true); }}>Change the target</Button>}
      </section>
      {!kpi.not_measured && <section className="card"><h2>Last 12 months</h2>
        <MonthChart points={series} unit={kpi.unit} kind={kpi.chart.includes("bars") ? "bars" : "line"}
                    target={kpi.target.kind === "min" || kpi.target.kind === "max" ? kpi.target.value : null} yTitle={yTitle(kpi)}
                    onOpen={(m) => navigate(`/analytics/kpis/${id}?month=${m}`)} /></section>}
      {!kpi.not_measured && <section className="card"><h2>Records behind {monthLabel(month)}</h2>
        {(v.records ?? []).length === 0 ? <p className="hint">No records in this period.</p> : (
          <table className="table"><thead><tr><th>Record</th>{kpi.unit === "%" && <th>Counted</th>}{(v.records ?? []).some((r) => r.amount !== null) && <th>Amount</th>}</tr></thead>
            <tbody>{(v.records ?? []).map((r, i) => (
              <tr key={`${r.rid}-${i}`}><td>{ROUTE[r.kind] ? <Link to={ROUTE[r.kind](r.rid)}>{r.ref}</Link> : r.ref}</td>
                {kpi.unit === "%" && <td>{r.in_num && r.in_den ? "yes" : r.in_den ? "no" : "numerator only"}</td>}
                {(v.records ?? []).some((x) => x.amount !== null) && <td>{r.amount === null ? "" : r.amount}</td>}</tr>))}</tbody></table>)}
        {kpi.unit === "%" && v.denominator !== null && <p className="hint">{counted.length} of {(v.records ?? []).filter((r) => r.in_den).length} records counted.</p>}
      </section>}
      {history.length > 0 && <section className="card"><h2>Target changes</h2><ul className="plain">{history.map((h) => (
        <li key={h.id}>{targetText({ kind: h.kind as Target["kind"], value: h.value, reason: null, standard: false, set_by_name: null }, kpi.unit)} by {h.set_by_name}
          <span className="hint"> {new Date(h.set_at).toLocaleDateString("en-GB")}: {h.reason}</span></li>))}</ul></section>}
      <Dialog open={open && !signing} title={`Change the target of ${kpi.id}`} onClose={() => setOpen(false)} footer={<>
        <Button onClick={() => setOpen(false)}>Cancel</Button>
        <Button variant="primary" disabled={form.reason.trim().length < 10 || (["min", "max"].includes(form.kind) && form.value === "")}
                onClick={() => setSigning(true)}>Sign</Button></>}>
        <ErrorBanner error={error} />
        <SelectField label="Target" value={form.kind} onChange={(k) => setForm({ ...form, kind: k })}
                     options={[{ value: "min", label: "At least" }, { value: "max", label: "At most" }, { value: "falling", label: "Falling" }, { value: "rising", label: "Rising" }]} />
        {["min", "max"].includes(form.kind) && <TextField label={`Value (${kpi.unit})`} type="number" value={form.value} onChange={(x) => setForm({ ...form, value: x })} />}
        <TextArea label="Reason" value={form.reason} onChange={(x) => setForm({ ...form, reason: x })} hint="For example the management review that agreed it." />
      </Dialog>
      <SignatureDialog open={signing} title={`Change the target of ${kpi.id}`} meaning="Approved" signerName={me.user.full_name}
                       needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={<p>You set the target of {kpi.id} {kpi.name} to {targetText({ kind: form.kind as Target["kind"], value: form.value === "" ? null : Number(form.value), reason: null, standard: false, set_by_name: null }, kpi.unit)}.</p>}
                       onSign={async (input: SignatureInput) => {
                         try {
                           await api.post(`/api/v1/analytics/kpis/${id}/target`, { kind: form.kind, value: form.value === "" ? null : Number(form.value),
                                                                                  reason: form.reason, signature: input.signature });
                           setSigning(false); setOpen(false); setNotice("Target changed."); data.reload();
                         } catch (e) { const err = e as ApiError; if (err.code === "signature_failed") throw err; setSigning(false); setError(err); }
                       }}
                       onClose={() => setSigning(false)} />
    </>
  );
}

type Catalogue = { month: string; kpis: (KpiInfo & { available: boolean })[] };

export function KpiCatalogue() {
  const cat = useApi<Catalogue>("/api/v1/analytics/kpis");
  const [search, setSearch] = useState("");
  if (!cat.data) return <Loading />;
  const rows = cat.data.kpis.filter((k) => `${k.id} ${k.name}`.toLowerCase().includes(search.toLowerCase()));
  return (
    <>
      <PageHeader title="KPI catalogue" intro="The 63 KPIs: each worked out once from the records, with one calculation, one unit and one target." />
      <div className="filters"><TextField label="Search" value={search} onChange={setSearch} /></div>
      {rows.length === 0 ? <Empty title="No KPI matches" /> : (
        <table className="table"><thead><tr><th>KPI</th><th>Measured</th><th>Target</th><th>Dashboards</th></tr></thead>
          <tbody>{rows.map((k) => <tr key={k.id}><td><Link to={`/analytics/kpis/${k.id}`}>{k.id} {k.name}</Link>
            {!k.available && <div className="hint">Not measured yet{k.not_measured ? `: ${k.not_measured}` : ""}</div>}</td>
            <td>{k.measured}</td><td>{targetText(k.target, k.unit)}</td><td>{k.dashboards.join(", ")}</td></tr>)}</tbody></table>)}
    </>
  );
}
