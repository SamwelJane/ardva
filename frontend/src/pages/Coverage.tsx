// The SOP coverage register: an overview of where the company stands, and the register itself by required topic or by
// SOP. What is filtered stands in the address, so a view can be shared and comes back with Back.
import { useEffect, useRef, useState } from "react";
import { ApiError, api, query } from "../api/client";
import { DataTable, type Column } from "../components/DataTable";
import { Choices } from "../components/Lists";
import { currentStatus, useDebounced } from "../components/QuickFind";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { LineForm, SopLinePanel } from "../components/SopLinePanel";
import { StageNote, StateBar, StateChip, percentText, type Cited, type Counts, type Line } from "../components/SopParts";
import { Icon } from "../components/icons";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { docStatus } from "../lib/docStatus";
import { Link, useRouter } from "../lib/router";
import { useSession } from "../lib/session";
import { STATE, STATES, type State } from "../lib/sopWords";
import { formatDateTime, useApi } from "../lib/useApi";
import { useTry } from "../lib/useTry";

const HERE = "/modules/documents/coverage";
type Topic = { code: string; title: string; area: string; basis: string; state: State; sops: number; sops_applicable: number; sops_covered: number };
type Dept = Counts & { name: string; department_id: string | null; review_overdue: number; impacts_open: number };
type Recent = { id: string; requirement_id: string; code: string; title: string; kind: string; document_number: string | null; basis: string; decided_by_name: string | null; status: string; ended_by_name: string | null; at: string };
type Data = { rows: Line[]; topics: Topic[]; departments: Dept[]; topic_totals: Counts; sop_totals: Counts; references: { code: string; title: string; reference_no: string; authority: string }[]; attention: Record<string, number>; recent: Recent[]; can_manage: boolean; note: string };

/** What the register can be narrowed to beside its state: each is a question the overview raises. */
const FLAGS: Record<string, [string, (r: Line) => boolean]> = {
  to_confirm: ["In use, to be confirmed by a decision", (r) => r.stage === "to_confirm"], retired: ["Its document is retired", (r) => r.stage === "obsolete"], late: ["Past the date it was wanted by", (r) => r.late],
  review_overdue: ["Periodic review overdue", (r) => r.review_overdue], unassigned: ["Nobody is assigned", (r) => r.stage === "required"], unsigned: ["Decision carried over without a signature", (r) => r.decision_basis === "carried_over"], impact: ["Waiting in an impact assessment", (r) => r.impacts_open > 0] };
const KEYS = ["tab", "by", "search", "state", "department", "area", "reference", "flag", "topic", "line", "cols"] as const;
type View = Record<(typeof KEYS)[number], string>;

function useView(): [View, (change: Partial<View>, push?: boolean) => void] {
  const { path, navigate } = useRouter(), q = new URLSearchParams(path.split("?")[1] ?? "");
  const view = Object.fromEntries(KEYS.map((k) => [k, q.get(k) ?? ""])) as View;
  return [view, (change, push) => navigate(`${HERE}${query({ ...view, ...change })}`, push ? undefined : { replace: true })];
}

export function Coverage() {
  const [v, set] = useView(), r = useApi<Data>("/api/v1/sop/coverage"), d = r.data, [adopt, setAdopt] = useState(false), [add, setAdd] = useState(false), [said, setSaid] = useState<string | null>(null);
  const empty = d && d.rows.length === 0;
  return <><PageHeader title="SOP coverage register" intro="The SOPs your company is required to have, what covers each, and what is still open." actions={d?.can_manage && <>
      {!empty && <a className="btn btn-secondary" href="/api/v1/sop/coverage/export" title="The whole register. The export is recorded in the audit trail."><Icon name="download" size={18} />Export</a>}<Button onClick={() => setAdopt(true)}>Take from the library</Button><Button variant="primary" icon="plus" onClick={() => setAdd(true)}>Add a required SOP</Button></>} />
    {said && <Banner tone="success">{said}</Banner>}<ErrorBanner error={r.error} />
    {!d ? !r.error && <Loading /> : empty ? <Empty title="The register is empty">{d.can_manage ? <><p>The library has {d.topics.length} required topics with their regulatory basis and the SOPs that answer them. Take what applies to you, and add your own.</p><Button variant="primary" onClick={() => setAdopt(true)}>Take from the library</Button></> : <p>Your documentation office has not set it up yet.</p>}</Empty> : <>
      <div className="tabs" role="tablist" aria-label="Views of the register"><button role="tab" aria-selected={v.tab !== "register"} onClick={() => set({ tab: "" })}>Overview</button><button role="tab" aria-selected={v.tab === "register"} onClick={() => set({ tab: "register" })}>Register</button></div>
      {v.tab === "register" ? <Register d={d} v={v} set={set} /> : <Overview d={d} v={v} set={set} />}</>}
    {v.line && <SopLinePanel key={v.line} id={v.line} onClose={() => set({ line: "" })} onChanged={() => void r.reload()} />}
    {d && v.topic && v.by !== "sop" && !v.line && <TopicPanel topic={d.topics.find((t) => t.code === v.topic)} lines={d.rows.filter((x) => x.topic_code === v.topic)} onClose={() => set({ topic: "" })} onLine={(id) => set({ line: id }, true)} />}
    {adopt && <Adopt onClose={() => setAdopt(false)} onDone={(t) => { setAdopt(false); setSaid(t); void r.reload(); }} />}{add && <LineForm line={null} onClose={() => setAdd(false)} onDone={(id) => { setAdd(false); void r.reload(); if (id) set({ line: id }); }} />}</>;
}

