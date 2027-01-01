// The production and laboratory pages that are not lists of one kind of record: overview, schedule, stability schedule, instruments,
// reports, and procedures with settings. Every figure is counted by the server and opens the records behind it.
import { useMemo, useState } from "react";
import type React from "react";
import { ApiError, api } from "../api/client";
import { DataTable } from "../components/DataTable";
import { ProceduresPage, ReportsPage } from "../components/ModuleTools";
import { PanelChart } from "../components/PanelChart";
import { useListAddress } from "../components/RecordFilters";
import { Icon } from "../components/icons";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { Figure } from "./Home";
import type { Rec } from "./qualitySpecs";
import { CONDITIONS } from "./streamCSpecs";

const API = "/api/v1/production", LIST = "/modules/production";
const w = (s: unknown) => (s === null || s === undefined ? "" : String(s).replace(/_/g, " "));
const day = (d: number) => new Date(d * 86400000).toISOString().slice(0, 10);
const num = (iso: string) => Math.round(Date.parse(`${iso}T00:00:00Z`) / 86400000);

// ---- overview ----------------------------------------------------------------------------------------------
type Overview = { counts: Record<string, number>; months: Rec[]; running: Rec[]; samples: Rec[]; short: Rec[]; short_count: number; set_up: { mbrs: boolean; specs: boolean; engineering: boolean } };

