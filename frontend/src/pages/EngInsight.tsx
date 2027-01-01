// The engineering pages that are not lists of one kind of record: overview, calendar, work board and utilities. Every
// figure is counted by the server from the records and opens the records behind it.
import type React from "react";
import { CalendarPage } from "../components/CalendarPage";
import { DataTable } from "../components/DataTable";
import { ProceduresPage, ReportsPage, ScanPage, openRecord } from "../components/ModuleTools";
import { PanelChart } from "../components/PanelChart";
import { useListAddress } from "../components/RecordFilters";
import { Banner, Chip, Empty, ErrorBanner, Loading, PageHeader, SelectField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { ConditionChip, Criticality, LEVEL, SOURCE, words, wordsOf } from "../lib/engWords";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { Figure } from "./Home";
import type { Rec } from "./qualitySpecs";

const API = "/api/v1/engineering", LIST = "/modules/engineering";
const n = (v: unknown) => (v === null || v === undefined ? "" : String(Number(v)));
const w = (s: unknown) => String(s ?? "").replace(/_/g, " ");

// ---- overview -----------------------------------------------------------------------------------------------------
type Item = { kind: string; record: string; id: string; ref: string; title: string; on_date: string; late: boolean };
type Overview = { counts: Record<string, number>; attention: Rec[]; next: Item[]; next_total: number; months: Rec[] };
type Tile = [show: boolean, to: string, label: string, value: number, late?: number, lateWord?: string, lateTo?: string, note?: string];

export function EngineeringOverview() {
  const can = useCan();
  const { me } = useSession();
  const data = useApi<Overview>(`${API}/overview`);
  const any = (...ps: string[]) => ps.some(can);
  const head = <PageHeader title="Engineering overview" intro="Whether equipment, utilities and rooms may be used, and what is open, counted from the records at this moment. Each figure opens the records behind it." />;
  if (data.error) return <>{head}<ErrorBanner error={data.error} /></>;
  if (!data.data) return <>{head}<Loading /></>;
  const { counts: c, attention, next, next_total, months } = data.data;
  const quick = ([
    [can("maintenance.request"), `${LIST}/work_orders?new=1`, "Report a breakdown or request work"], [can("calibration.perform"), `${LIST}/calibrations?new=1`, "Record a calibration"],
    [can("cleaning.record"), `${LIST}/cleanings?new=1`, "Record cleaning"], [can("deviation.report") && me.modules.some((m) => m.code === "quality"), "/modules/quality?new=1", "Report a deviation"], [true, `${LIST}/scan`, "Scan a code"],
  ] as const).filter(([show]) => show);
  const manage = can("asset.manage");
  const todo = [
    manage && c.areas === 0 && <li key="a"><Link to={`${LIST}/areas?new=1`}>Register the sites, buildings and rooms</Link>, so that each room shows its assets and readings.</li>,
    manage && c.areas > 0 && c.no_area > 0 && <li key="n"><Link to={`${LIST}/assets?view=no_area`}>{c.no_area} {c.no_area === 1 ? "asset has" : "assets have"} no registered area</Link>.</li>,
    manage && c.not_rated > 0 && <li key="r"><Link to={`${LIST}/assets?view=not_rated`}>{c.not_rated} GMP-critical {c.not_rated === 1 ? "asset has" : "assets have"} no criticality rating</Link>, which decides what is repaired first.</li>,
    manage && c.standards === 0 && c.calibrated > 0 && <li key="s"><Link to={`${LIST}/standards?new=1`}>Register the reference standards with their certificates</Link>, so that a calibration names a standard that was valid that day.</li>,
  ].filter(Boolean);
  const state: Tile[] = [
    [true, `${LIST}/assets?f_fit_for_use=false`, "Assets not fit for use", c.not_fit, c.critical_not_fit, "GMP-critical", `${LIST}/assets?f_fit_for_use=false`, `of ${c.assets} assets`],
    [true, `${LIST}/assets?view=under_maintenance`, "Under maintenance", c.under_maintenance],
    [true, `${LIST}/assets?f_condition=awaiting_release`, "Awaiting release", c.awaiting_release, undefined, undefined, undefined, "work done, not verified"],
    [true, `${LIST}/utilities`, "Utilities not fit", c.utilities_not_fit, undefined, undefined, undefined, `of ${c.utilities} utilities`],
    [true, c.calibration_overdue ? `${LIST}/assets?view=late` : `${LIST}/assets?view=calibration_soon`, "Calibration due in 30 days", c.calibration_soon, c.calibration_overdue, "overdue", `${LIST}/assets?view=late`, `of ${c.calibrated} calibrated assets`],
    [true, `${LIST}/assets?view=not_qualified`, "GMP-critical assets not qualified", c.not_qualified, undefined, undefined, undefined, c.qualification_soon ? `${c.qualification_soon} more due soon` : undefined],
    [true, `${LIST}/points?view=excursion`, "Monitoring excursions open", c.excursions, c.excursions_late, "waiting over 2 days", `${LIST}/points?view=excursion`],
  ];
  const work: Tile[] = [
    [true, `${LIST}/board`, "Open work orders", c.work_open, c.work_overdue, "overdue", `${LIST}/work_orders?view=late`, Number(c.backlog_hours) ? `${n(c.backlog_hours)} planned hours` : undefined],
    [true, `${LIST}/work_orders?view=breakdowns`, "Breakdowns open", c.breakdowns],
    [any("maintenance.plan", "maintenance.verify", "asset.manage"), `${LIST}/work_orders?f_stage=to_plan`, "Work to plan", c.work_to_plan],
    [true, `${LIST}/work_orders?f_stage=on_hold`, "Work on hold", c.on_hold],
    [any("maintenance.verify", "maintenance.plan", "maintenance.perform"), `${LIST}/work_orders?status=done`, "Work to verify", c.work_to_verify],
    [true, `${LIST}/assets?view=maintenance_overdue`, "Maintenance plans due in 14 days", c.maintenance_soon, c.maintenance_overdue, "overdue", `${LIST}/assets?view=maintenance_overdue`],
    [true, `${LIST}/permits`, "Permits to work open", c.permits_open, c.permits_over, "time is over", `${LIST}/permits?view=late`],
  ];
  const checks: Tile[] = [
    [any("calibration.review", "calibration.perform"), `${LIST}/calibrations?status=recorded`, "Calibrations to review", c.calibrations_to_review],
    [any("qualification.manage", "qualification.approve"), `${LIST}/qualifications?status=draft`, "Qualifications to approve", c.qualifications_to_approve],
    [any("qualification.manage", "qualification.approve", "asset.manage"), `${LIST}/impacts?status=open`, "Impact assessments to write", c.impacts_to_assess, c.impacts_late, "over 5 days", `${LIST}/impacts?view=late`],
    [any("qualification.manage", "qualification.approve"), `${LIST}/impacts?status=assessed`, "Impact assessments to close", c.impacts_to_close],
    [any("calibration.review", "asset.manage"), `${LIST}/standards?view=expiring`, "Standards whose certificate ends in 30 days", c.standards_expiring],
    [any("cleaning.record", "cleaning.verify", "asset.manage"), `${LIST}/assets?view=cleaning_overdue`, "Cleaning overdue", c.cleaning_overdue],
    [any("cleaning.verify", "cleaning.record"), `${LIST}/cleanings?status=done`, "Cleaning to check", c.cleanings_to_check],
    [any("em.record", "em.manage", "em.assess"), `${LIST}/points?view=late`, "Monitoring readings due", c.points_due],
    [any("em.record", "em.manage"), `${LIST}/stations?view=late`, "Pest control checks overdue", c.pest_overdue],
    [any("waste.manage", "asset.manage"), `${LIST}/waste?status=stored`, "Waste to hand over", c.waste_stored, c.certificates_late, "certificates missing", `${LIST}/waste?view=late`],
  ];
  const tiles = (label: string, list: Tile[]) => {
    const seen = list.filter(([show]) => show);
    return seen.length > 0 && <><h2>{label}</h2><section className="figures" aria-label={label}>{seen.map(([, to, name, value, late, lateWord, lateTo, note]) =>
      <Figure key={name} to={late ? lateTo! : to} label={name} value={value} note={note} mark={late ? <Chip tone="bad">{`${late} ${lateWord}`}</Chip> : undefined} />)}</section></>;
  };
  return (
    <>
      {head}
      <div className="quick" role="group" aria-label="Quick actions">{quick.map(([, to, label]) => <Link key={to} to={to} className="btn btn-secondary">{label}</Link>)}</div>
      {c.assets === 0 ? <Empty title="No assets yet">{manage ? <Link to={`${LIST}/assets?new=1`}>Register the first asset</Link> : "The asset manager registers the equipment, utilities and rooms."}</Empty> : <>
        {todo.length > 0 && <Banner><strong>To complete the register</strong><ul>{todo}</ul></Banner>}
        {tiles("May it be used?", state)}{tiles("Maintenance", work)}{tiles("To review and check", checks)}
        <div className="chart-grid">
          <div>
          <section className="card"><div className="card-head"><h2>Look at these first</h2><Link to={`${LIST}/assets?f_fit_for_use=false`}>All not fit for use</Link></div>
            {attention.length === 0 ? <p className="hint">Every asset is fit for use.</p>
              : <DataTable quiet label="Look at these first" rows={attention} rowKey={(r) => String(r.id)} columns={[
                  { key: "a", label: "Asset", cell: (r) => <>{openRecord("assets", r.id, r.number)}<div className="hint">{r.name}</div></> }, { key: "w", label: "Why not", cell: (r) => words(r.blocks, "blocks") },
                  { key: "c", label: "Criticality", cell: (r) => <Criticality value={r.criticality} /> }]} />}</section>
          <PanelChart p={{ name: "engineering_months", kind: "grouped", title: "Work orders by month", unit: "work orders", period: "last 12 months", note: "Breakdowns are counted in the month they happened", months: true,
            categories: months.map((m) => String(m.month)), series: [["Raised", "raised"], ["Finished", "finished"], ["Breakdowns", "breakdowns"]].map(([name, key]) => ({ name, values: months.map((m) => Number(m[key])) })) }} />
          </div>
          <section className="card"><div className="card-head"><h2>Next 14 days</h2><Link to={`${LIST}/calendar`}>Calendar</Link></div>
            {next.length === 0 ? <p className="hint">Nothing is planned.</p>
              : <DataTable quiet label="Next 14 days" rows={next} rowKey={(r) => `${r.kind}-${r.id}-${r.title}`} columns={[
                  { key: "d", label: "Day", cell: (r) => formatDate(r.on_date) }, { key: "t", label: "What", cell: (r) => <>{openRecord(r.record, r.id, r.ref)}<div className="hint">{r.title}</div></> }, { key: "k", label: "Kind", cell: (r) => KIND[r.kind] ?? w(r.kind) }]} />}
            {next_total > next.length && <p className="hint">{next_total - next.length} more in the calendar.</p>}</section>
        </div></>}
    </>
  );
}

// ---- calendar ---------------------------------------------------------------------------------------------------------------
const KIND: Record<string, string> = { calibration: "Calibration", qualification: "Requalification", maintenance: "Maintenance", inspection: "Inspection", work: "Work order", cleaning: "Cleaning", monitoring: "Monitoring",
  pest: "Pest control", standard: "Certificate", warranty: "Warranty", replacement: "Replacement" };
export const EngineeringCalendar = () => <CalendarPage apiBase={API} kinds={KIND} title="Engineering calendar"
  intro="What the plans, intervals and certificates ask for, day by day, and work orders on the day they are planned. Change a date on the record itself." />;

// ---- board --------------------------------------------------------------------------------------------------------------------
const STAGES: [string, string, string][] = [["to_plan", "To plan", "Waiting for a planner"], ["planned", "Planned", "Waiting for the technician"], ["in_progress", "In progress", "Being worked on"], ["on_hold", "On hold", "Waiting for something"],
  ["done", "To verify", "Waiting for someone other than the technician"]];

/** Where the open work stands. A card moves when the step is taken on the record, with its checks and signature, never by dragging. */
export function WorkBoard() {
  const address = useListAddress();
  const { me } = useSession();
  const data = useApi<Rec[]>(`${API}/work_orders?open_only=true`);
  const who = address.get("who"), all = data.data ?? [];
  const names = [...new Set(all.map((r) => r.assigned_to_name).filter(Boolean))].sort() as string[];
  const rows = all.filter((r) => !who || (who === "none" ? !r.assigned_to_name : who === "me" ? r.assigned_to === me.user.id : r.assigned_to_name === who));
  return (
    <>
      <PageHeader title="Work board" intro="Every open work order by where it stands. Open one to take its next step." actions={<Link className="btn btn-secondary" to={`${LIST}/work_orders`}>As a list</Link>} />
      <ErrorBanner error={data.error} />
      {!data.data ? !data.error && <Loading /> : all.length === 0 ? <Empty title="No open work" /> : <>
        <div className="filters"><SelectField label="Technician" value={who} onChange={(v) => address.set({ who: v })} options={[{ value: "", label: "Everyone" }, { value: "me", label: "Me" }, { value: "none", label: "No one yet" }, ...names.map((x) => ({ value: x, label: x }))]} /></div>
        <div className="board">{STAGES.map(([stage, label, hint]) => {
          const cards = rows.filter((r) => r.stage === stage);
          return <section key={stage} aria-labelledby={`b-${stage}`}><h2 id={`b-${stage}`}>{label} <span className="count">{cards.length}</span></h2><p className="hint">{hint}</p>
            {cards.length === 0 ? <p className="hint">None.</p> : <ul className="plain">{cards.map((r) => <li key={r.id} className={r.overdue ? "board-late" : undefined}>
              <Link to={`/engineering/work_orders/${r.id}`}>{r.number}</Link> <span className="hint">{w(r.kind)}</span>
              <div><strong>{r.asset_number}</strong> {r.asset_name}</div><div className="board-what">{r.description}</div>
              <div className="chips">{["urgent", "high"].includes(r.priority) && <Chip tone={r.priority === "urgent" ? "bad" : "warn"}>{r.priority}</Chip>}{r.gmp_critical && <Chip tone="neutral">GMP-critical</Chip>}{r.overdue && <Chip tone="bad">overdue</Chip>}{r.permit_needed && <Chip tone="info">permit</Chip>}</div>
              <div className="hint">{r.assigned_to_name ?? "no technician"}{(r.due_on || r.planned_on) && ` · due ${formatDate(r.due_on ?? r.planned_on)}`}{stage === "on_hold" && r.hold_reason && ` · ${r.hold_reason}`}</div></li>)}</ul>}</section>;
        })}</div></>}
    </>
  );
}

// ---- utilities -------------------------------------------------------------------------------------------------------------------
function Readings({ label, points }: { label: string; points: Rec[] }) {
  const { me } = useSession();
  const limits = (p: Rec) => (p.action_low !== null && p.action_high !== null ? `${n(p.action_low)} to ${n(p.action_high)}` : p.action_high !== null ? `at most ${n(p.action_high)}` : p.action_low !== null ? `at least ${n(p.action_low)}` : "");
  return <DataTable quiet label={label} rows={points} rowKey={(p) => String(p.id)} columns={[
    { key: "p", label: "Point", cell: (p) => <>{openRecord("points", p.id, p.number)}<div className="hint">{p.name}</div></> },
    { key: "v", label: "Latest reading", cell: (p) => (p.sampled_at ? <>{n(p.value)} {p.unit} <span className={`chip chip-${LEVEL[p.level]?.[1]}`}>{LEVEL[p.level]?.[0]}</span></> : "no reading yet") },
    { key: "l", label: "Action limits", cell: (p) => limits(p) || "—" },
    { key: "t", label: "Taken", cell: (p) => <>{p.sampled_at ? formatDateTime(p.sampled_at, me.tenant.time_zone) : "—"}{p.overdue && <span className="chip chip-warn">reading due</span>}{p.sampled_at && <div className="hint">{SOURCE[p.source] ?? w(p.source)}</div>}</> },
    { key: "e", label: "Open excursions", cell: (p) => (Number(p.open_excursions) ? <Chip tone="bad">{String(p.open_excursions)}</Chip> : "none") }]} />;
}

export function Utilities() {
  const data = useApi<{ utilities: Rec[]; other_points: Rec[] }>(`${API}/utilities`);
  const d = data.data;
  return (
    <>
      <PageHeader title="Utilities" intro="Water, air, steam, gases and power, with their latest readings. The readings are entered by hand or imported from a file; this is not a live feed from the plant."
                  actions={<Link className="btn btn-secondary" to={`${LIST}/assets?f_kind=utility`}>In the asset register</Link>} />
      <ErrorBanner error={data.error} />
      {!d ? !data.error && <Loading /> : <>
        {d.utilities.length === 0 && <Empty title="No utilities yet">Register them as assets of the kind “Utility”, and link their monitoring points to them.</Empty>}
        {d.utilities.map((u) => <section key={u.id} className="card"><div className="card-head"><h2>{openRecord("assets", u.id, u.number)} {u.name}</h2><ConditionChip code={u.condition} /></div>
          <p className="hint util-line">{u.location}{u.gmp_critical ? " · GMP-critical" : ""}{u.blocks?.length ? ` · ${words(u.blocks, "blocks")}` : u.warnings?.length ? ` · ${words(u.warnings, "warnings")}` : ""}</p>
          {u.points.length === 0 ? <p>No monitoring point is linked to it.</p> : <Readings label={`Readings of ${u.number}`} points={u.points} />}</section>)}
        {d.other_points.length > 0 && <section className="card"><h2>Utility points without a utility</h2><p className="hint">Open a point and choose “Change place” to link it.</p><Readings label="Utility points without a utility" points={d.other_points} /></section>}</>}
    </>
  );
}

// ---- reports, scanning, procedures ----------------------------------------------------------------------------------------------------
const HEADINGS: Record<string, string> = { gmp_critical: "GMP-critical", not_fit_because: "Not fit because", every_days: "Every (days)", times_out_of_tolerance: "Times out of tolerance", gmp_impact: "Affects GMP", too_few: "Too few", excursion: "State", value: "Reading",
  chance_in_30_days_pct: "Chance of a breakdown in 30 days (%)", mtbf_days: "Days between breakdowns", mtbf_low_days: "At least (90 % range)", mtbf_high_days: "At most (90 % range)", sampled_at: "Taken", source: "How recorded", every_hours: "Every (hours)", hours_late: "Hours late",
  previous: "Cleaned", next: "Cleaned next", deviation_ref: "Deviation", plans_without_hours: "Plans without hours", done_late: "Done late", returned_now: "Returned to do again", days_to_assess: "Days to assess" };
const CELLS: Record<string, (v: unknown) => React.ReactNode> = { not_fit_because: (v) => wordsOf(String(v)), criticality: (v) => <Criticality value={String(v)} />, qualification: w, priority: w, excursion: w, zone: w, category: w, cleaning_type: w, source: (v) => SOURCE[String(v)] ?? w(v),
  level: (v) => <Chip tone={LEVEL[String(v)]?.[1]}>{LEVEL[String(v)]?.[0] ?? w(v)}</Chip> };
export const EngineeringReports = () => <ReportsPage apiBase={API} first="assets" headings={HEADINGS} cell={(k, v) => (typeof v === "string" ? CELLS[k]?.(v) : k === "too_few" && v ? <Chip tone="bad">Yes</Chip> : undefined)} />;

export function EngineeringScan() {
  const can = useCan();
  return <ScanPage apiBase={API} intro="Scan the label on an asset with a handheld reader, or type its number or serial number. Work orders, monitoring points, areas, standards, permits and waste are found too."
    actions={(f) => (f.kind === "assets" && can("maintenance.request") ? <> <Link className="btn btn-secondary" to={`${LIST}/work_orders?new=1&p_asset_number=${encodeURIComponent(f.number)}`}>Report a breakdown</Link></> : null)} />;
}

const SUBJECTS: [string, string][] = [["maintenance", "Maintenance"], ["calibration", "Calibration"], ["qualification", "Qualification"], ["monitoring", "Environmental and utility monitoring"], ["cleaning", "Cleaning"], ["pest", "Pest control"], ["waste", "Waste"], ["permits", "Permits to work"]];
export const EngineeringProcedures = () => <ProceduresPage apiBase={API} subjects={SUBJECTS} may="asset.manage" title="Engineering procedures"
  intro="The controlled procedures for engineering work. They stay in document management and open here in the version now in force. Procedures and drawings of one asset are linked on the asset." />;
