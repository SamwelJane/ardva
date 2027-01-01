// Pages of paper logbooks: the list and upload on the logbook page, and the
// page screen with the scanned image beside the transcription. The reader's
// proposal fills the fields; the person types or corrects every one of them,
// and a second person checks the lines against the image and signs.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { Column, PaperEntry, PaperLine, PaperPageDetail, PaperPageRow } from "../api/types";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, TextField } from "../components/ui";
import { calcText, calcValue, typedOnly } from "../lib/calc";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { Cell, compact, outside, show } from "./Logbooks";

const STATUS: Record<PaperPageRow["status"], { label: string; tone: "info" | "warn" | "good" | "neutral" }> = {
  queued: { label: "being read", tone: "neutral" },
  read: { label: "to transcribe", tone: "warn" },
  transcribed: { label: "to check", tone: "info" },
  checked: { label: "checked", tone: "good" },
  set_aside: { label: "set aside", tone: "warn" },
  rejected: { label: "rejected", tone: "neutral" },
};

function pageName(p: { book_ref: string; page_no: number }) {
  return `${p.book_ref ? `${p.book_ref}, ` : ""}page ${p.page_no}`;
}

export function PaperPagesPanel({ logbookId, open }: { logbookId: string; open: boolean }) {
  const can = useCan();
  const pages = useApi<PaperPageRow[]>(`/api/v1/logbooks/${logbookId}/paper-pages`);
  const [uploading, setUploading] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [bookRef, setBookRef] = useState("");
  const [pageNo, setPageNo] = useState("");
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const transcriber = can("logbook.transcribe");
  if (!pages.data?.length && !(open && transcriber)) return null;

  const upload = async () => {
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    form.append("page_no", pageNo);
    form.append("book_ref", bookRef);
    try {
      await api.post("/api/v1/logbooks/" + logbookId + "/paper-pages", form);
      setNotice(`${pageName({ book_ref: bookRef, page_no: Number(pageNo) })} uploaded. The reader will propose its lines shortly.`);
      setUploading(false); setFile(null); setPageNo(String(Number(pageNo) + 1)); void pages.reload();
    } catch (e) { setError(e as ApiError); }
  };

  return (
    <section className="card paper-pages">
      <div className="card-head">
        <h2>Paper pages</h2>
        {open && transcriber && <Button onClick={() => setUploading(true)}>Upload a page</Button>}
      </div>
      <p className="hint">Scans of the paper book. Each line is typed in from the image and checked by a second person.</p>
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={pages.error} />
      {!pages.data ? <Loading /> : pages.data.length === 0 ? <p className="hint">No pages yet.</p> : (
        <table className="table">
          <thead><tr><th>Page</th><th>Status</th><th>Lines</th><th>Uploaded</th><th>Checked</th></tr></thead>
          <tbody>{pages.data.map((p) => (
            <tr key={p.id}>
              <td><Link to={`/paper-pages/${p.id}`}>{pageName(p)}</Link></td>
              <td><Chip tone={STATUS[p.status].tone}>{STATUS[p.status].label}</Chip>
                {p.returned_reason && <div className="hint">Returned: {p.returned_reason}</div>}
                {p.read_error && <div className="hint">Not read automatically</div>}</td>
              <td>{p.lines_transcribed}{p.lines_proposed > 0 && <span className="hint"> of {p.lines_proposed} proposed</span>}</td>
              <td>{p.uploaded_by_name}</td>
              <td>{p.checked_by_name ?? "—"}</td>
            </tr>))}
          </tbody>
        </table>
      )}
      <Dialog open={uploading} title="Upload a page of the paper logbook" onClose={() => setUploading(false)} footer={
        <><Button onClick={() => setUploading(false)}>Cancel</Button>
          <Button variant="primary" disabled={!file || !pageNo} onClick={() => void upload()}>Upload</Button></>}>
        <ErrorBanner error={error} />
        <TextField label="Book" value={bookRef} onChange={setBookRef} hint="As written on the cover, e.g. Book 3. Leave empty for a single book." />
        <TextField label="Page number" type="number" value={pageNo} onChange={setPageNo} />
        <label className="field">
          <span className="field-label">Scan of the page</span>
          <input type="file" accept="image/png,image/jpeg,image/tiff" aria-label="Scan of the page"
                 onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <span className="hint">PNG, JPEG or TIFF. The scan is kept as the true copy of the page.</span>
        </label>
      </Dialog>
    </section>
  );
}

