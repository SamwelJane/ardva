// The personnel part of Training and personnel: qualifications (gowning,
// hygiene and similar, granted by an assessor with a signature), the visitor
// log with its health declaration, and checks that training worked.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { EffectivenessCheck, Qualification, QualificationType, Visit, VisitForm } from "../api/types";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

type Person = { id: string; full_name: string; job_title: string | null; department_name: string | null };

function personOptions(people: Person[] | undefined, exclude?: string, first = "Choose a person") {
  return [{ value: "", label: first }, ...(people ?? []).filter((p) => p.id !== exclude)
    .map((p) => ({ value: p.id, label: `${p.full_name}${p.job_title ? ` (${p.job_title})` : ""}` }))];
}

function QualificationChip({ q }: { q: Qualification }) {
  if (q.status === "revoked") return <Chip tone="bad">revoked</Chip>;
  if (q.status === "superseded") return <Chip tone="info">replaced</Chip>;
  if (q.expired) return <Chip tone="bad">expired</Chip>;
  if (q.expiring) return <Chip tone="warn">expires soon</Chip>;
  return <Chip tone="good">qualified</Chip>;
}

export function Qualifications() {
  const { me } = useSession();
  const can = useCan();
  const [all, setAll] = useState(false);
  const list = useApi<Qualification[]>(`/api/v1/qualifications?current_only=${!all}`);
  const types = useApi<QualificationType[]>("/api/v1/qualification-types");
  const people = useApi<Person[]>("/api/v1/people-directory");
  const [creating, setCreating] = useState(false);
  const [typeForm, setTypeForm] = useState({ code: "", name: "", description: "", valid_months: "12" });
  const [granting, setGranting] = useState(false);
  const [grant, setGrant] = useState({ user_id: "", type_id: "", evidence: "" });
  const [signing, setSigning] = useState(false);
  const [revoking, setRevoking] = useState<Qualification | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const assessor = can("training.qualify");
  const type = types.data?.find((t) => t.id === grant.type_id);
  const person = people.data?.find((p) => p.id === grant.user_id);

  const createType = async () => {
    try {
      await api.post("/api/v1/qualification-types", { ...typeForm, valid_months: Number(typeForm.valid_months) });
      setCreating(false); setTypeForm({ code: "", name: "", description: "", valid_months: "12" }); void types.reload();
    } catch (e) { setError(e as ApiError); }
  };
  const sign = async (input: SignatureInput) => {
    const out = await api.post<{ valid_until: string }>("/api/v1/qualifications", { ...grant, signature: input.signature });
    setNotice(`${person?.full_name} is qualified for ${type?.name} until ${out.valid_until}.`);
    setSigning(false); setGranting(false); setGrant({ user_id: "", type_id: "", evidence: "" }); void list.reload();
  };

  return (
    <>
      <PageHeader title="Qualifications" intro="Who may do work that needs an observed qualification, such as gowning for clean rooms. An assessor signs each one; it lapses on its date."
                  actions={<>
                    {can("training.manage") && <Button onClick={() => setCreating(true)}>New qualification type</Button>}
                    {assessor && <Button variant="primary" disabled={!types.data?.length} onClick={() => setGranting(true)}>Qualify a person</Button>}
                  </>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={error ?? list.error} />
      <section className="card">
        <h2>Qualification types</h2>
        {!types.data ? <Loading /> : types.data.length === 0 ? <p className="hint">No qualification types yet.</p> : (
          <ul className="plain">{types.data.map((t) => <li key={t.id}><strong>{t.code}</strong> {t.name}
            <span className="hint"> valid {t.valid_months} months{t.description && `. ${t.description}`}</span></li>)}</ul>
        )}
      </section>
      <Checkbox label="Show replaced and revoked qualifications" checked={all} onChange={setAll} />
      {!list.data ? <Loading /> : list.data.length === 0 ? <Empty title="No qualifications yet">An assessor qualifies people after observing them.</Empty> : (
        <table className="table">
          <thead><tr><th>Person</th><th>Qualification</th><th>Valid until</th><th>Assessed by</th><th>Evidence</th><th>Status</th><th></th></tr></thead>
          <tbody>{list.data.map((q) => (
            <tr key={q.id}>
              <td>{q.full_name}</td>
              <td>{q.code} {q.type_name}</td>
              <td>{q.valid_until}</td>
              <td>{q.assessor_name}<div className="hint">{formatDateTime(q.granted_at, me.tenant.time_zone)}</div></td>
              <td>{q.evidence}{q.revoked_reason && <div className="hint">Revoked: {q.revoked_reason}</div>}</td>
              <td><QualificationChip q={q} /></td>
              <td className="actions-cell">{assessor && q.status === "active" &&
                <Button variant="ghost" onClick={() => setRevoking(q)}>Revoke</Button>}</td>
            </tr>))}
          </tbody>
        </table>
      )}
      <Dialog open={creating} title="New qualification type" onClose={() => setCreating(false)} footer={
        <><Button onClick={() => setCreating(false)}>Cancel</Button>
          <Button variant="primary" disabled={typeForm.code.length < 2 || typeForm.name.length < 3} onClick={() => void createType()}>Create</Button></>}>
        <TextField label="Code" value={typeForm.code} onChange={(v) => setTypeForm({ ...typeForm, code: v.toUpperCase() })} hint="e.g. GOWN-B" />
        <TextField label="Name" value={typeForm.name} onChange={(v) => setTypeForm({ ...typeForm, name: v })} />
        <TextField label="How it is assessed" value={typeForm.description} onChange={(v) => setTypeForm({ ...typeForm, description: v })} />
        <TextField label="Valid for (months)" type="number" value={typeForm.valid_months} onChange={(v) => setTypeForm({ ...typeForm, valid_months: v })} />
      </Dialog>
      <Dialog open={granting && !signing} title="Qualify a person" onClose={() => { if (!signing) setGranting(false); }} footer={
        <><Button onClick={() => setGranting(false)}>Cancel</Button>
          <Button variant="primary" disabled={!grant.user_id || !grant.type_id || grant.evidence.trim().length < 3} onClick={() => setSigning(true)}>Sign</Button></>}>
        <SelectField label="Person" value={grant.user_id} onChange={(v) => setGrant({ ...grant, user_id: v })}
                     options={personOptions(people.data, me.user.id)} hint="You cannot qualify yourself." />
        <SelectField label="Qualification" value={grant.type_id} onChange={(v) => setGrant({ ...grant, type_id: v })}
                     options={[{ value: "", label: "Choose a qualification" }, ...(types.data ?? []).filter((t) => t.active).map((t) => ({ value: t.id, label: `${t.code} ${t.name}` }))]} />
        <TextArea label="What you observed" value={grant.evidence} onChange={(v) => setGrant({ ...grant, evidence: v })}
                  hint="e.g. gowning sequence followed; glove prints and settle plates within limits." />
        {type && <p className="hint">Valid for {type.valid_months} months. An earlier qualification of this type is replaced.</p>}
      </Dialog>
      <SignatureDialog open={signing} title={`Qualify ${person?.full_name ?? ""}`} meaning="Assessed and qualified"
                       signerName={me.user.full_name} needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={<p>You confirm you observed {person?.full_name} and they meet {type?.code} {type?.name}. {grant.evidence}</p>}
                       onSign={sign} onClose={() => setSigning(false)} />
      {revoking && <ReasonDialog open title={`Revoke ${revoking.code} for ${revoking.full_name}`} action="Revoke" onClose={() => setRevoking(null)}
        onConfirm={async (reason) => {
          await api.post(`/api/v1/qualifications/${revoking.id}/revoke`, { row_version: revoking.row_version, reason });
          setRevoking(null); void list.reload();
        }}><p>The person may no longer do work that needs this qualification until they are qualified again.</p></ReasonDialog>}
    </>
  );
}

const AREA_TONE: Record<string, "info" | "warn" | "bad"> = { office: "info", non_gmp: "info", gmp: "warn", clean: "bad" };

export function Visitors() {
  const { me } = useSession();
  const can = useCan();
  const [history, setHistory] = useState(false);
  const [day, setDay] = useState(new Date().toISOString().slice(0, 10));
  const list = useApi<Visit[]>(history ? `/api/v1/visits?on_site=false&date_from=${day}&date_to=${day}` : "/api/v1/visits?on_site=true");
  const form = useApi<VisitForm>("/api/v1/visits/form");
  const people = useApi<Person[]>("/api/v1/people-directory");
  const blank = { visitor_name: "", organisation: "", purpose: "", host_id: "", areas: "office", badge_no: "", briefing_given: false };
  const [open, setOpen] = useState(false);
  const [v, setV] = useState(blank);
  const [health, setHealth] = useState<Record<string, boolean | undefined>>({});
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const manage = can("visitors.manage");
  const questions = Object.entries(form.data?.health_questions ?? {});
  const answered = questions.every(([k]) => health[k] !== undefined);
  const anyYes = questions.some(([k]) => health[k] === true);
  const restricted = v.areas === "gmp" || v.areas === "clean";
  const blocked = restricted && (anyYes || !v.briefing_given);

  const signIn = async () => {
    setError(null);
    try {
      await api.post("/api/v1/visits", { ...v, badge_no: v.badge_no || null, health_answers: health });
      setNotice(`${v.visitor_name} is signed in.`); setOpen(false); setV(blank); setHealth({}); void list.reload();
    } catch (e) { setError(e as ApiError); }
  };
  const signOut = async (visit: Visit) => {
    try { await api.post(`/api/v1/visits/${visit.id}/sign-out`); setNotice(`${visit.visitor_name} is signed out.`); void list.reload(); }
    catch (e) { setError(e as ApiError); }
  };

  return (
    <>
      <PageHeader title="Visitors" intro="Everyone on site who is not staff. A visitor with a health concern may not enter GMP or clean areas."
                  actions={manage && <Button variant="primary" onClick={() => setOpen(true)}>Sign a visitor in</Button>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={error ?? list.error} />
      <div className="filters">
        <Checkbox label="Show a past day" checked={history} onChange={setHistory} />
        {history && <TextField label="Day" type="date" value={day} onChange={setDay} />}
      </div>
      {!list.data ? <Loading /> : list.data.length === 0 ? <Empty title={history ? "No visitors that day" : "No visitors on site"} /> : (
        <table className="table">
          <thead><tr><th>Visitor</th><th>Host</th><th>Purpose</th><th>Areas</th><th>Badge</th><th>Arrived</th><th>Left</th><th></th></tr></thead>
          <tbody>{list.data.map((x) => (
            <tr key={x.id}>
              <td>{x.visitor_name}<div className="hint">{x.organisation}</div></td>
              <td>{x.host_name}</td>
              <td>{x.purpose}</td>
              <td><Chip tone={AREA_TONE[x.areas]}>{form.data?.areas[x.areas] ?? x.areas}</Chip>
                {!x.health_ok && <div className="hint">Health concern declared</div>}</td>
              <td>{x.badge_no ?? "—"}</td>
              <td>{formatDateTime(x.arrived_at, me.tenant.time_zone)}<div className="hint">by {x.signed_in_by_name}</div></td>
              <td>{x.departed_at ? <>{formatDateTime(x.departed_at, me.tenant.time_zone)}<div className="hint">by {x.signed_out_by_name}</div></> : <Chip tone="warn">on site</Chip>}</td>
              <td className="actions-cell">{manage && !x.departed_at && <Button onClick={() => void signOut(x)} aria-label={`Sign out ${x.visitor_name}`}>Sign out</Button>}</td>
            </tr>))}
          </tbody>
        </table>
      )}
      <Dialog open={open} title="Sign a visitor in" wide onClose={() => setOpen(false)} footer={
        <><Button onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="primary" disabled={v.visitor_name.length < 3 || v.purpose.length < 3 || !v.host_id || !answered || blocked}
                  onClick={() => void signIn()}>Sign in</Button></>}>
        <div className="two-col">
          <div>
            <TextField label="Visitor's name" value={v.visitor_name} onChange={(x) => setV({ ...v, visitor_name: x })} />
            <TextField label="Organisation" value={v.organisation} onChange={(x) => setV({ ...v, organisation: x })} />
            <TextField label="Purpose of the visit" value={v.purpose} onChange={(x) => setV({ ...v, purpose: x })} />
            <SelectField label="Host" value={v.host_id} onChange={(x) => setV({ ...v, host_id: x })} options={personOptions(people.data, undefined, "Choose the host")} />
            <SelectField label="Areas the visitor will enter" value={v.areas} onChange={(x) => setV({ ...v, areas: x })}
                         options={Object.entries(form.data?.areas ?? {}).map(([value, label]) => ({ value, label }))} />
            <TextField label="Badge number" value={v.badge_no} onChange={(x) => setV({ ...v, badge_no: x })} />
          </div>
          <fieldset className="health">
            <legend>Health declaration (ask the visitor)</legend>
            {questions.map(([k, q]) => (
              <div key={k} className="yes-no" role="radiogroup" aria-label={q}>
                <span>{q}</span>
                <label className="radio"><input type="radio" name={`h-${k}`} checked={health[k] === false} onChange={() => setHealth({ ...health, [k]: false })} /> No</label>
                <label className="radio"><input type="radio" name={`h-${k}`} checked={health[k] === true} onChange={() => setHealth({ ...health, [k]: true })} /> Yes</label>
              </div>
            ))}
            {restricted && <Checkbox label="Hygiene and gowning briefing given" checked={v.briefing_given} onChange={(x) => setV({ ...v, briefing_given: x })} />}
          </fieldset>
        </div>
        {restricted && anyYes && <Banner tone="danger">A visitor who answered yes may not enter GMP or clean areas. Choose offices or non-GMP areas, or ask the host.</Banner>}
        {restricted && !anyYes && !v.briefing_given && <Banner tone="info">Give the hygiene and gowning briefing before the visitor enters.</Banner>}
      </Dialog>
    </>
  );
}

export function EffectivenessChecks() {
  const { me } = useSession();
  const can = useCan();
  const [all, setAll] = useState(false);
  const list = useApi<EffectivenessCheck[]>(`/api/v1/effectiveness-checks?pending_only=${!all}`);
  const [checking, setChecking] = useState<EffectivenessCheck | null>(null);
  const [effective, setEffective] = useState<"" | "yes" | "no">("");
  const [observation, setObservation] = useState("");
  const [signing, setSigning] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const checker = can("training.effect");
  const sign = async (input: SignatureInput) => {
    if (!checking) return;
    const out = await api.post<{ status: string; retraining_id: string | null; retraining_enrolment_id?: string | null }>(`/api/v1/effectiveness-checks/${checking.id}`,
      { row_version: checking.row_version, effective: effective === "yes", observation, signature: input.signature });
    setNotice(out.retraining_id || out.retraining_enrolment_id ? `Recorded as not effective. ${checking.full_name} has been assigned retraining on ${checking.number}.`
      : `Recorded as effective for ${checking.full_name}.`);
    setSigning(false); setChecking(null); setEffective(""); setObservation(""); void list.reload();
  };
  return (
    <>
      <PageHeader title="Training effectiveness" intro="Some programmes and courses ask somebody to watch the person at work some days after training. Not effective means retraining." />
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={list.error} />
      <Checkbox label="Show completed checks" checked={all} onChange={setAll} />
      {!list.data ? <Loading /> : list.data.length === 0 ? <Empty title="No checks waiting">Checks appear when training is completed whose programme or course asks for one.</Empty> : (
        <table className="table">
          <thead><tr><th>Person</th><th>Training</th><th>Check due</th><th>Result</th><th></th></tr></thead>
          <tbody>{list.data.map((c) => (
            <tr key={c.id}>
              <td><Link to={`/training/people/${c.user_id}`}>{c.full_name}</Link></td>
              <td>{c.number} {c.title} v{c.version_no}</td>
              <td>{c.due_date}{c.status === "pending" && (c.due ? <Chip tone="warn">due</Chip> : <span className="hint"> not yet due</span>)}</td>
              <td>{c.status === "pending" ? "—" : <><Chip tone={c.status === "effective" ? "good" : "bad"}>{c.status === "effective" ? "effective" : "not effective"}</Chip>
                <div className="hint">{c.observation} ({c.checked_by_name}, {formatDateTime(c.checked_at, me.tenant.time_zone)})</div>
                {(c.retraining_id || c.retraining_enrolment_id) && <div className="hint">Retraining assigned</div>}</>}</td>
              <td className="actions-cell">{checker && c.status === "pending" && c.user_id !== me.user.id &&
                <Button variant={c.due ? "primary" : "secondary"} onClick={() => setChecking(c)}>Record the check</Button>}</td>
            </tr>))}
          </tbody>
        </table>
      )}
      <Dialog open={checking !== null && !signing} title={checking ? `Check training of ${checking.full_name}` : ""}
              onClose={() => { if (!signing) setChecking(null); }} footer={
        <><Button onClick={() => setChecking(null)}>Cancel</Button>
          <Button variant="primary" disabled={!effective || observation.trim().length < 3} onClick={() => setSigning(true)}>Sign</Button></>}>
        {checking && <p>{checking.number} {checking.title}, version {checking.version_no}</p>}
        {checking?.criteria && <p><strong>What to look for:</strong> {checking.criteria}</p>}
        <SelectField label="Was the training effective?" value={effective} onChange={(x) => setEffective(x as "" | "yes" | "no")}
                     options={[{ value: "", label: "Choose" }, { value: "yes", label: "Yes, works to the document" }, { value: "no", label: "No, retrain" }]} />
        <TextArea label="What you observed" value={observation} onChange={setObservation} />
        {effective === "no" && <p className="hint">The person is assigned the same version again, due in 14 days.</p>}
      </Dialog>
      <SignatureDialog open={signing} title="Training effectiveness" meaning="Verified" signerName={me.user.full_name}
                       needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={checking && <p>{checking.full_name}, {checking.number} v{checking.version_no}: {effective === "yes" ? "effective" : "not effective"}. {observation}</p>}
                       onSign={sign} onClose={() => setSigning(false)} />
    </>
  );
}
