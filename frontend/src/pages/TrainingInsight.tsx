// The training pages that show where people stand: overview, the two matrices, calendar and reports. Every percentage is
// counted by the server from one list, what each person must hold, and opens the people behind it.
import { useState } from "react";
import type React from "react";
import { CalendarPage, type CalendarItem } from "../components/CalendarPage";
import { DataTable } from "../components/DataTable";
import { ReportsPage, openRecord } from "../components/ModuleTools";
import { PanelChart } from "../components/PanelChart";
import { useListAddress } from "../components/RecordFilters";
import { Button, Chip, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { Link } from "../lib/router";
import { useCan } from "../lib/session";
import { CATEGORY, HELD, LATE, MAY, MayChip, STATE, StateChip, mayWork, share, because } from "../lib/trainingWords";
import { useApi } from "../lib/useApi";
import { Figure } from "./Home";
import type { Rec } from "./qualitySpecs";

const API = "/api/v1/training-records", LIST = "/modules/training";
const w = (s: unknown) => String(s ?? "").replace(/_/g, " ");

// ---- overview ----------------------------------------------------------------------------------------------------------------
type Sum = { required: number; held: number; late: number; open: number; pct: number | null };
type Group = Sum & { name: string | null; people: number };
type Overview = { total: Sum; counts: Record<string, number>; states: Record<string, number>; due_soon: number; authorisations: { held: number; ending: number; stopped: number; to_authorise: number; missing: number };
  departments: Group[]; sites: Group[]; jobs: Group[]; programmes: Group[]; categories: Group[]; people: (Group & { user_id: string })[]; attention: Rec[]; next: CalendarItem[]; next_total: number; months: Rec[] };
const BY = { departments: ["Department", "department"], programmes: ["Programme", "programme"], jobs: ["Job title", "job"], categories: ["Topic", "topic"], sites: ["Site", "site"] } as const;
const KINDS: Record<string, string> = { session: "Session", due: "Training due", authorisation: "Authorisation ends", qualification: "Qualification ends", effectiveness: "Effect to check" };

export function TrainingOverview() {
  const can = useCan();
  const address = useListAddress();
  const data = useApi<Overview>(`${API}/overview`);
  const head = <PageHeader title="Training overview" intro="Whether people hold the training their work needs and may do it, counted from the records at this moment. Each figure opens the people or records behind it." />;
  if (data.error) return <>{head}<ErrorBanner error={data.error} /></>;
  if (!data.data) return <>{head}<Loading /></>;
  const { total, counts: c, authorisations: a, attention, months, next, next_total } = data.data;
  const by = (address.get("by") in BY ? address.get("by") : "departments") as keyof typeof BY;
  const bad = (n: number, words: string) => (n ? <Chip tone="bad">{`${n} ${words}`}</Chip> : undefined);
  const plan = can("training.manage"), give = can("training.deliver") || plan;
  const quick = ([[plan, `${LIST}/assign`, "Assign training"], [give, `${LIST}/sessions?new=1`, "Plan a session"], [give, `${LIST}/practicals?new=1`, "Start practical training"], [true, `${LIST}/needs?new=1`, "Raise a training need"]] as const).filter(([on]) => on);
  return (
    <>
      {head}
      <div className="quick" role="group" aria-label="Quick actions">{quick.map(([, to, label]) => <Link key={to} to={to} className="btn btn-secondary">{label}</Link>)}</div>
      {total.required === 0 && <Empty title="No programme asks for any training yet">{plan ? <Link to={`${LIST}/curricula`}>Make a programme: who follows it, and what they must hold</Link> : "The training coordinator links people to the training their work needs."}</Empty>}
      <h2>Do people hold their training?</h2>
      <section className="figures" aria-label="Do people hold their training?">
        <Figure to={`${LIST}/matrix`} label="Training in place" value={total.pct === null ? "—" : `${Math.floor(total.pct)}%`} note={`${total.held} of ${total.required} required · now`} />
        <Figure to={`${LIST}/matrix?state=late`} label="Late" value={total.late} note="overdue, failed or refresher missed" mark={total.late ? <Chip tone="bad">act now</Chip> : undefined} />
        <Figure to={`${LIST}/matrix?state=open`} label="Still to do, in time" value={total.open} note={`${data.data.due_soon} due in 30 days`} />
        <Figure to={`${LIST}/people`} label="People" value={c.people} note="active accounts you may see" />
      </section>
      <h2>May they do the work?</h2>
      <section className="figures figures-six" aria-label="May they do the work?">
        <Figure to={`${LIST}/authorisations`} label="Authorisations in force" value={a.held} note={a.ending ? `${a.ending} end within 30 days` : "none ends within 30 days"} />
        <Figure to={`${LIST}/competence?state=stopped`} label="Stopped" value={a.stopped} note="suspended, expired, or training not in place" mark={a.stopped ? <Chip tone="bad">may not work alone</Chip> : undefined} />
        <Figure to={`${LIST}/competence?state=not_authorised`} label="Needed, not authorised" value={a.missing} note="asked for by a programme" />
        <Figure to={`${LIST}/practicals`} label="Practical training open" value={c.practical_open + c.practical_ready} note={`${c.practical_ready} wait for an assessor`} />
        <Figure to={`${LIST}/practicals?status=competent`} label="Competent, to authorise" value={a.to_authorise} />
        <Figure to={`${LIST}/qualifications`} label="Qualifications ending in 30 days" value={c.qualifications_ending} mark={bad(c.qualifications_expired, "expired")} />
      </section>
      <h2>Work for trainers and QA</h2>
      <section className="figures figures-six" aria-label="Work for trainers and QA">
        <Figure to={`${LIST}/sessions`} label="Sessions in the next 14 days" value={c.sessions_ahead} mark={bad(c.sessions_unsigned, "not signed")} />
        {give && <Figure to={`${LIST}/marking`} label="Written answers to mark" value={c.to_mark} />}
        <Figure to={`${LIST}/effectiveness`} label="Effect to check now" value={c.effectiveness_due} note={c.effectiveness_checked ? `${c.effective} of ${c.effectiveness_checked} effective, last 12 months` : "none checked in the last 12 months"} />
        <Figure to={`${LIST}/needs`} label="Training needs to decide" value={c.needs_open} />
        <Figure to={`${LIST}/waivers`} label="Exceptions to decide" value={c.waivers_open} />
        <Figure to={`${LIST}/reports?report=questions`} label="Passed at the first attempt" value={c.first_attempts ? `${Math.floor((100 * c.first_passed) / c.first_attempts)}%` : "—"} note={c.first_attempts ? `${c.first_passed} of ${c.first_attempts} · last 12 months` : "no assessment in the last 12 months"} />
      </section>
      <div className="chart-grid">
        <div>
          <section className="card"><div className="card-head"><h2>Training in place by</h2></div>
            <div className="tabs" role="tablist" aria-label="Compare by">{(Object.keys(BY) as (keyof typeof BY)[]).map((k) => <button key={k} role="tab" aria-selected={by === k} onClick={() => address.set({ by: k })}>{BY[k][0]}</button>)}</div>
            <DataTable quiet label={`Training in place by ${BY[by][0].toLowerCase()}`} rows={data.data[by]} rowKey={(r) => String(r.name)} columns={[
              { key: "n", label: BY[by][0], sort: (r) => r.name, cell: (r) => (r.name ? <Link to={`${LIST}/matrix?${BY[by][1]}=${encodeURIComponent(r.name)}`}>{by === "categories" ? CATEGORY[r.name] ?? w(r.name) : r.name}</Link> : <span className="hint">not stated</span>) },
              { key: "p", label: "In place", sort: (r) => r.pct, cell: (r) => <Share r={r} /> }, { key: "l", label: "Late", sort: (r) => r.late, cell: (r) => (r.late ? <Chip tone="bad">{String(r.late)}</Chip> : "0") }, { key: "c", label: "People", sort: (r) => r.people, cell: (r) => String(r.people) }]} /></section>
          <PanelChart p={{ name: "training_months", kind: "grouped", title: "Completed training by month", unit: "completions", period: "last 12 months", note: "Documents and courses, in the month they were signed", months: true,
            categories: months.map((m) => String(m.month)), series: [["Completed", "completed"], ["Of these in time", "on_time"]].map(([name, key]) => ({ name, values: months.map((m) => Number(m[key])) })) }} />
          <section className="card"><details><summary><strong>How these figures are counted</strong></summary><dl className="facts facts-long">
            <dt>Training in place</dt><dd>Of everything the programmes ask of a person (documents and courses), the part that is completed and has not lapsed, is covered by an approved exception, or was completed on the version before the one now being read in time.</dd>
            <dt>Late</dt><dd>Past its due date, every attempt used, or a refresher that was not done before the training lapsed.</dd>
            <dt>Authorisations in force</dt><dd>Granted, not ended or suspended, and everything the activity needs is in place today.</dd>
            <dt>Passed at the first attempt</dt><dd>First assessments marked in the last 12 months; an attempt made void is not counted.</dd>
            <dt>Targets</dt><dd>None is shown, because your company has not set one for these figures. The approved KPIs and their targets are under Analytics.</dd></dl></details></section>
        </div>
        <div>
          <section className="card"><h2>Waiting for a decision</h2>
            {attention.length === 0 ? <p className="hint">Nothing waits.</p> : <DataTable quiet pageSize={8} label="Waiting for a decision" rows={attention} rowKey={(r) => `${r.kind}-${r.id}-${r.why}`} columns={[
              { key: "r", label: "Record", cell: (r) => <>{openRecord(r.kind, r.id, r.ref)}<div className="hint">{r.title}</div></> }, { key: "w", label: "Why", cell: (r) => r.why }, { key: "s", label: "Since", cell: (r) => formatDate(r.since) }]} />}</section>
          <section className="card"><div className="card-head"><h2>People with late training</h2><Link to={`${LIST}/matrix?state=late`}>All late training</Link></div>
            {data.data.people.length === 0 ? <p className="hint">Nobody is late.</p> : <DataTable quiet label="People with late training" rows={data.data.people} rowKey={(r) => r.user_id} columns={[
              { key: "n", label: "Person", cell: (r) => <Link to={`/training/people/${r.user_id}`}>{r.name}</Link> }, { key: "l", label: "Late", cell: (r) => <Chip tone="bad">{String(r.late)}</Chip> }, { key: "p", label: "In place", cell: (r) => <Share r={r} /> }]} />}</section>
          <section className="card"><div className="card-head"><h2>Next 14 days</h2><Link to={`${LIST}/calendar`}>Calendar</Link></div>
            {next.length === 0 ? <p className="hint">Nothing is planned or due.</p> : <DataTable quiet label="Next 14 days" rows={next} rowKey={(r) => `${r.kind}-${r.id}-${r.on_date}-${r.title}`} columns={[
              { key: "d", label: "Day", cell: (r) => <>{formatDate(r.on_date)}{r.at_time && ` ${r.at_time}`}</> }, { key: "t", label: "What", cell: (r) => <>{openRecord(r.record, r.id, r.ref)}<div className="hint">{r.title}</div></> }, { key: "k", label: "Kind", cell: (r) => KINDS[r.kind] ?? w(r.kind) }]} />}
            {next_total > next.length && <p className="hint">{next_total - next.length} more in the calendar.</p>}</section>
        </div>
      </div>
    </>
  );
}

/** A bar with its count: the length is the share, the words say of how many. */
export const Share = ({ r }: { r: Sum }) => (r.required ? <span className="progress-cell"><progress max={r.required} value={r.held} aria-label={share(r)} /><span>{share(r)}</span></span> : <span className="hint">nothing required</span>);

export const TrainingCalendar = () => <CalendarPage apiBase={API} kinds={KINDS} title="Training calendar" intro="Sessions, due dates, and the days on which authorisations and qualifications end, for yourself and the people you may see." />;

// ---- matrices ---------------------------------------------------------------------------------------------------------------------
type Cell = Rec & { user_id: string; full_name: string };
const ROWS = 40;

function Grid({ label, rows, all, column, head, cell, sum }: { label: string; rows: Cell[]; all: Cell[]; column: (r: Cell) => string; head: (key: string, r: Cell) => React.ReactNode; cell: (r: Cell) => React.ReactNode; sum: [string, (mine: Cell[]) => string] }) {
  const [more, setMore] = useState(false);
  // The people and columns are those that match; their other lines stay in view, so a row is never half told.
  const people = [...new Map(rows.map((r) => [r.user_id, r])).values()], columns = [...new Map(rows.map((r) => [column(r), r])).entries()].sort(([x], [y]) => x.localeCompare(y, "en", { numeric: true }));
  const cells = new Map(all.map((r) => [`${r.user_id} ${column(r)}`, r])), mine = new Map<string, Cell[]>();
  for (const r of all) mine.set(r.user_id, [...(mine.get(r.user_id) ?? []), r]);
  const shown = more ? people : people.slice(0, ROWS);
  return <>
    <div className="matrix-wrap" tabIndex={0} role="region" aria-label={`${label}, can be scrolled sideways`}>
      <table className="table matrix"><thead><tr><th scope="col">Person</th><th scope="col">{sum[0]}</th>{columns.map(([k, r]) => <th key={k} scope="col">{head(k, r)}</th>)}</tr></thead>
        <tbody>{shown.map((p) => <tr key={p.user_id}><th scope="row"><Link to={`/training/people/${p.user_id}`}>{p.full_name}</Link>{p.department_name && <div className="hint">{p.department_name}</div>}</th><td>{sum[1](mine.get(p.user_id) ?? [])}</td>
          {columns.map(([k]) => { const c = cells.get(`${p.user_id} ${k}`); return <td key={k}>{c ? cell(c) : <span className="hint" aria-label="not needed">—</span>}</td>; })}</tr>)}</tbody></table></div>
    {people.length > ROWS && <p><Button onClick={() => setMore(!more)}>{more ? `Show the first ${ROWS} people` : `Show all ${people.length} people`}</Button></p>}
  </>;
}

type Pick = [key: string, label: string, of: (r: Cell) => string[], word?: (v: string) => string];
function useNarrowed(all: Cell[], picks: Pick[], words: (r: Cell) => string, views: [string, string, (r: Cell) => boolean][]) {
  const address = useListAddress();
  const [text, setText] = useState("");
  const chosen = picks.map(([key]) => address.get(key)), state = address.get("state");
  const some = all.filter((r) => picks.every(([, , of], i) => !chosen[i] || of(r).includes(chosen[i])) && words(r).toLowerCase().includes(text.trim().toLowerCase()));
  const view = views.find(([k]) => k === state);
  const clear = () => { setText(""); address.set(Object.fromEntries([...picks.map(([k]) => [k, ""]), ["state", ""]])); };
  const bar = <>
    <div className="tabs" role="tablist" aria-label="State">{([["", "All", () => true], ...views] as [string, string, (r: Cell) => boolean][]).map(([k, label, test]) => <button key={k} role="tab" aria-selected={state === k} onClick={() => address.set({ state: k })}>{label}<span className="tab-count">{some.filter(test).length}</span></button>)}</div>
    <div className="filters"><TextField label="Search" type="search" value={text} onChange={setText} placeholder="Person, number or title" />
      {picks.map(([key, label, of, word], i) => { const values = [...new Set(all.flatMap(of))].filter(Boolean).sort(); return values.length > 1 || chosen[i] ? <SelectField key={key} label={label} value={chosen[i]} onChange={(v) => address.set({ [key]: v })} options={[{ value: "", label: "All" }, ...[...new Set([...values, ...(chosen[i] ? [chosen[i]] : [])])].map((v) => ({ value: v, label: word?.(v) ?? v }))]} /> : null; })}</div></>;
  return { shown: view ? some.filter(view[2]) : some, bar, clear };
}
const Legend = ({ list }: { list: Record<string, [string, "neutral" | "good" | "warn" | "bad" | "info"]> }) => <details className="legend-words"><summary>What the words mean</summary><p className="chips">{Object.values(list).map(([label, tone]) => <Chip key={label} tone={tone}>{label}</Chip>)}</p></details>;

export function TrainingMatrix() {
  const data = useApi<Cell[]>(`${API}/matrix`);
  const all = data.data ?? [];
  const view = useNarrowed(all, [["department", "Department", (r) => [r.department_name ?? ""]], ["programme", "Programme", (r) => r.programmes ?? []], ["job", "Job title", (r) => [r.job_title ?? ""]], ["site", "Site", (r) => [r.site_name ?? ""]], ["topic", "Topic", (r) => [r.category ?? ""], (v) => CATEGORY[v] ?? w(v)]],
    (r) => `${r.full_name} ${r.ref} ${r.title}`, [["late", "Late", (r) => LATE.includes(r.state)], ["open", "Still to do", (r) => !LATE.includes(r.state) && !HELD.includes(r.state)], ["done", "In place", (r) => HELD.includes(r.state)]]);
  return (
    <>
      <PageHeader title="Training matrix" intro={`What each person must hold for their work, and where it stands${data.data ? `: ${all.filter((r) => HELD.includes(r.state)).length} of ${all.length} in place.` : "."}`}
                  actions={<a className="btn btn-secondary" href={`${API}/reports/gaps?format=csv`}>Download the gaps</a>} />
      <ErrorBanner error={data.error} />
      {!data.data ? !data.error && <Loading /> : all.length === 0 ? <Empty title="No programme asks for training yet"><Link to={`${LIST}/curricula`}>Programmes</Link> say who must hold what.</Empty> : <>{view.bar}
        {view.shown.length === 0 ? <Empty title="Nothing matches"><Button onClick={view.clear}>Show all</Button></Empty>
          : <Grid label="Training matrix" rows={view.shown} all={all} column={(r) => r.ref} head={(k, r) => <span title={r.title}>{k}<div className="hint matrix-title">{r.title}</div></span>} sum={["In place", (m) => `${m.filter((r) => HELD.includes(r.state)).length} of ${m.length}`]}
              cell={(r) => <><StateChip code={r.state} />{HELD.includes(r.state) ? r.valid_until && <div className="hint">until {formatDate(r.valid_until)}</div> : r.due_date && <div className="hint">due {formatDate(r.due_date)}</div>}</>} />}<Legend list={STATE} /></>}
    </>
  );
}

const STOPPED = ["suspended", "expired", "lapsed"];
export function CompetencyMatrix() {
  const data = useApi<Cell[]>(`${API}/competence`);
  const all = data.data ?? [];
  const view = useNarrowed(all, [["department", "Department", (r) => [r.department_name ?? ""]], ["activity", "Activity", (r) => [`${r.code} ${r.title}`]], ["risk", "Risk", (r) => [r.risk]]], (r) => `${r.full_name} ${r.code} ${r.title}`,
    [["authorised", "Authorised", (r) => mayWork(r.state)], ["stopped", "Stopped", (r) => STOPPED.includes(r.state)], ["training", "In training or to authorise", (r) => ["competent", "in_training"].includes(r.state)], ["not_authorised", "Needed, not authorised", (r) => r.state === "not_authorised"]]);
  return (
    <>
      <PageHeader title="Competency matrix" intro="Who may do which GMP work alone, today. A person shows here when a programme asks for the activity, or when they hold it or are being trained for it."
                  actions={<a className="btn btn-secondary" href={`${API}/reports/competence?format=csv`}>Download for a spreadsheet</a>} />
      <ErrorBanner error={data.error} />
      {!data.data ? !data.error && <Loading /> : all.length === 0 ? <Empty title="Nobody is trained for an activity yet"><Link to={`${LIST}/activities`}>Activities</Link> say which GMP work needs an authorisation.</Empty> : <>{view.bar}
        {view.shown.length === 0 ? <Empty title="Nothing matches"><Button onClick={view.clear}>Show all</Button></Empty>
          : <Grid label="Competency matrix" rows={view.shown} all={all} column={(r) => r.code} head={(k, r) => <span title={r.title}><Link to={`/training/activities/${r.activity_id}`}>{k}</Link><div className="hint matrix-title">{r.title}</div></span>} sum={["Authorised", (m) => `${m.filter((r) => mayWork(r.state)).length} of ${m.length}`]}
              cell={(r) => <>{r.authorisation_id ? <Link to={`/training/authorisations/${r.authorisation_id}`}><MayChip code={r.state} /></Link> : <MayChip code={r.state} />}{r.why && r.state !== "not_authorised" ? <div className="hint matrix-why">{because(r.why)}</div> : r.valid_until && <div className="hint">until {formatDate(r.valid_until)}</div>}</>} />}<Legend list={MAY} /></>}
    </>
  );
}

// ---- reports ------------------------------------------------------------------------------------------------------------------------
const HEADINGS: Record<string, string> = { ref: "Training", in_place: "In place", compliance_pct: "In place (%)", on_time: "In time", certificate_no: "Certificate", average_pct: "Average score (%)", answered: "Times answered", held_on: "Held on", what: "What ends", on_date: "On", valid_until: "Until", subject: "Document or course", status_reason: "Reason", question_kind: "Kind of question" };
const CELLS: Record<string, (v: string) => React.ReactNode> = { state: (v) => (MAY[v] ? <MayChip code={v} /> : <StateChip code={v} />), risk: w, attendance: w, source: w, question_kind: w };
export const TrainingReports = () => <ReportsPage apiBase={API} first="gaps" title="Training reports" headings={HEADINGS} cell={(k, v) => (typeof v === "string" ? CELLS[k]?.(v) : undefined)} />;
