// Intelligence home, findings and plain questions. Nothing is calculated here: every figure, state and finding comes from
// the server, which works each KPI out once. A finding says whether it is a record, a calculation or a projection.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { Sparkline } from "../components/AnalysisCharts";
import { Icon } from "../components/icons";
import { MonthChart, monthLabel } from "../components/MonthChart";
import { Banner, Button, Chip, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { changeWords, type Dept, lastMonth, PeriodFilter, query, RecordList, type RecordRef, type ScoreRow, show, signed, type Target, targetWords, TierChip, type Tier, TIERS } from "../lib/analytics";
import { formatDate } from "../lib/dates";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

type Area = { area: string; kpis: number; tiers: Record<Tier, number>; share: number | null; previous_share: number | null };
type View = { id: string; target: string; label: string };
type Home = { month: string; partial: boolean; departments: Dept[]; calculated_at: string; last_record_change: string | null; areas: Area[]; totals: Record<Tier, number>; headline: ScoreRow[]; pinned: ScoreRow[];
              changed: { now_met: { id: string; name: string }[]; now_not_met: { id: string; name: string }[] }; views: View[]; pins: Record<string, string>; governed: number; kpis: number;
              management_actions: { open: number; overdue: number; records: (RecordRef & { due_date: string; owner_name: string; status: string; overdue: boolean })[] } };
export type Insight = { id: string; kind: "event" | "finding" | "forecast"; severity: "high" | "medium" | "low"; area: string; title: string; detail: string; basis: string; records: RecordRef[]; link: string };
type Insights = { month: string; departments: Dept[]; insights: Insight[]; calculated_at: string; tested: number; areas: string[] };

const KIND = { event: ["Recorded event", "info", "documents"], finding: ["Calculated finding", "neutral", "analytics"], forecast: ["Projection", "warn", "clock"] } as const;
const AREA_PAGE: Record<string, [string, string]> = { Quality: ["quality", "quality.read"], Engineering: ["engineering", "eng.read"], Maintenance: ["maintenance", "eng.read"], Reliability: ["reliability", "eng.read"],
  Manufacturing: ["manufacturing", "production.read"], Laboratory: ["laboratory", "production.read"], Validation: ["validation", "system.manage"], "Warehouse and supply": ["warehouse", "stock.read"],
  "AI and models": ["ai", "ai.manage"], Business: ["executive", ""] };
const ORDER: Tier[] = ["on_target", "at_risk", "below_target", "critical", "no_data"];

function Headline({ r, month, department, pin, onPin }: { r: ScoreRow; month: string; department: string; pin?: string; onPin: (id: string, pin?: string) => void }) {
  return <li className="tile kpi-tile headline">
    <div className="headline-top"><h3><Link to={`/analytics/kpis/${r.id}?${query({ month, department })}`}>{r.name}</Link></h3>
      <button type="button" className="tool pin" aria-pressed={Boolean(pin)} aria-label={`${pin ? "Unpin" : "Pin"} ${r.name}`} title={pin ? "Remove from my pins" : "Pin to this page"} onClick={() => onPin(r.id, pin)}><Icon name={pin ? "check" : "plus"} size={16} /></button></div>
    <p className={`tile-value${r.value === null ? " none" : ""}`}>{show(r.value, r.unit)}{r.partial && r.value !== null && <span className="hint"> to date</span>}</p>
    <TierChip tier={r.tier} />
    <p className="hint">{targetWords(r.target, r.unit)}{r.variance !== null && r.variance !== 0 && <> ({signed(r.variance, r.unit)})</>}</p>
    <p className="hint">{r.value === null ? r.state_note ?? "No figure for this month." : changeWords(r)}</p>
    <Sparkline points={r.points ?? []} label={`${r.name}, last 12 months`} />
    {department && !r.by_department && <p className="hint">Site figure</p>}
  </li>;
}

function AreaTable({ areas, month, department }: { areas: Area[]; month: string; department: string }) {
  const can = useCan();
  const rank = (a: Area) => { const need = AREA_PAGE[a.area]?.[1]; return need && can(need) ? 0 : 1; };
  const rows = [...areas].sort((a, b) => rank(a) - rank(b));
  return <div className="table-scroll keep-scroll" tabIndex={0} role="region" aria-label="KPIs by area"><table className="table area-table"><caption className="sr-only">KPIs on target by area</caption>
    <thead><tr><th scope="col">Area</th><th scope="col">KPIs on target</th><th scope="col">Month before</th>{ORDER.slice(1).map((t) => <th key={t} scope="col" className="num">{TIERS[t].label}</th>)}</tr></thead>
    <tbody>{rows.map((a) => { const judged = a.kpis - a.tiers.no_data, met = a.tiers.on_target + a.tiers.at_risk;
      return <tr key={a.area}><th scope="row"><Link to={`/modules/analytics/${AREA_PAGE[a.area]?.[0] ?? "executive"}?${query({ month, department })}`}>{a.area}</Link></th>
        <td>{a.share === null ? <span className="hint">No figures yet</span> : <><progress max={100} value={a.share} aria-label={`${a.area}: ${met} of ${judged} on target`} /> {met} of {judged}</>}</td>
        <td>{a.previous_share === null ? <span className="hint">No figures</span> : a.share === null ? "" : a.share === a.previous_share ? "Same" : a.share > a.previous_share ? <><Icon name="up" size={14} /> Better, was {a.previous_share.toFixed(0)}%</> : <><Icon name="down" size={14} /> Worse, was {a.previous_share.toFixed(0)}%</>}</td>
        {ORDER.slice(1).map((t) => <td key={t} className="num">{a.tiers[t] || <span className="hint">0</span>}</td>)}</tr>; })}</tbody></table></div>;
}

export function InsightCard({ i }: { i: Insight }) {
  const [label, tone, icon] = KIND[i.kind];
  return <li className={`insight insight-${i.severity}`}>
    <div className="chips"><Chip tone={tone} icon={icon}>{label}</Chip>{i.severity === "high" && <Chip tone="bad" icon="alert">Look first</Chip>}<Chip>{i.area}</Chip></div>
    <h3>{i.title}</h3><p>{i.detail}</p><p className="hint">{i.basis}</p>
    {i.records.length > 0 && <details><summary>{i.records.length === 1 ? "The record" : `${i.records.length} records`}</summary><RecordList records={i.records} /></details>}
    <Link to={i.link}>Open the figures</Link></li>;
}

export function IntelligenceHome() {
  const { path, navigate } = useRouter();
  const { me } = useSession();
  const can = useCan();
  const q = new URLSearchParams(path.split("?")[1] ?? "");
  const month = q.get("month") ?? lastMonth(), department = q.get("department") ?? "";
  const go = (m: string, d: string) => navigate(`/modules/analytics?${query({ month: m, department: d })}`);
  const args = query({ month, department });
  const h = useApi<Home>(`/api/v1/analytics/home?${args}`);
  const found = useApi<Insights>(`/api/v1/analytics/insights?${args}`);
  const [error, setError] = useState<ApiError | null>(null);
  const pin = async (id: string, was?: string) => {
    setError(null);
    try { await (was ? api.post(`/api/v1/analytics/views/${was}/remove`) : api.post("/api/v1/analytics/views", { kind: "kpi", target: id })); void h.reload(); } catch (e) { setError(e as ApiError); }
  };
  const drop = async (id: string) => { try { await api.post(`/api/v1/analytics/views/${id}/remove`); void h.reload(); } catch (e) { setError(e as ApiError); } };
  const d = h.data, tz = me.tenant.time_zone;
  const top = (found.data?.insights ?? []).slice(0, 6);
  return <>
    <PageHeader title="Intelligence home" intro="How the company is doing, what needs attention and why. Every figure opens the records behind it."
                actions={<><a className="btn btn-secondary" href={`/api/v1/analytics/scorecard?format=csv&${args}`}><Icon name="download" /> Scorecard (CSV)</a><Link to="/modules/analytics/ask" className="btn btn-primary"><Icon name="search" /> Ask a question</Link></>} />
    <PeriodFilter month={month} onMonth={(m) => go(m, department)} department={department} onDepartment={(x) => go(month, x)} departments={d?.departments} />
    <ErrorBanner error={h.error ?? error} />
    {!d ? !h.error && <Loading /> : <>
      <p className="hint fresh"><Icon name="clock" size={14} /> Worked out {formatDateTime(d.calculated_at, tz)} from the records. {d.last_record_change ? `Last record change ${formatDateTime(d.last_record_change, tz)}.` : "No record has been entered yet."}{d.partial && " This month is not over, so its figures will still change."}</p>
      <section aria-label="All KPIs by state"><ul className="tier-strip">{ORDER.map((t) => <li key={t}><Link to={`/modules/analytics/kpis?${query({ month, department, state: t })}`}><span className="figure-value">{d.totals[t]}</span> <TierChip tier={t} /></Link></li>)}</ul></section>
      {(d.changed.now_not_met.length > 0 || d.changed.now_met.length > 0) && <section className="card"><h2>What changed since {monthLabel(d.headline[0].previous.month)}</h2>
        {([["No longer on target", d.changed.now_not_met], ["Back on target", d.changed.now_met]] as const).map(([t, list]) => list.length > 0 && <p key={t}><strong>{t}:</strong> {list.map((k, i) => <span key={k.id}>{i ? ", " : ""}<Link to={`/analytics/kpis/${k.id}?${args}`}>{k.name}</Link></span>)}</p>)}</section>}
      {d.pinned.length > 0 && <section aria-label="My pins"><h2>My pins</h2><ul className="tiles kpi-tiles plain-tiles">{d.pinned.map((r) => <Headline key={r.id} r={r} month={month} department={department} pin={d.pins[r.id]} onPin={pin} />)}</ul></section>}
      <section aria-label="Key indicators"><h2>Key indicators</h2><ul className="tiles kpi-tiles plain-tiles">{d.headline.map((r) => <Headline key={r.id} r={r} month={month} department={department} pin={d.pins[r.id]} onPin={pin} />)}</ul></section>
      <div className="home-grid intel-grid">
        <section className="card span-all"><h2>By area</h2><p className="hint">Areas you work in come first. At risk: the target is met, but the agreed warning value is passed. Critical: past the agreed critical value.</p><AreaTable areas={d.areas} month={month} department={department} />
          {d.governed < d.kpis && <p className="hint">{d.governed} of {d.kpis} KPIs have an agreed owner. <Link to={`/modules/analytics/kpis?${query({ owner: "none" })}`}>{can("kpi.target") ? "Agree the others" : "See the others"}</Link></p>}</section>
        <section className="card span-all"><h2>Needs a look</h2>
          {found.error ? <ErrorBanner error={found.error} /> : !found.data ? <Loading /> : top.length === 0 ? <p>Nothing stands out for this period.</p> : <ul className="plain insight-list insight-page">{top.map((i) => <InsightCard key={i.id} i={i} />)}</ul>}
          <p className="card-more"><Link to={`/modules/analytics/insights?${args}`}>All findings{found.data ? ` (${found.data.insights.length})` : ""}</Link></p></section>
        <section className="card"><h2>Management review actions</h2>
          {d.management_actions.records.length === 0 ? <p className="hint">No CAPA has been raised from a management review.</p> : <>
            <p>{d.management_actions.open} open{d.management_actions.overdue > 0 && <> <Chip tone="bad" icon="alert">{d.management_actions.overdue} overdue</Chip></>}</p>
            <RecordList records={d.management_actions.records.filter((r) => r.status === "open").slice(0, 6).map((r) => ({ ...r, detail: `${r.owner_name}, due ${formatDate(r.due_date)}: ${r.detail}` }))} /></>}
          <p className="card-more"><Link to="/modules/quality/reviews">Management reviews</Link></p></section>
        <section className="card"><h2>My saved views</h2>{d.views.length === 0 ? <p className="hint">Save an analysis from the Statistical analysis page to find it here.</p>
          : <ul className="plain">{d.views.map((v) => <li key={v.id} className="saved-view"><Link to={v.target}>{v.label}</Link><button type="button" className="link-btn" onClick={() => void drop(v.id)} aria-label={`Remove ${v.label}`}>Remove</button></li>)}</ul>}</section>
      </div></>}
  </>;
}

export function InsightsPage() {
  const { path, navigate } = useRouter();
  const { me } = useSession();
  const q = new URLSearchParams(path.split("?")[1] ?? "");
  const f = { month: q.get("month") ?? lastMonth(), department: q.get("department") ?? "", kind: q.get("kind") ?? "", area: q.get("area") ?? "" };
  const set = (x: Partial<typeof f>) => navigate(`/modules/analytics/insights?${query({ ...f, ...x })}`);
  const r = useApi<Insights>(`/api/v1/analytics/insights?${query({ month: f.month, department: f.department })}`);
  const rows = (r.data?.insights ?? []).filter((i) => (!f.kind || i.kind === f.kind) && (!f.area || i.area === f.area));
  return <>
    <PageHeader title="Findings" intro="What stands out in the records, with the rule that found it. Deciding what a finding means, and what to do, stays with you." />
    <PeriodFilter month={f.month} onMonth={(month) => set({ month })} department={f.department} onDepartment={(department) => set({ department })} departments={r.data?.departments}>
      <SelectField label="Kind" value={f.kind} onChange={(kind) => set({ kind })} options={[{ value: "", label: "All kinds" }, ...Object.entries(KIND).map(([value, [label]]) => ({ value, label }))]} />
      <SelectField label="Area" value={f.area} onChange={(area) => set({ area })} options={[{ value: "", label: "All areas" }, ...(r.data?.areas ?? []).map((a) => ({ value: a, label: a }))]} /></PeriodFilter>
    <ErrorBanner error={r.error} />
    {!r.data ? !r.error && <Loading /> : <>
      <section className="card"><h2>How to read these</h2><dl className="legend-list">
        <div><dt><Chip tone="info" icon="documents">Recorded event</Chip></dt><dd>A record that exists now.</dd></div>
        <div><dt><Chip icon="analytics">Calculated finding</Chip></dt><dd>Worked out from the records by the rule shown. {r.data.tested} KPIs had enough months to be tested, so a chance finding now and then is to be expected.</dd></div>
        <div><dt><Chip tone="warn" icon="clock">Projection</Chip></dt><dd>A statistical forecast. It may not come true.</dd></div></dl>
        <p className="hint">No generative AI is used. Worked out {formatDateTime(r.data.calculated_at, me.tenant.time_zone)}.</p></section>
      <p role="status">{rows.length} {rows.length === 1 ? "finding" : "findings"}</p>
      {rows.length === 0 ? <Empty title="Nothing found"><p>No record or figure meets a rule for this choice. That is not proof that nothing is wrong: only what is recorded is looked at.</p></Empty>
        : <ul className="plain insight-list insight-page">{rows.map((i) => <InsightCard key={i.id} i={i} />)}</ul>}</>}
  </>;
}

type Answer = { question: string; month: string; period_said: string; department: string | null; answer: ScoreRow | null; lists: { title: string; link: string; more: boolean; records: RecordRef[] }[];
                suggestions: { id: string; name: string }[]; method: string; refused?: string };
const EXAMPLES = ["Which CAPAs are overdue?", "What was the batch yield last month?", "How is laboratory turnaround time?", "Which lots are expiring?", "Open critical deviations"];

export function AskPage() {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [a, setA] = useState<Answer | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const { navigate } = useRouter();
  const ask = async (question: string) => {
    if (!question.trim()) return;
    setText(question); setBusy(true); setError(null);
    try { setA(await api.post<Answer>("/api/v1/analytics/ask", { question })); } catch (e) { setError(e as ApiError); setA(null); } finally { setBusy(false); }
  };
  const r = a?.answer;
  const t: Target | undefined = r?.target;
  return <>
    <PageHeader title="Ask a question" intro="Ask in plain words about a KPI or a list of records. The answer comes from the same figures and records as the dashboards, with its source." />
    <form className="card ask" onSubmit={(e) => { e.preventDefault(); void ask(text); }}>
      <TextField label="Your question" value={text} onChange={setText} maxLength={300} placeholder="For example: Which CAPAs are overdue?" />
      <Button type="submit" variant="primary" busy={busy} disabled={!text.trim()}>Ask</Button>
      <div className="filter-chips" aria-label="Examples">{EXAMPLES.map((x) => <button key={x} type="button" onClick={() => void ask(x)}>{x}</button>)}</div>
    </form>
    <ErrorBanner error={error} />
    <div aria-live="polite">{a && <>
      {a.refused && <Banner tone="warning">{a.refused}</Banner>}
      {r && t && <section className="card answer"><h2>{r.name}</h2>
        <p className="tile-value">{show(r.value, r.unit)}</p><TierChip tier={r.tier} />
        <p>{r.value === null ? r.state_note ?? "There is no figure for this month." : <>In {monthLabel(a.month)}, {a.period_said}{a.department && r.by_department ? `, for ${a.department}` : ""}. {targetWords(t, r.unit)}. {changeWords(r)}.</>}
          {a.department && !r.by_department && <> This is a site figure: its records carry no department.</>}</p>
        <MonthChart points={r.points ?? []} unit={r.unit} kind="line" target={t.kind === "min" || t.kind === "max" ? t.value : null} yTitle={r.unit === "%" ? "Share of records (%)" : r.unit} onOpen={(m) => navigate(`/analytics/kpis/${r.id}?month=${m}`)} />
        <p className="hint">Source: {r.name}, {r.calculation}</p><p><Link to={`/analytics/kpis/${r.id}?month=${a.month}`}>Open the records behind this figure</Link></p></section>}
      {a.lists.map((l) => <section key={l.title} className="card"><h2>{l.title} <span className="hint">({l.records.length}{l.more ? " or more" : ""})</span></h2>
        {l.records.length === 0 ? <p>None now.</p> : <RecordList records={l.records} />}<p className="hint">Records as they stand now. <Link to={l.link}>Open the dashboard</Link></p></section>)}
      {!r && !a.lists.length && !a.refused && <Empty title="No KPI or list matches this question"><p>Try other words, or look in the <Link to="/modules/analytics/kpis">KPI catalogue</Link>. Nothing is guessed.</p></Empty>}
      {a.suggestions.length > 0 && <section className="card"><h2>You may also mean</h2><ul className="plain">{a.suggestions.map((s) => <li key={s.id}><Link to={`/analytics/kpis/${s.id}?month=${a.month}`}>{s.name}</Link></li>)}</ul></section>}
      <p className="hint">{a.method}</p></>}</div>
  </>;
}
