// Quality management, first part: deviations (report, triage, investigate,
// approve and close) and CAPAs (plan, do, verify effectiveness).
import { useEffect, useState } from "react";
import { ApiError, api } from "../api/client";
import type { Capa, CapaDetail, Department, DeviationDetail, DeviationForm, DeviationRow, SignatureRow } from "../api/types";
import { DataTable, type Column } from "../components/DataTable";
import { LifecyclePanel } from "../components/Lifecycle";
import { ReasonDialog } from "../components/ReasonDialog";
import { FilterBar, useListAddress, useRecordFilters, useSearch, type Filter } from "../components/RecordFilters";
import { FormSteps, RecordHistory, SectionNav, StillNeeded, type Section } from "../components/RecordParts";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { monthLabel } from "../components/MonthChart";
import { Icon } from "../components/icons";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { dueText, formatDate } from "../lib/dates";
import { shown } from "../lib/recordLinks";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { FileChoice, UploadBar, sendFile } from "./NewDocument";

type Person = { id: string; full_name: string; job_title: string | null };
const STATUS: Record<DeviationRow["status"], { label: string; tone: "neutral" | "warn" | "info" | "good" | "bad" }> = {
  reported: { label: "to classify", tone: "warn" },
  investigation: { label: "under investigation", tone: "info" },
  approval: { label: "awaiting approval", tone: "info" },
  closed: { label: "closed", tone: "good" },
  cancelled: { label: "cancelled", tone: "neutral" },
};
const CLASS_TONE = { minor: "neutral", major: "warn", critical: "bad" } as const;
const CAPA_STATUS: Record<Capa["status"], { label: string; tone: "neutral" | "warn" | "info" | "good" | "bad" }> = {
  open: { label: "to do", tone: "warn" }, implemented: { label: "check pending", tone: "info" },
  effective: { label: "effective", tone: "good" }, not_effective: { label: "not effective", tone: "bad" },
  cancelled: { label: "cancelled", tone: "neutral" },
};
const words = (s: string) => s.replace(/_/g, " ");
const people = (list: Person[] | undefined, first: string, exclude: string[] = []) =>
  [{ value: "", label: first }, ...(list ?? []).filter((p) => !exclude.includes(p.id))
    .map((p) => ({ value: p.id, label: `${p.full_name}${p.job_title ? ` (${p.job_title})` : ""}` }))];
const localNow = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };
const addDays = (n: number) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);

const REPORT_STEPS = ["What happened", "Where and when", "What was done", "Check and report"];

/** Reporting a deviation, in steps. It cannot be changed after it is sent, so the last step shows it once more. */
function ReportDeviation({ open, onClose, about }: { open: boolean; onClose: () => void; about?: string }) {
  const { me } = useSession();
  const { navigate } = useRouter();
  const form = useApi<DeviationForm>(open ? "/api/v1/deviations/form" : null);
  const departments = useApi<Department[]>(open ? "/api/v1/departments" : null);
  const [f, setF] = useState(() => ({ title: "", description: "", category: "", department_id: "", location: "", batches: about ?? "",
    occurred_at: localNow(), discovered_at: localNow(), immediate_action: "" }));
  const [at, setAt] = useState(0);
  const [tried, setTried] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [saving, setSaving] = useState(false);
  const server = (error?.details.fields as Record<string, string> | undefined) ?? {};
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const times = { occurred_at: f.occurred_at ? "" : "Say when it happened.",
    discovered_at: !f.discovered_at ? "Say when it was found." : f.occurred_at && f.discovered_at < f.occurred_at ? "It cannot be found before it happened." : "" };
  const problems: Record<string, string>[] = [
    { title: f.title.trim().length < 5 ? "Say in a few words what happened (at least 5 characters)." : "",
      description: f.description.trim().length < 10 ? "Describe what was seen (at least 10 characters)." : "", category: f.category ? "" : "Choose the kind of deviation." },
    times,
    { immediate_action: f.immediate_action.trim().length < 3 ? "Say what was done straight away, or that nothing was needed." : "" }, {}];
  const bad = (i: number) => Object.values(problems[i]).some(Boolean);
  const err = (k: string) => (tried && problems[at][k]) || server[k] || undefined;
  const next = () => { if (bad(at)) { setTried(true); return; } setTried(false); setAt(at + 1); };
  const batches = f.batches.split(/[,\s]+/).filter(Boolean);
  const report = async () => {
    setError(null); setSaving(true);
    try {
      const out = await api.post<{ id: string; number: string }>("/api/v1/deviations", {
        ...f, department_id: f.department_id || null, location: f.location || null, batches,
        occurred_at: new Date(f.occurred_at).toISOString(), discovered_at: new Date(f.discovered_at).toISOString() });
      navigate(`/deviations/${out.id}`);
    } catch (e) {
      setError(e as ApiError);
      const fields = Object.keys(((e as ApiError).details?.fields as Record<string, string> | undefined) ?? {});
      if (fields.length) setAt(fields.some((k) => ["batches", "discovered_at", "occurred_at", "location"].includes(k)) ? 1 : fields.includes("immediate_action") ? 2 : 0);
    } finally { setSaving(false); }
  };
  return (
    <Dialog open={open} wide title="Report a deviation" onClose={onClose} footer={
      <><Button onClick={onClose}>Cancel</Button>{at > 0 && <Button onClick={() => setAt(at - 1)}>Back</Button>}
        {at < 3 ? <Button variant="primary" onClick={next}>Continue</Button>
          : <Button variant="primary" busy={saving} disabled={[0, 1, 2].some(bad)} onClick={() => void report()}>Report</Button>}</>}>
      <ErrorBanner error={error} />
      <FormSteps names={REPORT_STEPS} at={at} />
      {at === 0 && <>
        <TextField label="What happened, in a few words" value={f.title} onChange={set("title")} error={err("title")} maxLength={200} />
        <TextArea label="Description" value={f.description} onChange={set("description")} error={err("description")}
                  hint="What was seen, where, and how it differs from the procedure or limit." />
        <SelectField label="Kind" value={f.category} onChange={set("category")} error={err("category")}
                     options={[{ value: "", label: "Choose" }, ...(form.data?.categories ?? []).map((c) => ({ value: c, label: words(c) }))]} />
      </>}
      {at === 1 && <div className="two-col">
        <SelectField label="Department" value={f.department_id} onChange={set("department_id")}
                     options={[{ value: "", label: "Not one department" }, ...(departments.data ?? []).map((d) => ({ value: d.id, label: d.name }))]} />
        <TextField label="Where" value={f.location} onChange={set("location")} hint="Optional. Room, line or equipment." />
        <TextField label="Batches affected" value={f.batches} onChange={set("batches")} hint="Optional. Separate with commas." error={err("batches")} />
        <span />
        <TextField label="When it happened" type="datetime-local" value={f.occurred_at} onChange={set("occurred_at")} error={err("occurred_at")} />
        <TextField label="When it was found" type="datetime-local" value={f.discovered_at} onChange={set("discovered_at")} error={err("discovered_at")} />
      </div>}
      {at === 2 && <TextArea label="What was done straight away" value={f.immediate_action} onChange={set("immediate_action")} error={err("immediate_action")} rows={5}
                             hint="For example: stock quarantined, line stopped, supervisor told." />}
      {at === 3 && <>
        <p>Check the report. It is sent to quality assurance and cannot be changed afterwards; go back to correct it.</p>
        <dl className="facts">
          <dt>What happened</dt><dd>{f.title}</dd><dt>Description</dt><dd className="pre">{f.description}</dd><dt>Kind</dt><dd>{words(f.category)}</dd>
          <dt>Department</dt><dd>{departments.data?.find((d) => d.id === f.department_id)?.name ?? "Not one department"}</dd>
          <dt>Where</dt><dd>{f.location || "left empty"}</dd><dt>Batches affected</dt><dd>{batches.join(", ") || "none named"}</dd>
          <dt>Happened</dt><dd>{f.occurred_at && formatDateTime(new Date(f.occurred_at).toISOString(), me.tenant.time_zone)}</dd>
          <dt>Found</dt><dd>{f.discovered_at && formatDateTime(new Date(f.discovered_at).toISOString(), me.tenant.time_zone)}</dd>
          <dt>Done straight away</dt><dd className="pre">{f.immediate_action}</dd></dl>
      </>}
    </Dialog>
  );
}

