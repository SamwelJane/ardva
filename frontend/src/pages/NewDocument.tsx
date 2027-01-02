// A new document in three short steps: what it is, what it says, and a last look before the draft is made. Nothing is
// stored before the last button; a file is sent only then, because a stored file cannot be deleted again.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { Department } from "../api/types";
import { DocumentBody } from "../components/DocumentView";
import { Icon } from "../components/icons";
import { Banner, Button, Dialog, ErrorBanner, SelectField, TextArea, TextField } from "../components/ui";
import { DOC_STEPS } from "../lib/docStatus";
import { TYPES } from "../lib/documentTypes";
import { useCan } from "../lib/session";
import { useApi } from "../lib/useApi";
import type { Line } from "../components/SopParts";

const ACCEPT = ".pdf,.docx,.xlsx,.png,.jpg,.jpeg,.tif,.tiff,.csv,.txt";
const size = (n: number) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);

/** Choose, replace or take off the file of a version. It is sent by sendFile when the draft is saved. */
export function FileChoice({ kept, file, onFile, onRemoveKept, label = "Attached file (optional)", hint = "PDF, Word, Excel, picture, CSV or text. PDFs and pictures can be read on the document's page." }: { label?: string; hint?: string; kept?: string | null; file: File | null; onFile: (f: File | null) => void; onRemoveKept?: () => void }) {
  const shown = file ? `${file.name} (${size(file.size)})` : kept;
  return (
    <div className="field file-choice">
      <span className="field-label" id="file-label">{label}</span>
      {shown ? <div className="file-chosen"><Icon name="documents" /><span>{shown}</span>
          <Button variant="ghost" onClick={() => { if (file) onFile(null); else onRemoveKept?.(); }}>Take off</Button></div>
        : <label className="file-drop" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) onFile(f); }}>
            <Icon name="upload" size={24} /><span><strong>Choose a file</strong> or drop it here</span>
            <input type="file" accept={ACCEPT} aria-labelledby="file-label" onChange={(e) => onFile(e.target.files?.[0] ?? null)} /></label>}
      <p className="hint">{hint}</p>
    </div>
  );
}

export async function sendFile(file: File, onProgress: (part: number) => void): Promise<string> {
  const form = new FormData();
  form.append("file", file);
  return (await api.uploadFile<{ id: string }>("/api/v1/files", form, onProgress)).id;
}

export function UploadBar({ part }: { part: number | null }) {
  if (part === null) return null;
  return <div className="upload"><progress value={part} max={1} aria-label="Sending the file" /><span className="hint">{part < 1 ? `Sending the file: ${Math.round(part * 100)}%` : "The file has arrived. Saving…"}</span></div>;
}