type Draft = { values: Record<string, unknown>; written_by: string; written_on: string; comment: string };

function draftFrom(line: PaperLine | null, columns: Column[]): Draft {
  const p = line?.proposed ?? {};
  const values = Object.fromEntries(Object.entries(p).filter(([k, v]) => !k.startsWith("_") && v !== null));
  const dateCol = columns.find((c) => c.type === "date");
  return { values, written_by: typeof p._written_by === "string" ? p._written_by : "",
           written_on: dateCol && typeof p[dateCol.key] === "string" ? (p[dateCol.key] as string) : "", comment: "" };
}

export function PaperPage({ id }: { id: string }) {
  const { me } = useSession();
  const can = useCan();
  const data = useApi<PaperPageDetail>(`/api/v1/paper-pages/${id}`);
  const [zoom, setZoom] = useState(1);
  const [editing, setEditing] = useState<{ line_no: number; draft: Draft; correcting?: PaperEntry } | null>(null);
  const [reason, setReason] = useState("");
  const [blank, setBlank] = useState(false);
  const [returning, setReturning] = useState(false);
  const [signing, setSigning] = useState(false);
  const [verifying, setVerifying] = useState<PaperEntry | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  if (data.error) return <ErrorBanner error={data.error} />;
  if (!data.data) return <Loading />;
  const { page, columns, lines, entries } = data.data;
  const typed = columns.filter((c) => c.type !== "calc");
  const current = entries.filter((e) => e.status !== "corrected");
  const byLine = new Map(current.map((e) => [e.paper_line, e]));
  const transcribing = page.status === "read" && can("logbook.transcribe") && page.logbook_status === "open";
  const isTranscriber = page.transcribed_by === me.user.id || entries.some((e) => e.entered_by === me.user.id);
  const checking = page.status === "transcribed" && can("logbook.verify") && !isTranscriber;
  const nextLine = Math.max(0, ...lines.map((l) => l.line_no), ...entries.map((e) => e.paper_line)) + 1;
  const fieldErrors = (error?.details.fields as Record<string, string> | undefined) ?? {};

  const save = async () => {
    if (!editing) return;
    setError(null);
    try {
      const d = editing.draft;
      await api.post(`/api/v1/paper-pages/${id}/lines`, {
        line_no: editing.line_no, values: compact(typedOnly(columns, d.values)), written_by: d.written_by,
        written_on: d.written_on || null, comment: d.comment || null,
        corrects_id: editing.correcting?.id ?? null, correction_reason: editing.correcting ? reason : null });
      setNotice(editing.correcting ? `Line ${editing.line_no} corrected; the first version stays visible.` : `Line ${editing.line_no} saved.`);
      setEditing(null); setReason(""); void data.reload();
    } catch (e) { setError(e as ApiError); }
  };
  const handOver = async () => {
    try {
      await api.post(`/api/v1/paper-pages/${id}/hand-over`, { row_version: page.row_version, blank });
      setNotice("The page is handed over for checking."); void data.reload();
    } catch (e) { setError(e as ApiError); }
  };
  const check = async (input: SignatureInput) => {
    const out = await api.post<{ entries_verified: number }>(`/api/v1/paper-pages/${id}/check`,
      { row_version: page.row_version, signature: input.signature });
    setSigning(false); setNotice(`Page checked. ${out.entries_verified} lines verified against the image.`); void data.reload();
  };
  const verify = async (input: SignatureInput) => {
    if (!verifying) return;
    await api.post(`/api/v1/logbook-entries/${verifying.id}/verify`, { row_version: verifying.row_version, signature: input.signature });
    setVerifying(null); setNotice(`Correction of line ${verifying.paper_line} verified.`); void data.reload();
  };

  const rows: { line_no: number; proposal: PaperLine | null; entry: PaperEntry | undefined }[] = [];
  const numbers = [...new Set([...lines.map((l) => l.line_no), ...current.map((e) => e.paper_line)])].sort((a, b) => a - b);
  for (const n of numbers) rows.push({ line_no: n, proposal: lines.find((l) => l.line_no === n) ?? null, entry: byLine.get(n) });

  return (
    <>
      <PageHeader title={`${page.logbook_number}: ${pageName(page)}`} intro={page.logbook_title}
                  actions={<Link to={`/logbooks/${page.logbook_id}`} className="btn btn-secondary">Back to the logbook</Link>} />
      <div className="paper-status">
        <Chip tone={STATUS[page.status].tone}>{STATUS[page.status].label}</Chip>
        <span className="hint">Uploaded by {page.uploaded_by_name} {formatDateTime(page.uploaded_at, me.tenant.time_zone)}.
          {page.read_engine && page.read_engine !== "none" && ` Read by ${page.read_engine}${page.read_confidence !== null ? `, average confidence ${Math.round(Number(page.read_confidence))}%` : ""}.`}
          {page.checked_by_name && ` Checked by ${page.checked_by_name} ${formatDateTime(page.checked_at, me.tenant.time_zone)}.`}</span>
      </div>
      {page.status === "queued" && <Banner tone="info">The reader has not looked at this page yet. Come back in a few minutes.</Banner>}
      {page.read_error && <Banner tone="warning">The page was not read automatically: {page.read_error} Type the lines from the image.</Banner>}
      {page.status === "set_aside" && <Banner tone="warning">This page is not clearly the approved format of the logbook. Quality assurance compares it before anything is typed from it.{can("logbook.convert") && <> <Link to="/modules/documents/scans">Pages set aside</Link></>}</Banner>}
      {page.status === "rejected" && <Banner tone="warning">This page was rejected and does not count: {page.review_note}</Banner>}
      {page.returned_reason && page.status === "read" && <Banner tone="warning">Returned by the checker: {page.returned_reason}</Banner>}
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={error} />
      <div className="paper-split">
        <figure className="page-image">
          <div className="zoom" role="group" aria-label="Zoom">
            <Button variant="ghost" onClick={() => setZoom(1)} aria-pressed={zoom === 1}>Fit</Button>
            <Button variant="ghost" onClick={() => setZoom(1.6)} aria-pressed={zoom === 1.6}>Larger</Button>
            <Button variant="ghost" onClick={() => setZoom(2.4)} aria-pressed={zoom === 2.4}>Largest</Button>
          </div>
          <div className="page-scroll">
            <img src={`/api/v1/paper-pages/${id}/image`} alt={`Scan of ${pageName(page)}`} style={{ width: `${zoom * 100}%` }} />
          </div>
          <figcaption className="hint">True copy {page.file_name}, SHA-256 {page.file_sha256.slice(0, 12)}…</figcaption>
        </figure>
        <div className="transcription">
          <h2>Lines</h2>
          {rows.length === 0 && <Empty title="No lines yet">{transcribing ? "Add the lines written on the page." : "Nothing was transcribed from this page."}</Empty>}
          <ol className="paper-lines">
            {rows.map(({ line_no, proposal, entry }) => (
              <li key={line_no} className={entry ? "line-done" : "line-todo"}>
                <div className="line-head"><strong>Line {line_no}</strong>
                  {entry ? <Chip tone={entry.status === "verified" ? "good" : "warn"}>{entry.status === "verified" ? "verified" : "typed"}</Chip>
                    : <Chip tone="neutral">proposed</Chip>}
                  {proposal && <span className="hint raw" title="What the reader saw">“{proposal.raw_text}”</span>}</div>
                {entry ? <EntryView entry={entry} columns={columns} />
                  : proposal && <ProposalView line={proposal} columns={typed} />}
                <div className="action-row">
                  {!entry && transcribing && <Button variant="primary" onClick={() => { setError(null); setEditing({ line_no, draft: draftFrom(proposal, columns) }); }}>Type this line</Button>}
                  {entry && can("logbook.transcribe") && page.logbook_status === "open" && entry.status !== "corrected" &&
                    <Button variant="ghost" onClick={() => { setError(null); setEditing({ line_no, correcting: entry,
                      draft: { values: typedOnly(columns, entry.values), written_by: entry.written_by, written_on: entry.written_on ?? "", comment: entry.comment ?? "" } }); }}>Correct</Button>}
                  {entry && page.status === "checked" && entry.status === "awaiting_verification" && can("logbook.verify") && entry.entered_by !== me.user.id &&
                    <Button variant="primary" onClick={() => setVerifying(entry)}>Verify the correction</Button>}
                </div>
                {entries.filter((e) => e.paper_line === line_no && e.status === "corrected").map((old) => (
                  <p key={old.id} className="hint corrected-note">Earlier version (entry {old.seq_no}): {typed.map((c) => `${c.label} ${show(old.values[c.key]) || "—"}`).join(", ")}</p>))}
              </li>
            ))}
          </ol>
          {transcribing && <div className="action-row">
            <Button onClick={() => setEditing({ line_no: nextLine, draft: draftFrom(null, columns) })}>Add a line the reader missed</Button>
          </div>}
          {transcribing && (
            <section className="hand-over">
              {current.length === 0 && <Checkbox label="The page is blank" checked={blank} onChange={setBlank} />}
              <Button variant="primary" disabled={current.length === 0 && !blank} onClick={() => void handOver()}>Hand over for checking</Button>
              <p className="hint">{rows.length - current.length > 0 ? `${rows.length - current.length} proposed lines are not typed. Hand over only if they are not real lines.` : "Someone else checks every line against the image."}</p>
            </section>
          )}
          {checking && (
            <section className="hand-over">
              <p>Compare every line with the image. Check the values, the initials and the date of each line, and that no line is missing.</p>
              <div className="action-row">
                <Button onClick={() => setReturning(true)}>Return to the transcriber</Button>
                <Button variant="primary" onClick={() => setSigning(true)}>Sign: the page is checked</Button>
              </div>
            </section>
          )}
          {page.status === "transcribed" && isTranscriber && <Banner tone="info">Waiting for someone else to check this page.</Banner>}
        </div>
      </div>
      <Dialog open={editing !== null} wide title={editing ? `${editing.correcting ? "Correct" : "Type"} line ${editing.line_no}` : ""}
              onClose={() => setEditing(null)} footer={<><Button onClick={() => setEditing(null)}>Cancel</Button>
                <Button variant="primary" onClick={() => void save()}
                        disabled={!editing?.draft.written_by.trim() || (!!editing?.correcting && reason.trim().length < 3)}>Save line</Button></>}>
        {editing && <LineForm draft={editing.draft} columns={columns} errors={fieldErrors}
                              unsure={lines.find((l) => l.line_no === editing.line_no)?.unsure ?? []}
                              onChange={(draft) => setEditing({ ...editing, draft })} />}
        {editing?.correcting && <TextField label="Reason for the correction" value={reason} onChange={setReason}
                                           hint="Say what the page shows. The first version stays visible." />}
      </Dialog>
      <ReasonDialog open={returning} title="Return the page to the transcriber" action="Return" onClose={() => setReturning(false)}
        onConfirm={async (r) => {
          await api.post(`/api/v1/paper-pages/${id}/return`, { row_version: page.row_version, reason: r });
          setReturning(false); setNotice("The page is returned with your reason."); void data.reload();
        }}><p>Say which line is missing or wrong. The transcriber adds or corrects it; nothing already typed is lost.</p></ReasonDialog>
      <SignatureDialog open={signing} title={`Check ${pageName(page)}`} meaning="Verified" signerName={me.user.full_name}
                       needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={<p>You confirm the {current.length} lines below match the scanned page {pageName(page)} of {page.logbook_number}, and no line is missing.</p>}
                       onSign={check} onClose={() => setSigning(false)} />
      <SignatureDialog open={verifying !== null} title={verifying ? `Verify the correction of line ${verifying.paper_line}` : ""} meaning="Verified"
                       signerName={me.user.full_name} needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={verifying && <p>{verifying.correction_reason}</p>} onSign={verify} onClose={() => setVerifying(null)} />
    </>
  );
}