/** The month it was reported in, as the company's clock has it: the same month the charts count it in. */
const monthOf = (iso: string, zone: string) => new Intl.DateTimeFormat("sv-SE", { year: "numeric", month: "2-digit", timeZone: zone }).format(new Date(iso));
const deviationFilters = (zone: string): Filter<DeviationRow>[] => [
  { key: "class", label: "Class", of: (d) => d.classification ?? "none", word: (v) => (v === "none" ? "not classified yet" : v) },
  { key: "category", label: "Kind", of: (d) => d.category }, { key: "department", label: "Department", of: (d) => d.department_name ?? "No department" },
  { key: "investigator", label: "Investigator", of: (d) => d.investigator_name },
  { key: "month", label: "Reported in", of: (d) => monthOf(d.reported_at, zone), word: monthLabel }];
const DEVIATION_VIEWS = [{ key: "valid", label: "not cancelled", quiet: true, test: (d: DeviationRow) => d.status !== "cancelled" }, { key: "late", label: "overdue", test: (d: DeviationRow) => d.overdue }];

export function Deviations() {
  const { me } = useSession();
  const can = useCan();
  const address = useListAddress();
  const search = useSearch();
  const { typed, openOnly } = search;
  const list = useApi<DeviationRow[]>(`/api/v1/deviations?open_only=${openOnly}${typed ? `&search=${encodeURIComponent(typed)}` : ""}`);
  const mayReport = can("deviation.report");
  const [reporting, setReporting] = useState(mayReport && new URLSearchParams(window.location.search).get("report") === "1");  // opened from a document
  const about = address.get("report"), wanted = address.get("new") === "1" || about !== "";  // report: a lot or batch the report is about
  useEffect(() => { if (wanted && mayReport) setReporting(true); }, [wanted]);
  const filters = useRecordFilters(list.data, { statusOf: (d) => d.status, statusWord: (s) => STATUS[s as DeviationRow["status"]]?.label ?? s, filters: deviationFilters(me.tenant.time_zone), views: DEVIATION_VIEWS });
  return (
    <>
      <PageHeader title="Deviations" intro="Anything that departs from an approved procedure, specification or standard. Report it as soon as you see it."
                  actions={mayReport && <Button variant="primary" icon="plus" onClick={() => setReporting(true)}>Report a deviation</Button>} />
      <FilterBar search={search} hint="Number, title or batch" state={filters} label="Deviations" />
      <ErrorBanner error={list.error} />
      {list.error ? null : !list.data ? <Loading /> : list.data.length === 0
        ? <Empty title={typed ? `No deviations match "${typed}"` : openOnly ? "No open deviations" : "No deviations"}>
            {typed ? <Button onClick={() => search.setText("")}>Clear the search</Button> : openOnly && <Button onClick={() => search.setOpenOnly(false)}>Show closed ones too</Button>}</Empty>
        : filters.shown.length === 0 ? <Empty title="No deviations match these filters"><Button onClick={filters.clear}>Clear filters</Button></Empty>
        : <DataTable label="Deviations" rows={filters.shown} rowKey={(d) => d.id} busy={list.loading} rowClass={(d) => (d.overdue ? "row-late" : undefined)} columns={[
            { key: "number", label: "Number", className: "col-id", sort: (d) => d.number, cell: (d) => <Link to={`/deviations/${d.id}`}>{d.number}</Link> },
            { key: "title", label: "Title", className: "col-title", sort: (d) => d.title, cell: (d) => <>{d.title}<div className="hint">{words(d.category)} · reported by {d.reported_by_name}</div></> },
            { key: "class", label: "Class", sort: (d) => (d.classification ? ["minor", "major", "critical"].indexOf(d.classification) : null),
              cell: (d) => (d.classification ? <Chip tone={CLASS_TONE[d.classification]}>{d.classification}</Chip> : "—") },
            { key: "status", label: "Status", sort: (d) => STATUS[d.status].label,
              cell: (d) => <span className="chips"><Chip tone={STATUS[d.status].tone}>{STATUS[d.status].label}</Chip>{d.overdue && <Chip tone="bad">overdue</Chip>}</span> },
            { key: "investigator", label: "Investigator", sort: (d) => d.investigator_name, cell: (d) => d.investigator_name ?? "—" },
            { key: "due", label: "Due", className: "col-date", sort: (d) => d.due_date, cell: (d) => formatDate(d.due_date) },
            { key: "batches", label: "Batches", cell: (d) => d.batches.join(", ") || "—" }]} />}
      {mayReport && <ReportDeviation open={reporting} about={about} onClose={() => { setReporting(false); if (wanted) address.set({ report: "" }); }} />}
    </>
  );
}