export function ProductionOverview() {
  const can = useCan();
  const { me } = useSession();
  const data = useApi<Overview>(`${API}/overview`);
  const head = <PageHeader title="Production and QC overview" intro="Where production and the laboratory stand, counted from the records at this moment. Each figure opens the records behind it." />;
  if (data.error) return <>{head}<ErrorBanner error={data.error} /></>;
  if (!data.data) return <>{head}<Loading /></>;
  const { counts: c, months, running, samples, short, short_count, set_up } = data.data;
  const on = (m: string) => me.modules.some((x) => x.code === m);
  const mark = (count: number, word: string, tone: "bad" | "warn" = "bad", good = "none") => (count > 0 ? <Chip tone={tone}>{word}</Chip> : <Chip tone="good">{good}</Chip>);
  const actions = ([
    [["plan.manage"], `${LIST}/orders?new=1`, "Write a production order"], [["batch.execute", "plan.manage"], `${LIST}/batches?new=1`, "Start a batch"], [["sample.manage"], `${LIST}/samples?new=1`, "Register a sample"],
    [["reagent.manage"], `${LIST}/reagents?new=1`, "Register a reagent or standard"], [["production.read"], `${LIST}/schedule`, "Open the schedule"],
  ] as [string[], string, string][]).filter(([p]) => p.some(can));
  const todo = [
    !set_up.mbrs && can("mbr.author") && <li key="m"><Link to={`${LIST}/mbrs?new=1`}>Write the first master batch record</Link> and have it approved. Orders and batches are made from it.</li>,
    !set_up.specs && can("spec.author") && <li key="s"><Link to={`${LIST}/specs?new=1`}>Write the first specification</Link>. Samples are tested against it.</li>,
  ].filter(Boolean);
  const chart = (name: string, title: string, unit: string, series: [string, string, string][]) => <PanelChart p={{ name, kind: "stacked", title, unit, period: "last 12 months", months: true, categories: months.map((m) => String(m.month)),
    series: series.map(([label, key, tone]) => ({ name: label, tone, values: months.map((m) => Number(m[key])) })) }} />;
  return (
    <>
      {head}
      {actions.length > 0 && <div className="quick" role="group" aria-label="Quick actions">{actions.map(([, to, label]) => <Link key={to} to={to} className="btn btn-secondary">{label}</Link>)}</div>}
      {todo.length > 0 && <Banner><strong>To finish setting up</strong><ul>{todo}</ul></Banner>}

      <div className="area area-production"><h2><Icon name="factory" size={20} />Production</h2>
        <section className="figures" aria-label="Production">
          <Figure to={`${LIST}/batches?status=in_progress`} label="Batches in progress" value={c.batches_running} mark={c.batches_held > 0 ? <Chip tone="bad">{c.batches_held} on hold</Chip> : undefined} />
          <Figure to={`${LIST}/schedule`} label="Starting within 7 days" value={c.batches_next_week} note={c.batches_unplanned > 0 ? `${c.batches_unplanned} batches have no plan yet` : undefined} />
          <Figure to={`${LIST}/batches?view=late`} label="Behind the plan" value={c.batches_late} mark={mark(c.batches_late, "check")} />
          <Figure to={`${LIST}/batches?status=completed`} label="Waiting for a QA decision" value={c.batches_completed} note={c.batches_to_review > 0 ? `${c.batches_to_review} not reviewed by production` : undefined} />
          <Figure to={`${LIST}/orders?status=approved`} label="Open production orders" value={c.orders_open} note={c.orders_to_approve > 0 ? `${c.orders_to_approve} more to approve` : undefined} mark={c.orders_late > 0 ? <Chip tone="bad">{c.orders_late} late</Chip> : undefined} />
          {on("warehouse") && <a href="#short" className="figure"><span className="figure-label">Batches short of material</span><span className="figure-value">{short_count}</span>{mark(short_count, "see below", "warn")}</a>}
        </section>
        <div className="chart-grid">
          <section className="card"><div className="card-head"><h3>In progress</h3><Link to={`${LIST}/batches`}>All open batches</Link></div>
            {running.length === 0 ? <p className="hint">No batch is in progress.</p> : <DataTable quiet label="In progress" rows={running} rowKey={(r) => String(r.id)} columns={[
              { key: "b", label: "Batch", cell: (r) => <><Link to={`/production/batches/${r.id}`}>{String(r.number)}</Link><div className="hint">{r.product}</div></> },
              { key: "n", label: "Next step", cell: (r) => (r.on_hold ? <Chip tone="bad">on hold</Chip> : r.next_step ?? "every step is recorded") },
              { key: "p", label: "Steps", cell: (r) => <Progress done={Number(r.steps_done)} of={Number(r.steps_total)} /> },
              { key: "e", label: "Planned end", cell: (r) => (r.planned_end ? formatDate(r.planned_end) : "—") }]} />}</section>
          {chart("batches_decided", "Batches decided by QA", "batches", [["Released", "released", "good"], ["Rejected", "rejected", "critical"]])}
        </div>
        {on("warehouse") && <section className="card" id="short" tabIndex={-1}><h3>Batches short of material</h3><p className="hint">Released stock in the warehouse, and what is reserved for the batch, is less than the batch still needs.</p>
          {short.length === 0 ? <p>No open batch is short of material.</p> : <DataTable quiet label="Batches short of material" rows={short} rowKey={(r) => String(r.id)} columns={[{ key: "b", label: "Batch", cell: (r) => <Link to={`/production/batches/${r.id}`}>{String(r.number)}</Link> }, { key: "p", label: "Product", cell: (r) => r.product },
            { key: "m", label: "Short of", cell: (r) => (r.short as string[]).join(", ") }]} />}</section>}
      </div>

      <div className="area area-laboratory"><h2><Icon name="laboratory" size={20} />QC laboratory</h2>
        <section className="figures" aria-label="QC laboratory">
          <Figure to={`${LIST}/samples?status=testing`} label="Samples in testing" value={c.samples_testing} note={c.samples_to_receive > 0 ? `${c.samples_to_receive} not received yet` : undefined} />
          <Figure to={`${LIST}/samples?status=review`} label="Results to review" value={c.samples_to_review} />
          <Figure to={`${LIST}/samples?view=late`} label="Samples past the day needed" value={c.samples_late} mark={mark(c.samples_late, "late")} />
          <Figure to={`${LIST}/stability`} label="Stability samples to pull in 14 days" value={c.pulls_due} mark={c.pulls_overdue > 0 ? <Chip tone="bad">{c.pulls_overdue} overdue</Chip> : undefined} />
          {on("engineering") && <Figure to={`${LIST}/instruments?fit=no`} label="Instruments not fit for use" value={c.instruments_unfit} note={`of ${c.instruments}`} mark={mark(c.instruments_unfit, "do not use")} />}
          <Figure to={`${LIST}/reagents?view=${c.reagents_expired > 0 ? "expired" : "expiring"}`} label="Reagents expiring in 30 days" value={c.reagents_expiring} note={c.reagents_waiting > 0 ? `${c.reagents_waiting} to approve` : undefined} mark={c.reagents_expired > 0 ? <Chip tone="bad">{c.reagents_expired} expired</Chip> : undefined} />
          {c.samples_to_dispose > 0 && <Figure to={`${LIST}/samples?all=1&view=dispose`} label="Kept samples to dispose of" value={c.samples_to_dispose} />}
          {c.methods_overdue > 0 && <Figure to={`${LIST}/methods?view=late`} label="Method reviews overdue" value={c.methods_overdue} mark={<Chip tone="bad">review</Chip>} />}
        </section>
        <div className="chart-grid">
          <section className="card"><div className="card-head"><h3>Samples in work</h3><Link to={`${LIST}/samples`}>All open samples</Link></div>
            {samples.length === 0 ? <p className="hint">No sample is waiting for results.</p> : <DataTable quiet label="Samples in work" rows={samples} rowKey={(r) => String(r.id)} columns={[
              { key: "s", label: "Sample", cell: (r) => <><Link to={`/production/samples/${r.id}`}>{String(r.number)}</Link><div className="hint">{w(r.source_kind)} {r.source_ref}</div></> },
              { key: "p", label: "Results", cell: (r) => <Progress done={Number(r.tests_done)} of={Number(r.tests_total)} /> }, { key: "d", label: "Needed by", cell: (r) => <>{r.due_on ? formatDate(r.due_on) : "—"}{r.overdue && <Chip tone="bad">late</Chip>}</> },
              { key: "t", label: "Status", cell: (r) => <Chip tone={r.status === "review" ? "info" : "warn"}>{r.status === "review" ? "to review" : "testing"}</Chip> }]} />}</section>
          {chart("samples_reviewed", "Samples reviewed", "samples", [["Approved", "samples_approved", "good"], ["Rejected", "samples_rejected", "critical"]])}
        </div>
      </div>

      <div className="area area-shared"><h2><Icon name="quality" size={20} />What holds up both</h2>
        <section className="figures" aria-label="What holds up both">
          <Figure to={`${LIST}/oos`} label="Open OOS investigations" value={c.oos_open} mark={mark(c.oos_open, "blocks release")} />
          <Figure to={`${LIST}/oot`} label="Open out-of-trend records" value={c.oot_open} mark={mark(c.oot_open, "assess", "warn")} />
          <Figure to={`${LIST}/reports?report=corrections`} label="Corrections waiting for a decision" value={c.corrections_open} mark={mark(c.corrections_open, "decide", "warn")} />
        </section></div>
    </>
  );
}

