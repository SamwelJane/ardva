// Document management: documents by group, a document's versions with the
// signed review-approve-release cycle, drafts and controlled copies.
import { useEffect, useState } from "react";
import { ApiError, api, query } from "../api/client";
import type { Department, DocumentDetail, DocumentRow, VersionAction, VersionFull, VersionRow } from "../api/types";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { QuestionsPanel } from "./Training";

const GROUPS = [
  { code: "site", name: "Site documents" },
  { code: "sop_bmr", name: "SOPs and batch manufacturing records" },
  { code: "protocols", name: "Protocols, specifications, work instructions and testing procedures" },
  { code: "records", name: "Records and logbooks" },
];
const TYPES: Record<string, [string, string]> = {
  site_master_file: ["site", "Site master file"], policy: ["site", "Policy"], quality_manual: ["site", "Quality manual"],
  sop: ["sop_bmr", "SOP"], bmr: ["sop_bmr", "Batch manufacturing record"], protocol: ["protocols", "Protocol"],
  specification: ["protocols", "Specification"], work_instruction: ["protocols", "Work instruction"],
  test_procedure: ["protocols", "Testing procedure"], form: ["records", "Form"], logbook_form: ["records", "Logbook form"],
};
const STATUS_TEXT: Record<string, string> = {
  draft: "draft", in_review: "in review", in_approval: "in approval", approved: "approved", released: "released",
  effective: "effective", superseded: "superseded", retired: "retired", new: "not yet effective",
};
const STATUS_TONE: Record<string, "good" | "warn" | "neutral" | "info" | "bad"> = {
  effective: "good", draft: "neutral", in_review: "info", in_approval: "info", approved: "info", released: "warn",
  superseded: "neutral", retired: "bad", new: "neutral",
};

export function Documents({ initialGroup }: { initialGroup?: string }) {
  const can = useCan();
  const { navigate } = useRouter();
  const [group, setGroup] = useState(GROUPS.some((g) => g.code === initialGroup) ? initialGroup as string : "sop_bmr");
  const [search, setSearch] = useState("");
  const [dueOnly, setDueOnly] = useState(false);
  const docs = useApi<DocumentRow[]>(`/api/v1/documents${query({ group, search, due_only: dueOnly ? "true" : "" })}`);
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader title="Documents" intro="Controlled documents. Only the effective version of each is in use."
                  actions={can("docs.author") && <Button variant="primary" onClick={() => setCreating(true)}>New document</Button>} />
      <div className="tabs" role="tablist" aria-label="Document groups">
        {GROUPS.map((g) => (
          <button key={g.code} role="tab" aria-selected={group === g.code} onClick={() => setGroup(g.code)}>{g.name}</button>
        ))}
      </div>
      <div className="filters">
        <TextField label="Search" value={search} onChange={setSearch} placeholder="Number or title" />
        <Checkbox label="Due for periodic review within 30 days" checked={dueOnly} onChange={setDueOnly} />
      </div>
      <ErrorBanner error={docs.error} />
      {docs.loading && !docs.data ? <Loading /> : docs.data && docs.data.length === 0 ? (
        <Empty title="No documents in this group yet">{can("docs.author") ? "Create the first one with New document." : ""}</Empty>
      ) : (
        <table className="table">
          <thead><tr><th>Number</th><th>Title</th><th>Effective version</th><th>In progress</th><th>Review due</th><th>Department</th></tr></thead>
          <tbody>{docs.data?.map((d) => (
            <tr key={d.id}>
              <td><Link to={`/documents/${d.id}`}>{d.number}</Link></td>
              <td>{d.title}{d.status === "retired" && <Chip tone="bad">retired</Chip>}</td>
              <td>{d.effective_version ? `Version ${d.effective_version}` : "—"}</td>
              <td>{d.open_version ? <>Version {d.open_version} <Chip tone={STATUS_TONE[d.open_status ?? "draft"]}>{STATUS_TEXT[d.open_status ?? "draft"]}</Chip></> : "—"}</td>
              <td>{d.review_due ?? "—"}{d.review_due_soon && <Chip tone="warn">due</Chip>}</td>
              <td>{d.department_name ?? "All"}</td>
            </tr>))}
          </tbody>
        </table>
      )}
      {creating && <NewDocument group={group} onClose={() => setCreating(false)}
                                onCreated={(id) => navigate(`/documents/${id}`)} />}
    </>
  );
}

