// What stands around one document: the required SOPs it answers and their regulations, training on the version in use,
// and the quality events about it. Training and quality records are kept in their own modules; here they are shown and linked.
import { useState } from "react";
import { api } from "../api/client";
import { dueText, formatDate } from "../lib/dates";
import { RECORD_KINDS } from "../lib/recordLinks";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import type { State } from "../lib/sopWords";
import { useApi } from "../lib/useApi";
import { useTry } from "../lib/useTry";
import { ReasonDialog } from "./ReasonDialog";
import { ReferenceList, type RefRow } from "./SopLinePanel";
import { StageNote, StateChip } from "./SopParts";
import { Button, Chip, Dialog, ErrorBanner, TextArea, TextField } from "./ui";

type Event = { link_id: string | null; kind: string; record_id: string; number: string; title: string; status: string; note: string; linked_by_name: string | null; at: string };
export type ContextData = { lines: { id: string; code: string; title: string; topic_code: string | null; state: State; stage: string }[]; references: RefRow[]; can_link: boolean; can_report: boolean; can_manage: boolean; events: Event[] | null;
  training: null | { mine: { id: string; status: string; due_date: string; completed_at: string | null } | null; numbers: { version_no: number; assigned: number; completed: number; waiting: number; overdue: number; curricula: number } | null; waiting: { full_name: string; due_date: string; overdue: boolean }[]; activities: { id: string; number: string; title: string; competent: number; authorised: number }[]; scoped?: boolean } };

export function SopContext({ id, retired, inUse }: { id: string; retired: boolean; inUse: boolean }) {
  const r = useApi<ContextData>(`/api/v1/sop/documents/${id}/context`), can = useCan(), { me } = useSession(), zone = me.tenant.time_zone, [link, setLink] = useState(false), [off, setOff] = useState<Event | null>(null), d = r.data;
  if (r.error) return <section className="card"><h2>Coverage, training and quality</h2><ErrorBanner error={r.error} /></section>;
  if (!d) return null;
  const t = d.training, n = t?.numbers;
  return <><section className="card"><h2>Coverage and regulations</h2>{d.lines.length === 0 ? <p className="hint">It is not named in the coverage register.</p> : <ul className="plain topic-sops">{d.lines.map((l) => <li key={l.id}><div><Link to={`/modules/documents/coverage?tab=register&by=sop&line=${l.id}`}>{l.code} {l.title}</Link></div><div>{l.stage === "to_confirm" ? <Chip tone="warn">Coverage to be confirmed</Chip> : <><StateChip state={l.state} /><StageNote line={l} /></>}</div></li>)}</ul>}
      {d.references.length > 0 && <><h3>Regulatory basis</h3><ReferenceList rows={d.references} /></>}</section>
    {t && <section className="card"><h2>Training</h2>{t.mine && <p>You: {t.mine.status === "completed" ? `completed ${formatDate(t.mine.completed_at, zone)}` : <Link to={`/training/${t.mine.id}`}>read and confirm, {dueText(t.mine.due_date, zone)}</Link>}</p>}
      {!n ? <p className="hint">{t.mine ? "" : inUse ? "Who is trained on it shows to people who may read training records." : "Training starts when a version is in use."}</p> : <><dl className="facts"><dt>Assigned</dt><dd>{n.assigned} {n.assigned === 1 ? "person" : "people"}{t.scoped && <span className="hint"> in your departments</span>}</dd><dt>Completed</dt><dd>{n.completed}</dd><dt>Still to complete</dt><dd>{n.waiting} {n.overdue > 0 && <Chip tone="bad">{n.overdue} overdue</Chip>}</dd>
          <dt>Competency demonstrated</dt><dd>{t.activities.length ? t.activities.map((a) => <div key={a.id}>{a.competent} for <Link to={`/training/activities/${a.id}`}>{a.number} {a.title}</Link></div>) : "No activity needs this SOP"}</dd><dt>Authorised today</dt><dd>{t.activities.length ? t.activities.map((a) => <div key={a.id}>{a.authorised} for {a.number}</div>) : "—"}</dd></dl>
        <p className="hint">Having read version {n.version_no} is not yet competency, and competency is not yet an authorisation: each is recorded on its own.</p>{t.waiting.length > 0 && <details className="part"><summary>Who still has to complete it ({t.waiting.length}{t.waiting.length === 50 ? " shown" : ""})</summary><ul className="plain">{t.waiting.map((w) => <li key={w.full_name + w.due_date}>{w.full_name} <span className="hint">{dueText(w.due_date, zone)}</span></li>)}</ul></details>}</>}
      {can("training.read") && <p className="card-more"><Link to="/modules/training/documents">Document training</Link></p>}</section>}
    {d.events && <section className="card"><h2>Quality events</h2>{d.events.length === 0 ? <p className="hint">None linked.</p> : <ul className="plain events">{d.events.map((e, i) => <li key={e.link_id ?? i}><Link to={RECORD_KINDS[e.kind].to(e.record_id)}>{e.number}</Link> {e.title} <Chip>{e.status.replace(/_/g, " ")}</Chip><div className="hint">{e.note}{e.linked_by_name && ` (${e.linked_by_name}, ${formatDate(e.at, zone)})`}</div>{e.link_id && d.can_link && <button type="button" className="link-btn" onClick={() => setOff(e)}>Take off the link</button>}</li>)}</ul>}
      <div className="action-row">{d.can_link && !retired && <Button onClick={() => setLink(true)}>Link an event</Button>}{d.can_report && <Link className="btn btn-secondary" to="/modules/quality?report=1">Report a deviation</Link>}</div></section>}
    {link && <LinkEvent id={id} onClose={() => setLink(false)} onDone={() => { setLink(false); void r.reload(); }} />}
    {off && <ReasonDialog open title={`Take off the link to ${off.number}`} action="Take it off" onClose={() => setOff(null)} onConfirm={async (reason) => { await api.post(`/api/v1/sop/documents/${id}/events/${off.link_id}/end`, { reason }); setOff(null); void r.reload(); }}><p>The record in Quality management stays as it is.</p></ReasonDialog>}</>;
}

function LinkEvent({ id, onClose, onDone }: { id: string; onClose: () => void; onDone: () => void }) {
  const [number, setNumber] = useState(""), [note, setNote] = useState(""), go = useTry();
  return <Dialog open title="Link a quality event" onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={number.trim().length < 2 || note.trim().length < 5} onClick={() => void go.run(async () => { await api.post(`/api/v1/sop/documents/${id}/events`, { number: number.trim(), note: note.trim() }); onDone(); })}>Link it</Button></>}><ErrorBanner error={go.error} />
    <TextField label="Number" required value={number} maxLength={40} onChange={setNumber} hint="Of a deviation, CAPA or change request, for example DEV-2026-0004." /><TextArea label="How it concerns this document" required value={note} maxLength={500} onChange={setNote} /></Dialog>;
}
