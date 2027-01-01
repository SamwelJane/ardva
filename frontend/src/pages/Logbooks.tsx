// E-logbooks: the books
// and the logbook page laid out like the paper book, with entry, second-person
// verification and corrections that keep the original line.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { Column, Department, Entry, LogbookDetail, LogbookRow, Template } from "../api/types";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { calcText, calcValue, typedOnly } from "../lib/calc";
import { KEEPING, KeepingPanel } from "./LogbookKeeping";
import { PaperPagesPanel } from "./PaperPages";
import { formatDateTime, useApi } from "../lib/useApi";

// ---- logbooks ---------------------------------------------------------------------
export function Logbooks() {
  const can = useCan();
  const { navigate } = useRouter();
  const books = useApi<LogbookRow[]>("/api/v1/logbooks");
  const templates = useApi<Template[]>("/api/v1/logbook-templates?status=effective");
  const departments = useApi<Department[]>("/api/v1/departments");
  const [opening, setOpening] = useState(false);
  const [form, setForm] = useState({ template_code: "", title: "", department_id: "", location: "", site_id: "", keeping: "both", asset_id: "", continues_id: "" });
  const sites = useApi<{ id: string; name: string }[]>("/api/v1/sites");
  const { me } = useSession();
  const assets = useApi<{ id: string; label: string }[]>(opening && me.modules.some((m) => m.code === "engineering") && can("eng.read") ? "/api/v1/engineering/lookups/assets" : null);
  const closed = (books.data ?? []).filter((b) => b.status === "closed" && b.template_code === form.template_code);
  const [headerValues, setHeaderValues] = useState<Record<string, string>>({});
  const chosen = templates.data?.find((t) => t.code === form.template_code);
  const [error, setError] = useState<ApiError | null>(null);
  const open = async () => {
    try {
      const out = await api.post<{ id: string }>("/api/v1/logbooks", { ...form, department_id: form.department_id || null,
        location: form.location || null, site_id: form.site_id || null, asset_id: form.asset_id || null, continues_id: form.continues_id || null, header_values: headerValues });
      navigate(`/logbooks/${out.id}`);
    } catch (e) { setError(e as ApiError); }
  };
  return (
    <>
      <PageHeader title="Logbooks" intro="Logbooks kept on screen or on paper. Each keeps the approved format it was opened with."
                  actions={can("logbook.manage") && <Button variant="primary" onClick={() => setOpening(true)}>Open a logbook</Button>} />
      <ErrorBanner error={books.error} />
      {!books.data ? <Loading /> : books.data.length === 0 ? <Empty title="No logbooks yet" /> : (
        <table className="table">
          <thead><tr><th>Number</th><th>Title</th><th>Format</th><th>Location</th><th>Status</th><th>Awaiting verification</th></tr></thead>
          <tbody>{books.data.map((b) => (
            <tr key={b.id}><td><Link to={`/logbooks/${b.id}`}>{b.number}</Link></td><td>{b.title}</td>
              <td>{b.format_no ?? b.template_code} v{b.template_version}</td><td>{b.location ?? "—"}</td>
              <td><Chip tone={b.status === "open" ? "good" : "neutral"}>{b.status}</Chip></td>
              <td>{b.awaiting > 0 ? <Chip tone="warn">{b.awaiting}</Chip> : "—"}</td></tr>))}
          </tbody>
        </table>
      )}
      <Dialog open={opening} title="Open a logbook" onClose={() => setOpening(false)} footer={
        <><Button onClick={() => setOpening(false)}>Cancel</Button><Button variant="primary" disabled={!form.template_code || form.title.length < 3} onClick={() => void open()}>Open logbook</Button></>}>
        <ErrorBanner error={error} />
        <SelectField label="Template" value={form.template_code} onChange={(v) => setForm({ ...form, template_code: v })}
                     options={[{ value: "", label: "Choose an approved template" }, ...(templates.data ?? []).map((t) => ({ value: t.code, label: `${t.code} — ${t.name}` }))]} />
        <TextField label="Title" value={form.title} onChange={(v) => setForm({ ...form, title: v })} hint="e.g. Raw material store 1" />
        <SelectField label="Department" value={form.department_id} onChange={(v) => setForm({ ...form, department_id: v })}
                     options={[{ value: "", label: "All departments" }, ...(departments.data ?? []).map((d) => ({ value: d.id, label: d.name }))]} />
        <TextField label="Location" value={form.location} onChange={(v) => setForm({ ...form, location: v })} />
        {(sites.data ?? []).length > 1 && <SelectField label="Site" value={form.site_id} onChange={(v) => setForm({ ...form, site_id: v })} options={[{ value: "", label: "The site of the department" }, ...sites.data!.map((s) => ({ value: s.id, label: s.name }))]} />}
        <SelectField label="How it is kept" value={form.keeping} onChange={(v) => setForm({ ...form, keeping: v })} options={Object.entries(KEEPING).map(([value, label]) => ({ value, label }))} />
        {(assets.data ?? []).length > 0 && <SelectField find label="Equipment" value={form.asset_id} onChange={(v) => setForm({ ...form, asset_id: v })} options={[{ value: "", label: "None" }, ...assets.data!.map((a) => ({ value: a.id, label: a.label }))]} />}
        {closed.length > 0 && <SelectField find label="Goes on from the full book" value={form.continues_id} onChange={(v) => setForm({ ...form, continues_id: v })} options={[{ value: "", label: "None: a new book" }, ...closed.map((b) => ({ value: b.id, label: `${b.number} ${b.title}` }))]} />}
        {(chosen?.header ?? []).map((h) => <TextField key={h.key} label={h.label} value={headerValues[h.key] ?? ""}
                                              onChange={(v) => setHeaderValues({ ...headerValues, [h.key]: v })} />)}
      </Dialog>
    </>
  );
}

