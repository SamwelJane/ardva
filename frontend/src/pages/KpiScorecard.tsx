// The KPI catalogue as a scorecard: each KPI with its value, state, target, owner and agreed definition; and on a KPI's own
// page what the company agreed about it, the targets earlier months ran under, and where its figure comes from.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { DataTable } from "../components/DataTable";
import { monthLabel } from "../components/MonthChart";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { type Dept, Download, lastMonth, PeriodFilter, query, type ScoreRow, show, signed, type Target, targetWords, TierChip, TIERS } from "../lib/analytics";
import { formatDate } from "../lib/dates";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { useApi } from "../lib/useApi";

type Card = { month: string; kpis: ScoreRow[]; areas: string[]; departments: Dept[] };

export function KpiCatalogue() {
  const { path, navigate } = useRouter();
  const q = new URLSearchParams(path.split("?")[1] ?? "");
  const f = { month: q.get("month") ?? lastMonth(), department: q.get("department") ?? "", state: q.get("state") ?? "", area: q.get("area") ?? "", owner: q.get("owner") ?? "" };
  const set = (x: Partial<typeof f>) => navigate(`/modules/analytics/kpis?${query({ ...f, ...x })}`);
  const [search, setSearch] = useState("");
  const args = query({ month: f.month, department: f.department });
  const card = useApi<Card>(`/api/v1/analytics/scorecard?${args}`);
  const rows = (card.data?.kpis ?? []).filter((k) => `${k.name} ${k.calculation} ${k.owner ?? ""}`.toLowerCase().includes(search.toLowerCase())
    && (!f.state || k.tier === f.state) && (!f.area || k.area === f.area) && (!f.owner || (f.owner === "none" ? !k.owner : k.definition_changed || !k.thresholds_fit)));
  return <>
    <PageHeader title="KPI catalogue" intro="Every KPI once: one calculation, one unit, one target. The figures are for the month you choose."
                actions={<Download href={`/api/v1/analytics/scorecard?format=csv&${args}`}>Export (CSV)</Download>} />
    <PeriodFilter month={f.month} onMonth={(month) => set({ month })} department={f.department} onDepartment={(department) => set({ department })} departments={card.data?.departments}>
      <TextField label="Search" value={search} onChange={setSearch} />
      <SelectField label="State" value={f.state} onChange={(state) => set({ state })} options={[{ value: "", label: "All states" }, ...Object.entries(TIERS).map(([value, t]) => ({ value, label: t.label }))]} />
      <SelectField label="Area" value={f.area} onChange={(area) => set({ area })} options={[{ value: "", label: "All areas" }, ...(card.data?.areas ?? []).map((a) => ({ value: a, label: a }))]} />
      <SelectField label="Definition" value={f.owner} onChange={(owner) => set({ owner })} options={[{ value: "", label: "All" }, { value: "none", label: "No agreed owner" }, { value: "check", label: "Needs a check" }]} /></PeriodFilter>
    <ErrorBanner error={card.error} />
    {!card.data ? !card.error && <Loading /> : rows.length === 0 ? <Empty title="No KPI matches" /> :
      <DataTable<ScoreRow> label="KPI catalogue" rows={rows} rowKey={(k) => k.id} pageSize={70} columns={[
        { key: "kpi", label: "KPI", className: "col-title", sort: (k) => k.name, cell: (k) => <><Link to={`/analytics/kpis/${k.id}?${args}`}>{k.name}</Link>
          <div className="hint">{k.not_measured ? `Not measured yet: ${k.not_measured}` : !k.available ? "Its module is switched off." : k.area}{f.department && k.available && !k.by_department ? " · site figure" : ""}</div></> },
        { key: "value", label: monthLabel(card.data.month), sort: (k) => k.value, cell: (k) => (k.value === null ? <span className="hint">{k.not_measured ? "Not measured" : k.state_note ?? "No data"}</span> : <strong>{show(k.value, k.unit)}</strong>) },
        { key: "state", label: "State", sort: (k) => Object.keys(TIERS).indexOf(k.tier), cell: (k) => <TierChip tier={k.tier} /> },
        { key: "target", label: "Target", cell: (k) => <>{targetWords(k.target, k.unit)}{k.variance !== null && k.variance !== 0 && <div className="hint">{signed(k.variance, k.unit)}</div>}</> },
        { key: "previous", label: "Month before", sort: (k) => k.previous.value, cell: (k) => (k.previous.value === null ? <span className="hint">No data</span> : show(k.previous.value, k.unit)) },
        { key: "owner", label: "Owner", sort: (k) => k.owner, cell: (k) => <>{k.owner ?? <span className="hint">None agreed</span>}{k.version && <div className="hint">Definition version {k.version}</div>}
          {k.definition_changed && <Chip tone="warn">Calculation changed</Chip>}{!k.thresholds_fit && <Chip tone="warn">Warning values out of date</Chip>}</> }]} />}
  </>;
}