function NewDocument({ group, onClose, onCreated }: { group: string; onClose: () => void; onCreated: (id: string) => void }) {
  const departments = useApi<Department[]>("/api/v1/departments");
  const firstType = Object.entries(TYPES).find(([, [g]]) => g === group)?.[0] ?? "sop";
  const [form, setForm] = useState({ title: "", doc_type: firstType, department_id: "", review_period_months: "24", body: "" });
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const out = await api.post<{ id: string }>("/api/v1/documents", {
        title: form.title, doc_type: form.doc_type, department_id: form.department_id || null,
        review_period_months: Number(form.review_period_months), body: form.body, change_summary: "First issue" });
      onCreated(out.id);
    } catch (e) { setError(e as ApiError); } finally { setBusy(false); }
  };
  return (
    <Dialog open title="New document" onClose={onClose} wide footer={
      <><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy} disabled={form.title.length < 3} onClick={save}>Create draft</Button></>}>
      <ErrorBanner error={error} />
      <TextField label="Title" value={form.title} onChange={(v) => setForm({ ...form, title: v })} />
      <SelectField label="Type" value={form.doc_type} onChange={(v) => setForm({ ...form, doc_type: v })}
                   options={Object.entries(TYPES).map(([code, [, name]]) => ({ value: code, label: name }))}
                   hint="The type sets the group and the number prefix, e.g. SOP-0001." />
      <SelectField label="Owning department" value={form.department_id} onChange={(v) => setForm({ ...form, department_id: v })}
                   options={[{ value: "", label: "All departments" }, ...(departments.data ?? []).map((d) => ({ value: d.id, label: d.name }))]} />
      <SelectField label="Periodic review" value={form.review_period_months} onChange={(v) => setForm({ ...form, review_period_months: v })}
                   options={["12", "24", "36"].map((m) => ({ value: m, label: `Every ${m} months` }))} />
      <TextArea label="Content" value={form.body} onChange={(v) => setForm({ ...form, body: v })}
                hint="You can keep editing the draft until you submit it for review." />
    </Dialog>
  );
}

