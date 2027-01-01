// The parts of a document's page that come from its company's rules: the signatures it still needs, who may read it, its
// periodic reviews, and copies asked for.
import { useState } from "react";
import { api } from "../api/client";
import type { Department, DocumentDetail, VersionRow } from "../api/types";
import { DataTable } from "../components/DataTable";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog } from "../components/SignatureDialog";
import { Banner, Button, Checkbox, Chip, Dialog, ErrorBanner, SelectField, TextArea, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { useTry } from "../lib/useTry";

export type DocExtra = DocumentDetail["document"] & { restricted?: boolean; site_wide?: boolean; site_id?: string | null };
export type ChainStep = { id: string; round: number; seq: number; label: string; meaning: string; role_name: string | null; person_name: string | null; due_date: string | null; status: string; signed_by_name: string | null; signed_at: string | null; mine: boolean };
export type VersionExtra = VersionRow & { edition?: string | null; template_code?: string | null; template_version?: number | null; steps?: ChainStep[]; step_round?: number };

export function ChainSteps({ v, zone }: { v: VersionExtra; zone: string }) {
  const rows = (v.steps ?? []).filter((s) => s.round === v.step_round);
  if (!rows.length) return null;
  const now = rows.find((s) => s.status === "waiting");
  return <ol className="sign-steps chain">{rows.map((s) => <li key={s.id}><strong>{s.label}</strong> {s.status === "signed" ? <Chip tone="good">signed</Chip> : s.status === "cancelled" ? <Chip>not needed any more</Chip> : s === now ? <Chip tone="warn">now</Chip> : <Chip>later</Chip>}
    <div className="hint">{s.signed_by_name ? `${s.signed_by_name}, ${formatDateTime(s.signed_at, zone)}` : [s.person_name ?? (s.role_name ? `role ${s.role_name}` : s.meaning === "approved" ? "any approver" : "any reviewer"), s.due_date && `by ${formatDate(s.due_date)}`].filter(Boolean).join(", ")}</div></li>)}</ol>;
}

type Share = { id: string; kind: string; name: string; reason: string; active: boolean; granted_by_name: string; granted_at: string };
export function AccessPanel({ id }: { id: string }) {
  type A = { restricted: boolean; site_wide: boolean; site_id: string | null; row_version: number; shares: Share[]; can_manage: boolean };
  const a = useApi<A>(`/api/v1/sop/documents/${id}/access`);
  const [adding, setAdding] = useState(false), [ending, setEnding] = useState<Share | null>(null), [scope, setScope] = useState<string | null>(null), [f, setF] = useState({ kind: "department", target: "", reason: "" });
  const go = useTry(a.reload);
  const departments = useApi<Department[]>(adding ? "/api/v1/departments" : null), sites = useApi<{ id: string; name: string }[]>(adding ? "/api/v1/sites" : null), people = useApi<{ id: string; full_name: string }[]>(adding ? "/api/v1/people-directory" : null), roles = useApi<{ code: string; name: string }[]>(adding ? "/api/v1/roles" : null);
  if (!a.data) return a.error ? <section className="card"><h2>Who may read it</h2><ErrorBanner error={a.error} /></section> : null;
  const d = a.data, now = d.restricted ? "restricted" : d.site_wide ? "site" : "normal", live = d.shares.filter((s) => s.active);
  const words: Record<string, string> = { normal: "Everybody whose role lets them read documents of its department", site: "Everybody on the site", restricted: "Only its department, and the people named here" };
  const targets = f.kind === "department" ? departments.data?.map((x) => ({ value: x.id, label: x.name })) : f.kind === "site" ? sites.data?.map((x) => ({ value: x.id, label: x.name })) : f.kind === "user" ? people.data?.map((x) => ({ value: x.id, label: x.full_name })) : roles.data?.map((x) => ({ value: x.code, label: x.name }));
  return <section className="card"><div className="card-head"><h2>Who may read it</h2>{d.can_manage && <Button onClick={() => { setF({ kind: "department", target: "", reason: "" }); setAdding(true); }}>Share</Button>}</div><p>{words[now]}.</p>
    {d.can_manage && <SelectField label="Reach" value={now} options={Object.entries(words).map(([value, label]) => ({ value, label }))} onChange={(x) => x !== now && setScope(x)} />}
    {live.length > 0 && <ul className="plain">{live.map((s) => <li key={s.id}><strong>{s.name}</strong> <span className="hint">{s.kind === "user" ? "person" : s.kind}, by {s.granted_by_name}: {s.reason}</span>{d.can_manage && <Button variant="ghost" onClick={() => setEnding(s)}>End</Button>}</li>)}</ul>}
    {d.shares.length > live.length && <details><summary>Ended</summary><ul className="plain">{d.shares.filter((s) => !s.active).map((s) => <li key={s.id}>{s.name} <span className="hint">{s.reason}</span></li>)}</ul></details>}
    {adding && <Dialog open title="Share the document" onClose={() => setAdding(false)} footer={<><Button onClick={() => setAdding(false)}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={!f.target || f.reason.trim().length < 5} onClick={async () => { if (await go.run(() => api.post(`/api/v1/sop/documents/${id}/access`, { ...f, reason: f.reason.trim() }))) setAdding(false); }}>Share</Button></>}><ErrorBanner error={go.error} /><p>They may read it. It does not let them change, sign or copy it.</p>
      <SelectField label="With" value={f.kind} options={[["department", "A department"], ["site", "A site"], ["user", "A person"], ["role", "A role"]].map(([value, label]) => ({ value, label }))} onChange={(x) => setF({ ...f, kind: x, target: "" })} /><SelectField find label="Which" value={f.target} options={[{ value: "", label: "Choose" }, ...(targets ?? [])]} onChange={(x) => setF({ ...f, target: x })} /><TextArea label="Why" value={f.reason} maxLength={500} onChange={(x) => setF({ ...f, reason: x })} /></Dialog>}
    <ReasonDialog open={!!ending} title={`End the access of ${ending?.name ?? ""}`} action="End it" onClose={() => setEnding(null)} onConfirm={async (reason) => { await api.post(`/api/v1/sop/documents/${id}/access/${ending!.id}/end`, { reason }); setEnding(null); await a.reload(); }} />
    <ReasonDialog open={!!scope} title="Change who may read it" action="Change" onClose={() => setScope(null)} onConfirm={async (reason) => { await api.patch(`/api/v1/sop/documents/${id}/access`, { restricted: scope === "restricted", site_wide: scope === "site", site_id: d.site_id, row_version: d.row_version, reason }); setScope(null); await a.reload(); }}><p>{scope && words[scope]}.</p></ReasonDialog></section>;
}

const OUTCOME: Record<string, string> = { no_change: "No change needed", revise: "A new edition is needed", retire: "To be retired" };
export function ReviewPanel({ doc, effective, reload }: { doc: DocExtra; effective?: VersionRow; reload: () => Promise<unknown> }) {
  type R = { opens_on: string | null; today: string; reviews: { id: string; outcome: string; findings: string; was_due: string; next_due: string | null; reviewed_at: string; reviewed_by_name: string; version_no: number; edition: string | null }[]; extensions: { id: string; old_due: string; new_due: string; reason: string; status: string; requested_by_name: string; decided_by_name: string | null; decision_note: string | null }[] };
  const r = useApi<R>(`/api/v1/sop/documents/${doc.id}/reviews`);
  const { me } = useSession(), can = useCan();
  const [doing, setDoing] = useState(false), [asking, setAsking] = useState(false), [f, setF] = useState({ outcome: "no_change", findings: "" }), [e, setE] = useState({ new_due: "", reason: "" });
  const go = useTry(r.reload);
  if (!r.data || (!effective && !r.data.reviews.length)) return null;
  const early = !!r.data.opens_on && r.data.today < r.data.opens_on;
  const waiting = r.data.extensions.some((x) => x.status === "requested");
  return <section className="card"><div className="card-head"><h2>Periodic review</h2>{effective && <div className="action-row">{can("docs.review") && <Button onClick={() => { setF({ outcome: early ? "revise" : "no_change", findings: "" }); setDoing(true); }}>Record the review</Button>}{!waiting && ["docs.author", "docs.review", "docs.manage"].some(can) && <Button variant="ghost" onClick={() => setAsking(true)}>Ask for more time</Button>}</div>}</div>
    {waiting && <Banner tone="info">More time was asked for and waits for a decision.</Banner>}
    {r.data.reviews.length === 0 && r.data.extensions.length === 0 ? <p className="hint">Not reviewed yet. Due {formatDate(doc.review_due)}.</p> : <ul className="plain">{r.data.reviews.map((x) => <li key={x.id}><strong>{OUTCOME[x.outcome]}</strong> <span className="hint">version {x.version_no}, {x.reviewed_by_name}, {formatDateTime(x.reviewed_at, me.tenant.time_zone)}{x.next_due && `; next ${formatDate(x.next_due)}`}</span><div>{x.findings}</div></li>)}
      {r.data.extensions.map((x) => <li key={x.id}><strong>Extension to {formatDate(x.new_due)}: {x.status}</strong> <span className="hint">asked by {x.requested_by_name}{x.decided_by_name && `, decided by ${x.decided_by_name}`}</span><div>{x.reason}</div>{x.decision_note && <div className="hint">{x.decision_note}</div>}</li>)}</ul>}
    <SignatureDialog open={doing} title={`Periodic review of ${doc.number}`} meaning="Reviewed" signerName={me.user.full_name} needsCode={me.signature_needs_code} reasonRequired={false} askReason={false} summary={<p>{doc.title}, version {effective?.version_no}. Due {formatDate(doc.review_due)}.{early && ` From ${formatDate(r.data.opens_on)} it can be confirmed without a change; until then a review ends in a new edition or a retirement.`}</p>} onClose={() => setDoing(false)}
      onSign={async (i) => { await api.post(`/api/v1/sop/documents/${doc.id}/review`, { ...f, row_version: doc.row_version, signature: i.signature }); setDoing(false); await Promise.all([r.reload(), reload()]); }}><SelectField label="Outcome" value={f.outcome} options={Object.entries(OUTCOME).filter(([k]) => !early || k !== "no_change").map(([value, label]) => ({ value, label }))} onChange={(x) => setF({ ...f, outcome: x })} /><TextArea label="What was checked and found" hint="At least 10 characters." value={f.findings} maxLength={4000} onChange={(x) => setF({ ...f, findings: x })} /></SignatureDialog>
    <Dialog open={asking} title="Ask for more time" onClose={() => setAsking(false)} footer={<><Button onClick={() => setAsking(false)}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={!e.new_due || e.reason.trim().length < 10} onClick={async () => { if (await go.run(() => api.post(`/api/v1/sop/documents/${doc.id}/extension`, e))) setAsking(false); }}>Ask</Button></>}><ErrorBanner error={go.error} /><p>An approver decides. The document stays in use meanwhile.</p><TextField label="New review date" type="date" value={e.new_due} onChange={(x) => setE({ ...e, new_due: x })} /><TextArea label="Why" value={e.reason} maxLength={2000} onChange={(x) => setE({ ...e, reason: x })} /></Dialog></section>;
}

export function CopyRequest({ doc, copies, onClose, onDone }: { doc: DocExtra; copies: DocumentDetail["copies"]; onClose: () => void; onDone: (number: string) => void }) {
  const [f, setF] = useState({ copies: "1", location: "", reason: "", department_id: "", lost_copy_id: "", deviation_number: "" }), [lost, setLost] = useState(false);
  const departments = useApi<Department[]>("/api/v1/departments"), go = useTry(), set = (k: keyof typeof f) => (x: string) => setF({ ...f, [k]: x });
  const ask = () => go.run(async () => onDone((await api.post<{ number: string }>(`/api/v1/sop/documents/${doc.id}/copy-requests`, { copies: Number(f.copies), location: f.location.trim(), reason: f.reason.trim(), department_id: f.department_id || null, lost_copy_id: lost ? f.lost_copy_id || null : null, deviation_number: lost ? f.deviation_number.trim() || null : null })).number));
  return <Dialog open title={`Ask for copies of ${doc.number}`} onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={f.location.trim().length < 2 || f.reason.trim().length < 5 || (lost && (!f.lost_copy_id || !f.deviation_number.trim()))} onClick={() => void ask()}>Ask</Button></>}><ErrorBanner error={go.error} />
    <div className="two-col"><TextField label="Copies" type="number" min={1} max={5} value={f.copies} onChange={set("copies")} /><TextField label="Where they will be kept" value={f.location} maxLength={120} onChange={set("location")} /></div><SelectField label="Department" value={f.department_id} options={[{ value: "", label: "Not said" }, ...(departments.data ?? []).map((d) => ({ value: d.id, label: d.name }))]} onChange={set("department_id")} /><TextArea label="Why" value={f.reason} maxLength={500} onChange={set("reason")} />
    <Checkbox label="It replaces a copy that was lost" checked={lost} onChange={setLost} />{lost && <><SelectField label="The lost copy" value={f.lost_copy_id} options={[{ value: "", label: "Choose" }, ...copies.map((c) => ({ value: c.id, label: `copy ${c.copy_no} of version ${c.version_no}, ${c.holder}` }))]} onChange={set("lost_copy_id")} /><TextField label="Number of the deviation" hint="A lost controlled copy is a deviation." value={f.deviation_number} onChange={set("deviation_number")} /></>}</Dialog>;
}

export function CopyRequests({ id, zone }: { id: string; zone: string }) {
  const r = useApi<{ id: string; number: string; copies: number; location: string; status: string; requested_by_name: string; requested_at: string; decision_note: string | null }[]>(`/api/v1/sop/copy-requests?document_id=${id}`);
  if (!r.data?.length) return null;
  return <><h3>Copies asked for</h3><DataTable label="Copies asked for" rows={r.data} rowKey={(x) => x.id} columns={[{ key: "n", label: "Number", cell: (x) => x.number }, { key: "c", label: "Copies", cell: (x) => x.copies }, { key: "l", label: "For", cell: (x) => x.location }, { key: "b", label: "Asked by", cell: (x) => <>{x.requested_by_name}<div className="hint">{formatDateTime(x.requested_at, zone)}</div></> }, { key: "s", label: "Status", cell: (x) => <><Chip tone={x.status === "issued" ? "good" : x.status === "requested" ? "warn" : "neutral"}>{x.status}</Chip>{x.decision_note && <div className="hint">{x.decision_note}</div>}</> }]} /></>;
}