type Version = { id: string; version_no: number; purpose: string; owner_name: string; department_name: string | null; warning_value: number | null; critical_value: number | null; reason: string; effective_from: string; approved_by_name: string; calculation_changed: boolean };
type Governance = { kpi: string; versions: Version[]; thresholds_fit: boolean; target_then: { month: string; kind: Target["kind"]; value: number | null; same: boolean }[]; fingerprint: string;
                    lineage: { tables: string[]; functions: string[]; sources: { code: string; name: string; link: string }[] }; people: { id: string; full_name: string; job_title: string | null }[]; departments: Dept[] };

export function KpiDefinition({ id, name, unit, target, month }: { id: string; name: string; unit: string; target: Target; month: string }) {
  const { me } = useSession();
  const can = useCan();
  const g = useApi<Governance>(`/api/v1/analytics/kpis/${id}/governance?month=${month}`);
  const [open, setOpen] = useState(false);
  const [signing, setSigning] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState("");
  const [form, setForm] = useState({ purpose: "", owner_id: "", department_id: "", warning: "", critical: "", reason: "" });
  if (!g.data) return g.error ? <ErrorBanner error={g.error} /> : <Loading />;
  const { versions, lineage, target_then, people, departments } = g.data;
  const now = versions[0], fixed = target.kind === "min" || target.kind === "max";
  const other = target_then.filter((t) => !t.same);
  const start = () => { setError(null); setForm({ purpose: now?.purpose ?? "", owner_id: people.find((p) => p.full_name === now?.owner_name)?.id ?? "", department_id: departments.find((d) => d.name === now?.department_name)?.id ?? "",
    warning: now?.warning_value?.toString() ?? "", critical: now?.critical_value?.toString() ?? "", reason: "" }); setOpen(true); };
  const values = (v: Version) => [v.warning_value !== null && `warning ${show(v.warning_value, unit)}`, v.critical_value !== null && `critical ${show(v.critical_value, unit)}`].filter(Boolean).join(", ") || "none agreed";
  const data = { purpose: form.purpose, owner_id: form.owner_id, department_id: form.department_id || null, warning_value: form.warning === "" ? null : Number(form.warning), critical_value: form.critical === "" ? null : Number(form.critical), reason: form.reason };
  return <>
    {other.length > 0 && <Banner tone="info">The target has changed since. The states above compare every month with today's target. {other.length === 1 ? "One month" : `${other.length} months`} ran under another one: {
      other.map((t) => `${monthLabel(t.month)} (${targetWords({ ...target, kind: t.kind, value: t.value }, unit).toLowerCase()})`).slice(-4).join(", ")}{other.length > 4 ? " and earlier" : ""}.</Banner>}
    <section className="card"><div className="card-head"><h2>What is agreed about this KPI</h2>{can("kpi.target") && <Button onClick={start}>{now ? "Agree a new version" : "Agree the definition"}</Button>}</div>
      {notice && <Banner tone="success">{notice}</Banner>}
      {!now ? <p className="hint">Nobody has agreed an owner, a purpose or warning values yet. The calculation and the standard target apply.</p> : <dl className="facts">
        <dt>Purpose</dt><dd>{now.purpose}</dd><dt>Owner</dt><dd>{now.owner_name}{now.department_name && `, ${now.department_name}`}</dd><dt>Warning values</dt><dd>{values(now)}</dd>
        <dt>Version</dt><dd>{now.version_no}, in force since {formatDate(now.effective_from, me.tenant.time_zone)}, signed by {now.approved_by_name}</dd></dl>}
      {now?.calculation_changed && <Banner tone="warning">The calculation has changed since this version was signed. Check it and agree a new version.</Banner>}
      {!g.data.thresholds_fit && <Banner tone="warning">The target has moved past the agreed warning or critical value, so they are not used. Agree a new version.</Banner>}
      {versions.length > 1 && <details><summary>Earlier versions</summary><ul className="plain">{versions.slice(1).map((v) => <li key={v.id}>Version {v.version_no}, {formatDate(v.effective_from, me.tenant.time_zone)}: owner {v.owner_name}, {values(v)}. <span className="hint">{v.reason}</span></li>)}</ul></details>}</section>
    <section className="card"><h2>Where the figure comes from</h2>
      {lineage.sources.length === 0 ? <p className="hint">Nothing is recorded for it yet.</p> : <dl className="facts">
        <dt>Records</dt><dd>{lineage.sources.map((s, i) => <span key={s.code}>{i ? ", " : ""}<Link to={s.link}>{s.name}</Link></span>)}</dd>
        <dt>Tables read</dt><dd>{lineage.tables.join(", ")}</dd>{lineage.functions.length > 0 && <><dt>Rules in the database</dt><dd>{lineage.functions.join(", ")}</dd></>}
        <dt>Calculation fingerprint</dt><dd><code>{g.data.fingerprint}</code></dd></dl>}
      <p className="hint">Read from the calculation itself. <Link to="/modules/analytics/data-quality">Data quality and sources</Link> · <Link to={`/modules/analytics/statistics?series=kpi:${id}`}>Analyse this KPI</Link></p></section>
    <Dialog open={open && !signing} title={`Agree the definition of ${name}`} onClose={() => setOpen(false)} footer={<><Button onClick={() => setOpen(false)}>Cancel</Button>
      <Button variant="primary" disabled={form.purpose.trim().length < 10 || !form.owner_id || form.reason.trim().length < 10} onClick={() => setSigning(true)}>Sign</Button></>}>
      <ErrorBanner error={error} />
      <TextArea label="Purpose" value={form.purpose} onChange={(purpose) => setForm({ ...form, purpose })} hint="Which decision this KPI supports." />
      <SelectField find label="Owner" value={form.owner_id} onChange={(owner_id) => setForm({ ...form, owner_id })} options={[{ value: "", label: "Choose" }, ...people.map((p) => ({ value: p.id, label: p.job_title ? `${p.full_name}, ${p.job_title}` : p.full_name }))]} />
      <SelectField label="Department (optional)" value={form.department_id} onChange={(department_id) => setForm({ ...form, department_id })} options={[{ value: "", label: "None" }, ...departments.map((d) => ({ value: d.id, label: d.name }))]} />
      {fixed ? <div className="two-col"><TextField label={`Warning value (${unit}, optional)`} type="number" step="any" value={form.warning} onChange={(warning) => setForm({ ...form, warning })} hint={`The target is met, but close: ${target.kind === "min" ? "above" : "below"} ${show(target.value, unit)}.`} />
        <TextField label={`Critical value (${unit}, optional)`} type="number" step="any" value={form.critical} onChange={(critical) => setForm({ ...form, critical })} hint={`Far off target: ${target.kind === "min" ? "below" : "above"} ${show(target.value, unit)}.`} /></div>
        : <p className="hint">A {target.kind} target has no fixed value, so it cannot have warning values.</p>}
      <TextArea label="Reason" value={form.reason} onChange={(reason) => setForm({ ...form, reason })} hint="For example the management review that agreed it." /></Dialog>
    <SignatureDialog open={signing} title={`Agree the definition of ${name}`} meaning="Approved" signerName={me.user.full_name} needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
      summary={<p>You approve version {(now?.version_no ?? 0) + 1} of the definition of {name}. Earlier versions stay in the record.</p>}
      onSign={async (input: SignatureInput) => {
        try { await api.post(`/api/v1/analytics/kpis/${id}/governance`, { ...data, signature: input.signature }); setSigning(false); setOpen(false); setNotice("Definition agreed."); void g.reload(); }
        catch (e) { const err = e as ApiError; if (err.code === "signature_failed") throw err; setSigning(false); setError(err); }
      }} onClose={() => setSigning(false)} />
  </>;
}