export function DeviationPage({ id }: { id: string }) {
  const { me } = useSession();
  const can = useCan();
  const data = useApi<DeviationDetail>(`/api/v1/deviations/${id}`);
  const form = useApi<DeviationForm>("/api/v1/deviations/form");
  const staff = useApi<Person[]>(can("deviation.triage") || can("capa.manage") ? "/api/v1/people-directory" : null);
  const [triage, setTriage] = useState({ classification: "", reason: "", investigator_id: "", due_date: "" });
  const [inv, setInv] = useState<Record<string, string> | null>(null);
  const [capa, setCapa] = useState<{ kind: string; action: string; owner_id: string; due_date: string; effectiveness_criteria: string; effectiveness_due: string } | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [cancelReason, setCancelReason] = useState("");
  const [returning, setReturning] = useState(false);
  const [moving, setMoving] = useState<{ classification: string; investigator_id: string; due_date: string; reason: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [closing, setClosing] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  if (data.error && !data.data) return <ErrorBanner error={data.error} />;
  if (!data.data) return <Loading />;
  const { deviation: d, capas, signatures } = data.data;
  const fields = (error?.details.fields as Record<string, string> | undefined) ?? {};
  const isInvestigator = d.investigator_id === me.user.id && can("deviation.investigate");
  const draft = inv ?? { root_cause_method: d.root_cause_method ?? "", root_cause_category: d.root_cause_category ?? "",
    root_cause: d.root_cause ?? "", product_impact: d.product_impact ?? "", other_batches: d.other_batches ?? "",
    conclusion: d.conclusion ?? "", no_capa_reason: d.no_capa_reason ?? "" };
  const run = async (fn: () => Promise<unknown>, done: string) => {
    setError(null); setNotice(null); setBusy(true);
    try { await fn(); setInv(null); await data.reload(); setNotice(done); } catch (e) { setError(e as ApiError); } finally { setBusy(false); }
  };
  const saveInv = () => api.put(`/api/v1/deviations/${id}/investigation`, { row_version: d.row_version, ...draft,
    root_cause_method: draft.root_cause_method || null, root_cause_category: draft.root_cause_category || null,
    no_capa_reason: draft.no_capa_reason || null });
  const liveCapas = capas.filter((c) => c.status !== "cancelled");
  const needsCapa = (d.classification === "major" || d.classification === "critical") && liveCapas.length === 0;

  const zone = me.tenant.time_zone;
  const outsider = d.investigator_id !== me.user.id && d.reported_by !== me.user.id;
  const investigated = d.status === "investigation" || d.status === "approval" || d.status === "closed";
  const showCapas = d.status !== "cancelled" && (d.status !== "reported" || capas.length > 0);
  const mayPlan = (d.status === "reported" || d.status === "investigation") && can("capa.manage");
  const nav: Section[] = [{ id: "report", label: "What was reported" }, ...(d.status === "reported" && can("deviation.triage") ? [{ id: "classify", label: "Classify" }] : []),
    ...(investigated ? [{ id: "investigation", label: "Investigation" }] : []), ...(showCapas ? [{ id: "capas", label: "CAPAs", count: capas.length }] : []),
    ...(signatures.length ? [{ id: "signatures", label: "Signatures", count: signatures.length }] : []), ...(can("audit.read") ? [{ id: "history", label: "Activity history" }] : [])];
  const jump = (id: string) => { const el = document.getElementById(id); el?.scrollIntoView({ block: "start" }); el?.focus({ preventScroll: true }); };
  const step = d.status === "reported" && can("deviation.triage")
      ? <><p>Read the report, then classify it and name the investigator.</p><div className="action-row"><Button variant="primary" onClick={() => jump("classify")}>Go to the classification</Button></div></>
    : d.status === "investigation" && isInvestigator
      ? <><p>Write the investigation{d.due_date ? `; it is due ${formatDate(d.due_date)}` : ""}. You can save it as often as you need before you submit it.</p>
          <div className="action-row"><Button variant="primary" onClick={() => jump("investigation")}>Go to the investigation</Button></div></>
    : d.status === "approval" && can("deviation.approve") && outsider
      ? <><p>Check that the root cause is supported, the impact on product and other batches is assessed, and the CAPAs address the cause.</p>
          <div className="action-row"><Button variant="primary" onClick={() => setClosing(true)}>Approve and close</Button><Button onClick={() => setReturning(true)}>Return to the investigator</Button></div></>
    : undefined;

  return (
    <>
      <PageHeader title={`${d.number} ${d.title}`} intro={`Reported by ${d.reported_by_name} ${formatDateTime(d.reported_at, me.tenant.time_zone)}`}
                  status={<span className="chips"><Chip tone={STATUS[d.status].tone}>{STATUS[d.status].label}</Chip>
                    {d.classification && <Chip tone={CLASS_TONE[d.classification]}>{d.classification}</Chip>}
                    {d.overdue && <Chip tone="bad">investigation overdue</Chip>}
                    {d.reported_late && <Chip tone="warn">reported more than a day after it was found</Chip>}</span>}
                  actions={<>{d.status === "investigation" && can("deviation.triage") && <Button onClick={() => { setError(null);
                      setMoving({ classification: d.classification ?? "", investigator_id: d.investigator_id ?? "", due_date: d.due_date ?? "", reason: "" }); }}>Reassign</Button>}
                    <Link to="/modules/quality" className="btn btn-secondary">All deviations</Link></>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      {d.returned_reason && d.status === "investigation" && <Banner tone="warning">Returned by the approver: {d.returned_reason}</Banner>}
      {d.status === "cancelled" && <Banner tone="info">Cancelled: {d.cancel_reason}</Banner>}
      <ErrorBanner error={moving || capa ? null : error} />
      <LifecyclePanel kind="/deviations" rec={d} zone={zone} idle={d.status === "approval" && !outsider && can("deviation.approve")
        ? "Someone who neither reported nor investigated this deviation approves it." : "There is no step for you here now."}>{step}</LifecyclePanel>
      <SectionNav sections={nav} />
      <section className="card" id="report" tabIndex={-1}>
        <h2>What was reported</h2>
        <p className="pre">{shown(d.description)}</p>
        <dl className="facts">
          <dt>Kind</dt><dd>{words(d.category)}</dd>
          <dt>Where</dt><dd>{[d.department_name, d.location].filter(Boolean).join(", ") || "—"}</dd>
          <dt>Batches</dt><dd>{d.batches.join(", ") || "none named"}</dd>
          <dt>Happened</dt><dd>{formatDateTime(d.occurred_at, me.tenant.time_zone)}</dd>
          <dt>Found</dt><dd>{formatDateTime(d.discovered_at, me.tenant.time_zone)}</dd>
          <dt>Done straight away</dt><dd>{shown(d.immediate_action)}</dd>
          {d.classification && <><dt>Classified</dt><dd>{d.classification} by {d.triaged_by_name}: {d.classification_reason}</dd>
            <dt>Investigator</dt><dd>{d.investigator_name}, due {formatDate(d.due_date)}</dd></>}
        </dl>
      </section>

      {d.status === "reported" && can("deviation.triage") && (
        <section className="card" id="classify" tabIndex={-1}>
          <h2>Classify and assign</h2>
          <div className="two-col">
            <SelectField label="Classification" value={triage.classification}
                         onChange={(v) => setTriage({ ...triage, classification: v, due_date: v ? addDays(form.data?.investigation_days[v] ?? 30) : "" })}
                         options={[{ value: "", label: "Choose" }, { value: "minor", label: "Minor" }, { value: "major", label: "Major" }, { value: "critical", label: "Critical" }]}
                         hint="Critical: may affect patient safety. Major: may affect product quality. Minor: no effect expected." />
            <SelectField label="Investigator" value={triage.investigator_id} onChange={(v) => setTriage({ ...triage, investigator_id: v })}
                         options={people(staff.data, "Choose the investigator")} find />
            <TextField label="Investigation due" type="date" value={triage.due_date} onChange={(v) => setTriage({ ...triage, due_date: v })} />
          </div>
          <TextArea label="Why this classification" value={triage.reason} onChange={(v) => setTriage({ ...triage, reason: v })} />
          <div className="action-row">
            <Button variant="primary" busy={busy} disabled={!triage.classification || !triage.investigator_id || triage.reason.trim().length < 3}
                    onClick={() => void run(() => api.post(`/api/v1/deviations/${id}/triage`, { row_version: d.row_version, ...triage, due_date: triage.due_date || null }),
                                            "Classified and assigned to the investigator.")}>Classify and assign</Button>
            <Button onClick={() => setCancelling(true)}>Not a deviation</Button>
          </div>
          <StillNeeded labels={[...(triage.classification ? [] : ["Classification"]), ...(triage.investigator_id ? [] : ["Investigator"]), ...(triage.reason.trim().length < 3 ? ["Why this classification"] : [])]} />
        </section>
      )}

      {investigated && (
        <section className="card" id="investigation" tabIndex={-1}>
          <h2>Investigation</h2>
          {d.status === "investigation" && isInvestigator ? (
            <>
              <div className="two-col">
                <SelectField label="How the root cause was found" value={draft.root_cause_method} onChange={(v) => setInv({ ...draft, root_cause_method: v })}
                             options={[{ value: "", label: "Choose" }, ...(form.data?.root_cause_methods ?? []).map((m) => ({ value: m, label: words(m) }))]} />
                <SelectField label="Kind of root cause" value={draft.root_cause_category} onChange={(v) => setInv({ ...draft, root_cause_category: v })}
                             options={[{ value: "", label: "Choose" }, ...(form.data?.root_cause_categories ?? []).map((m) => ({ value: m, label: words(m) }))]} />
              </div>
              <TextArea label="Root cause" value={draft.root_cause} onChange={(v) => setInv({ ...draft, root_cause: v })} error={fields.root_cause} />
              <TextArea label="Impact on the product" value={draft.product_impact} onChange={(v) => setInv({ ...draft, product_impact: v })} error={fields.product_impact} />
              <TextArea label="Other batches or products affected" value={draft.other_batches} onChange={(v) => setInv({ ...draft, other_batches: v })} error={fields.other_batches} />
              <TextArea label="Conclusion" value={draft.conclusion} onChange={(v) => setInv({ ...draft, conclusion: v })} error={fields.conclusion} />
              {needsCapa && <TextArea label="Why no CAPA is needed" value={draft.no_capa_reason} onChange={(v) => setInv({ ...draft, no_capa_reason: v })}
                                      error={fields.no_capa_reason} hint="A major or critical deviation needs a CAPA, or this reason." />}
              <div className="action-row">
                <Button busy={busy} onClick={() => void run(saveInv, "Investigation saved.")}>Save</Button>
                <Button variant="primary" busy={busy} onClick={() => void run(async () => {
                  const saved = inv ? await saveInv() as { row_version: number } : { row_version: d.row_version };
                  await api.post(`/api/v1/deviations/${id}/submit`, { row_version: saved.row_version });
                }, "Investigation submitted for approval.")}>Submit for approval</Button>
              </div>
            </>
          ) : d.root_cause ? (
            <dl className="facts">
              <dt>Method</dt><dd>{words(d.root_cause_method ?? "—")}</dd>
              <dt>Root cause</dt><dd>{words(d.root_cause_category ?? "")}: {shown(d.root_cause)}</dd>
              <dt>Product impact</dt><dd>{shown(d.product_impact)}</dd>
              <dt>Other batches</dt><dd>{shown(d.other_batches)}</dd>
              <dt>Conclusion</dt><dd>{shown(d.conclusion)}</dd>
              {d.no_capa_reason && <><dt>No CAPA because</dt><dd>{shown(d.no_capa_reason)}</dd></>}
            </dl>
          ) : <p className="hint">{d.investigator_name} has not written the investigation yet.</p>}
        </section>
      )}

      {showCapas && (
        <section className="card" id="capas" tabIndex={-1}>
          <div className="card-head"><h2>CAPAs</h2>
            {mayPlan &&
              <Button icon="plus" onClick={() => setCapa({ kind: "corrective", action: "", owner_id: d.investigator_id ?? "", due_date: addDays(30),
                                               effectiveness_criteria: "", effectiveness_due: addDays(120) })}>Plan a CAPA</Button>}</div>
          {capas.length === 0 ? <p className="hint">No CAPAs planned.</p> : <CapaTable capas={capas} showDeviation={false} />}
        </section>
      )}

      {signatures.length > 0 && (
        <Signatures list={signatures} zone={zone} word={(m) => (m === "approved" ? "Approved and closed" : m === "rejected" ? "Cancelled" : m)} />
      )}
      <RecordHistory table="quality.deviation" id={id} />

      <Dialog open={moving !== null} title={`Reassign ${d.number}`} onClose={() => setMoving(null)} footer={
        <><Button onClick={() => setMoving(null)}>Cancel</Button>
          <Button variant="primary" busy={busy} disabled={!moving || !moving.classification || !moving.investigator_id || !moving.due_date || moving.reason.trim().length < 3}
                  onClick={() => moving && void run(async () => { await api.post(`/api/v1/deviations/${id}/reassign`, { row_version: d.row_version, ...moving }); setMoving(null); }, "Reassigned.")}>Reassign</Button></>}>
        <ErrorBanner error={error} />
        {moving && <>
          <SelectField label="Classification" value={moving.classification} onChange={(v) => setMoving({ ...moving, classification: v })}
                       options={[{ value: "minor", label: "Minor" }, { value: "major", label: "Major" }, { value: "critical", label: "Critical" }]} />
          <SelectField label="Investigator" value={moving.investigator_id} onChange={(v) => setMoving({ ...moving, investigator_id: v })} options={people(staff.data, "Choose the investigator")} find />
          <TextField label="Investigation due" type="date" value={moving.due_date} onChange={(v) => setMoving({ ...moving, due_date: v })} />
          <TextArea label="Reason" value={moving.reason} onChange={(v) => setMoving({ ...moving, reason: v })} hint="Kept in the audit trail with this change." />
        </>}
      </Dialog>
      <Dialog open={capa !== null} wide title={`Plan a CAPA for ${d.number}`} onClose={() => setCapa(null)} footer={
        <><Button onClick={() => setCapa(null)}>Cancel</Button>
          <Button variant="primary" busy={busy} disabled={!capa || capa.action.length < 10 || !capa.owner_id || capa.effectiveness_criteria.length < 10}
                  onClick={() => capa && void run(async () => { await api.post("/api/v1/capas", { ...capa, deviation_id: id, source: "deviation" }); setCapa(null); }, "CAPA planned.")}>Plan</Button></>}>
        <ErrorBanner error={error} />
        {capa && <>
          <SelectField label="Kind" value={capa.kind} onChange={(v) => setCapa({ ...capa, kind: v })}
                       options={[{ value: "corrective", label: "Corrective: removes the cause" }, { value: "preventive", label: "Preventive: stops it elsewhere" }]} />
          <TextArea label="Action" value={capa.action} onChange={(v) => setCapa({ ...capa, action: v })} />
          <div className="two-col">
            <SelectField label="Owner" value={capa.owner_id} onChange={(v) => setCapa({ ...capa, owner_id: v })} options={people(staff.data, "Choose the owner")} find />
            <TextField label="Due" type="date" value={capa.due_date} onChange={(v) => setCapa({ ...capa, due_date: v })} />
          </div>
          <TextArea label="How its effect will be judged" value={capa.effectiveness_criteria} onChange={(v) => setCapa({ ...capa, effectiveness_criteria: v })}
                    hint="Measurable, e.g. no repeat of the deviation in three months." />
          <TextField label="Effectiveness check on" type="date" value={capa.effectiveness_due} onChange={(v) => setCapa({ ...capa, effectiveness_due: v })} />
        </>}
      </Dialog>
      <ReasonDialog open={returning} title="Return to the investigator" action="Return" onClose={() => setReturning(false)}
        onConfirm={async (r) => { await api.post(`/api/v1/deviations/${id}/return`, { row_version: d.row_version, reason: r });
          setReturning(false); setNotice("Returned to the investigator."); void data.reload(); }}>
        <p>Say what the investigation still needs.</p></ReasonDialog>
      <SignatureDialog open={closing} title={`Approve and close ${d.number}`} meaning="Approved" signerName={me.user.full_name}
                       needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={<p>You approve the investigation of {d.number} ({d.classification}): {d.root_cause} {liveCapas.length ? `CAPAs: ${liveCapas.map((c) => c.number).join(", ")}.` : ""}</p>}
                       onSign={async (input: SignatureInput) => {
                         await api.post(`/api/v1/deviations/${id}/close`, { row_version: d.row_version, comment: input.reason || null, signature: input.signature });
                         setClosing(false); setNotice(`${d.number} is closed.`); void data.reload();
                       }} onClose={() => setClosing(false)} />
      <SignatureDialog open={cancelling} title={`Cancel ${d.number}`} meaning="Rejected" signerName={me.user.full_name}
                       needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={<TextArea label="Why this is not a deviation" value={cancelReason} onChange={setCancelReason} />}
                       onSign={async (input: SignatureInput) => {
                         await api.post(`/api/v1/deviations/${id}/cancel`, { row_version: d.row_version, reason: cancelReason, signature: input.signature });
                         setCancelling(false); setNotice(`${d.number} is cancelled.`); void data.reload();
                       }} onClose={() => setCancelling(false)} />
    </>
  );
}

function Signatures({ list, zone, word }: { list: SignatureRow[]; zone: string; word: (meaning: string) => string }) {
  return (
    <section className="card" id="signatures" tabIndex={-1}><h2>Signatures</h2>
      <ul className="plain sig-list">{list.map((s) => <li key={s.id}><Icon name={s.meaning === "rejected" ? "ban" : "check"} size={16} /><div>{word(s.meaning)} by {s.signer_name}
        <span className="hint"> {formatDateTime(s.signed_at, zone)}{s.reason ? ` · ${s.reason}` : ""}</span></div></li>)}</ul>
    </section>
  );
}

function CapaTable({ capas, showDeviation, onAction }: { capas: Capa[]; showDeviation: boolean;
  onAction?: (c: Capa, what: "implement" | "verify") => void }) {
  const { me } = useSession();
  const can = useCan();
  const mayOpen = (c: Capa) => can("quality.read") || c.owner_id === me.user.id;
  const columns: Column<Capa>[] = [
    { key: "number", label: "Number", className: "col-id", sort: (c) => c.number, cell: (c) => <>{mayOpen(c) ? <Link to={`/capas/${c.id}`}>{c.number}</Link> : c.number}<div className="hint">{c.kind}</div></> },
    ...(showDeviation ? [{ key: "from", label: "From", className: "col-id", cell: (c: Capa) => (c.deviation_id ? <Link to={`/deviations/${c.deviation_id}`}>{c.deviation_number}</Link> : words(c.source)) }] : []),
    { key: "action", label: "Action", className: "col-title", cell: (c) => <>{c.action}<div className="hint">Effective when: {c.effectiveness_criteria}</div></> },
    { key: "owner", label: "Owner", sort: (c) => c.owner_name, cell: (c) => c.owner_name },
    { key: "due", label: "Due", className: "col-date", sort: (c) => c.due_date, cell: (c) => <>{formatDate(c.due_date)}{c.overdue && <div><Chip tone="bad">overdue</Chip></div>}</> },
    { key: "check", label: "Check on", className: "col-date", sort: (c) => c.effectiveness_due, cell: (c) => <>{formatDate(c.effectiveness_due)}{c.check_due && <div><Chip tone="warn">due now</Chip></div>}</> },
    { key: "status", label: "Status", sort: (c) => CAPA_STATUS[c.status].label, cell: (c) => <Chip tone={CAPA_STATUS[c.status].tone}>{CAPA_STATUS[c.status].label}</Chip> },
    ...(onAction && capas.some((c) => capaStep(c, me.user.id, can)) ? [{ key: "do", label: "Actions", className: "actions-cell", cell: (c: Capa) => { const step = capaStep(c, me.user.id, can); return <>
      {step === "implement" && <Button variant="primary" onClick={() => onAction(c, "implement")}>Record as done</Button>}
      {step === "verify" && <Button variant={c.check_due ? "primary" : "secondary"} onClick={() => onAction(c, "verify")}>Check effectiveness</Button>}</>; } }] : []),
  ];
  return <DataTable label="CAPAs" rows={capas} columns={columns} rowKey={(c) => c.id} quiet={!showDeviation} rowClass={(c) => (c.overdue ? "row-late" : undefined)} />;
}

/** Implementation is the owner's step, the check of its effect someone else's: never the same person, never one step. */
function capaStep(c: Capa, me: string, can: (p: string) => boolean): "implement" | "verify" | null {
  if (c.status === "open" && c.owner_id === me) return "implement";
  return c.status === "implemented" && can("capa.verify") && c.owner_id !== me ? "verify" : null;
}

/** The two steps of a CAPA as dialogs, used by the list and by the CAPA's own page. */
function CapaSteps({ capa, what, onClose, onDone }: { capa: Capa | null; what: "implement" | "verify" | null; onClose: () => void; onDone: (message: string) => void }) {
  const { me } = useSession();
  const can = useCan();
  const [text, setText] = useState("");
  const [effective, setEffective] = useState<"" | "yes" | "no">("");
  const [signing, setSigning] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [sent, setSent] = useState<{ file: File; id: string } | null>(null);
  const [part, setPart] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  useEffect(() => { setText(""); setEffective(""); setSigning(false); setFile(null); setSent(null); setPart(null); setError(null); }, [capa?.id, what]);
  const save = async () => {
    if (!capa) return;
    setBusy(true); setError(null);
    try {
      // a file that has arrived is not sent again when only the record was refused
      let evidence = file && sent?.file === file ? sent.id : null;
      if (file && !evidence) { setPart(0); evidence = await sendFile(file, setPart); setSent({ file, id: evidence }); }
      await api.post(`/api/v1/capas/${capa.id}/implement`, { row_version: capa.row_version, implementation: text, evidence_file_id: evidence });
      onDone(`${capa.number} recorded as done. Its effectiveness is checked on ${formatDate(capa.effectiveness_due)}.`);
    } catch (e) { setError(e as ApiError); } finally { setBusy(false); setPart(null); }
  };
  return (
    <>
      <Dialog open={capa !== null && what === "implement"} title={capa ? `Record ${capa.number} as done` : ""} onClose={onClose} footer={
        <><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy} disabled={text.trim().length < 10} onClick={() => void save()}>Save</Button></>}>
        <ErrorBanner error={error} />
        {capa && <p>{capa.action}</p>}
        <TextArea label="What was done" value={text} onChange={setText} hint="Include references: work order, document version, training record." />
        {can("files.upload") && <FileChoice label="Evidence (optional)" hint="PDF, Word, Excel, picture, CSV or text: a report, a photograph, a signed form." file={file} onFile={setFile} />}
        <UploadBar part={part} />
        <p className="hint">This records the work as done. Whether it worked is checked later by someone else.</p>
      </Dialog>
      <Dialog open={capa !== null && what === "verify" && !signing} title={capa ? `Check ${capa.number}` : ""} onClose={() => { if (!signing) onClose(); }} footer={
        <><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!effective || text.trim().length < 10} onClick={() => setSigning(true)}>Sign</Button></>}>
        {capa && <><p>{capa.action}</p><dl className="facts"><dt>Effective when</dt><dd>{capa.effectiveness_criteria}</dd><dt>Done</dt><dd className="pre">{capa.implementation}</dd></dl>
          {!capa.check_due && <Banner tone="info">The check is planned for {formatDate(capa.effectiveness_due)}. Record it earlier only when the evidence is already complete.</Banner>}</>}
        <SelectField label="Did it work?" value={effective} onChange={(v) => setEffective(v as "" | "yes" | "no")}
                     options={[{ value: "", label: "Choose" }, { value: "yes", label: "Yes, effective" }, { value: "no", label: "No, not effective" }]} />
        <TextArea label="What showed it" value={text} onChange={setText} />
        {effective === "no" && <p className="hint">Plan a new CAPA after recording this.</p>}
      </Dialog>
      <SignatureDialog open={signing} title="CAPA effectiveness" meaning="Verified" signerName={me.user.full_name} needsCode={me.signature_needs_code}
                       reasonRequired={false} reasonLabel="Comment"
                       summary={capa && <p>{capa.number}: {effective === "yes" ? "effective" : "not effective"}. {text}</p>}
                       onSign={async (input: SignatureInput) => {
                         if (!capa) return;
                         await api.post(`/api/v1/capas/${capa.id}/verify`, { row_version: capa.row_version, effective: effective === "yes", result: text, signature: input.signature });
                         setSigning(false); onDone(`${capa.number} recorded as ${effective === "yes" ? "effective" : "not effective"}.`);
                       }} onClose={() => setSigning(false)} />
    </>
  );
}