function ProposalView({ line, columns }: { line: PaperLine; columns: Column[] }) {
  return (
    <dl className="line-values proposal">
      {columns.map((c) => [<dt key={`${c.key}-l`}>{c.label}</dt>,
        <dd key={`${c.key}-v`} className={line.unsure.includes(c.key) ? "unsure" : undefined}>
          {show(line.proposed[c.key]) || "—"}{line.unsure.includes(c.key) && <span className="hint"> check</span>}</dd>])}
      <dt>Written by</dt><dd>{show(line.proposed._written_by) || "—"}</dd>
    </dl>
  );
}

function EntryView({ entry, columns }: { entry: PaperEntry; columns: Column[] }) {
  return (
    <dl className="line-values">
      {columns.map((c) => [<dt key={`${c.key}-l`}>{c.label}{c.type === "calc" && " (calculated)"}</dt>,
        <dd key={`${c.key}-v`} className={outside(c, entry.values[c.key]) ? "excursion" : undefined}>{show(entry.values[c.key]) || "—"}{c.unit && entry.values[c.key] !== undefined ? ` ${c.unit}` : ""}</dd>])}
      <dt>Written by</dt><dd>{entry.written_by}{entry.written_on && ` on ${entry.written_on}`}</dd>
      {entry.comment && <><dt>Comment</dt><dd>{entry.comment}</dd></>}
      <dt>Typed by</dt><dd>{entry.entered_by_name} (entry {entry.seq_no}){entry.verified_by_name && `, verified by ${entry.verified_by_name}`}</dd>
    </dl>
  );
}