function Overview({ d, v, set }: { d: Data; v: View; set: (c: Partial<View>, push?: boolean) => void }) {
  const sop = v.by === "sop", c = sop ? d.sop_totals : d.topic_totals, a = d.attention, { me } = useSession(), zone = me.tenant.time_zone;
  const open = (x: Partial<View>) => set({ tab: "register", search: "", state: "", department: "", area: "", reference: "", flag: "", topic: "", ...x }, true);
  const todo = ([["to_confirm", "SOPs in use that no signed decision confirms yet"], ["retired", "required SOPs whose document is retired"], ["late", "SOPs past the date they were wanted by"], ["review_overdue", "covering SOPs past their periodic review"], ["unassigned", "required SOPs that nobody is assigned to"], ["unsigned", "decisions carried over without a signature"]] as [string, string][]).filter(([k]) => a[k] > 0);
  const depts: Column<Dept>[] = [{ key: "n", label: "Department", sort: (x) => x.name, cell: (x) => <button type="button" className="link-btn" onClick={() => open({ by: "sop", department: x.name })}>{x.name}</button> }, { key: "b", label: "How it stands", className: "col-bar", cell: (x) => <StateBar counts={x} name={x.name} /> },
    { key: "c", label: "Covered", className: "num", sort: (x) => x.covered, cell: (x) => `${x.covered} of ${x.applicable}` }, { key: "p", label: "Coverage", className: "num", sort: (x) => x.percent, cell: (x) => percentText(x) }, ...STATES.slice(1).map(([s, w]) => ({ key: s, label: w.text, className: "num", sort: (x: Dept) => x[s], cell: (x: Dept) => x[s] })),
    { key: "o", label: "Review overdue", className: "num", sort: (x) => x.review_overdue, cell: (x) => (x.review_overdue ? <Chip tone="bad">{x.review_overdue}</Chip> : 0) }];
  return <><div className="seg" role="group" aria-label="Count by"><button type="button" aria-pressed={!sop} onClick={() => set({ by: "" })}>By required topic</button><button type="button" aria-pressed={sop} onClick={() => set({ by: "sop" })}>By SOP</button></div>
    <section className="card cover-head" aria-label="Coverage"><div><p className="hero">{percentText(c)}</p><p>{c.covered} of {c.applicable} {sop ? "SOPs" : "required topics"} that apply are covered</p></div><div><StateBar counts={c} name={sop ? "All SOPs" : "All required topics"} />
      <p className="hint">{sop ? "Each SOP of the register counts once." : "A topic is as far as the least advanced of its SOPs: one SOP missing leaves the topic open."} {d.note}</p></div></section>
    <div className="tiles state-tiles"><button type="button" className="tile" onClick={() => open({ by: v.by })}><span className="tile-name">{sop ? "SOPs in the register" : "Required topics"}</span><span className="tile-value">{c.total}</span><span className="hint">{c.applicable} apply to your company</span></button>
      {STATES.map(([s, w]) => <button key={s} type="button" className="tile" onClick={() => open({ by: v.by, state: s })}><span className="tile-name"><span className={`swatch bar-${s}`} aria-hidden="true" />{w.text}</span><span className="tile-value">{c[s]}</span><span className="hint">{w.meaning}</span></button>)}</div>
    <div className="cover-cols"><section className="card"><h2>Needs attention</h2>{todo.length + a.impacts_open + a.references_unchecked === 0 ? <p className="hint">Nothing is open.</p> : <ul className="cover-todo">{todo.map(([k, t]) => <li key={k}><strong>{a[k]}</strong><button type="button" className="link-btn" onClick={() => open({ by: "sop", flag: k })}>{t}</button></li>)}
        {a.impacts_open > 0 && <li><strong>{a.impacts_open}</strong><Link to="/modules/documents/references?tab=impacts">regulations with an open impact assessment</Link></li>}{a.references_unchecked > 0 && <li><strong>{a.references_unchecked}</strong><Link to="/modules/documents/references?status=pending">references whose edition nobody has checked</Link></li>}</ul>}</section>
      <section className="card"><h2>Recent decisions</h2>{d.recent.length === 0 ? <p className="hint">None yet.</p> : <ul className="plain recent">{d.recent.map((x) => <li key={x.id}><button type="button" className="link-btn" onClick={() => set({ line: x.requirement_id }, true)}>{x.code} {x.title}</button><div className="hint">{x.status !== "open" ? `Decision ended by ${x.ended_by_name}` : x.kind === "not_applicable" ? "Does not apply" : x.document_number ? `Covered by ${x.document_number}` : "Covered"}{x.status === "open" && (x.basis === "carried_over" ? ", carried over" : `, signed by ${x.decided_by_name}`)}, {formatDateTime(x.at, zone)}</div></li>)}</ul>}</section></div>
    <section className="card"><h2>Departments</h2><p className="hint">Each SOP is counted once, at the department that owns it. Open a department to see its records.</p><DataTable quiet label="Coverage by department" rows={d.departments} rowKey={(x) => x.name} columns={depts} /></section></>;
}