function Progress({ done, of }: { done: number; of: number }) {
  return <span className="progress-cell"><progress max={Math.max(of, 1)} value={done} aria-label={`${done} of ${of}`} /><span>{done} of {of}</span></span>;
}

// ---- schedule --------------------------------------------------------------------------------------------------
type Schedule = { date_from: string; date_to: string; today: string; lines: Rec[]; batches: Rec[]; unplanned: Rec[] };
const STATE: Record<string, [string, "warn" | "info" | "good" | "bad" | "neutral"]> = { planned: ["not started", "neutral"], in_progress: ["in progress", "info"], completed: ["awaiting QA", "info"], released: ["released", "good"], rejected: ["rejected", "bad"] };
const batchState = (b: Rec): [string, "warn" | "info" | "good" | "bad" | "neutral"] => (b.on_hold ? ["on hold", "bad"] : b.late ? [b.status === "planned" ? "late to start" : "late to finish", "bad"] : (b.conflicts ?? []).length ? ["line double-booked", "warn"] : STATE[b.status]);
const SPANS: [string, string][] = [["14", "2 weeks"], ["28", "4 weeks"], ["84", "12 weeks"]];

export function ProductionSchedule() {
  const address = useListAddress();
  const can = useCan();
  const span = SPANS.some(([k]) => k === address.get("days")) ? Number(address.get("days")) : 28;
  const from = /^\d{4}-\d{2}-\d{2}$/.test(address.get("from")) ? address.get("from") : "";
  const query = `date_from=${from || day(num(new Date().toISOString().slice(0, 10)) - 3)}`;
  const first = query.slice(10), last = day(num(first) + span - 1);
  const data = useApi<Schedule>(`${API}/schedule?${query}&date_to=${last}`);
  const [edit, setEdit] = useState<Rec | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const s = data.data;
  const move = (days: number) => address.set({ from: day(num(first) + days) });
  const rows = useMemo(() => {
    if (!s) return [];
    const known = s.lines.map((l) => ({ ...l, list: s.batches.filter((b) => b.line_id === l.id) } as Rec));
    const without = s.batches.filter((b) => !s.lines.some((l) => l.id === b.line_id));
    return [...known, ...(without.length ? [{ id: "none", number: "No line chosen", name: "", fit: true, list: without } as Rec] : [])].filter((r) => r.list.length || r.id !== "none");
  }, [s]);
  const days = Array.from({ length: span }, (_, i) => day(num(first) + i));
  const may = can("plan.manage"), movable = (b: Rec) => may && ["planned", "in_progress"].includes(b.status);
  const actual = (b: Rec) => (b.started_on ? `${formatDate(b.started_on)} to ${b.completed_on ? formatDate(b.completed_on) : "now"}` : "not started");
  const behind = (b: Rec) => (b.completed_on && b.first_end ? num(b.completed_on) - num(b.first_end) : null);
  return (
    <>
      <PageHeader title="Production schedule" intro="Batches by line and day: the plan, what really happened below it, and where two batches want the same line."
                  actions={<Link className="btn btn-secondary" to={`${LIST}/reports?report=plan`}>Planned against actual</Link>} />
      <div className="filters">
        <SelectField label="Show" value={String(span)} onChange={(v) => address.set({ days: v })} options={SPANS.map(([value, label]) => ({ value, label }))} />
        <TextField label="From" type="date" value={first} onChange={(v) => v && address.set({ from: v })} />
        <div className="action-row"><Button onClick={() => move(-span)}>Earlier</Button><Button onClick={() => address.set({ from: "" })}>Today</Button><Button onClick={() => move(span)}>Later</Button></div>
      </div>
      {notice && <Banner tone={notice.includes("same line") ? "warning" : "success"}>{notice}</Banner>}
      <ErrorBanner error={data.error} />
      {!s ? !data.error && <Loading /> : <>
        {rows.length === 0 ? <Empty title="Nothing is planned in these days">{s.unplanned.length > 0 ? "Give the batches below a line and days." : may ? <Link to={`${LIST}/orders`}>Start from a production order</Link> : null}</Empty>
          : <div className="plan-scroll" tabIndex={0} role="region" aria-label={`Schedule from ${formatDate(first)} to ${formatDate(last)}`} aria-busy={data.loading || undefined}>
            <div className="plan" style={{ "--days": span } as React.CSSProperties}>
              <div className="plan-head" aria-hidden="true"><span className="plan-line" />{days.map((d, i) => { const x = new Date(`${d}T00:00:00Z`), wd = x.getUTCDay();
                return <span key={d} className={`plan-day${wd === 0 || wd === 6 ? " off" : ""}${d === s.today ? " now" : ""}`}>{(i === 0 || x.getUTCDate() === 1) && <b>{x.toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" })}</b>}{span <= 28 || wd === 1 ? x.getUTCDate() : ""}</span>; })}</div>
              {rows.map((r) => <Line key={r.id} readable={can("eng.read")} row={r} first={first} last={last} today={s.today} span={span} onPick={(b) => (movable(b) ? setEdit(b) : undefined)} movable={movable} />)}
            </div></div>}
        <ul className="legend plan-legend"><li><span className="swatch plan-key-plan" aria-hidden="true" />Planned days</li><li><span className="swatch plan-key-actual" aria-hidden="true" />What happened</li><li><span className="swatch plan-key-today" aria-hidden="true" />Today</li></ul>
        {s.unplanned.length > 0 && <section className="card"><h2>Not planned yet</h2>
          <DataTable quiet label="Not planned yet" rows={s.unplanned} rowKey={(b) => String(b.id)} columns={[
            { key: "b", label: "Batch", cell: (b) => <Link to={`/production/batches/${b.id}`}>{String(b.number)}</Link> }, { key: "p", label: "Product", cell: (b) => b.product }, { key: "q", label: "Quantity", cell: (b) => `${Number(b.planned_qty)} ${b.unit}` },
            { key: "o", label: "Order", cell: (b) => b.order_number ?? "—" }, ...(may ? [{ key: "do", label: "Actions", className: "actions-cell", cell: (b: Rec) => <Button onClick={() => { setNotice(null); setEdit(b); }} aria-label={`Plan ${b.number}`}>Plan</Button> }] : [])]} /></section>}
        {s.batches.length > 0 && <section className="card"><h2>Batches in these days</h2>
          <DataTable quiet label="Batches in these days" rows={s.batches} rowKey={(b) => String(b.id)} columns={[
            { key: "b", label: "Batch", sort: (b) => b.number, cell: (b) => <><Link to={`/production/batches/${b.id}`}>{String(b.number)}</Link><div className="hint">{b.product}</div></> },
            { key: "l", label: "Line", cell: (b) => s.lines.find((l) => l.id === b.line_id)?.number ?? "—" },
            { key: "p", label: "Planned", sort: (b) => b.planned_start, cell: (b) => <>{formatDate(b.planned_start)} to {formatDate(b.planned_end)}{Number(b.moved) > 0 && <div className="hint">first plan {formatDate(b.first_start)} to {formatDate(b.first_end)}</div>}</> },
            { key: "a", label: "Actual", cell: (b) => <>{actual(b)}{behind(b) !== null && <div className="hint">{behind(b)! > 0 ? `${behind(b)} days later than first planned` : "within the first plan"}</div>}</> },
            { key: "w", label: "Responsible", cell: (b) => b.assigned_to_name ?? "—" },
            { key: "s", label: "Status", cell: (b) => <>{<Chip tone={batchState(b)[1]}>{batchState(b)[0]}</Chip>}{(b.conflicts ?? []).length > 0 && <div className="hint">same line as {(b.conflicts as string[]).join(", ")}</div>}</> },
            ...(may ? [{ key: "do", label: "Actions", className: "actions-cell", cell: (b: Rec) => (movable(b) ? <Button onClick={() => { setNotice(null); setEdit(b); }} aria-label={`Move ${b.number}`}>Move</Button> : null) }] : [])]} /></section>}
      </>}
      {edit && <PlanDialog batch={edit} onClose={() => setEdit(null)} onSaved={async (text) => { setEdit(null); await data.reload(); setNotice(text); }} />}
    </>
  );
}

function Line({ readable, row, first, last, today, span, onPick, movable }: { readable: boolean; row: Rec; first: string; last: string; today: string; span: number; onPick: (b: Rec) => void; movable: (b: Rec) => boolean }) {
  // batches that overlap on one line go below each other
  const lanes: string[] = [];
  const placed = (row.list as Rec[]).map((b) => {
    const end = b.completed_on && b.completed_on > b.planned_end ? b.completed_on : b.planned_end;
    let lane = lanes.findIndex((busy) => busy < b.planned_start);
    if (lane < 0) { lane = lanes.length; lanes.push(end); } else lanes[lane] = end;
    return { b, lane };
  });
  const cut = (a: string, z: string) => { const x = Math.max(num(a), num(first)) - num(first), y = Math.min(num(z), num(last)) - num(first); return y < x ? null : { gridColumn: `${x + 1} / ${y + 2}` }; };
  const now = num(today) - num(first);
  return (
    <div className="plan-row">
      <div className="plan-line"><strong>{row.id === "none" || !readable ? row.number : <Link to={`/engineering/assets/${row.id}`}>{row.number}</Link>}</strong><span className="hint">{row.name}</span>
        {row.fit === false && <Chip tone="bad">not fit for use</Chip>}{Number(row.work_open) > 0 && <Chip tone="warn">{row.work_open} work orders open</Chip>}</div>
      <div className="plan-track" style={{ gridTemplateColumns: `repeat(${span}, 1fr)` }}>
        {now >= 0 && now < span && <span className="plan-now" style={{ gridColumn: now + 1, gridRow: `1 / span ${Math.max(lanes.length, 1) * 2}` }} aria-hidden="true" />}
        {placed.map(({ b, lane }) => {
          const plan = cut(b.planned_start, b.planned_end), did = b.started_on ? cut(b.started_on, b.completed_on ?? today) : null, [word, tone] = batchState(b);
          const label = `${b.number}, ${b.product}, ${formatDate(b.planned_start)} to ${formatDate(b.planned_end)}, ${word}${movable(b) ? ": change the plan" : ""}`;
          const inside = <><b>{b.number}</b><span>{word}</span></>;
          return [plan && (movable(b) ? <button key={b.id} type="button" className={`plan-bar bar-${tone}`} style={{ ...plan, gridRow: lane * 2 + 1 }} title={label} aria-label={label} onClick={() => onPick(b)}>{inside}</button>
            : <Link key={b.id} to={`/production/batches/${b.id}`} className={`plan-bar bar-${tone}`} style={{ ...plan, gridRow: lane * 2 + 1 }} title={label} aria-label={label}>{inside}</Link>),
            did && <span key={`${b.id}-a`} className="plan-actual" style={{ ...did, gridRow: lane * 2 + 2 }} title={`${b.number}: ${formatDate(b.started_on)} to ${b.completed_on ? formatDate(b.completed_on) : "now"}`} />];
        })}
      </div>
    </div>
  );
}

function PlanDialog({ batch: b, onClose, onSaved }: { batch: Rec; onClose: () => void; onSaved: (text: string) => Promise<void> }) {
  const lines = useApi<Rec[]>(`${API}/lookups/lines`);
  const people = useApi<Rec[]>("/api/v1/people-directory");
  const [v, setV] = useState({ planned_start: b.planned_start ?? "", planned_end: b.planned_end ?? "", line_id: b.line_id ?? "", assigned_to: b.assigned_to ?? "", reason: "" });
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const fields = (error?.details?.fields as Record<string, string> | undefined) ?? {};
  const planned = !!b.planned_start;
  const save = async () => {
    setError(null); setBusy(true);
    try {
      const out = await api.post<{ conflicts: string[] }>(`${API}/batches/${b.id}/plan`, { ...Object.fromEntries(Object.entries(v).map(([k, x]) => [k, x || null])), row_version: b.row_version });
      await onSaved(out.conflicts.length ? `${b.number} is planned, on the same line and days as ${out.conflicts.join(", ")}.` : `${b.number} is planned.`);
    } catch (e) { setError(e as ApiError); setBusy(false); }
  };
  return (
    <Dialog open title={`${planned ? "Move" : "Plan"} ${b.number}`} onClose={onClose} footer={<><Link className="btn btn-secondary" to={`/production/batches/${b.id}`}>Open the batch</Link><Button onClick={onClose}>Cancel</Button>
      <Button variant="primary" busy={busy} disabled={!v.planned_start || !v.planned_end || (planned && v.reason.trim().length < 3)} onClick={() => void save()}>Save</Button></>}>
      <ErrorBanner error={error} /><p>{b.product}, {Number(b.planned_qty)} {b.unit}.{planned && " The first plan stays on record next to what really happened."}</p>
      <div className="two-col">
        <TextField label="First day" type="date" value={v.planned_start} onChange={(x) => setV({ ...v, planned_start: x, planned_end: v.planned_end && v.planned_end >= x ? v.planned_end : x })} error={fields.planned_start} />
        <TextField label="Last day" type="date" value={v.planned_end} onChange={(x) => setV({ ...v, planned_end: x })} error={fields.planned_end} />
        <SelectField label="Line or room (optional)" find value={v.line_id} onChange={(x) => setV({ ...v, line_id: x })} error={fields.line_id} options={[{ value: "", label: "None" }, ...(lines.data ?? []).map((l) => ({ value: String(l.id), label: String(l.label) }))]} />
        <SelectField label="Responsible (optional)" find value={v.assigned_to} onChange={(x) => setV({ ...v, assigned_to: x })} error={fields.assigned_to} options={[{ value: "", label: "None" }, ...(people.data ?? []).map((p) => ({ value: String(p.id), label: String(p.full_name) }))]} />
      </div>
      {planned && <TextArea label="Why the plan changes" value={v.reason} onChange={(x) => setV({ ...v, reason: x })} error={fields.reason} />}
    </Dialog>
  );
}

// ---- stability schedule -------------------------------------------------------------------------------------------------
type Pulls = { date_from: string; date_to: string; pulls: Rec[] };
export function StabilitySchedule() {
  const address = useListAddress();
  const data = useApi<Pulls>(`${API}/stability-schedule`);
  const show = address.get("show") || "todo", condition = address.get("condition");
  const all = data.data?.pulls ?? [];
  const soon = new Date(Date.now() + 14 * 86400000).toISOString().slice(0, 10);
  const word = (r: Rec): [string, "bad" | "warn" | "neutral" | "good" | "info"] => (r.sample_id ? (["approved", "rejected"].includes(r.sample_status) ? [`results ${r.sample_status}`, r.sample_status === "approved" ? "good" : "bad"] : ["in the laboratory", "info"])
    : r.overdue ? ["overdue", "bad"] : r.due_date <= soon ? ["due soon", "warn"] : ["to come", "neutral"]);
  const rows = all.filter((r) => (show === "all" || !r.sample_id) && (!condition || r.condition === condition));
  const name = (c: unknown) => CONDITIONS.find(([k]) => k === c)?.[1] ?? w(c);
  return (
    <>
      <PageHeader title="Stability schedule" intro="The time points of every running study for the next six months, and anything overdue. Pull the sample from its study."
                  actions={<Link className="btn btn-secondary" to={`${LIST}/studies`}>All studies</Link>} />
      <ErrorBanner error={data.error} />
      {!data.data ? !data.error && <Loading /> : <>
        <div className="filters"><SelectField label="Show" value={show} onChange={(v) => address.set({ show: v })} options={[{ value: "todo", label: "Still to pull" }, { value: "all", label: "Pulled ones too" }]} />
          <SelectField label="Storage condition" value={condition} onChange={(v) => address.set({ condition: v })} options={[{ value: "", label: "All" }, ...[...new Set(all.map((r) => String(r.condition)))].map((c) => ({ value: c, label: name(c) }))]} /></div>
        {rows.length === 0 ? <Empty title="No time points to show">{all.length === 0 ? "Time points appear here once a stability protocol is approved." : null}</Empty>
          : <DataTable label="Stability schedule" rows={rows} rowKey={(r) => String(r.id)} rowClass={(r) => (r.overdue ? "row-late" : undefined)} columns={[
              { key: "d", label: "Due", className: "col-date", sort: (r) => r.due_date, cell: (r) => formatDate(r.due_date) }, { key: "s", label: "Study", className: "col-id", sort: (r) => r.study_number, cell: (r) => <Link to={`/production/studies/${r.study_id}`}>{String(r.study_number)}</Link> },
              { key: "p", label: "Product", sort: (r) => r.product, cell: (r) => <>{r.product}<div className="hint">{r.batch_ref}, {w(r.study_type)}</div></> }, { key: "c", label: "Condition", sort: (r) => r.condition, cell: (r) => name(r.condition) },
              { key: "m", label: "Month", sort: (r) => Number(r.month), cell: (r) => r.month }, { key: "a", label: "Sample", cell: (r) => (r.sample_id ? <Link to={`/production/samples/${r.sample_id}`}>{String(r.sample_number)}</Link> : "—") },
              { key: "w", label: "Status", sort: (r) => word(r)[0], cell: (r) => <Chip tone={word(r)[1]}>{word(r)[0]}</Chip> }]} />}
      </>}
    </>
  );
}

// ---- instruments ------------------------------------------------------------------------------------------------------------
export function Instruments() {
  const address = useListAddress();
  const { me } = useSession();
  const can = useCan();
  const on = me.modules.some((m) => m.code === "engineering");
  const data = useApi<Rec[]>(on ? `${API}/instruments` : null);
  const fit = address.get("fit");
  const rows = (data.data ?? []).filter((r) => !fit || r.fit === (fit === "yes"));
  return (
    <>
      <PageHeader title="Laboratory instruments" intro="The instruments of the engineering register, with their calibration and qualification as engineering keeps them. A result cannot name one that is not fit for use." />
      {!on ? <Empty title="The engineering module is off">Instruments, their calibration and qualification are kept there. A company administrator can switch it on.</Empty> : <>
        <ErrorBanner error={data.error} />
        {!data.data ? !data.error && <Loading /> : data.data.length === 0 ? <Empty title="No instruments are registered">Register them in engineering as assets of the kind instrument.</Empty> : <>
          <div className="filters"><SelectField label="Fit for use" value={fit} onChange={(v) => address.set({ fit: v })} options={[{ value: "", label: "All" }, { value: "yes", label: "Fit" }, { value: "no", label: "Not fit" }]} /></div>
          {rows.length === 0 ? <Empty title="No instruments match this filter"><Button onClick={() => address.set({ fit: "" })}>Clear the filter</Button></Empty>
            : <DataTable label="Laboratory instruments" rows={rows} rowKey={(r) => String(r.id)} rowClass={(r) => (r.fit ? undefined : "row-late")} columns={[
                { key: "n", label: "Instrument", className: "col-title", sort: (r) => r.number, cell: (r) => <>{can("eng.read") ? <Link to={`/engineering/assets/${r.id}`}>{String(r.number)}</Link> : String(r.number)}<div className="hint">{r.name}{r.manufacturer ? `, ${r.manufacturer} ${r.model ?? ""}` : ""}</div></> },
                { key: "l", label: "Location", sort: (r) => r.location, cell: (r) => r.location }, { key: "f", label: "Fit for use", sort: (r) => Number(r.fit), cell: (r) => <Chip tone={r.fit ? "good" : "bad"}>{r.fit ? "fit for use" : "do not use"}</Chip> },
                { key: "c", label: "Calibration due", className: "col-date", sort: (r) => r.calibration_due, cell: (r) => (r.calibration_due ? formatDate(r.calibration_due) : "—") }, { key: "q", label: "Qualification", cell: (r) => w(r.qualification) || "—" },
                { key: "u", label: "Results in 30 days", sort: (r) => Number(r.results_30), cell: (r) => r.results_30 }, { key: "t", label: "Last used", cell: (r) => (r.last_used ? formatDateTime(r.last_used, me.tenant.time_zone) : "—") }]} />}</>}
      </>}
    </>
  );
}

// ---- reports, procedures and settings ---------------------------------------------------------------------------------------------
export const ProductionReports = () => <ReportsPage apiBase={API} first="batches" title="Production and laboratory reports" />;

const SUBJECTS: [string, string][] = [["planning", "Planning"], ["manufacturing", "Manufacturing"], ["packaging", "Packaging"], ["in_process_control", "In-process control"], ["sampling", "Sampling"], ["testing", "Testing"], ["oos", "Out of specification results"],
  ["reagents", "Reagents and standards"], ["stability", "Stability"]];
type Setting = { row_version: number; require_production_review: boolean; require_sample_receipt: boolean; require_result_instrument: boolean };
const RULES: [Exclude<keyof Setting, "row_version">, string, string][] = [
  ["require_production_review", "A batch is released only after production has reviewed its record", "The reviewer is not the person who completed the batch, and QA still decides."],
  ["require_sample_receipt", "Results are entered only for samples the laboratory has received", "Stability samples are received when they are pulled."],
  ["require_result_instrument", "Every measured result names its instrument", "Needs the engineering module, where instruments are kept."]];

export function ProductionSettings() {
  const can = useCan();
  const data = useApi<Setting>(`${API}/settings`);
  const [edit, setEdit] = useState<(Setting & { reason: string }) | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [saved, setSaved] = useState(false);
  const s = data.data;
  const save = async () => { setError(null); try { await api.post(`${API}/settings`, edit); setEdit(null); setSaved(true); await data.reload(); } catch (e) { setError(e as ApiError); } };
  return (
    <ProceduresPage apiBase={API} subjects={SUBJECTS} may="production.settings" title="Procedures and settings" intro="The controlled procedures for production and the laboratory, in the version now in force, and the rules the company has chosen.">
      <section className="card"><div className="card-head"><h2>Rules</h2>{s && can("production.settings") && <Button onClick={() => { setSaved(false); setError(null); setEdit({ ...s, reason: "" }); }}>Change</Button>}</div>
        {saved && <Banner tone="success">Settings saved.</Banner>}
        <ErrorBanner error={data.error} />
        {!s ? !data.error && <Loading /> : <dl className="facts facts-long">{RULES.flatMap(([k, label]) => [<dt key={k}>{label}</dt>, <dd key={`${k}-v`}>{s[k] ? "Yes" : "No"}</dd>])}</dl>}
        <Dialog open={edit !== null} title="Change the rules" onClose={() => setEdit(null)} footer={<><Button onClick={() => setEdit(null)}>Cancel</Button><Button variant="primary" disabled={(edit?.reason ?? "").trim().length < 3} onClick={() => void save()}>Save</Button></>}>
          <ErrorBanner error={error} />
          {edit && <>{RULES.map(([k, label, hint]) => <Checkbox key={k} label={label} hint={hint} checked={edit[k]} onChange={(v) => setEdit({ ...edit, [k]: v })} />)}<TextArea label="Reason" value={edit.reason} onChange={(v) => setEdit({ ...edit, reason: v })} /></>}</Dialog>
      </section>
    </ProceduresPage>
  );
}