type Ready = { title?: string; department_id?: string; requirement_id?: string; site_wide?: boolean };
type Options = { templates: { code: string; name: string; version_no: number; doc_types: string[]; department_ids: string[] }[]; review: { period_months: number; period_by_type: Record<string, number> } };
export function NewDocument({ group, onClose, onCreated, start = {} }: { group: string; onClose: () => void; onCreated: (id: string, laid: boolean) => void; start?: Ready }) {
  const can = useCan();
  const departments = useApi<Department[]>("/api/v1/departments");
  const firstType = Object.entries(TYPES).find(([, [g]]) => g === (group || "sop_bmr"))?.[0] ?? "sop";
  const [form, setForm] = useState({ title: start.title ?? "", doc_type: firstType, department_id: start.department_id ?? "", review_period_months: "", body: "", template: "auto", reach: start.site_wide ? "site" : "normal" });
  const [file, setFile] = useState<File | null>(null);
  const [sent, setSent] = useState<{ file: File; id: string } | null>(null);
  const [part, setPart] = useState<number | null>(null);
  const [step, setStep] = useState(1);
  const [tried, setTried] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const options = useApi<Options>("/api/v1/sop/options");
  const waiting = !options.data && !options.error;  // until the templates are known the draft would silently start without one
  const fits = (options.data?.templates ?? []).filter((t) => t.doc_types.includes(form.doc_type) && (!t.department_ids.length || t.department_ids.includes(form.department_id)));
  const template = form.template === "" ? undefined : fits.find((t) => t.code === form.template) ?? fits[0];  // the company's own layout unless the author says otherwise
  const rule = options.data?.review, months = form.review_period_months || String(rule?.period_by_type[form.doc_type] ?? rule?.period_months ?? 24);
  // A required SOP without a document can be named here, so that the register follows the draft from its first day.
  const [answers, setAnswers] = useState(start.requirement_id ?? "");
  const cover = useApi<{ rows: Line[] }>(form.doc_type === "sop" ? "/api/v1/sop/coverage" : null), open = (cover.data?.rows ?? []).filter((l) => l.id === answers || (l.state === "none" && !l.decision_id && (!form.department_id || !l.department_id || l.department_id === form.department_id)));
  const answer = (id: string) => { const l = open.find((x) => x.id === id); setAnswers(id); if (l) setForm({ ...form, title: form.title.trim() ? form.title : l.title, department_id: form.department_id || (l.department_id ?? ""), reach: l.site_wide && form.reach === "normal" ? "site" : form.reach }); };
  const same = (cover.data?.rows ?? []).find((l) => l.document_title && l.document_status !== "retired" && l.document_title.trim().toLowerCase() === form.title.trim().toLowerCase());
  const line = form.doc_type === "sop" ? cover.data?.rows.find((l) => l.id === answers) : undefined;
  const badReach = form.reach === "restricted" && !form.department_id;
  const badTitle = form.title.trim().length < 3;
  const save = async () => {
    setBusy(true); setError(null);
    try {
      let fileId = file && sent?.file === file ? sent.id : null;  // a second try does not send the file again
      if (file && !fileId) { fileId = await sendFile(file, setPart); setSent({ file, id: fileId }); }
      const out = await api.post<{ id: string }>("/api/v1/documents", {
        title: form.title, doc_type: form.doc_type, department_id: form.department_id || null,
        review_period_months: Number(months), body: template ? "" : form.body, change_summary: "First issue", file_id: fileId, template_code: template?.code ?? null,
        site_wide: form.reach === "site", restricted: form.reach === "restricted", requirement_id: (form.doc_type === "sop" && answers) || null });
      onCreated(out.id, !!template);
    } catch (e) { setError(e as ApiError); setBusy(false); } finally { setPart(null); }
  };
  const next = () => { if (step === 1 && (badTitle || badReach)) { setTried(true); return; } setStep(step + 1); };
  const names = ["Document", "Content", "Check"];
  return (
    <Dialog open title="New document" onClose={onClose} wide footer={<>
      <Button onClick={onClose}>Cancel</Button><span className="spacer" />
      {step > 1 && <Button icon="back" disabled={busy} onClick={() => setStep(step - 1)}>Back</Button>}
      {step < 3 ? <Button variant="primary" busy={waiting} onClick={next}>Next</Button> : <Button variant="primary" busy={busy} onClick={() => void save()}>Create draft</Button>}</>}>
      <ol className="form-steps" aria-label="Steps">{names.map((n, i) => <li key={n} aria-current={step === i + 1 ? "step" : undefined} className={step > i + 1 ? "done" : undefined}>
        <span aria-hidden="true">{step > i + 1 ? <Icon name="check" size={14} /> : i + 1}</span>{n}</li>)}</ol>
      <ErrorBanner error={error} />
      {options.error && <Banner tone="warning">The document templates could not be read: {options.error.message} A draft made now starts as plain text. <Button variant="ghost" onClick={() => void options.reload()}>Try again</Button></Banner>}
      {step === 1 && <>
        {form.doc_type === "sop" && open.length > 0 && <SelectField find label="Required SOP it answers" value={answers} onChange={answer} hint="From the coverage register: those without a document yet. Leave it open for an SOP that is not in the register."
                       options={[{ value: "", label: "None" }, ...open.map((l) => ({ value: l.id, label: `${l.code} ${l.title}` }))]} />}
        <TextField label="Title" value={form.title} onChange={(v) => setForm({ ...form, title: v })} maxLength={200} required
                   hint="What the document is about, as it will stand on every page." error={tried && badTitle ? "Give a title of at least 3 characters." : undefined} />
        {same && <Banner tone="warning">{same.document_number} already has this title. Open it and write a new version instead, if it is the same SOP.</Banner>}
        <div className="two-col">
          <SelectField label="Type" value={form.doc_type} onChange={(v) => setForm({ ...form, doc_type: v })}
                       options={Object.entries(TYPES).map(([code, [, name]]) => ({ value: code, label: name }))}
                       hint="The type sets the group and the number prefix, e.g. SOP-0001." />
          <SelectField label="Owning department" value={form.department_id} onChange={(v) => setForm({ ...form, department_id: v })}
                       options={[{ value: "", label: "All departments" }, ...(departments.data ?? []).map((d) => ({ value: d.id, label: d.name }))]} />
          <SelectField label="Layout" value={template?.code ?? ""} onChange={(v) => setForm({ ...form, template: v })}
                       options={[{ value: "", label: waiting ? "Reading the templates…" : fits.length ? "Plain text, without a template" : "No approved template for this type" }, ...fits.map((t) => ({ value: t.code, label: `${t.name}, version ${t.version_no}` }))]} />
          <SelectField label="Who may read it" value={form.reach} onChange={(v) => setForm({ ...form, reach: v })} error={tried && badReach ? "Choose the owning department first." : undefined}
                       options={[{ value: "normal", label: "By role and department" }, { value: "site", label: "Everybody on the site" }, { value: "restricted", label: "Only its department" }]} />
          <SelectField label="Periodic review" value={months} onChange={(v) => setForm({ ...form, review_period_months: v })}
                       options={[...new Set(["12", "24", "36", months])].sort((a, b) => Number(a) - Number(b)).map((m) => ({ value: m, label: `Every ${m} months` }))} hint="Counted from the day a version becomes effective." />
        </div>
      </>}
      {step === 2 && template && <Banner tone="info">The draft starts with the sections of “{template.name}”. You write them on the next page, with the printed page beside you.</Banner>}
      {step === 2 && !template && <>
        <TextArea label="Content" value={form.body} onChange={(v) => setForm({ ...form, body: v })} rows={12}
                  hint={'Start a line with "# " for a heading and "- " for a bullet. You can keep editing the draft until you submit it for review.'} />
        {can("files.upload") && <FileChoice file={file} onFile={setFile} />}
      </>}
      {step === 3 && <>
        <dl className="facts">
          <dt>Title</dt><dd>{form.title}</dd><dt>Type</dt><dd>{TYPES[form.doc_type][1]}</dd>
          <dt>Owning department</dt><dd>{departments.data?.find((d) => d.id === form.department_id)?.name ?? "All departments"}</dd>
          {line && <><dt>Required SOP</dt><dd>{line.code} {line.title}</dd><dt>Regulatory basis</dt><dd>{line.basis || "None given"}</dd></>}
          <dt>Periodic review</dt><dd>Every {months} months</dd>
          <dt>Layout</dt><dd>{template ? template.name : "Plain text"}</dd>
          <dt>Attached file</dt><dd>{file ? `${file.name} (${size(file.size)})` : "None"}</dd></dl>
        {!template && !form.body.trim() && !file && <Banner tone="warning">There is no content yet. You can create the draft now and write it later, but it cannot be submitted empty.</Banner>}
        {form.body.trim() && <div className="mini-paper"><DocumentBody body={form.body} /></div>}
        <h3>What happens next</h3>
        <p className="hint">The number is given when the draft is created. After you submit it, {DOC_STEPS.slice(1, 4).map((s) => s.role).join(", then ")} each sign it. Nobody signs their own version.</p>
        <UploadBar part={part} />
      </>}
    </Dialog>
  );
}