export function LogbookPage({ id }: { id: string }) {
  const { me } = useSession();
  const can = useCan();
  const detail = useApi<LogbookDetail>(`/api/v1/logbooks/${id}`);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [comment, setComment] = useState("");
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [verifying, setVerifying] = useState<Entry | null>(null);
  const [correcting, setCorrecting] = useState<Entry | null>(null);
  const [closing, setClosing] = useState(false);

  if (detail.error) return <ErrorBanner error={detail.error} />;
  if (!detail.data) return <Loading />;
  const { logbook: lb, entries } = detail.data;
  const fieldErrors = (error?.details.fields as Record<string, string> | undefined) ?? {};

  const save = async () => {
    setError(null);
    try {
      const out = await api.post<{ seq_no: number; status: string; excursions: Record<string, string> }>(`/api/v1/logbooks/${id}/entries`,
        { values: compact(typedOnly(lb.columns, values)), comment: comment || null, corrects_id: correcting?.id ?? null,
          correction_reason: correcting ? comment : null });
      setNotice(`Entry ${out.seq_no} saved${out.status === "awaiting_verification" ? "; it now needs verification by a second person" : ""}.`
        + (Object.keys(out.excursions).length ? " Values outside the limits are flagged." : ""));
      setValues({}); setComment(""); setCorrecting(null);
      void detail.reload();
    } catch (e) { setError(e as ApiError); }
  };
  const verify = async (input: SignatureInput) => {
    if (!verifying) return;
    await api.post(`/api/v1/logbook-entries/${verifying.id}/verify`, { row_version: verifying.row_version, signature: input.signature });
    setNotice(`Entry ${verifying.seq_no} verified.`);
    setVerifying(null);
    void detail.reload();
  };

  return (
    <>
      <PageHeader title={`${lb.number} ${lb.title}`} intro={`${lb.template_name} (${lb.format_no ?? lb.template_code} version ${lb.template_version})${lb.location ? ` · ${lb.location}` : ""}`}
                  actions={<>
                    <Link to="/modules/documents/logbooks" className="btn btn-secondary">All logbooks</Link>
                    {lb.status === "open" && can("logbook.manage") && <Button onClick={() => setClosing(true)}>Close logbook</Button>}
                  </>} />
      {(lb.site_name || lb.asset_number || lb.continues_number || lb.continued_by_number) && <p className="hint">{[lb.site_name, lb.asset_number && `equipment ${lb.asset_number} ${lb.asset_name}`, lb.continues_number && `goes on from ${lb.continues_number}`].filter(Boolean).join(" · ")}{lb.continued_by_id && <> · goes on in <Link to={`/logbooks/${lb.continued_by_id}`}>{lb.continued_by_number}</Link></>}</p>}
      {(lb.header ?? []).length > 0 && <dl className="facts paper-head">{(lb.header ?? []).flatMap((h) => [
        <dt key={`${h.key}-l`}>{h.label}</dt>, <dd key={`${h.key}-v`}>{lb.header_values?.[h.key]}</dd>])}</dl>}
      {lb.status === "closed" && <Banner tone="info">This logbook is closed. No more entries can be made.</Banner>}
      {notice && <Banner tone="success">{notice}</Banner>}
      <div className="paper">
        <table className="paper-table">
          <thead><tr><th>No.</th>{lb.columns.map((c) => <th key={c.key} className={c.type === "calc" ? "calc-col" : undefined}>{c.label}{c.unit && ` (${c.unit})`}
            {c.type === "calc" && <div className="formula">{calcText(c, lb.columns)}</div>}
            {(c.min !== undefined || c.max !== undefined) && <div className="limits">limits {limitText(c)}</div>}</th>)}
            <th>Comment</th><th>Entered by</th><th>Verified by</th><th></th></tr></thead>
          <tbody>
            {entries.map((e) => (
              <tr key={e.id} className={e.status === "corrected" ? "corrected" : undefined}>
                <td>{e.seq_no}</td>
                {lb.columns.map((c) => <td key={c.key} className={outside(c, e.values[c.key]) ? "excursion" : undefined}>{show(e.values[c.key])}</td>)}
                <td>{e.correction_reason ? <>Corrects an entry: {e.correction_reason}</> : e.comment}
                  {e.status === "corrected" && <div className="hint">Corrected by entry {e.corrected_by_seq}</div>}</td>
                <td>{e.source === "paper" ? <>
                    <Link to={`/paper-pages/${e.paper_page_id}`} className="paper-source">
                      Paper{e.book_ref ? ` ${e.book_ref}` : ""} p.{e.page_no} line {e.paper_line}</Link>
                    <div className="hint">written by {e.written_by}{e.written_on ? ` on ${e.written_on}` : ""}</div>
                    <div className="hint">typed by {e.entered_by_name}</div></>
                  : <>{e.entered_by_name}<div className="hint">{formatDateTime(e.entered_at, me.tenant.time_zone)}</div></>}</td>
                <td>{e.verified_by_name ? <>{e.verified_by_name}<div className="hint">{formatDateTime(e.verified_at, me.tenant.time_zone)}</div></>
                  : e.status === "awaiting_verification" ? <Chip tone="warn">awaiting</Chip> : e.needs_verification ? "" : "not needed"}</td>
                <td className="actions-cell">
                  {e.status === "awaiting_verification" && can("logbook.verify") && e.entered_by !== me.user.id && e.source !== "paper" &&
                    <Button variant="primary" onClick={() => setVerifying(e)}>Verify</Button>}
                  {lb.status === "open" && e.status !== "corrected" && can("logbook.enter") && e.source !== "paper" &&
                    <Button variant="ghost" onClick={() => { setCorrecting(e); setValues(typedOnly(lb.columns, e.values)); setComment(""); }}>Correct</Button>}
                </td>
              </tr>
            ))}
            {lb.status === "open" && lb.keeping !== "paper" && can("logbook.enter") && (
              <tr className="entry-row">
                <td>{correcting ? `fix ${correcting.seq_no}` : "new"}</td>
                {lb.columns.map((c) => <td key={c.key} className={c.type === "calc" ? "calc-col" : undefined}>{c.type === "calc"
                  ? <output aria-label={`${c.label} (calculated)`} className={outside(c, calcValue(c, values)) ? "excursion" : undefined}>
                      {show(calcValue(c, values)) || "—"}</output>
                  : <Cell column={c} value={values[c.key]} error={fieldErrors[c.key]} onChange={(v) => setValues({ ...values, [c.key]: v })} />}</td>)}
                <td colSpan={4}>
                  <TextArea label={correcting ? "Reason for the correction" : "Comment"} value={comment} onChange={setComment}
                            hint={correcting ? "Required. The original entry stays visible." : "Required when a value is outside its limits."} />
                  <div className="action-row">
                    <Button variant="primary" onClick={() => void save()}>{correcting ? "Save correction" : "Save entry"}</Button>
                    {correcting && <Button onClick={() => { setCorrecting(null); setValues({}); setComment(""); }}>Cancel</Button>}
                  </div>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <ErrorBanner error={error} />
      <KeepingPanel id={id} number={lb.number} open={lb.status === "open"} onChanged={detail.reload} />
      <PaperPagesPanel logbookId={id} open={lb.status === "open"} />
      <SignatureDialog open={verifying !== null} title={verifying ? `Verify entry ${verifying.seq_no}` : ""} meaning="Verified"
                       signerName={me.user.full_name} needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={verifying && <p>{lb.columns.map((c) => `${c.label}: ${show(verifying.values[c.key])}`).join(" · ")} — entered by {verifying.entered_by_name}</p>}
                       onSign={verify} onClose={() => setVerifying(null)} />
      <ReasonDialog open={closing} title="Close logbook" action="Close" onClose={() => setClosing(false)} onConfirm={async (reason) => {
        await api.post(`/api/v1/logbooks/${id}/close`, { row_version: lb.row_version, reason });
        setClosing(false); void detail.reload();
      }}><p>After closing, no entries can be added. All entries must be verified first.</p></ReasonDialog>
    </>
  );
}

export function Cell({ column, value, error, onChange }: { column: Column; value: unknown; error?: string; onChange: (v: unknown) => void }) {
  const label = `${column.label}${column.required ? " (required)" : ""}`;
  const common = { "aria-label": label, "aria-invalid": error ? true : undefined, title: error };
  let input;
  if (column.type === "boolean") {
    input = <select {...common} value={value === true ? "yes" : value === false ? "no" : ""} onChange={(e) => onChange(e.target.value === "" ? null : e.target.value === "yes")}>
      <option value="">—</option><option value="yes">Yes</option><option value="no">No</option></select>;
  } else if (column.type === "select") {
    input = <select {...common} value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value || null)}>
      <option value="">—</option>{(column.options ?? []).map((o) => <option key={o} value={o}>{o}</option>)}</select>;
  } else {
    const type = column.type === "number" ? "number" : column.type === "date" ? "date" : column.type === "time" ? "time" : "text";
    input = <input {...common} type={type} step="any" value={value === undefined || value === null ? "" : String(value)}
                   onChange={(e) => onChange(e.target.value === "" ? null : column.type === "number" ? Number(e.target.value) : e.target.value)} />;
  }
  return <div className={error ? "cell cell-error" : "cell"}>{input}{error && <div className="error-text">{error}</div>}</div>;
}

export function compact(values: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(Object.entries(values).filter(([, v]) => v !== null && v !== undefined && v !== ""));
}

function limitText(c: Column): string {
  if (c.min !== undefined && c.max !== undefined) return `${c.min}–${c.max}`;
  return c.min !== undefined ? `at least ${c.min}` : `at most ${c.max}`;
}

export function outside(c: Column, v: unknown): boolean {
  if (typeof v !== "number") return false;
  return (c.min !== undefined && v < c.min) || (c.max !== undefined && v > c.max);
}

export function show(v: unknown): string {
  if (v === true) return "Yes";
  if (v === false) return "No";
  if (v === null || v === undefined) return "";
  return String(v);
}