function LineForm({ draft, columns, errors, unsure, onChange }: { draft: Draft; columns: Column[];
  errors: Record<string, string>; unsure: string[]; onChange: (d: Draft) => void }) {
  return (
    <div className="line-form">
      <p className="hint">Type what is written on the page. Fields marked “check” were hard to read.</p>
      <div className="line-grid">
        {columns.map((c) => (
          <div key={c.key} className={unsure.includes(c.key) ? "line-field unsure" : "line-field"}>
            <span className="field-label">{c.label}{c.unit ? ` (${c.unit})` : ""}{unsure.includes(c.key) && <span className="chip chip-warn">check</span>}</span>
            {c.type === "calc"
              ? <output aria-label={`${c.label} (calculated)`}>{show(calcValue(c, draft.values)) || "—"} <span className="hint">{calcText(c, columns)}</span></output>
              : <Cell column={c} value={draft.values[c.key]} error={errors[c.key]} onChange={(v) => onChange({ ...draft, values: { ...draft.values, [c.key]: v } })} />}
          </div>
        ))}
      </div>
      <div className="two-col">
        <TextField label="Written by (name or initials on the page)" value={draft.written_by} onChange={(v) => onChange({ ...draft, written_by: v })}
                   error={errors.written_by} />
        <TextField label="Date written" type="date" value={draft.written_on} onChange={(v) => onChange({ ...draft, written_on: v })} />
      </div>
      <TextField label="Comment" value={draft.comment} onChange={(v) => onChange({ ...draft, comment: v })}
                 hint="Copy the comment written on the line. Needed when a value is outside its limits: if the page has none, say so." />
    </div>
  );
}
