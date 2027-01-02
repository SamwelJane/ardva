// One controlled document: its content beside the facts about it, the steps of the version with who signed each, the
// history of versions, and the controlled copies. The page is about one version at a time; it says which one is in use.
import { useEffect, useState } from "react";
import { ApiError, api } from "../api/client";
import type { DocumentDetail, VersionAction, VersionFull, VersionRow } from "../api/types";
import { DataTable, type Column } from "../components/DataTable";
import { DocumentBody, DocumentView } from "../components/DocumentView";
import { Icon } from "../components/icons";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Stepper, type Step } from "../components/Stepper";
import { Banner, Button, Chip, Dialog, ErrorBanner, Loading, PageHeader, TextArea, TextField } from "../components/ui";
import { daysUntil, dueText, formatDate } from "../lib/dates";
import { DOC_STEPS, OPEN_STATES, docStatus } from "../lib/docStatus";
import { GROUPS, TYPES } from "../lib/documentTypes";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { FileChoice, UploadBar, sendFile } from "./NewDocument";
import { AccessPanel, ChainSteps, CopyRequest, CopyRequests, type DocExtra, ReviewPanel, type VersionExtra } from "./DocumentPanels";
import { AnnexureList, type Laid } from "./DocumentWriter";
import { SopContext } from "../components/SopContext";
import { QuestionsPanel } from "./Training";

/** Why the server would refuse this person's signature, by its own rule: every step of a version has another signer. */
function refusal(v: VersionRow, action: VersionAction, me: string): string | null {
  if (!["review", "approve", "release"].includes(action.name)) return null;
  const verb = action.name;
  if (v.signatures.some((s) => s.signer_user_id === me && ["reviewed", "approved", "released"].includes(s.meaning)))
    return `You have already signed another step of this version, so someone else must ${verb} it.`;
  if (v.signatures.some((s) => s.signer_user_id === me && s.meaning === "authored")) return `You wrote this version, so someone else must ${verb} it.`;
  return null;
}

function steps(v: VersionRow, zone: string): Step[] {
  const at = OPEN_STATES.indexOf(v.status);
  const now = at === -1 ? DOC_STEPS.length : at;  // effective, superseded and retired have passed every step
  const from = v.signatures.map((s) => s.meaning).lastIndexOf("authored");  // a returned version is signed anew
  return DOC_STEPS.map((s, i) => {
    const signed = s.meaning && i < now ? v.signatures.find((x, n) => x.meaning === s.meaning && n >= from) : undefined;
    const detail = i < now
      ? s.meaning === null ? formatDate(v.effective_at, zone) : signed ? <>{signed.signer_name}<br />{formatDate(signed.signed_at, zone)}</> : <>{i === 0 && <>{v.author_name}<br /></>}no signature in this system</>
      : i === now ? (s.status === "draft" ? `being written by ${v.author_name}` : s.status === "released" ? `on ${formatDate(v.effective_from)}` : `waiting for ${s.role}`) : undefined;
    return { label: s.label, state: i < now && s.meaning && !signed ? "unsigned" : i < now ? "done" : i === now ? "current" : "next", detail };
  });
}

