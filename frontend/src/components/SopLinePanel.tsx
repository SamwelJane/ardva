// One line of the coverage register, beside the register: what is required and why, what covers it, every decision, and
// what has to happen next.
import { useState } from "react";
import { api } from "../api/client";
import type { Department } from "../api/types";
import { formatDate } from "../lib/dates";
import { docStatus } from "../lib/docStatus";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { REFERENCE, STAGE, STATE } from "../lib/sopWords";
import { formatDateTime, useApi } from "../lib/useApi";
import { useTry } from "../lib/useTry";
import { NewDocument } from "../pages/NewDocument";
import { Choices } from "./Lists";
import { DecisionDialog, EndDecision, StageNote, StateChip, type Line } from "./SopParts";
import { Banner, Button, Checkbox, Chip, Dialog, ErrorBanner, Loading, SelectField, TextArea, TextField } from "./ui";

type Decision = { id: string; kind: string; document_id: string | null; document_number: string | null; reason: string | null; basis: string; decided_by_name: string | null; decided_at: string; status: string; end_reason: string | null; ended_by_name: string | null; ended_at: string | null };
type Impact = { id: string; impact_id?: string; decision: string | null; rationale: string | null; change_id: string | null; change_number: string | null };
export type RefRow = { code: string; title: string; reference_no: string; authority: string; kind: string; status: string | null; version_label: string | null; clause: string | null; impact_id?: string | null };
type Detail = { line: Line; topic: { code: string; title: string; area: string; basis: string } | null; references: RefRow[]; decisions: Decision[]; impacts: Impact[]; can_manage: boolean };
export const referenceState = (r: Pick<RefRow, "kind" | "status">) => ({ body: "body_only", company: "company_document" } as Record<string, string>)[r.kind] ?? r.status ?? "pending";

export function ReferenceList({ rows }: { rows: RefRow[] }) {
  return <ul className="plain ref-list">{rows.map((r) => { const w = REFERENCE[referenceState(r)]; return <li key={r.code}><div><Link to={`/modules/documents/references/${r.code}`}>{r.reference_no}</Link>{r.clause && <> {r.clause}</>}<div className="hint">{r.title}, {r.authority}{r.version_label && `, ${r.version_label}`}</div></div><Chip tone={w.tone}>{w.text}</Chip></li>; })}</ul>;
}

