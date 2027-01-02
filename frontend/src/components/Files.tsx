// Files attached to a batch, sample or reagent: printouts, chromatograms, certificates. They stay with the record.
import { useRef, useState } from "react";
import { ApiError, api } from "../api/client";
import type { Rec } from "../pages/qualitySpecs";
import { useCan } from "../lib/session";
import { formatDateTime } from "../lib/useApi";
import { DataTable } from "./DataTable";
import { Button, Dialog, ErrorBanner, Field, TextField } from "./ui";

export function Files({ kind, id, files, may, open, reload }: { kind: string; id: string; files: Rec[]; may: string[]; open: boolean; reload: () => Promise<unknown> }) {
  const can = useCan();
  const [adding, setAdding] = useState(false);
  const [title, setTitle] = useState("");
  const [part, setPart] = useState<number | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [ready, setReady] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const mayAdd = open && can("files.upload") && may.some(can);
  if (!files.length && !mayAdd) return null;
  const start = () => { setTitle(""); setError(null); setPart(null); setReady(false); setAdding(true); };
  const save = async () => {
    const file = input.current?.files?.[0];
    if (!file) return;
    setError(null); setPart(0);
    try {
      const form = new FormData();
      form.append("file", file);
      const stored = await api.uploadFile<{ id: string }>("/api/v1/files", form, setPart);
      await api.post(`/api/v1/production/${kind}/${id}/attachments`, { file_id: stored.id, title: title.trim() });
      setAdding(false);
      await reload();
    } catch (e) { setError(e as ApiError); } finally { setPart(null); }
  };
  return (
    <section className="card" id="files" tabIndex={-1}><div className="card-head"><h2>Files</h2>{mayAdd && <Button icon="plus" onClick={start}>Attach a file</Button>}</div>
      {files.length === 0 ? <p className="hint">None yet.</p> : <DataTable quiet label="Files" rows={files} rowKey={(f) => String(f.id)} columns={[
        { key: "t", label: "What it is", cell: (f) => <a href={`/api/v1/files/${f.file_id}`}>{String(f.title)}</a> }, { key: "f", label: "File", cell: (f) => String(f.original_name) },
        { key: "b", label: "Attached by", cell: (f) => <>{String(f.added_by_name)}<div className="hint">{formatDateTime(f.added_at)}</div></> }]} />}
      <Dialog open={adding} title="Attach a file" onClose={() => setAdding(false)} footer={<><Button onClick={() => setAdding(false)}>Cancel</Button>
        <Button variant="primary" busy={part !== null} disabled={title.trim().length < 3 || !ready} onClick={() => void save()}>Attach</Button></>}>
        <ErrorBanner error={error} /><p>It stays with the record and cannot be taken off again.</p>
        <TextField label="What it is" value={title} onChange={setTitle} maxLength={200} placeholder="e.g. Chromatogram of the assay" />
        <Field label="File">{(fid, by) => <input id={fid} aria-describedby={by} ref={input} type="file" onChange={(e) => setReady(!!e.target.files?.length)} />}</Field>
        {part !== null && <p role="status">{Math.round(part * 100)}% sent</p>}</Dialog>
    </section>
  );
}

/** A file in a form: stored when it is chosen; the form keeps its id. The server checks the kind and the size. */
export function UploadField({ label, hint, value, onChange, error, accept }: { label: string; hint?: string; value: string; onChange: (id: string) => void; error?: string; accept?: string }) {
  const [part, setPart] = useState<number | null>(null);
  const [problem, setProblem] = useState("");
  const send = async (file?: File) => {
    onChange(""); setProblem("");
    if (!file) return;
    setPart(0);
    try {
      const form = new FormData();
      form.append("file", file);
      onChange((await api.uploadFile<{ id: string }>("/api/v1/files", form, setPart)).id);
    } catch (e) { setProblem((e as ApiError).message); } finally { setPart(null); }
  };
  return <Field label={label} hint={part !== null ? `${Math.round(part * 100)}% sent` : value ? "The file is stored." : hint} error={problem || error}>
    {(id, by) => <input id={id} aria-describedby={by} type="file" accept={accept} disabled={part !== null} onChange={(e) => void send(e.target.files?.[0])} />}</Field>;
}
