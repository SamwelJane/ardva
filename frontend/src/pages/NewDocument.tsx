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

export function NewDocument({ group, onClose, onCreated }: { group: string; onClose: () => void; onCreated: (id: string) => void }) {
  const can = useCan();
  const departments = useApi<Department[]>("/api/v1/departments");
  const firstType = Object.entries(TYPES).find(([, [g]]) => g === (group || "sop_bmr"))?.[0] ?? "sop";
  const [form, setForm] = useState({ title: "", doc_type: firstType, department_id: "", review_period_months: "24", body: "" });
  const [file, setFile] = useState<File | null>(null);
  const [sent, setSent] = useState<{ file: File; id: string } | null>(null);
  const [part, setPart] = useState<number | null>(null);
  const [step, setStep] = useState(1);
  const [tried, setTried] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const badTitle = form.title.trim().length < 3;
  const save = async () => {
    setBusy(true); setError(null);
    try {
      let fileId = file && sent?.file === file ? sent.id : null;  // a second try does not send the file again
      if (file && !fileId) { fileId = await sendFile(file, setPart); setSent({ file, id: fileId }); }
      const out = await api.post<{ id: string }>("/api/v1/documents", {
        title: form.title, doc_type: form.doc_type, department_id: form.department_id || null,
        review_period_months: Number(form.review_period_months), body: form.body, change_summary: "First issue", file_id: fileId });
      onCreated(out.id);
    } catch (e) { setError(e as ApiError); setBusy(false); } finally { setPart(null); }
  };
  const next = () => { if (step === 1 && badTitle) { setTried(true); return; } setStep(step + 1); };
  const names = ["Document", "Content", "Check"];
  return (
    <Dialog open title="New document" onClose={onClose} wide footer={<>
      <Button onClick={onClose}>Cancel</Button><span className="spacer" />
      {step > 1 && <Button icon="back" disabled={busy} onClick={() => setStep(step - 1)}>Back</Button>}
      {step < 3 ? <Button variant="primary" onClick={next}>Next</Button> : <Button variant="primary" busy={busy} onClick={() => void save()}>Create draft</Button>}</>}>
      <ol className="form-steps" aria-label="Steps">{names.map((n, i) => <li key={n} aria-current={step === i + 1 ? "step" : undefined} className={step > i + 1 ? "done" : undefined}>
        <span aria-hidden="true">{step > i + 1 ? <Icon name="check" size={14} /> : i + 1}</span>{n}</li>)}</ol>
      <ErrorBanner error={error} />
      {step === 1 && <>
        <TextField label="Title" value={form.title} onChange={(v) => setForm({ ...form, title: v })} maxLength={200} required
                   hint="What the document is about, as it will stand on every page." error={tried && badTitle ? "Give a title of at least 3 characters." : undefined} />
        <div className="two-col">
          <SelectField label="Type" value={form.doc_type} onChange={(v) => setForm({ ...form, doc_type: v })}
                       options={Object.entries(TYPES).map(([code, [, name]]) => ({ value: code, label: name }))}
                       hint="The type sets the group and the number prefix, e.g. SOP-0001." />
          <SelectField label="Owning department" value={form.department_id} onChange={(v) => setForm({ ...form, department_id: v })}
                       options={[{ value: "", label: "All departments" }, ...(departments.data ?? []).map((d) => ({ value: d.id, label: d.name }))]} />
          <SelectField label="Periodic review" value={form.review_period_months} onChange={(v) => setForm({ ...form, review_period_months: v })}
                       options={["12", "24", "36"].map((m) => ({ value: m, label: `Every ${m} months` }))} hint="Counted from the day a version becomes effective." />
        </div>
      </>}
      {step === 2 && <>
        <TextArea label="Content" value={form.body} onChange={(v) => setForm({ ...form, body: v })} rows={12}
                  hint={'Start a line with "# " for a heading and "- " for a bullet. You can keep editing the draft until you submit it for review.'} />
        {can("files.upload") && <FileChoice file={file} onFile={setFile} />}
      </>}
      {step === 3 && <>
        <dl className="facts">
          <dt>Title</dt><dd>{form.title}</dd><dt>Type</dt><dd>{TYPES[form.doc_type][1]}</dd>
          <dt>Owning department</dt><dd>{departments.data?.find((d) => d.id === form.department_id)?.name ?? "All departments"}</dd>
          <dt>Periodic review</dt><dd>Every {form.review_period_months} months</dd>
          <dt>Attached file</dt><dd>{file ? `${file.name} (${size(file.size)})` : "None"}</dd></dl>
        {!form.body.trim() && !file && <Banner tone="warning">There is no content yet. You can create the draft now and write it later, but it cannot be submitted empty.</Banner>}
        {form.body.trim() && <div className="mini-paper"><DocumentBody body={form.body} /></div>}
        <h3>What happens next</h3>
        <p className="hint">The number is given when the draft is created. After you submit it, {DOC_STEPS.slice(1, 4).map((s) => s.role).join(", then ")} each sign it. Nobody signs their own version.</p>
        <UploadBar part={part} />
      </>}
    </Dialog>
  );
}