const lineText = (x: Line, names: Record<string, string>) => `${x.code} ${x.title} ${x.topic_code ?? ""} ${x.basis} ${x.document_number ?? ""} ${x.owner_name ?? ""} ${x.references.map((g) => `${g.code} ${names[g.code] ?? ""} ${g.clause ?? ""}`).join(" ")}`.toLowerCase();
const has = (text: string, words: string) => words.trim().toLowerCase().split(/\s+/).every((w) => text.includes(w));
const EXTRA: [string, string][] = [["area", "Area"], ["basis", "Regulatory basis"], ["shared", "Shared with"], ["owner", "Who sees to it"], ["wanted", "Wanted by"], ["effective", "Effective"], ["review", "Next review"], ["changed", "Last change"]];
const NORMAL = "basis.effective.review";

function Register({ d, v, set }: { d: Data; v: View; set: (c: Partial<View>, push?: boolean) => void }) {
  const { me } = useSession(), zone = me.tenant.time_zone, sop = v.by === "sop", [words, setWords] = useState(v.search), typed = useDebounced(words), sent = useRef(v.search), [filters, setFilters] = useState(false);
  useEffect(() => { if (typed !== v.search && typed === words) { sent.current = typed; set({ search: typed }); } }, [typed]);
  useEffect(() => { if (v.search !== sent.current) { sent.current = v.search; setWords(v.search); } }, [v.search]);
  const names = Object.fromEntries(d.references.map((g) => [g.code, `${g.reference_no} ${g.title} ${g.authority}`])), short = Object.fromEntries(d.references.map((g) => [g.code, g.reference_no])), cols = (v.cols || NORMAL).split(".");
  const cited = (x: { references: Cited[] }) => x.references.map((g) => `${short[g.code] ?? g.code}${g.clause ? ` ${g.clause}` : ""}`).join("; ");
  const fits = (x: Line) => (!v.department || x.department_shown === v.department) && (!v.area || x.area === v.area) && (!v.reference || x.references.some((g) => g.code === v.reference)) && (!v.flag || !FLAGS[v.flag] || FLAGS[v.flag][1](x)) && (!v.topic || !sop || x.topic_code === v.topic);
  const narrow = Boolean(v.department || v.reference || v.flag), by: Record<string, Line[]> = {};
  for (const x of d.rows) if (x.topic_code) (by[x.topic_code] ??= []).push(x);
  const lines = d.rows.filter((x) => (!v.state || x.state === v.state) && fits(x) && has(lineText(x, names), v.search));
  const topics = d.topics.filter((t) => (!v.state || t.state === v.state) && (!v.area || t.area === v.area) && (!narrow || (by[t.code] ?? []).some(fits)) && has(`${t.code} ${t.title} ${t.basis} ${(by[t.code] ?? []).map((x) => lineText(x, names)).join(" ")}`.toLowerCase(), v.search));
  const areas = [...new Set([...d.topics, ...d.rows].map((x) => x.area))].sort(), used = d.references.filter((g) => d.rows.some((x) => x.references.some((c) => c.code === g.code)));
  const chips = ([["state", v.state && STATE[v.state as State]?.text], ["department", v.department], ["area", v.area], ["reference", v.reference && short[v.reference]], ["flag", v.flag && FLAGS[v.flag]?.[0]], ["topic", sop && v.topic && `Topic ${v.topic}`], ["search", v.search && `“${v.search}”`]] as [keyof View, string][]).filter(([, t]) => t);
  const clear = () => { sent.current = ""; setWords(""); set({ search: "", state: "", department: "", area: "", reference: "", flag: "", topic: "" }); };
  const extra: Record<string, Column<Line>> = { area: { key: "area", label: "Area", sort: (x) => x.area, cell: (x) => x.area }, basis: { key: "basis", label: "Regulatory basis", className: "col-basis", sort: (x) => cited(x), cell: (x) => cited(x) || x.basis || "—" }, shared: { key: "shared", label: "Shared with", cell: (x) => x.shared_names.join(", ") || "—" }, owner: { key: "owner", label: "Who sees to it", sort: (x) => x.owner_name, cell: (x) => x.owner_name ?? "—" },
    wanted: { key: "wanted", label: "Wanted by", className: "col-date", sort: (x) => x.target_date, cell: (x) => <>{formatDate(x.target_date)}{x.late && <div><Chip tone="bad">late</Chip></div>}</> }, effective: { key: "effective", label: "Effective", className: "col-date", sort: (x) => x.effective_at, cell: (x) => formatDate(x.effective_at, zone) },
    review: { key: "review", label: "Next review", className: "col-date", sort: (x) => x.review_due, cell: (x) => <>{formatDate(x.review_due)}{x.review_overdue && <div><Chip tone="bad">overdue</Chip></div>}</> }, changed: { key: "changed", label: "Last change", className: "col-date", sort: (x) => x.changed_at, cell: (x) => formatDate(x.changed_at, zone) } };
  const columns: Column<Line>[] = [{ key: "c", label: "SOP", sort: (x) => x.code, className: "col-id", cell: (x) => <>{x.code}{x.topic_code && <div className="hint">{x.topic_code}</div>}</> }, { key: "t", label: "Title", sort: (x) => x.title, className: "col-title", cell: (x) => <button type="button" className="link-btn" onClick={() => set({ line: x.id }, true)}>{x.title}</button> },
    { key: "d", label: "Owner department", sort: (x) => x.department_shown, cell: (x) => <>{x.department_shown}{x.site_name && <div className="hint">{x.site_name}</div>}</> }, { key: "s", label: "Status", sort: (x) => STATES.findIndex(([s]) => s === x.state), cell: (x) => <><StateChip state={x.state} /><StageNote line={x} /></> },
    { key: "l", label: "Linked SOP", className: "col-id", sort: (x) => x.document_number, cell: (x) => (x.document_hidden ? <span className="hint">not open to you</span> : x.document_id ? <><Link to={`/documents/${x.document_id}`}>{x.document_number}</Link><div className="hint">{x.effective_version ? `version ${x.effective_version}` : docStatus(currentStatus({ status: x.document_status ?? "", effective_version: null, open_status: x.open_status } as never)).text}</div></> : "—") }, ...cols.filter((k) => extra[k]).map((k) => extra[k])];
  const topicColumns: Column<Topic>[] = [{ key: "c", label: "Topic", sort: (x) => x.code, className: "col-id", cell: (x) => x.code }, { key: "t", label: "Required topic", sort: (x) => x.title, className: "col-title", cell: (x) => <button type="button" className="link-btn" onClick={() => set({ topic: x.code }, true)}>{x.title}</button> }, { key: "a", label: "Area", sort: (x) => x.area, cell: (x) => x.area },
    { key: "b", label: "Regulatory basis", className: "col-basis", sort: (x) => x.basis, cell: (x) => x.basis || "—" }, { key: "o", label: "Departments", cell: (x) => [...new Set((by[x.code] ?? []).map((l) => l.department_shown))].join(", ") || "—" }, { key: "s", label: "Status", sort: (x) => STATES.findIndex(([s]) => s === x.state), cell: (x) => <StateChip state={x.state} /> },
    { key: "n", label: "SOPs covered", className: "num", sort: (x) => x.sops_covered, cell: (x) => (x.sops ? `${x.sops_covered} of ${x.sops_applicable}` : <span className="hint">not taken into the register</span>) }];
  return <><div className="seg" role="group" aria-label="Show"><button type="button" aria-pressed={!sop} onClick={() => set({ by: "", topic: "" })}>Required topics ({d.topics.length})</button><button type="button" aria-pressed={sop} onClick={() => set({ by: "sop", topic: "" })}>SOPs ({d.rows.length})</button></div>
    <div className="filter-bar"><div className="filter-search"><TextField label="Search" type="search" value={words} onChange={setWords} placeholder="Code, title, or reference such as WHO or Annex 11" /></div><button type="button" className="btn btn-secondary filter-toggle" aria-expanded={filters} onClick={() => setFilters(!filters)}><Icon name="filter" size={18} />Filters</button>
      <div className={`filter-fields${filters ? " open" : ""}`}><SelectField label="Status" value={v.state} onChange={(state) => set({ state })} options={[{ value: "", label: "Any status" }, ...STATES.map(([value, w]) => ({ value, label: w.text }))]} /><SelectField label="Owner department" value={v.department} onChange={(department) => set({ department })} options={[{ value: "", label: "Any department" }, ...d.departments.map((x) => ({ value: x.name, label: x.name }))]} />
        <SelectField label="Area" value={v.area} onChange={(area) => set({ area })} options={[{ value: "", label: "Any area" }, ...areas.map((x) => ({ value: x, label: x }))]} /><SelectField label="Reference" value={v.reference} onChange={(reference) => set({ reference })} options={[{ value: "", label: "Any reference" }, ...used.map((g) => ({ value: g.code, label: g.reference_no }))]} />
        <SelectField label="Open point" value={v.flag} onChange={(flag) => set({ flag })} options={[{ value: "", label: "Any" }, ...Object.entries(FLAGS).map(([value, [label]]) => ({ value, label }))]} /></div></div>
    {chips.length > 0 && <div className="filter-chips" aria-label="Filters in use">{chips.map(([k, t]) => <button key={k} type="button" aria-label={`Remove the filter ${t}`} onClick={() => { if (k === "search") { sent.current = ""; setWords(""); } set({ [k]: "" }); }}>{t}<Icon name="close" size={14} /></button>)}<button type="button" className="link-btn" onClick={clear}>Clear all filters</button></div>}
    {(sop ? lines : topics).length === 0 ? <Empty title="Nothing matches these filters"><Button onClick={clear}>Clear all filters</Button></Empty> : sop ? <><details className="part columns"><summary>Columns</summary><Choices label="Show beside the standard columns" value={cols.filter((k) => extra[k])} options={EXTRA.map(([value, label]) => ({ value, label }))} onChange={(x) => set({ cols: EXTRA.map(([k]) => k).filter((k) => x.includes(k)).join(".") || "none" })} /></details>
      <DataTable label="Required SOPs" className="register" rows={lines} rowKey={(x) => x.id} rowClass={(x) => (x.state === "not_applicable" ? "row-out" : undefined)} columns={columns} /></> : <DataTable label="Required topics" className="register" rows={topics} rowKey={(x) => x.code} rowClass={(x) => (x.state === "not_applicable" ? "row-out" : undefined)} columns={topicColumns} />}</>;
}