export function DocumentPage({ id }: { id: string }) {
  const { me } = useSession();
  const can = useCan();
  const { path, navigate } = useRouter();
  const zone = me.tenant.time_zone;
  const detail = useApi<DocumentDetail>(`/api/v1/documents/${id}`);
  const [action, setAction] = useState<{ version: VersionRow; action: VersionAction } | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [newVersion, setNewVersion] = useState(false);
  const [issuing, setIssuing] = useState<VersionRow | null>(null);
  const [retrieving, setRetrieving] = useState<string | null>(null);
  const [effectiveFrom, setEffectiveFrom] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [compareNo, setCompareNo] = useState<number | null>(null);

  const versions = detail.data?.versions ?? [];
  const effective = versions.find((v) => v.status === "effective");
  const open = versions.find((v) => OPEN_STATES.includes(v.status));
  // The version asked for in the address; else one this person can act on, else the one in use, else the newest.
  const asked = Number(new URLSearchParams(path.split("?")[1] ?? "").get("version"));
  const v = versions.find((x) => x.version_no === asked)
    ?? (open && (open.editable || open.actions.some((a) => !refusal(open, a, me.user.id))) ? open : effective ?? versions[0]);
  const content = useApi<VersionFull>(v ? `/api/v1/document-versions/${v.id}` : null);
  const other = versions.find((x) => x.version_no === compareNo && x.id !== v?.id);
  const otherContent = useApi<VersionFull>(other ? `/api/v1/document-versions/${other.id}` : null);
  useEffect(() => { setCompareNo(null); }, [v?.id]);

  if (detail.error && !detail.data) return <ErrorBanner error={detail.error} />;
  if (!detail.data || !v) return <Loading />;
  const { document: doc, copies } = detail.data;
  const type = TYPES[doc.doc_type]?.[1] ?? doc.doc_type;
  const st = docStatus(v.status);
  const show = (n: number) => navigate(`/documents/${id}?version=${n}`, { replace: true });
  const refresh = async () => { await Promise.all([detail.reload(), content.reload()]); };

  const run = async (input: SignatureInput | { reason: string }) => {
    if (!action) return;
    const signed = "signature" in input;
    setNotice(null);  // the last step's notice must not look like the answer to this one
    const out = await api.post<{ status: string }>(`/api/v1/document-versions/${action.version.id}/transition`, {
      action: action.action.name, row_version: action.version.row_version, comment: input.reason || null,
      effective_from: action.action.name === "release" && effectiveFrom ? effectiveFrom : null,
      ...(signed ? { signature: (input as SignatureInput).signature } : {}),
    });
    setAction(null);
    setEffectiveFrom("");
    show(action.version.version_no);
    await refresh();  // the page shows the version as it now stands before it says the step is done
    setNotice(`Version ${action.version.version_no}: ${action.action.label.toLowerCase()}. Status now ${docStatus(out.status).text}.`);
  };

  const acts = v.actions.map((a) => ({ a, no: refusal(v, a, me.user.id) }));
  const refused = [...new Set(acts.map((x) => x.no).filter(Boolean))];
  // A paper print of a version that is not in use is for the people who work on it, as the server decides.
  const canPdf = !["superseded", "retired"].includes(v.status) && (v.status === "effective" || can("docs.author") || can("docs.review") || can("docs.approve") || can("docs.release"));
  const shown = content.data?.id === v.id ? content.data : undefined;
  const approved = v.signatures.filter((s) => s.meaning === "approved").at(-1);
  const before = versions.find((x) => x.version_no < v.version_no);
  const role = DOC_STEPS.find((s) => s.status === v.status)?.role;

  const history: Column<VersionRow>[] = [
    { key: "no", label: "Version", cell: (x) => <button className="link-btn" aria-current={x.id === v.id || undefined} onClick={() => { show(x.version_no); window.scrollTo({ top: 0 }); }}>Version {x.version_no}</button> },
    { key: "status", label: "Status", cell: (x) => { const s = docStatus(x.status); return <><Chip tone={s.tone} icon={s.icon}>{s.text}</Chip>{x.id === effective?.id && <div className="hint">in use now</div>}</>; } },
    { key: "change", label: "What changed", className: "col-title", cell: (x) => x.change_summary },
    { key: "author", label: "Author", cell: (x) => <>{x.author_name}<div className="hint">{formatDate(x.created_at, zone)}</div></> },
    { key: "from", label: "In use from", className: "col-date", cell: (x) => (x.effective_at ? formatDate(x.effective_at, zone) : x.effective_from ? <>{formatDate(x.effective_from)}<div className="hint">planned</div></> : "—") },
    { key: "to", label: "Until", className: "col-date", cell: (x) => formatDate(x.ended_at, zone) },
    { key: "replaces", label: "Replaces", cell: (x) => { const p = versions.find((y) => y.version_no < x.version_no); return p ? `version ${p.version_no}` : "—"; } },
  ];
  const copyColumns: Column<DocumentDetail["copies"][number]>[] = [
    { key: "copy", label: "Copy", cell: (c) => `${doc.number} v${c.version_no} copy ${c.copy_no}` },
    { key: "holder", label: "Holder", cell: (c) => <>{c.holder}{c.location && <div className="hint">{c.location}</div>}</> },
    { key: "issued", label: "Issued", cell: (c) => <>{formatDateTime(c.issued_at, zone)}<div className="hint">by {c.issued_by_name}</div></> },
    { key: "status", label: "Status", cell: (c) => <Chip tone={c.must_retrieve ? "bad" : c.status === "issued" ? "good" : c.status === "lost" ? "warn" : "neutral"}>{c.must_retrieve ? "out of date: retrieve" : c.status}</Chip> },
    { key: "do", label: "Actions", className: "actions-cell", cell: (c) => <>{c.status === "issued" && c.version_status === "effective" && can("docs.copies") &&
      <a className="btn btn-secondary" href={`/api/v1/document-versions/${c.version_id}/pdf?copy_id=${c.id}`}>Print copy</a>}
      {c.status === "issued" && can("docs.copies") && <Button variant={c.must_retrieve ? "primary" : "ghost"} onClick={() => setRetrieving(c.id)}>Retrieve</Button>}</> },
  ];

  return (
    <>
      <PageHeader title={`${doc.number} ${doc.title}`} status={<Chip tone={st.tone} icon={st.icon}>{st.text}</Chip>}
                  crumbs={[{ label: "Document management", to: "/modules/documents" },
                    { label: GROUPS.find((g) => g.code === doc.group_code)?.name ?? "Documents", to: `/modules/documents?group=${doc.group_code}` },
                    { label: type, to: `/modules/documents?group=${doc.group_code}&type=${doc.doc_type}` }]}
                  intro={doc.status === "retired" ? "This document is retired. Do not use it." : effective ? `Version ${effective.version_no} is in use. Next periodic review: ${formatDate(doc.review_due)}.` : "No version is in use yet."}
                  actions={<>{(can("code.read") || can("code.generate")) && <Link className="btn btn-secondary" to={`/codes/of/documents/${id}`}>Codes</Link>}{can("docs.author") && !open && doc.status !== "retired" && <Button variant="primary" icon="plus" onClick={() => setNewVersion(true)}>New version</Button>}</>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={detail.error ?? content.error} />
      {effective && v.id !== effective.id && <div className={`version-note${["superseded", "retired"].includes(v.status) ? " out" : ""}`}><Icon name="info" />
        <span>You are looking at version {v.version_no}. Version {effective.version_no} is the one in use.</span><Button onClick={() => show(effective.version_no)}>Show the version in use</Button></div>}
      {effective && v.id === effective.id && open && <div className="version-note"><Icon name="pencil" />
        <span>A newer version is on its way: version {open.version_no}, {docStatus(open.status).text}.</span><Button onClick={() => show(open.version_no)}>Show version {open.version_no}</Button></div>}

      <section className="card flow" aria-label={`Steps of version ${v.version_no}`}>
        <Stepper label={`Steps of version ${v.version_no}`} steps={steps(v, zone)} />
        {v.returned && <Banner tone="warning"><strong>Sent back for changes</strong> by {v.returned.actor} on {formatDate(v.returned.occurred_at, zone)}<br />{v.returned.reason}</Banner>}
        <ChainSteps v={v as VersionExtra} zone={zone} />
        <div className="flow-foot">
          <div className="flow-say">
            {OPEN_STATES.includes(v.status) && v.status !== "draft" && !acts.some((x) => !x.no) && <p>{v.status === "released" ? `This version comes into use on ${formatDate(v.effective_from)}.` : `Waiting for ${role}.`}</p>}
            {refused.map((r) => <p key={r}>{r}</p>)}
          </div>
          <div className="action-row">
            {v.editable && ((v as VersionExtra).template_code ? <Link className="btn btn-secondary" to={`/documents/${id}/write`}><Icon name="pencil" size={18} />Write</Link> : <Button icon="pencil" onClick={() => setEditing(v.id)}>Edit draft</Button>)}
            {(v.status === "draft" || (v as VersionExtra).template_code) && can("docs.author") && <a className="btn btn-secondary" href={`/api/v1/document-versions/${v.id}/docx`}><Icon name="download" size={18} />Word</a>}
            {canPdf && <a className="btn btn-secondary" href={`/api/v1/document-versions/${v.id}/pdf`} title="Prints are recorded in the audit trail"><Icon name="download" size={18} />PDF</a>}
            {v.status === "effective" && can("docs.copies") && <Button icon="copies" onClick={() => setIssuing(v)}>Issue a copy</Button>}
            {v.status === "effective" && !can("docs.copies") && <Button icon="copies" onClick={() => setAsking(true)}>Ask for copies</Button>}
            {[...acts].sort((x, y) => Number(back(y.a)) - Number(back(x.a))).filter((x) => !x.no).map(({ a }) => <Button key={a.name} variant={back(a) ? "secondary" : "primary"} onClick={() => setAction({ version: v, action: a })}>{actionLabel(a, (v as VersionExtra).steps?.length ? a.label : undefined)}</Button>)}
          </div>
        </div>
      </section>

      <div className="doc-split">
        {shown ? <DocumentView doc={{ number: doc.number, version_no: v.version_no, title: shown.title, status: v.status, body: shown.body, file_id: shown.file_id, file_name: shown.file_name,
                                      company: me.tenant.name, effective: v.effective_at ? formatDate(v.effective_at, zone) : null }}
                               compare={other && otherContent.data?.id === other.id ? { version_no: other.version_no, body: otherContent.data.body } : null}
                               others={versions.filter((x) => x.id !== v.id).map((x) => x.version_no)} onCompare={setCompareNo} />
          : <section className="doc-view"><Loading /></section>}
        <aside className="doc-side" aria-label="About this document">
          <section className="card"><h2>About this version</h2><dl className="facts">
            <dt>Number</dt><dd>{doc.number}</dd>
            <dt>Version</dt><dd>{v.version_no}{before && <span className="hint"> replaces version {before.version_no}</span>}</dd>
            {(v as VersionExtra).edition && <><dt>Edition</dt><dd>{(v as VersionExtra).edition}</dd></>}
            <dt>Type</dt><dd>{type}</dd>
            {(v as VersionExtra).template_code && <><dt>Template</dt><dd>{(shown as Laid | undefined)?.template?.name ?? (v as VersionExtra).template_code}, version {(v as VersionExtra).template_version}</dd></>}
            <dt>Department</dt><dd>{doc.department_name ?? "All departments"}</dd>
            <dt>Author</dt><dd>{v.author_name}</dd>
            <dt>What changed</dt><dd>{v.change_summary}</dd>
            <dt>Approved</dt><dd>{approved ? `${formatDate(approved.signed_at, zone)} by ${approved.signer_name}` : "—"}{approved && !v.effective_at && <div className="hint">Approved is not in use: it comes into use when it is effective.</div>}</dd>
            <dt>Effective</dt><dd>{v.effective_at ? formatDate(v.effective_at, zone) : v.effective_from ? `from ${formatDate(v.effective_from)}` : "—"}</dd>
            {v.ended_at && <><dt>{v.status === "retired" ? "Retired" : "Replaced"}</dt><dd>{formatDate(v.ended_at, zone)}</dd></>}
            <dt>Periodic review</dt><dd>{doc.review_due ? <>{formatDate(doc.review_due)} <Due date={doc.review_due} zone={zone} /></> : "—"}<div className="hint">every {doc.review_period_months} months</div></dd>
            {shown?.file_id && <><dt>Attached file</dt><dd className="wrap">{canPdf ? <a href={`/api/v1/files/${shown.file_id}`}>{shown.file_name ?? "Download"}</a> : shown.file_name}
              {shown.file_sha256 && <div className="hint" title={shown.file_sha256}>SHA-256 {shown.file_sha256.slice(0, 12)}…</div>}</dd></>}
          </dl></section>
          {((shown as Laid | undefined)?.annexures ?? []).length > 0 && <section className="card"><h2>Annexures</h2><AnnexureList rows={(shown as Laid).annexures} may={canPdf} /></section>}
          <section className="card"><h2>Signatures</h2>
            {v.signatures.length === 0 ? <p className="hint">{v.status === "draft" ? "None yet." : "This version has no electronic signature in this system."}</p>
              : <ul className="plain sig-list">{v.signatures.map((s, i) => <li key={i}><Icon name="check" size={16} /><div><strong>{MEANING[s.meaning] ?? s.meaning}</strong> by {s.signer_name}
                  <div className="hint">{formatDateTime(s.signed_at, zone)}</div>{s.reason && <div className="hint">“{s.reason}”</div>}</div></li>)}</ul>}
            {can("audit.read") && <p className="card-more"><Link to={`/audit?table=docs.document_version&record=${v.id}`}>Audit trail of this version</Link></p>}
          </section>
          <SopContext key={`${id}-${v.status}`} id={id} retired={doc.status === "retired"} inUse={Boolean(effective)} />
          <ReviewPanel doc={doc as DocExtra} effective={effective} reload={detail.reload} />
          <AccessPanel id={id} />
        </aside>
      </div>

      <h2>Version history</h2>
      <DataTable label="Version history" rows={versions} columns={history} rowKey={(x) => x.id} rowClass={(x) => (x.id === v.id ? "row-on" : ["superseded", "retired"].includes(x.status) ? "row-out" : undefined)} />

      {me.modules.some((m) => m.code === "training") && can("training.assess") && versions[0] &&
        <QuestionsPanel key={versions[0].id} versionId={versions[0].id} editable={versions[0].status === "draft"} />}

      <h2>Controlled copies</h2>
      {copies.length === 0 ? <p className="hint">No controlled copies issued.</p> : <DataTable label="Controlled copies" rows={copies} columns={copyColumns} rowKey={(c) => c.id} />}
      <CopyRequests key={notice ?? ""} id={id} zone={zone} />
      {asking && <CopyRequest doc={doc as DocExtra} copies={copies} onClose={() => setAsking(false)} onDone={(n) => { setAsking(false); setNotice(`${n}: the documentation office decides on it.`); }} />}

      {action && action.action.signature && (
        <SignatureDialog open title={`${actionLabel(action.action, (action.version as VersionExtra).steps?.length ? action.action.label : undefined)}: ${doc.number} version ${action.version.version_no}`}
                         meaning={MEANING[action.action.signature] ?? action.action.signature} signerName={me.user.full_name}
                         needsCode={me.signature_needs_code} reasonRequired={action.action.needs_reason}
                         reasonLabel={action.action.needs_reason ? "Reason" : "Comment"}
                         summary={<p>{doc.title} — version {action.version.version_no}: {action.version.change_summary}</p>}
                         onSign={run} onClose={() => setAction(null)}>
          {action.action.name === "release" &&
            <TextField label="Effective from" type="date" value={effectiveFrom} onChange={setEffectiveFrom}
                       hint="Leave empty to make it effective now. The current version stays in use until this date." />}
        </SignatureDialog>
      )}
      {action && !action.action.signature && (
        <ReasonDialog open title={`${actionLabel(action.action, (action.version as VersionExtra).steps?.length ? action.action.label : undefined)}: version ${action.version.version_no}`} action={actionLabel(action.action, (action.version as VersionExtra).steps?.length ? action.action.label : undefined)}
                      onClose={() => setAction(null)} onConfirm={(reason) => run({ reason })}>
          <p>The version goes back to its author as a draft. Say what needs to change: the author sees this reason on the document.</p>
        </ReasonDialog>
      )}
      {editing && <DraftEditor versionId={editing} onClose={() => setEditing(null)}
                               onSaved={() => { setEditing(null); void refresh().then(() => setNotice("Draft saved.")); }} />}
      {newVersion && <ReasonDialog open title="New version" action="Create draft" onClose={() => setNewVersion(false)}
                                   onConfirm={async (summary) => {
                                     await api.post(`/api/v1/documents/${id}/versions`, { change_summary: summary });
                                     setNewVersion(false); await detail.reload(); show((versions[0]?.version_no ?? 0) + 1); setNotice("New draft created from the effective version.");
                                   }}>
        <p>The new draft starts from the effective content. The "reason" is the change summary shown on the version.</p>
      </ReasonDialog>}
      {issuing && <IssueCopy version={issuing} onClose={() => setIssuing(null)}
                             onDone={(label) => { setIssuing(null); setNotice(`Issued ${label}.`); void detail.reload(); }} />}
      {retrieving && <ReasonDialog open title="Retrieve controlled copy" action="Retrieve" onClose={() => setRetrieving(null)}
                                   onConfirm={async (reason) => {
                                     const c = copies.find((x) => x.id === retrieving)!;
                                     await api.post(`/api/v1/controlled-copies/${c.id}/retrieve`, { lost: false, row_version: c.row_version, reason });
                                     setRetrieving(null); setNotice(`Copy ${c.copy_no} of version ${c.version_no} is recorded as retrieved.`); void detail.reload();
                                   }} />}
    </>
  );
}

function Due({ date, zone }: { date: string; zone: string }) {
  const n = daysUntil(date, zone);
  return n > 30 ? null : <Chip tone={n < 0 ? "bad" : "warn"}>{dueText(date, zone)}</Chip>;
}

const back = (a: VersionAction) => a.name.startsWith("return") || a.name === "retire";

const MEANING: Record<string, string> = { authored: "Prepared", reviewed: "Reviewed", approved: "Approved", released: "Released" };

function actionLabel(a: VersionAction, step?: string): string {
  if (step && (a.name === "review" || a.name === "approve")) return step;  // the name the company gave this step
  return ({ submit: "Submit for review", review: "Review", approve: "Approve", release: "Release",
    return_review: "Return to author", return_approval: "Return to author", return_release: "Return to author",
    retire: "Retire" } as Record<string, string>)[a.name] ?? a.label;
}

function DraftEditor({ versionId, onClose, onSaved }: { versionId: string; onClose: () => void; onSaved: () => void }) {
  const can = useCan();
  const v = useApi<VersionFull>(`/api/v1/document-versions/${versionId}`);
  const [form, setForm] = useState<{ title: string; body: string; change_summary: string; file_id: string | null } | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [part, setPart] = useState<number | null>(null);
  const [looking, setLooking] = useState(false);
  const [confirm, setConfirm] = useState(false);
  useEffect(() => {
    if (v.data) setForm({ title: v.data.title, body: v.data.body, change_summary: v.data.change_summary, file_id: v.data.file_id });
  }, [v.data]);
  if (v.error) return <Dialog open title="Edit draft" onClose={onClose}><ErrorBanner error={v.error} /></Dialog>;
  if (!form || !v.data) return null;
  return (
    <>
      <Dialog open={!confirm} title={`Edit draft: version ${v.data.version_no}`} onClose={onClose} wide footer={
        <><Button onClick={onClose}>Cancel</Button><Button variant="primary" onClick={() => setConfirm(true)}>Save draft</Button></>}>
        <TextField label="Title" value={form.title} onChange={(t) => setForm({ ...form, title: t })} />
        <TextField label="Change summary" value={form.change_summary} onChange={(t) => setForm({ ...form, change_summary: t })} />
        <div className="field-tools"><button type="button" className="link-btn" onClick={() => setLooking(!looking)}>{looking ? "Go on writing" : "See how it will look"}</button></div>
        {looking ? <div className="mini-paper"><DocumentBody body={form.body} /></div>
          : <TextArea label="Content" value={form.body} onChange={(t) => setForm({ ...form, body: t })} rows={14} hint={'"# " starts a heading, "- " a bullet.'} />}
        {(can("files.upload") || form.file_id) && <FileChoice kept={form.file_id ? v.data.file_name ?? "Attached file" : null} file={file} onFile={setFile}
                                                             onRemoveKept={() => setForm({ ...form, file_id: null })} />}
      </Dialog>
      <ReasonDialog open={confirm} title="Save draft" onClose={() => setConfirm(false)} onConfirm={async (reason) => {
        let id = form.file_id;
        if (file) { try { id = await sendFile(file, setPart); } finally { setPart(null); } setForm({ ...form, file_id: id }); setFile(null); }
        await api.patch(`/api/v1/document-versions/${versionId}`, { ...form, file_id: id, row_version: v.data!.row_version, reason });
        onSaved();
      }}><UploadBar part={part} /></ReasonDialog>
    </>
  );
}

function IssueCopy({ version, onClose, onDone }: { version: VersionRow; onClose: () => void; onDone: (label: string) => void }) {
  const [holder, setHolder] = useState("");
  const [location, setLocation] = useState("");
  const [error, setError] = useState<ApiError | null>(null);
  const issue = async () => {
    try {
      const out = await api.post<{ label: string }>(`/api/v1/document-versions/${version.id}/copies`, { holder, location: location || null });
      onDone(out.label);
    } catch (e) { setError(e as ApiError); }
  };
  return (
    <Dialog open title={`Issue a controlled copy of version ${version.version_no}`} onClose={onClose} footer={
      <><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={holder.length < 2} onClick={() => void issue()}>Issue copy</Button></>}>
      <ErrorBanner error={error} />
      <TextField label="Holder" value={holder} onChange={setHolder} hint="Area, workstation or person keeping the copy." />
      <TextField label="Location" value={location} onChange={setLocation} />
    </Dialog>
  );
}
