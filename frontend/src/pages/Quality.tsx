// Quality management, first part: deviations (report, triage, investigate,
// approve and close) and CAPAs (plan, do, verify effectiveness).
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { Capa, Department, DeviationDetail, DeviationForm, DeviationRow } from "../api/types";
import { DataTable, type Column } from "../components/DataTable";
import { useDebounced } from "../components/QuickFind";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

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
  open: { label: "to do", tone: "warn" }, implemented: { label: "done, check pending", tone: "info" },
  effective: { label: "effective", tone: "good" }, not_effective: { label: "not effective", tone: "bad" },
  cancelled: { label: "cancelled", tone: "neutral" },
};
const words = (s: string) => s.replace(/_/g, " ");
const people = (list: Person[] | undefined, first: string, exclude: string[] = []) =>
  [{ value: "", label: first }, ...(list ?? []).filter((p) => !exclude.includes(p.id))
    .map((p) => ({ value: p.id, label: `${p.full_name}${p.job_title ? ` (${p.job_title})` : ""}` }))];
const localNow = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };
const addDays = (n: number) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);

export function Deviations() {
  const can = useCan();
  const { navigate } = useRouter();
  const [openOnly, setOpenOnly] = useState(true);
  const [search, setSearch] = useState("");
  const typed = useDebounced(search);
  const list = useApi<DeviationRow[]>(`/api/v1/deviations?open_only=${openOnly}${typed ? `&search=${encodeURIComponent(typed)}` : ""}`);
  const form = useApi<DeviationForm>("/api/v1/deviations/form");
  const departments = useApi<Department[]>("/api/v1/departments");
  const blank = { title: "", description: "", category: "", department_id: "", location: "", batches: "",
                  occurred_at: localNow(), discovered_at: localNow(), immediate_action: "" };
  const [reporting, setReporting] = useState(false);
  const [f, setF] = useState(blank);
  const [error, setError] = useState<ApiError | null>(null);
  const fields = (error?.details.fields as Record<string, string> | undefined) ?? {};
  const [saving, setSaving] = useState(false);
  const report = async () => {
    setError(null); setSaving(true);
    try {
      const out = await api.post<{ id: string; number: string }>("/api/v1/deviations", {
        ...f, department_id: f.department_id || null, location: f.location || null,
        batches: f.batches.split(/[,\s]+/).filter(Boolean),
        occurred_at: new Date(f.occurred_at).toISOString(), discovered_at: new Date(f.discovered_at).toISOString() });
      navigate(`/deviations/${out.id}`);
    } catch (e) { setError(e as ApiError); } finally { setSaving(false); }
  };
  return (
    <>
      <PageHeader title="Deviations" intro="Anything that departs from an approved procedure, specification or standard. Report it as soon as you see it."
                  actions={can("deviation.report") && <Button variant="primary" icon="plus" onClick={() => setReporting(true)}>Report a deviation</Button>} />
      <div className="filters">
        <TextField label="Search" value={search} onChange={setSearch} hint="Number, title or batch" />
        <Checkbox label="Open only" checked={openOnly} onChange={setOpenOnly} />
      </div>
      <ErrorBanner error={list.error} />
      {list.error ? null : !list.data ? <Loading /> : list.data.length === 0
        ? <Empty title={typed ? `No deviations match "${typed}"` : openOnly ? "No open deviations" : "No deviations"}>
            {typed ? <Button onClick={() => setSearch("")}>Clear the search</Button> : openOnly && <Button onClick={() => setOpenOnly(false)}>Show closed ones too</Button>}</Empty>
        : <DataTable label="Deviations" rows={list.data} rowKey={(d) => d.id} busy={list.loading} columns={[
            { key: "number", label: "Number", className: "col-id", sort: (d) => d.number, cell: (d) => <Link to={`/deviations/${d.id}`}>{d.number}</Link> },
            { key: "title", label: "Title", className: "col-title", sort: (d) => d.title, cell: (d) => <>{d.title}<div className="hint">{words(d.category)} · reported by {d.reported_by_name}</div></> },
            { key: "class", label: "Class", sort: (d) => (d.classification ? ["minor", "major", "critical"].indexOf(d.classification) : null),
              cell: (d) => (d.classification ? <Chip tone={CLASS_TONE[d.classification]}>{d.classification}</Chip> : "—") },
            { key: "status", label: "Status", sort: (d) => STATUS[d.status].label,
              cell: (d) => <span className="chips"><Chip tone={STATUS[d.status].tone}>{STATUS[d.status].label}</Chip>{d.overdue && <Chip tone="bad">overdue</Chip>}</span> },
            { key: "investigator", label: "Investigator", sort: (d) => d.investigator_name, cell: (d) => d.investigator_name ?? "—" },
            { key: "due", label: "Due", className: "col-date", sort: (d) => d.due_date, cell: (d) => formatDate(d.due_date) },
            { key: "batches", label: "Batches", cell: (d) => d.batches.join(", ") || "—" }]} />}
      <Dialog open={reporting} wide title="Report a deviation" onClose={() => setReporting(false)} footer={
        <><Button onClick={() => setReporting(false)}>Cancel</Button>
          <Button variant="primary" busy={saving} disabled={f.title.length < 5 || f.description.length < 10 || !f.category || f.immediate_action.length < 3}
                  onClick={() => void report()}>Report</Button></>}>
        <ErrorBanner error={error} />
        <TextField label="What happened, in a few words" value={f.title} onChange={(v) => setF({ ...f, title: v })} />
        <TextArea label="Description" value={f.description} onChange={(v) => setF({ ...f, description: v })}
                  hint="What was seen, where, and how it differs from the procedure or limit." />
        <div className="two-col">
          <SelectField label="Kind" value={f.category} onChange={(v) => setF({ ...f, category: v })}
                       options={[{ value: "", label: "Choose" }, ...(form.data?.categories ?? []).map((c) => ({ value: c, label: words(c) }))]} />
          <SelectField label="Department" value={f.department_id} onChange={(v) => setF({ ...f, department_id: v })}
                       options={[{ value: "", label: "Not one department" }, ...(departments.data ?? []).map((d) => ({ value: d.id, label: d.name }))]} />
          <TextField label="Where" value={f.location} onChange={(v) => setF({ ...f, location: v })} hint="Room, line or equipment" />
          <TextField label="Batches affected" value={f.batches} onChange={(v) => setF({ ...f, batches: v })} hint="Separate with commas" error={fields.batches} />
          <TextField label="When it happened" type="datetime-local" value={f.occurred_at} onChange={(v) => setF({ ...f, occurred_at: v })} />
          <TextField label="When it was found" type="datetime-local" value={f.discovered_at} onChange={(v) => setF({ ...f, discovered_at: v })} error={fields.discovered_at} />
        </div>
        <TextArea label="What was done straight away" value={f.immediate_action} onChange={(v) => setF({ ...f, immediate_action: v })}
                  hint="For example: stock quarantined, line stopped, supervisor told." />
      </Dialog>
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
  const [closing, setClosing] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  if (data.error) return <ErrorBanner error={data.error} />;
  if (!data.data) return <Loading />;
  const { deviation: d, capas, signatures } = data.data;
  const fields = (error?.details.fields as Record<string, string> | undefined) ?? {};
  const isInvestigator = d.investigator_id === me.user.id && can("deviation.investigate");
  const draft = inv ?? { root_cause_method: d.root_cause_method ?? "", root_cause_category: d.root_cause_category ?? "",
    root_cause: d.root_cause ?? "", product_impact: d.product_impact ?? "", other_batches: d.other_batches ?? "",
    conclusion: d.conclusion ?? "", no_capa_reason: d.no_capa_reason ?? "" };
  const run = async (fn: () => Promise<unknown>, done: string) => {
    setError(null);
    try { await fn(); setNotice(done); setInv(null); void data.reload(); } catch (e) { setError(e as ApiError); }
  };
  const saveInv = () => api.put(`/api/v1/deviations/${id}/investigation`, { row_version: d.row_version, ...draft,
    root_cause_method: draft.root_cause_method || null, root_cause_category: draft.root_cause_category || null,
    no_capa_reason: draft.no_capa_reason || null });
  const liveCapas = capas.filter((c) => c.status !== "cancelled");
  const needsCapa = (d.classification === "major" || d.classification === "critical") && liveCapas.length === 0;

  return (
    <>
      <PageHeader title={`${d.number} ${d.title}`} intro={`Reported by ${d.reported_by_name} ${formatDateTime(d.reported_at, me.tenant.time_zone)}`}
                  actions={<Link to="/modules/quality" className="btn btn-secondary">All deviations</Link>} />
      <div className="paper-status">
        <Chip tone={STATUS[d.status].tone}>{STATUS[d.status].label}</Chip>
        {d.classification && <Chip tone={CLASS_TONE[d.classification]}>{d.classification}</Chip>}
        {d.overdue && <Chip tone="bad">investigation overdue</Chip>}
        {d.reported_late && <Chip tone="warn">reported more than a day after it was found</Chip>}
      </div>
      {notice && <Banner tone="success">{notice}</Banner>}
      {d.returned_reason && d.status === "investigation" && <Banner tone="warning">Returned by the approver: {d.returned_reason}</Banner>}
      {d.status === "cancelled" && <Banner tone="info">Cancelled: {d.cancel_reason}</Banner>}
      <ErrorBanner error={error} />
      <section className="card">
        <h2>What was reported</h2>
        <p className="pre">{d.description}</p>
        <dl className="facts">
          <dt>Kind</dt><dd>{words(d.category)}</dd>
          <dt>Where</dt><dd>{[d.department_name, d.location].filter(Boolean).join(", ") || "—"}</dd>
          <dt>Batches</dt><dd>{d.batches.join(", ") || "none named"}</dd>
          <dt>Happened</dt><dd>{formatDateTime(d.occurred_at, me.tenant.time_zone)}</dd>
          <dt>Found</dt><dd>{formatDateTime(d.discovered_at, me.tenant.time_zone)}</dd>
          <dt>Done straight away</dt><dd>{d.immediate_action}</dd>
          {d.classification && <><dt>Classified</dt><dd>{d.classification} by {d.triaged_by_name}: {d.classification_reason}</dd>
            <dt>Investigator</dt><dd>{d.investigator_name}, due {d.due_date}</dd></>}
        </dl>
      </section>

      {d.status === "reported" && can("deviation.triage") && (
        <section className="card">
          <h2>Classify and assign</h2>
          <div className="two-col">
            <SelectField label="Classification" value={triage.classification}
                         onChange={(v) => setTriage({ ...triage, classification: v, due_date: v ? addDays(form.data?.investigation_days[v] ?? 30) : "" })}
                         options={[{ value: "", label: "Choose" }, { value: "minor", label: "Minor" }, { value: "major", label: "Major" }, { value: "critical", label: "Critical" }]}
                         hint="Critical: may affect patient safety. Major: may affect product quality. Minor: no effect expected." />
            <SelectField label="Investigator" value={triage.investigator_id} onChange={(v) => setTriage({ ...triage, investigator_id: v })}
                         options={people(staff.data, "Choose the investigator")} />
            <TextField label="Investigation due" type="date" value={triage.due_date} onChange={(v) => setTriage({ ...triage, due_date: v })} />
          </div>
          <TextArea label="Why this classification" value={triage.reason} onChange={(v) => setTriage({ ...triage, reason: v })} />
          <div className="action-row">
            <Button variant="primary" disabled={!triage.classification || !triage.investigator_id || triage.reason.trim().length < 3}
                    onClick={() => void run(() => api.post(`/api/v1/deviations/${id}/triage`, { row_version: d.row_version, ...triage, due_date: triage.due_date || null }),
                                            "Classified and assigned to the investigator.")}>Classify and assign</Button>
            <Button onClick={() => setCancelling(true)}>Not a deviation</Button>
          </div>
        </section>
      )}

      {(d.status === "investigation" || d.status === "approval" || d.status === "closed") && (
        <section className="card">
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
                <Button onClick={() => void run(saveInv, "Investigation saved.")}>Save</Button>
                <Button variant="primary" onClick={() => void run(async () => {
                  const saved = inv ? await saveInv() as { row_version: number } : { row_version: d.row_version };
                  await api.post(`/api/v1/deviations/${id}/submit`, { row_version: saved.row_version });
                }, "Investigation submitted for approval.")}>Submit for approval</Button>
              </div>
            </>
          ) : d.root_cause ? (
            <dl className="facts">
              <dt>Method</dt><dd>{words(d.root_cause_method ?? "—")}</dd>
              <dt>Root cause</dt><dd>{words(d.root_cause_category ?? "")}: {d.root_cause}</dd>
              <dt>Product impact</dt><dd>{d.product_impact}</dd>
              <dt>Other batches</dt><dd>{d.other_batches}</dd>
              <dt>Conclusion</dt><dd>{d.conclusion}</dd>
              {d.no_capa_reason && <><dt>No CAPA because</dt><dd>{d.no_capa_reason}</dd></>}
            </dl>
          ) : <p className="hint">{d.investigator_name} has not written the investigation yet.</p>}
        </section>
      )}

      {d.status !== "cancelled" && (d.status !== "reported" || capas.length > 0) && (
        <section className="card">
          <div className="card-head"><h2>CAPAs</h2>
            {(d.status === "reported" || d.status === "investigation") && can("capa.manage") &&
              <Button onClick={() => setCapa({ kind: "corrective", action: "", owner_id: d.investigator_id ?? "", due_date: addDays(30),
                                               effectiveness_criteria: "", effectiveness_due: addDays(120) })}>Plan a CAPA</Button>}</div>
          {capas.length === 0 ? <p className="hint">No CAPAs planned.</p> : <CapaTable capas={capas} showDeviation={false} />}
        </section>
      )}

      {d.status === "approval" && can("deviation.approve") && (
        d.investigator_id === me.user.id || d.reported_by === me.user.id
          ? <Banner tone="info">Someone who neither reported nor investigated this deviation approves it.</Banner>
          : <section className="card">
              <h2>Approval</h2>
              <p>Check that the root cause is supported, the impact on product and other batches is assessed, and the CAPAs address the cause.</p>
              <div className="action-row">
                <Button onClick={() => setReturning(true)}>Return to the investigator</Button>
                <Button variant="primary" onClick={() => setClosing(true)}>Approve and close</Button>
              </div>
            </section>
      )}

      {signatures.length > 0 && (
        <section className="card"><h2>Signatures</h2>
          <ul className="plain">{signatures.map((s) => <li key={s.id}>{s.meaning === "approved" ? "Approved and closed" : s.meaning === "rejected" ? "Cancelled" : s.meaning} by {s.signer_name}
            <span className="hint"> {formatDateTime(s.signed_at, me.tenant.time_zone)}{s.reason ? ` · ${s.reason}` : ""}</span></li>)}</ul>
        </section>
      )}

      <Dialog open={capa !== null} wide title={`Plan a CAPA for ${d.number}`} onClose={() => setCapa(null)} footer={
        <><Button onClick={() => setCapa(null)}>Cancel</Button>
          <Button variant="primary" disabled={!capa || capa.action.length < 10 || !capa.owner_id || capa.effectiveness_criteria.length < 10}
                  onClick={() => capa && void run(async () => { await api.post("/api/v1/capas", { ...capa, deviation_id: id, source: "deviation" }); setCapa(null); }, "CAPA planned.")}>Plan</Button></>}>
        {capa && <>
          <SelectField label="Kind" value={capa.kind} onChange={(v) => setCapa({ ...capa, kind: v })}
                       options={[{ value: "corrective", label: "Corrective: removes the cause" }, { value: "preventive", label: "Preventive: stops it elsewhere" }]} />
          <TextArea label="Action" value={capa.action} onChange={(v) => setCapa({ ...capa, action: v })} />
          <div className="two-col">
            <SelectField label="Owner" value={capa.owner_id} onChange={(v) => setCapa({ ...capa, owner_id: v })} options={people(staff.data, "Choose the owner")} />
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

function CapaTable({ capas, showDeviation, onAction }: { capas: Capa[]; showDeviation: boolean;
  onAction?: (c: Capa, what: "implement" | "verify") => void }) {
  const { me } = useSession();
  const can = useCan();
  const columns: Column<Capa>[] = [
    { key: "number", label: "Number", className: "col-id", sort: (c) => c.number, cell: (c) => <>{c.number}<div className="hint">{c.kind}</div></> },
    ...(showDeviation ? [{ key: "from", label: "From", cell: (c: Capa) => (c.deviation_id ? <Link to={`/deviations/${c.deviation_id}`}>{c.deviation_number}</Link> : words(c.source)) }] : []),
    { key: "action", label: "Action", className: "col-title", cell: (c) => <>{c.action}<div className="hint">Effective when: {c.effectiveness_criteria}</div>
      {c.implementation && <div className="hint">Done: {c.implementation}</div>}
      {c.effectiveness_result && <div className="hint">Check: {c.effectiveness_result} ({c.verified_by_name})</div>}</> },
    { key: "owner", label: "Owner", sort: (c) => c.owner_name, cell: (c) => c.owner_name },
    { key: "due", label: "Due", className: "col-date", sort: (c) => c.due_date, cell: (c) => <>{formatDate(c.due_date)}{c.overdue && <div><Chip tone="bad">overdue</Chip></div>}<div className="hint">check {formatDate(c.effectiveness_due)}</div></> },
    { key: "status", label: "Status", sort: (c) => CAPA_STATUS[c.status].label, cell: (c) => <Chip tone={CAPA_STATUS[c.status].tone}>{CAPA_STATUS[c.status].label}</Chip> },
    ...(onAction ? [{ key: "do", label: "Actions", className: "actions-cell", cell: (c: Capa) => <>
      {c.status === "open" && c.owner_id === me.user.id && <Button variant="primary" onClick={() => onAction(c, "implement")}>Record as done</Button>}
      {c.status === "implemented" && can("capa.verify") && c.owner_id !== me.user.id &&
        <Button variant={c.check_due ? "primary" : "secondary"} onClick={() => onAction(c, "verify")}>Check effectiveness</Button>}</> }] : []),
  ];
  return <DataTable label="CAPAs" rows={capas} columns={columns} rowKey={(c) => c.id} />;
}

export function Capas() {
  const { me } = useSession();
  const can = useCan();
  const [mine, setMine] = useState(!can("quality.read"));
  const [openOnly, setOpenOnly] = useState(true);
  const list = useApi<Capa[]>(`/api/v1/capas?mine=${mine}&open_only=${openOnly}`);
  const [doing, setDoing] = useState<Capa | null>(null);
  const [text, setText] = useState("");
  const [checking, setChecking] = useState<Capa | null>(null);
  const [effective, setEffective] = useState<"" | "yes" | "no">("");
  const [signing, setSigning] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  return (
    <>
      <PageHeader title="CAPAs" intro="Corrective and preventive actions. The owner records what was done; someone else checks that it worked." />
      <div className="filters">
        {can("quality.read") && <Checkbox label="Only mine" checked={mine} onChange={setMine} />}
        <Checkbox label="Open only" checked={openOnly} onChange={setOpenOnly} />
      </div>
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={error ?? list.error} />
      {!list.data ? <Loading /> : list.data.length === 0 ? <Empty title="No CAPAs" /> :
        <CapaTable capas={list.data} showDeviation onAction={(c, what) => { setError(null); if (what === "implement") { setDoing(c); setText(""); } else { setChecking(c); setEffective(""); setText(""); } }} />}
      <Dialog open={doing !== null} title={doing ? `Record ${doing.number} as done` : ""} onClose={() => setDoing(null)} footer={
        <><Button onClick={() => setDoing(null)}>Cancel</Button>
          <Button variant="primary" disabled={text.trim().length < 10} onClick={async () => {
            if (!doing) return;
            try { await api.post(`/api/v1/capas/${doing.id}/implement`, { row_version: doing.row_version, implementation: text, evidence_file_id: null });
              setNotice(`${doing.number} recorded as done. Its effectiveness is checked on ${doing.effectiveness_due}.`); setDoing(null); void list.reload(); }
            catch (e) { setError(e as ApiError); }
          }}>Save</Button></>}>
        {doing && <p>{doing.action}</p>}
        <TextArea label="What was done" value={text} onChange={setText} hint="Include references: work order, document version, training record." />
      </Dialog>
      <Dialog open={checking !== null && !signing} title={checking ? `Check ${checking.number}` : ""} onClose={() => { if (!signing) setChecking(null); }} footer={
        <><Button onClick={() => setChecking(null)}>Cancel</Button>
          <Button variant="primary" disabled={!effective || text.trim().length < 10} onClick={() => setSigning(true)}>Sign</Button></>}>
        {checking && <><p>{checking.action}</p><p className="hint">Effective when: {checking.effectiveness_criteria}</p><p className="hint">Done: {checking.implementation}</p></>}
        <SelectField label="Did it work?" value={effective} onChange={(v) => setEffective(v as "" | "yes" | "no")}
                     options={[{ value: "", label: "Choose" }, { value: "yes", label: "Yes, effective" }, { value: "no", label: "No, not effective" }]} />
        <TextArea label="What showed it" value={text} onChange={setText} />
        {effective === "no" && <p className="hint">Plan a new CAPA after recording this.</p>}
      </Dialog>
      <SignatureDialog open={signing} title="CAPA effectiveness" meaning="Verified" signerName={me.user.full_name} needsCode={me.signature_needs_code}
                       reasonRequired={false} reasonLabel="Comment"
                       summary={checking && <p>{checking.number}: {effective === "yes" ? "effective" : "not effective"}. {text}</p>}
                       onSign={async (input: SignatureInput) => {
                         if (!checking) return;
                         await api.post(`/api/v1/capas/${checking.id}/verify`, { row_version: checking.row_version, effective: effective === "yes", result: text, signature: input.signature });
                         setSigning(false); setNotice(`${checking.number} recorded as ${effective === "yes" ? "effective" : "not effective"}.`); setChecking(null); void list.reload();
                       }} onClose={() => setSigning(false)} />
    </>
  );
}