const CAPA_FILTERS: Filter<Capa>[] = [
  { key: "kind", label: "Kind", of: (c) => c.kind }, { key: "source", label: "From", of: (c) => c.source }, { key: "owner", label: "Owner", of: (c) => c.owner_name }];
const CAPA_VIEWS = [{ key: "late", label: "overdue", test: (c: Capa) => c.overdue }, { key: "check", label: "check due", test: (c: Capa) => c.check_due }];

export function Capas() {
  const can = useCan();
  const { get, set } = useListAddress();
  const mine = !can("quality.read") || get("mine") === "1", openOnly = get("all") !== "1";
  const list = useApi<Capa[]>(`/api/v1/capas?mine=${mine}&open_only=${openOnly}`);
  const [doing, setDoing] = useState<{ capa: Capa; what: "implement" | "verify" } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const filters = useRecordFilters(list.data, { statusOf: (c) => c.status, statusWord: (s) => CAPA_STATUS[s as Capa["status"]]?.label ?? s, filters: CAPA_FILTERS, views: CAPA_VIEWS });
  return (
    <>
      <PageHeader title="CAPAs" intro="Corrective and preventive actions. The owner records what was done; someone else checks that it worked." />
      <FilterBar state={filters} label="CAPAs">
        {can("quality.read") && <Checkbox label="Only mine" checked={mine} onChange={(v) => set({ mine: v ? "1" : "" })} />}
        <Checkbox label="Open only" checked={openOnly} onChange={(v) => set({ all: v ? "" : "1", status: "", view: "" })} />
      </FilterBar>
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={list.error} />
      {list.error ? null : !list.data ? <Loading /> : list.data.length === 0 ? <Empty title="No CAPAs">{openOnly && <Button onClick={() => set({ all: "1" })}>Show closed ones too</Button>}</Empty>
        : filters.shown.length === 0 ? <Empty title="No CAPAs match these filters"><Button onClick={filters.clear}>Clear filters</Button></Empty>
        : <CapaTable capas={filters.shown} showDeviation onAction={(capa, what) => { setNotice(null); setDoing({ capa, what }); }} />}
      <CapaSteps capa={doing?.capa ?? null} what={doing?.what ?? null} onClose={() => setDoing(null)}
                 onDone={async (message) => { setDoing(null); await list.reload(); setNotice(message); }} />
    </>
  );
}