function TopicPanel({ topic, lines, onClose, onLine }: { topic?: Topic; lines: Line[]; onClose: () => void; onLine: (id: string) => void }) {
  if (!topic) return null;
  return <Dialog open side title={`${topic.code} ${topic.title}`} onClose={onClose} footer={<Button onClick={onClose}>Close</Button>}><div className="panel-state"><StateChip state={topic.state} /></div><p className="hint">{STATE[topic.state].meaning}{topic.sops > 1 && " The topic is as far as the least advanced of its SOPs."}</p>
    <dl className="facts"><dt>Area</dt><dd>{topic.area}</dd><dt>Regulatory basis</dt><dd>{topic.basis || "None given"}</dd></dl><h3>The SOPs that answer it</h3>{lines.length === 0 ? <p>None is in your register. Take them from the library to work on this topic.</p> : <ul className="plain topic-sops">{lines.map((l) => <li key={l.id}><div><button type="button" className="link-btn" onClick={() => onLine(l.id)}>{l.code} {l.title}</button><div className="hint">{l.department_shown}{l.document_number && `, ${l.document_number}`}</div></div><div><StateChip state={l.state} /><StageNote line={l} /></div></li>)}</ul>}</Dialog>;
}

type Title = { code: string; title: string; area: string; basis: string; owner_name: string; applies_when: string; adopted: boolean };
function Adopt({ onClose, onDone }: { onClose: () => void; onDone: (said: string) => void }) {
  const c = useApi<{ titles: Title[]; operations: Record<string, string> }>("/api/v1/sop/catalogue"), sites = useApi<{ id: string; name: string }[]>("/api/v1/sites"), { me } = useSession();
  const [ops, setOps] = useState<string[]>([]), [site, setSite] = useState(""), [all, setAll] = useState(true), [codes, setCodes] = useState<string[]>([]), [search, setSearch] = useState(""), [sign, setSign] = useState<number | null>(null), go = useTry();
  const shown = (c.data?.titles ?? []).filter((t) => has(`${t.code} ${t.title} ${t.area} ${t.basis}`.toLowerCase(), search));
  const send = async (x?: SignatureInput) => { const out = await api.post<{ added: number; not_applicable: number }>("/api/v1/sop/coverage/adopt", { codes: all ? null : codes, operations: ops, site_id: site || null, signature: x?.signature ?? null }); onDone(`${out.added} required SOPs were added${out.not_applicable ? `, ${out.not_applicable} of them marked as not applicable` : ""}.`); };
  // SOPs for work the company does not do are decided as not applicable, and such a decision is signed.
  const take = () => go.run(async () => { try { await send(); } catch (e) { if (e instanceof ApiError && e.code === "signature_required") setSign(Number(e.details.not_applicable)); else throw e; } });
  if (sign !== null) return <SignatureDialog open title="Take from the library" meaning={`Approved: ${sign} SOPs do not apply to the company`} signerName={me.user.full_name} needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment" onClose={() => setSign(null)} onSign={send}
    summary={<p>{sign} of the SOPs are for work you did not mark as yours: {Object.entries(c.data?.operations ?? {}).filter(([k]) => !ops.includes(k)).map(([, t]) => t.toLowerCase()).join(", ")}. They come in as not applicable. You can end such a decision later.</p>} />;
  return <Dialog open wide title="Take from the library" onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={!c.data || (!all && !codes.length)} onClick={() => void take()}>{all ? "Take them all" : `Take ${codes.length}`}</Button></>}><ErrorBanner error={go.error ?? c.error} />
    <p>The library is a starting list kept by Ardva. What you take becomes a line of your own register. SOPs already in it are left as they are.</p>{c.data && <Choices label="What your company does" value={ops} options={Object.entries(c.data.operations).map(([value, label]) => ({ value, label }))} onChange={setOps} />}
    {(sites.data ?? []).length > 1 && <SelectField label="For" value={site} options={[{ value: "", label: "The whole company" }, ...(sites.data ?? []).map((s) => ({ value: s.id, label: s.name }))]} onChange={setSite} />}<Checkbox label={`All ${c.data?.titles.length ?? ""} SOPs of the library`} checked={all} onChange={setAll} />
    {!all && <><TextField label="Search" type="search" value={search} onChange={setSearch} /><DataTable quiet label="Library" rows={shown} rowKey={(t) => t.code} columns={[{ key: "x", label: "Take", cell: (t) => (t.adopted && !site ? <span className="hint">taken</span> : <input type="checkbox" aria-label={`Take ${t.code}`} checked={codes.includes(t.code)} onChange={(e) => setCodes(e.target.checked ? [...codes, t.code] : codes.filter((k) => k !== t.code))} />) }, { key: "c", label: "Code", sort: (t) => t.code, cell: (t) => t.code }, { key: "t", label: "Title", sort: (t) => t.title, cell: (t) => <>{t.title}<div className="hint">{t.area} · {t.basis}</div></> }, { key: "o", label: "Department", sort: (t) => t.owner_name, cell: (t) => t.owner_name }]} /></>}</Dialog>;
}