export function DocumentPage({ id }: { id: string }) {
  const { me } = useSession();
  const can = useCan();
  const detail = useApi<DocumentDetail>(`/api/v1/documents/${id}`);
  const [action, setAction] = useState<{ version: VersionRow; action: VersionAction } | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [viewing, setViewing] = useState<string | null>(null);
  const [newVersion, setNewVersion] = useState(false);
  const [issuing, setIssuing] = useState<VersionRow | null>(null);
  const [retrieving, setRetrieving] = useState<string | null>(null);
  const [effectiveFrom, setEffectiveFrom] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  if (detail.error) return <ErrorBanner error={detail.error} />;
  if (!detail.data) return <Loading />;
  const { document: doc, versions, copies } = detail.data;
  const effective = versions.find((v) => v.status === "effective");
  const inProgress = versions.some((v) => ["draft", "in_review", "in_approval", "approved", "released"].includes(v.status));

  const run = async (input: SignatureInput | { reason: string }) => {
    if (!action) return;
    const signed = "signature" in input;
    const out = await api.post<{ status: string }>(`/api/v1/document-versions/${action.version.id}/transition`, {
      action: action.action.name, row_version: action.version.row_version, comment: input.reason || null,
      effective_from: action.action.name === "release" && effectiveFrom ? effectiveFrom : null,
      ...(signed ? { signature: (input as SignatureInput).signature } : {}),
    });
    setNotice(`Version ${action.version.version_no}: ${action.action.label.toLowerCase()}. Status now ${STATUS_TEXT[out.status]}.`);
    setAction(null);
    setEffectiveFrom("");
    void detail.reload();
  };

  return (
    <>
      <PageHeader title={`${doc.number} ${doc.title}`}
                  intro={effective ? `Version ${effective.version_no} is effective. Next periodic review: ${doc.review_due ?? "—"}.`
                                   : doc.status === "retired" ? "This document is retired." : "No version is effective yet."}
                  actions={<>
                    <Link to="/modules/documents" className="btn btn-secondary">All documents</Link>
                    {can("docs.author") && !inProgress && doc.status !== "retired" &&
                      <Button variant="primary" onClick={() => setNewVersion(true)}>New version</Button>}
                  </>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={error} />
      <h2>Versions</h2>
      <table className="table">
        <thead><tr><th>Version</th><th>Status</th><th>Change</th><th>Signatures</th><th>Actions</th></tr></thead>
        <tbody>{versions.map((v) => (
          <tr key={v.id}>
            <td><button className="link-btn" onClick={() => setViewing(v.id)}>Version {v.version_no}</button>
              <div className="hint">by {v.author_name}</div></td>
            <td><Chip tone={STATUS_TONE[v.status]}>{STATUS_TEXT[v.status]}</Chip>
              {v.status === "released" && v.effective_from && <div className="hint">effective from {v.effective_from}</div>}
              {v.effective_at && <div className="hint">effective {formatDateTime(v.effective_at, me.tenant.time_zone)}</div>}</td>
            <td>{v.change_summary}</td>
            <td><ul className="plain sig-list">{v.signatures.map((s, i) => (
              <li key={i}><strong>{s.meaning}</strong> {s.signer_name}<div className="hint">{formatDateTime(s.signed_at, me.tenant.time_zone)}</div></li>))}
            </ul></td>
            <td className="actions-cell">
              {v.editable && <Button onClick={() => setEditing(v.id)}>Edit draft</Button>}
              {(v.status === "effective" || can("docs.author") || can("docs.review") || can("docs.approve") || can("docs.release")) &&
                !["superseded", "retired"].includes(v.status) &&
                <a className="btn btn-secondary" href={`/api/v1/document-versions/${v.id}/pdf`}>PDF</a>}
              {v.status === "draft" && can("docs.author") && <a className="btn btn-secondary" href={`/api/v1/document-versions/${v.id}/docx`}>Word</a>}
              {v.actions.map((a) => <Button key={a.name} variant={a.name.startsWith("return") || a.name === "retire" ? "secondary" : "primary"}
                                            onClick={() => { setError(null); setAction({ version: v, action: a }); }}>{actionLabel(a)}</Button>)}
              {v.status === "effective" && can("docs.copies") && <Button onClick={() => setIssuing(v)}>Issue a copy</Button>}
            </td>
          </tr>))}
        </tbody>
      </table>

      {me.modules.some((m) => m.code === "training") && can("training.assess") && versions[0] &&
        <QuestionsPanel key={versions[0].id} versionId={versions[0].id} editable={versions[0].status === "draft"} />}

      <h2>Controlled copies</h2>
      {copies.length === 0 ? <p className="hint">No controlled copies issued.</p> : (
        <table className="table">
          <thead><tr><th>Copy</th><th>Holder</th><th>Issued</th><th>Status</th><th></th></tr></thead>
          <tbody>{copies.map((c) => (
            <tr key={c.id}>
              <td>{doc.number} v{c.version_no} copy {c.copy_no}</td>
              <td>{c.holder}{c.location && <div className="hint">{c.location}</div>}</td>
              <td>{formatDateTime(c.issued_at, me.tenant.time_zone)}<div className="hint">by {c.issued_by_name}</div></td>
              <td><Chip tone={c.must_retrieve ? "bad" : c.status === "issued" ? "good" : "neutral"}>
                {c.must_retrieve ? "out of date: retrieve" : c.status}</Chip></td>
              <td className="actions-cell">{c.status === "issued" && c.version_status === "effective" && can("docs.copies") &&
                <a className="btn btn-secondary" href={`/api/v1/document-versions/${c.version_id}/pdf?copy_id=${c.id}`}>Print copy</a>}
                {c.status === "issued" && can("docs.copies") && <Button variant="ghost" onClick={() => setRetrieving(c.id)}>Retrieve</Button>}</td>
            </tr>))}
          </tbody>
        </table>
      )}

      {action && action.action.signature && (
        <SignatureDialog open title={`${actionLabel(action.action)}: ${doc.number} version ${action.version.version_no}`}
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
        <ReasonDialog open title={`${actionLabel(action.action)}: version ${action.version.version_no}`} action={actionLabel(action.action)}
                      onClose={() => setAction(null)} onConfirm={(reason) => run({ reason })}>
          <p>The version goes back to its author as a draft. Say what needs to change.</p>
        </ReasonDialog>
      )}
      {editing && <DraftEditor versionId={editing} onClose={() => setEditing(null)}
                               onSaved={() => { setEditing(null); setNotice("Draft saved."); void detail.reload(); }} />}
      {viewing && <VersionViewer versionId={viewing} onClose={() => setViewing(null)} />}
      {newVersion && <ReasonDialog open title="New version" action="Create draft" onClose={() => setNewVersion(false)}
                                   onConfirm={async (summary) => {
                                     await api.post(`/api/v1/documents/${id}/versions`, { change_summary: summary });
                                     setNewVersion(false); setNotice("New draft created from the effective version."); void detail.reload();
                                   }}>
        <p>The new draft starts from the effective content. The "reason" is the change summary shown on the version.</p>
      </ReasonDialog>}
      {issuing && <IssueCopy version={issuing} onClose={() => setIssuing(null)}
                             onDone={(label) => { setIssuing(null); setNotice(`Issued ${label}.`); void detail.reload(); }} />}
      {retrieving && <ReasonDialog open title="Retrieve controlled copy" action="Retrieve" onClose={() => setRetrieving(null)}
                                   onConfirm={async (reason) => {
                                     const c = copies.find((x) => x.id === retrieving)!;
                                     await api.post(`/api/v1/controlled-copies/${c.id}/retrieve`, { lost: false, row_version: c.row_version, reason });
                                     setRetrieving(null); void detail.reload();
                                   }} />}
    </>
  );
}

const MEANING: Record<string, string> = { authored: "Prepared", reviewed: "Reviewed", approved: "Approved", released: "Released" };

function actionLabel(a: VersionAction): string {
  return ({ submit: "Submit for review", review: "Review", approve: "Approve", release: "Release",
    return_review: "Return to author", return_approval: "Return to author", return_release: "Return to author",
    retire: "Retire" } as Record<string, string>)[a.name] ?? a.label;
}

function DraftEditor({ versionId, onClose, onSaved }: { versionId: string; onClose: () => void; onSaved: () => void }) {
  const v = useApi<VersionFull>(`/api/v1/document-versions/${versionId}`);
  const [form, setForm] = useState<{ title: string; body: string; change_summary: string } | null>(null);
  const [confirm, setConfirm] = useState(false);
  useEffect(() => {
    if (v.data) setForm({ title: v.data.title, body: v.data.body, change_summary: v.data.change_summary });
  }, [v.data]);
  if (!form || !v.data) return null;
  return (
    <>
      <Dialog open={!confirm} title={`Edit draft: version ${v.data.version_no}`} onClose={onClose} wide footer={
        <><Button onClick={onClose}>Cancel</Button><Button variant="primary" onClick={() => setConfirm(true)}>Save draft</Button></>}>
        <TextField label="Title" value={form.title} onChange={(t) => setForm({ ...form, title: t })} />
        <TextField label="Change summary" value={form.change_summary} onChange={(t) => setForm({ ...form, change_summary: t })} />
        <TextArea label="Content" value={form.body} onChange={(t) => setForm({ ...form, body: t })} rows={14} />
      </Dialog>
      <ReasonDialog open={confirm} title="Save draft" onClose={() => setConfirm(false)} onConfirm={async (reason) => {
        await api.patch(`/api/v1/document-versions/${versionId}`, { ...form, file_id: v.data!.file_id, row_version: v.data!.row_version, reason });
        onSaved();
      }} />
    </>
  );
}

function VersionViewer({ versionId, onClose }: { versionId: string; onClose: () => void }) {
  const v = useApi<VersionFull>(`/api/v1/document-versions/${versionId}`);
  return (
    <Dialog open title={v.data ? `${v.data.number} version ${v.data.version_no}` : "Version"} onClose={onClose} wide>
      {!v.data ? <Loading /> : (
        <>
          {v.data.status !== "effective" && <Banner tone="warning">This is not the effective version. Do not use it for work.</Banner>}
          <h3>{v.data.title}</h3>
          <pre className="doc-body">{v.data.body || "(content in the attached file)"}</pre>
        </>
      )}
    </Dialog>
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

export { GROUPS, TYPES };