export function SopLinePanel({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const r = useApi<Detail>(`/api/v1/sop/coverage/${id}`), can = useCan(), { me } = useSession(), zone = me.tenant.time_zone;
  const [act, setAct] = useState<"document" | "not_applicable" | "end" | "edit" | "write" | null>(null), [said, setSaid] = useState<string | null>(null);
  const done = async (text: string) => { onChanged(); await r.reload(); setAct(null); setSaid(text); };  // the dialog stays busy until the new state is here
  const d = r.data, l = d?.line, keep = d?.can_manage, next = l && STAGE[l.stage]?.next, doc = l?.document_id;
  const todo = l && d ? [next && l.state !== "not_applicable" ? next : "", l.late ? `It was wanted by ${formatDate(l.target_date)}.` : "", l.review_overdue ? `The periodic review was due on ${formatDate(l.review_due)}.` : "",
    l.decision_basis === "carried_over" ? "The decision was carried over from before decisions were signed. End it and decide again to have a signature on it." : "", l.impacts_open ? "A regulation behind it changed: the impact assessment waits for a decision on this SOP." : ""].filter(Boolean) : [];
  return <><Dialog open side title={l ? `${l.code} ${l.title}` : "Required SOP"} onClose={onClose} footer={l && <>
      {!l.decision_id && !l.document_hidden && !(doc && l.document_status !== "retired") && l.state === "none" && can("docs.author") && <Button icon="pencil" onClick={() => setAct("write")}>Write it</Button>}
      {keep && <Button onClick={() => setAct("edit")}>Change details</Button>}{keep && !l.decision_id && <Button onClick={() => setAct("not_applicable")}>Does not apply</Button>}
      {keep && !l.decision_id && <Button variant="primary" onClick={() => setAct("document")}>{l.stage === "to_confirm" ? "Confirm the SOP" : "Name the SOP"}</Button>}{keep && l.decision_id && <Button onClick={() => setAct("end")}>End the decision</Button>}
      {!keep && <Button onClick={onClose}>Close</Button>}</>}>
    {!l || !d ? r.error ? <ErrorBanner error={r.error} /> : <Loading /> : <>{said && <Banner tone="success">{said}</Banner>}
      <div className="panel-state"><StateChip state={l.state} /><StageNote line={l} /></div><p className="hint">{STATE[l.state].meaning}</p>
      {todo.length > 0 && <section><h3>To do</h3><ul className="todo-list">{todo.map((t) => <li key={t}>{t}</li>)}</ul></section>}
      <section><h3>{l.state === "covered" ? "What covers it" : "The document for it"}</h3>{l.document_hidden ? <p>A document you may not read.</p> : doc ? <><p><Link to={`/documents/${doc}`}>{l.document_number} {l.document_title}</Link></p><dl className="facts">
          <dt>Version in use</dt><dd>{l.effective_version ? `${l.effective_version}, since ${formatDate(l.effective_at, zone)}` : "None yet"}</dd>{l.open_version && <><dt>Next version</dt><dd>{l.open_version}, {docStatus(l.open_status ?? "draft").text}{l.planned_from && ` from ${formatDate(l.planned_from)}`}</dd></>}
          <dt>Periodic review</dt><dd>{formatDate(l.review_due)} {l.review_overdue && <Chip tone="bad">overdue</Chip>}</dd></dl></> : <p>{l.state === "not_applicable" ? "Nothing: it does not apply." : "No document yet."}</p>}
        {l.decision_id ? <p className="hint">{l.decision_basis === "carried_over" ? "Carried over, not signed" : `Decided and signed by ${l.decided_by_name} on ${formatDate(l.decided_at, zone)}`}{l.decision_reason && `: “${l.decision_reason}”`}</p> : <p className="hint">No coverage decision yet.</p>}</section>
      <section><h3>What is required</h3><dl className="facts">{d.topic && <><dt>Required topic</dt><dd>{d.topic.code} {d.topic.title}</dd></>}<dt>Area</dt><dd>{l.area}</dd><dt>Owner department</dt><dd>{l.department_name ?? (l.library_department ? `${l.library_department} (library; no department of yours yet)` : "Not given yet")}</dd>
        {l.shared_names.length > 0 && <><dt>Shared with</dt><dd>{l.shared_names.join(", ")}</dd></>}{l.site_name && <><dt>Site</dt><dd>{l.site_name}</dd></>}<dt>Reach</dt><dd>{l.site_wide ? "The whole site" : "The department"}</dd><dt>Who sees to it</dt><dd>{l.owner_name ?? "Nobody yet"}</dd><dt>Wanted by</dt><dd>{formatDate(l.target_date)} {l.late && <Chip tone="bad">late</Chip>}</dd>
        <dt>Where it comes from</dt><dd>{l.catalogue_code ? "The Ardva library" : "Your company"}</dd></dl></section>
      <section><h3>Regulatory basis</h3>{d.references.length ? <ReferenceList rows={d.references} /> : <p className="hint">{l.basis || "None given."}</p>}</section>
      {d.impacts.length > 0 && <section><h3>Impact assessments</h3><ul className="plain">{d.impacts.map((i) => <li key={i.id}>{i.decision === "revise" ? "To be revised" : i.decision === "no_change" ? "No change needed" : "Waiting for a decision"}{i.rationale && `: ${i.rationale}`}{i.change_number && (can("quality.read") ? <> <Link to={`/quality/changes/${i.change_id}`}>{i.change_number}</Link></> : ` ${i.change_number}`)}</li>)}</ul></section>}
      <section><h3>Decision history</h3>{d.decisions.length === 0 ? <p className="hint">No decision has been made.</p> : <ol className="plain timeline">{d.decisions.map((x) => <li key={x.id}><strong>{x.kind === "document" ? (x.document_number ? `Covered by ${x.document_number}` : "Covered by a document you may not read") : "Does not apply"}</strong> <Chip tone={x.status === "open" ? "good" : "neutral"}>{x.status === "open" ? "stands" : "ended"}</Chip>
          <div className="hint">{x.basis === "carried_over" ? "Carried over, not signed" : `Signed by ${x.decided_by_name}`}, {formatDateTime(x.decided_at, zone)}</div>{x.reason && <div>“{x.reason}”</div>}{x.status !== "open" && <div>Ended by {x.ended_by_name}, {formatDateTime(x.ended_at, zone)}: “{x.end_reason}”</div>}</li>)}</ol>}
        {can("audit.read") && <p className="card-more"><Link to={`/audit?table=docs.sop_requirement&record=${l.id}`}>Audit trail of this line</Link></p>}</section></>}</Dialog>
    {l && (act === "document" || act === "not_applicable") && <DecisionDialog line={l} kind={act} onClose={() => setAct(null)} onDone={() => done("The decision is signed.")} />}
    {l && act === "end" && <EndDecision line={l} onClose={() => setAct(null)} onDone={() => done("The decision has ended.")} />}{l && act === "edit" && <LineForm line={l} onClose={() => setAct(null)} onDone={() => done("The details are saved.")} />}
    {l && act === "write" && <NewDocument group="sop_bmr" start={{ title: l.title, department_id: l.department_id ?? "", requirement_id: l.id, site_wide: l.site_wide }} onClose={() => setAct(null)} onCreated={() => done("The draft is made. Open it above to write it.")} />}</>;
}

/** The details of a line. What covers it, and whether it applies, is decided with a signature and not here. */
export function LineForm({ line, onClose, onDone }: { line: Line | null; onClose: () => void; onDone: (id?: string) => void | Promise<void> }) {
  const [f, setF] = useState({ code: "", title: line?.title ?? "", area: line?.area ?? "Company additions", basis: "", department_id: line?.department_id ?? "", owner_id: line?.owner_id ?? "", target_date: line?.target_date ?? "", site_wide: line?.site_wide ?? false, reason: "" });
  const [refs, setRefs] = useState<string[]>(line?.reference_codes ?? []), go = useTry();
  const departments = useApi<Department[]>("/api/v1/departments"), people = useApi<{ id: string; full_name: string }[]>("/api/v1/people-directory"), known = useApi<{ rows: { code: string; reference_no: string }[] }>("/api/v1/sop/references"), own = !line?.catalogue_code;
  const same = { title: f.title.trim(), department_id: f.department_id || null, owner_id: f.owner_id || null, target_date: f.target_date || null, site_wide: f.site_wide, reference_codes: refs };
  const save = () => go.run(async () => { const out = line ? (await api.patch(`/api/v1/sop/coverage/${line.id}`, { ...same, row_version: line.row_version, reason: f.reason.trim() }), undefined) : await api.post<{ id: string }>("/api/v1/sop/coverage", { ...same, code: f.code.trim(), area: f.area.trim(), basis: f.basis.trim() }); await onDone(out?.id); });
  return <Dialog open wide title={line ? `${line.code}: change the details` : "Add a required SOP"} onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={f.title.trim().length < 3 || (line ? f.reason.trim().length < 5 : !f.code.trim() || f.area.trim().length < 2)} onClick={() => void save()}>Save</Button></>}><ErrorBanner error={go.error} />
    {!line && <div className="two-col"><TextField label="Code" required value={f.code} maxLength={40} hint="Your own, for example CO-001." onChange={(x) => setF({ ...f, code: x })} /><TextField label="Area" required value={f.area} maxLength={120} onChange={(x) => setF({ ...f, area: x })} /></div>}
    <TextField label="Title" required value={f.title} maxLength={200} onChange={(x) => setF({ ...f, title: x })} />
    <div className="two-col"><SelectField label="Owner department" value={f.department_id} options={[{ value: "", label: "Not given yet" }, ...(departments.data ?? []).map((d) => ({ value: d.id, label: d.name }))]} onChange={(x) => setF({ ...f, department_id: x })} />
      <SelectField find label="Who sees to it" value={f.owner_id} options={[{ value: "", label: "Nobody yet" }, ...(people.data ?? []).map((d) => ({ value: d.id, label: d.full_name }))]} onChange={(x) => setF({ ...f, owner_id: x })} /><TextField label="Wanted by" type="date" value={f.target_date} onChange={(x) => setF({ ...f, target_date: x })} /></div>
    <Checkbox label="For the whole site" checked={f.site_wide} onChange={(x) => setF({ ...f, site_wide: x })} />
    {own ? <details className="part" open={refs.length > 0 || undefined}><summary>Regulatory basis{refs.length > 0 && ` (${refs.length})`}</summary><Choices label="References it answers" value={refs} options={(known.data?.rows ?? []).map((g) => ({ value: g.code, label: g.reference_no }))} onChange={setRefs} /></details> : <p className="hint">The regulatory basis of a library SOP comes with the library and is not changed here.</p>}
    {line && <TextArea label="Reason for the change" required value={f.reason} maxLength={500} onChange={(x) => setF({ ...f, reason: x })} hint="At least 5 characters. Kept in the audit trail." />}</Dialog>;
}