const SOURCE_PAGE: Record<string, string> = { complaint: "/quality/complaints/", management_review: "/quality/reviews/" };

export function CapaPage({ id }: { id: string }) {
  const { me } = useSession();
  const can = useCan();
  const data = useApi<CapaDetail>(`/api/v1/capas/${id}`);
  const staff = useApi<Person[]>(can("capa.manage") ? "/api/v1/people-directory" : null);
  const [doing, setDoing] = useState<"implement" | "verify" | null>(null);
  const [plan, setPlan] = useState<{ owner_id: string; due_date: string; effectiveness_due: string; reason: string } | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  if (data.error && !data.data) return <ErrorBanner error={data.error} />;
  if (!data.data) return <Loading />;
  const { capa: c, signatures } = data.data;
  const zone = me.tenant.time_zone, step = capaStep(c, me.user.id, can), manage = c.status === "open" && can("capa.manage");
  const done = async (message: string) => { setDoing(null); setPlan(null); setCancelling(false); await data.reload(); setNotice(message); };
  const badDates = Boolean(plan && plan.due_date && plan.effectiveness_due && plan.effectiveness_due < plan.due_date);
  const replan = async () => {
    if (!plan) return;
    setBusy(true); setError(null);
    try { await api.post(`/api/v1/capas/${id}/replan`, { row_version: c.row_version, ...plan }); await done("The plan is changed."); }
    catch (e) { setError(e as ApiError); } finally { setBusy(false); }
  };
  const from = c.deviation_id ? <Link to={`/deviations/${c.deviation_id}`}>{c.deviation_number} {c.deviation_title}</Link>
    : c.source_id && SOURCE_PAGE[c.source] ? <Link to={`${SOURCE_PAGE[c.source]}${c.source_id}`}>{c.source_ref ?? words(c.source)}</Link> : shown(c.source_ref ?? words(c.source));
  const nav: Section[] = [{ id: "plan", label: "Plan" }, { id: "implementation", label: "Implementation" }, { id: "effectiveness", label: "Effectiveness" },
    ...(signatures.length ? [{ id: "signatures", label: "Signatures", count: signatures.length }] : []), ...(can("audit.read") ? [{ id: "history", label: "Activity history" }] : [])];
  return (
    <>
      <PageHeader title={c.number} intro={c.action} crumbs={[{ label: "Quality management", to: "/modules/quality" }, { label: "CAPAs", to: "/modules/quality/capas" }]}
                  status={<span className="chips"><Chip tone={CAPA_STATUS[c.status].tone}>{CAPA_STATUS[c.status].label}</Chip><Chip>{c.kind}</Chip>
                    {c.overdue && <Chip tone="bad">overdue</Chip>}{c.check_due && <Chip tone="warn">effectiveness check due</Chip>}</span>}
                  actions={<>{manage && <Button onClick={() => { setError(null); setPlan({ owner_id: c.owner_id, due_date: c.due_date, effectiveness_due: c.effectiveness_due, reason: "" }); }}>Change the plan</Button>}
                    {manage && <Button onClick={() => setCancelling(true)}>Cancel this CAPA</Button>}
                    <Link to="/modules/quality/capas" className="btn btn-secondary">All CAPAs</Link></>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      {c.status === "cancelled" && <Banner tone="info">Cancelled: {c.cancel_reason}</Banner>}
      {c.status === "not_effective" && <Banner tone="warning">This CAPA did not work. Plan a new one for the same cause.</Banner>}
      <LifecyclePanel kind="/capas" rec={c} zone={zone} idle={c.status === "implemented" && c.owner_id === me.user.id
        ? "Someone other than you, the owner, checks whether it worked." : "There is no step for you here now."}>
        {step === "implement" ? <><p>When the action is finished, record what was done with its references.</p><div className="action-row"><Button variant="primary" onClick={() => setDoing("implement")}>Record as done</Button></div></>
          : step === "verify" ? <><p>Compare the result with how its effect is judged. The check is signed.</p>
              <div className="action-row"><Button variant={c.check_due ? "primary" : "secondary"} onClick={() => setDoing("verify")}>Check effectiveness</Button></div></> : undefined}
      </LifecyclePanel>
      <SectionNav sections={nav} />
      <section className="card" id="plan" tabIndex={-1}><h2>Plan</h2>
        <dl className="facts"><dt>From</dt><dd>{from}</dd>{c.deviation_root_cause && <><dt>Root cause</dt><dd className="pre">{shown(c.deviation_root_cause)}</dd></>}
          <dt>Action</dt><dd className="pre">{shown(c.action)}</dd><dt>Owner</dt><dd>{c.owner_name}</dd><dt>Due</dt><dd>{formatDate(c.due_date)}{c.status === "open" && <span className="hint"> {dueText(c.due_date, zone)}</span>}</dd>
          <dt>Planned by</dt><dd>{c.created_by_name}</dd></dl></section>
      <section className="card" id="implementation" tabIndex={-1}><h2>Implementation</h2>
        {c.implementation ? <dl className="facts"><dt>What was done</dt><dd className="pre">{shown(c.implementation)}</dd><dt>Recorded</dt><dd>{c.owner_name}, {formatDateTime(c.implemented_at, zone)}</dd>
            <dt>Evidence</dt><dd>{c.evidence_file_id ? <a href={`/api/v1/files/${c.evidence_file_id}`}>{c.evidence_name ?? "Download"}</a> : "no file attached"}</dd></dl>
          : <p className="hint">Not recorded as done yet.</p>}</section>
      <section className="card" id="effectiveness" tabIndex={-1}><h2>Effectiveness</h2>
        <dl className="facts"><dt>Effective when</dt><dd className="pre">{shown(c.effectiveness_criteria)}</dd><dt>Check on</dt><dd>{formatDate(c.effectiveness_due)}</dd>
          {c.effectiveness_result && <><dt>Result</dt><dd><Chip tone={CAPA_STATUS[c.status].tone}>{CAPA_STATUS[c.status].label}</Chip></dd><dt>What showed it</dt><dd className="pre">{shown(c.effectiveness_result)}</dd>
            <dt>Checked by</dt><dd>{c.verified_by_name}, {formatDateTime(c.verified_at, zone)}</dd></>}</dl></section>
      {signatures.length > 0 && <Signatures list={signatures} zone={zone} word={(m) => (m === "verified" ? "Effectiveness checked" : m)} />}
      <RecordHistory table="quality.capa" id={id} />
      <CapaSteps capa={c} what={doing} onClose={() => setDoing(null)} onDone={(m) => void done(m)} />
      <Dialog open={plan !== null} title={`Change the plan of ${c.number}`} onClose={() => setPlan(null)} footer={
        <><Button onClick={() => setPlan(null)}>Cancel</Button>
          <Button variant="primary" busy={busy} disabled={!plan || !plan.owner_id || !plan.due_date || !plan.effectiveness_due || badDates || plan.reason.trim().length < 3} onClick={() => void replan()}>Save</Button></>}>
        <ErrorBanner error={error} />
        {plan && <>
          <SelectField label="Owner" value={plan.owner_id} onChange={(v) => setPlan({ ...plan, owner_id: v })} options={people(staff.data, "Choose the owner")} find />
          <div className="two-col"><TextField label="Due" type="date" value={plan.due_date} onChange={(v) => setPlan({ ...plan, due_date: v })} />
            <TextField label="Effectiveness check on" type="date" value={plan.effectiveness_due} onChange={(v) => setPlan({ ...plan, effectiveness_due: v })}
                       error={badDates ? "The check comes after the CAPA is due." : undefined} /></div>
          <TextArea label="Reason" value={plan.reason} onChange={(v) => setPlan({ ...plan, reason: v })} hint="Kept in the audit trail with this change." /></>}
      </Dialog>
      <ReasonDialog open={cancelling} title={`Cancel ${c.number}`} action="Cancel the CAPA" tone="danger" onClose={() => setCancelling(false)}
        onConfirm={async (reason) => { await api.post(`/api/v1/capas/${id}/cancel`, { row_version: c.row_version, reason }); await done(`${c.number} is cancelled.`); }}>
        <p>A cancelled CAPA stays on record and cannot be opened again.</p></ReasonDialog>
    </>
  );
}
