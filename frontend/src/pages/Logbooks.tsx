// E-logbooks: templates (designed, then approved by someone else), logbooks,
// and the logbook page laid out like the paper book, with entry, second-person
// verification and corrections that keep the original line.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { Column, Department, Entry, HeaderField, Library, LogbookDetail, LogbookRow, Template } from "../api/types";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { CALC_OPS, calcText, calcValue, typedOnly } from "../lib/calc";
import { PaperPagesPanel } from "./PaperPages";
import { formatDateTime, useApi } from "../lib/useApi";

// ---- templates -------------------------------------------------------------------
export function LogbookTemplates() {
  const can = useCan();
  const { me } = useSession();
  const list = useApi<Template[]>("/api/v1/logbook-templates");
  const [designing, setDesigning] = useState<Template | "new" | null>(null);
  const [approving, setApproving] = useState<Template | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [browsing, setBrowsing] = useState(false);
  const approve = async (input: SignatureInput) => {
    if (!approving) return;
    await api.post(`/api/v1/logbook-templates/${approving.id}/approve`,
      { row_version: approving.row_version, comment: input.reason || null, signature: input.signature });
    setNotice(`${approving.code} version ${approving.version_no} approved. New logbooks use it from now on.`);
    setApproving(null);
    void list.reload();
  };
  return (
    <>
      <PageHeader title="Logbook templates" intro="A template sets the columns of a logbook. It is approved by someone other than its designer before use."
                  actions={can("logbook.design") && <>
                    <Button onClick={() => setBrowsing(true)}>Standard library</Button>
                    <Button variant="primary" onClick={() => setDesigning("new")}>New template</Button></>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      <ErrorBanner error={list.error} />
      {!list.data ? <Loading /> : list.data.length === 0 ? <Empty title="No templates yet" /> : (
        <table className="table">
          <thead><tr><th>Code</th><th>Name</th><th>Version</th><th>Columns</th><th>Status</th><th></th></tr></thead>
          <tbody>{list.data.map((t) => (
            <tr key={t.id}>
              <td>{t.code}</td><td>{t.name}<div className="hint">{t.purpose}</div></td><td>{t.version_no}</td>
              <td>{t.columns.map((c) => c.label).join(", ")}</td>
              <td><Chip tone={t.status === "effective" ? "good" : t.status === "draft" ? "info" : "neutral"}>{t.status === "effective" ? "approved" : t.status}</Chip></td>
              <td className="actions-cell">
                {t.status === "draft" && can("logbook.design") && <Button onClick={() => setDesigning(t)}>Edit</Button>}
                {t.status === "draft" && can("logbook.approve") && t.created_by !== me.user.id &&
                  <Button variant="primary" onClick={() => setApproving(t)}>Approve</Button>}
                {t.status === "effective" && can("logbook.design") && !list.data!.some((x) => x.code === t.code && x.status === "draft") &&
                  <Button onClick={async () => { await api.post(`/api/v1/logbook-templates/${t.id}/new-version`); void list.reload(); }}>New version</Button>}
              </td>
            </tr>))}
          </tbody>
        </table>
      )}
      {browsing && <LibraryDialog onClose={() => setBrowsing(false)} onImported={(code) => {
        setBrowsing(false); setNotice(`${code} added as a draft. Check it, then have it approved.`); void list.reload(); }} />}
      {designing && <TemplateDesigner template={designing === "new" ? null : designing} onClose={() => setDesigning(null)}
                                      onSaved={() => { setDesigning(null); void list.reload(); }} />}
      <SignatureDialog open={approving !== null} title={approving ? `Approve ${approving.code} version ${approving.version_no}` : ""}
                       meaning="Approved" signerName={me.user.full_name} needsCode={me.signature_needs_code}
                       reasonRequired={false} reasonLabel="Comment"
                       summary={approving && <PaperPreview columns={approving.columns} />}
                       onSign={approve} onClose={() => setApproving(null)} />
    </>
  );
}

const EMPTY_COLUMN: Column = { key: "", label: "", type: "text", required: false, critical: false };

function TemplateDesigner({ template, onClose, onSaved }: { template: Template | null; onClose: () => void; onSaved: () => void }) {
  const [code, setCode] = useState(template?.code ?? "");
  const [name, setName] = useState(template?.name ?? "");
  const [purpose, setPurpose] = useState(template?.purpose ?? "");
  const [verifyAll, setVerifyAll] = useState(template?.verify_all ?? false);
  const [columns, setColumns] = useState<Column[]>(template?.columns ?? [{ ...EMPTY_COLUMN }]);
  const [header, setHeader] = useState<HeaderField[]>(template?.header ?? []);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const setCol = (i: number, patch: Partial<Column>) => setColumns(columns.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  const body = { name, purpose, verify_all: verifyAll, columns: columns.map(clean),
    header: header.filter((h) => h.label.trim()).map((h) => ({ key: h.key || slug(h.label), label: h.label })) };
  const create = async () => {
    try { await api.post("/api/v1/logbook-templates", { code, ...body }); onSaved(); } catch (e) { setError(e as ApiError); }
  };
  const problems = (error?.details.problems as string[] | undefined) ?? [];
  return (
    <>
      <Dialog open={!confirm} title={template ? `Edit ${template.code} version ${template.version_no}` : "New logbook template"}
              onClose={onClose} wide footer={<><Button onClick={onClose}>Cancel</Button>
                <Button variant="primary" onClick={() => (template ? setConfirm(true) : void create())}>{template ? "Save" : "Create draft"}</Button></>}>
        <ErrorBanner error={error} />
        {problems.length > 0 && <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        {!template && <TextField label="Code" value={code} onChange={(v) => setCode(v.toUpperCase())} hint="e.g. TEMP-HUM" />}
        <TextField label="Name" value={name} onChange={setName} />
        <TextField label="Purpose" value={purpose} onChange={setPurpose} />
        <Checkbox label="Every entry is verified by a second person" checked={verifyAll} onChange={setVerifyAll}
                  hint="Otherwise only entries with a critical column or a value outside its limits are." />
        <h3>Header fields</h3>
        <p className="hint">Filled in once when a logbook is opened, e.g. the equipment name and ID.</p>
        {header.map((h, i) => (
          <div key={i} className="inline-form">
            <TextField label={`Header field ${i + 1}`} value={h.label} onChange={(v) => setHeader(header.map((x, j) => (j === i ? { key: x.key || "", label: v } : x)))} />
            <Button variant="ghost" onClick={() => setHeader(header.filter((_, j) => j !== i))}>Remove</Button>
          </div>
        ))}
        <Button onClick={() => setHeader([...header, { key: "", label: "" }])}>Add a header field</Button>
        <h3>Columns</h3>
        {columns.map((c, i) => (
          <fieldset key={i} className="column-editor">
            <legend>Column {i + 1}</legend>
            <TextField label="Label" value={c.label} onChange={(v) => setCol(i, { label: v, key: c.key || slug(v) })} />
            <TextField label="Key" value={c.key} onChange={(v) => setCol(i, { key: v.toLowerCase() })} />
            <SelectField label="Type" value={c.type}
                         onChange={(v) => setCol(i, v === "calc" ? { type: "calc", calc: c.calc ?? { op: "difference" } } : { type: v as Column["type"] })}
                         options={["text", "number", "date", "time", "select", "boolean", "calc"].map((t) => ({ value: t, label: t === "calc" ? "calculated" : t }))} />
            {c.type === "calc" && <CalcEditor column={c} columns={columns} onChange={(calc) => setCol(i, { calc })} />}
            {(c.type === "number" || c.type === "calc") && <>
              <TextField label="Unit" value={c.unit ?? ""} onChange={(v) => setCol(i, { unit: v })} />
              <TextField label="Lower limit" type="number" value={c.min?.toString() ?? ""} onChange={(v) => setCol(i, { min: v === "" ? undefined : Number(v) })} />
              <TextField label="Upper limit" type="number" value={c.max?.toString() ?? ""} onChange={(v) => setCol(i, { max: v === "" ? undefined : Number(v) })} />
            </>}
            {c.type === "select" && <TextField label="Options (comma separated)" value={(c.options ?? []).join(", ")}
                                               onChange={(v) => setCol(i, { options: v.split(",").map((o) => o.trim()).filter(Boolean) })} />}
            {c.type !== "calc" && <Checkbox label="Required" checked={!!c.required} onChange={(v) => setCol(i, { required: v })} />}
            <Checkbox label="Critical (needs verification)" checked={!!c.critical} onChange={(v) => setCol(i, { critical: v })} />
            {columns.length > 1 && <Button variant="ghost" onClick={() => setColumns(columns.filter((_, j) => j !== i))}>Remove column</Button>}
          </fieldset>
        ))}
        <Button onClick={() => setColumns([...columns, { ...EMPTY_COLUMN }])}>Add a column</Button>
        <h3>Preview</h3>
        <PaperPreview columns={columns} />
      </Dialog>
      {template && <ReasonDialog open={confirm} title="Save template" onClose={() => setConfirm(false)} onConfirm={async (reason) => {
        await api.patch(`/api/v1/logbook-templates/${template.id}`, { ...body, row_version: template.row_version, reason });
        onSaved();
      }} />}
    </>
  );
}

function clean(c: Column): Column {
  const out: Column = { key: c.key, label: c.label, type: c.type, required: !!c.required, critical: !!c.critical };
  if (c.type === "number" || c.type === "calc") {
    if (c.unit) out.unit = c.unit; if (c.min !== undefined) out.min = c.min; if (c.max !== undefined) out.max = c.max;
    if (c.decimals !== undefined) out.decimals = c.decimals;
  }
  if (c.type === "select") out.options = c.options ?? [];
  if (c.type === "calc") { out.calc = c.calc; out.required = false; }
  return out;
}

function CalcEditor({ column, columns, onChange }: { column: Column; columns: Column[]; onChange: (c: NonNullable<Column["calc"]>) => void }) {
  const calc = column.calc ?? { op: "difference" as const };
  const wanted = calc.op === "duration" ? "time" : "number";
  const choices = [{ value: "", label: "Choose a column" },
    ...columns.filter((x) => x.type === wanted && x.key && x.key !== column.key).map((x) => ({ value: x.key, label: x.label || x.key }))];
  return (
    <div className="calc-editor">
      <SelectField label="Calculation" value={calc.op} onChange={(op) => onChange({ op: op as typeof calc.op })} options={CALC_OPS} />
      {calc.op === "duration" && <>
        <SelectField label="Start time" value={calc.from ?? ""} onChange={(v) => onChange({ ...calc, from: v })} options={choices} />
        <SelectField label="End time" value={calc.to ?? ""} onChange={(v) => onChange({ ...calc, to: v })} options={choices} />
      </>}
      {calc.op === "difference" && <>
        <SelectField label="From" value={calc.a ?? ""} onChange={(v) => onChange({ ...calc, a: v })} options={choices} />
        <SelectField label="Take away" value={calc.b ?? ""} onChange={(v) => onChange({ ...calc, b: v })} options={choices} />
      </>}
      {(calc.op === "sum" || calc.op === "average") && <fieldset className="calc-of"><legend>Columns</legend>
        {choices.slice(1).map((o) => <Checkbox key={o.value} label={o.label} checked={(calc.of ?? []).includes(o.value)}
          onChange={(on) => onChange({ ...calc, of: on ? [...(calc.of ?? []), o.value] : (calc.of ?? []).filter((k) => k !== o.value) })} />)}
      </fieldset>}
      <p className="hint">{calc.op === "duration" ? "Needs two time columns. An end before the start counts as past midnight." :
        "Needs number columns."} The system works the value out; nobody types it. {calcText(column, columns)}</p>
    </div>
  );
}

function slug(label: string): string {
  return label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^(\d)/, "c_$1").slice(0, 30);
}

function PaperPreview({ columns }: { columns: Column[] }) {
  return (
    <div className="paper">
      <table className="paper-table">
        <thead><tr><th>No.</th>{columns.map((c, i) => <th key={i} className={c.type === "calc" ? "calc-col" : undefined}>{c.label || "…"}{c.unit && ` (${c.unit})`}
          {c.type === "calc" && <div className="formula">{calcText(c, columns)}</div>}
          {(c.min !== undefined || c.max !== undefined) && <div className="limits">{limitText(c)}</div>}</th>)}
          <th>Entered by</th><th>Verified by</th></tr></thead>
        <tbody><tr><td>1</td>{columns.map((c, i) => <td key={i} className={c.type === "calc" ? "calc-col" : undefined}>{c.type === "calc" ? "auto" : "\u00a0"}</td>)}<td></td><td></td></tr></tbody>
      </table>
    </div>
  );
}

// ---- logbooks ---------------------------------------------------------------------
export function Logbooks() {
  const can = useCan();
  const { navigate } = useRouter();
  const books = useApi<LogbookRow[]>("/api/v1/logbooks");
  const templates = useApi<Template[]>("/api/v1/logbook-templates?status=effective");
  const departments = useApi<Department[]>("/api/v1/departments");
  const [opening, setOpening] = useState(false);
  const [form, setForm] = useState({ template_code: "", title: "", department_id: "", location: "" });
  const [headerValues, setHeaderValues] = useState<Record<string, string>>({});
  const chosen = templates.data?.find((t) => t.code === form.template_code);
  const [error, setError] = useState<ApiError | null>(null);
  const open = async () => {
    try {
      const out = await api.post<{ id: string }>("/api/v1/logbooks", { ...form, department_id: form.department_id || null,
        location: form.location || null, header_values: headerValues });
      navigate(`/logbooks/${out.id}`);
    } catch (e) { setError(e as ApiError); }
  };
  return (
    <>
      <PageHeader title="Logbooks" intro="Electronic logbooks. Each uses one approved template version."
                  actions={can("logbook.manage") && <Button variant="primary" onClick={() => setOpening(true)}>Open a logbook</Button>} />
      <ErrorBanner error={books.error} />
      {!books.data ? <Loading /> : books.data.length === 0 ? <Empty title="No logbooks yet" /> : (
        <table className="table">
          <thead><tr><th>Number</th><th>Title</th><th>Template</th><th>Location</th><th>Status</th><th>Awaiting verification</th></tr></thead>
          <tbody>{books.data.map((b) => (
            <tr key={b.id}><td><Link to={`/logbooks/${b.id}`}>{b.number}</Link></td><td>{b.title}</td>
              <td>{b.template_code} v{b.template_version}</td><td>{b.location ?? "—"}</td>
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
      <PageHeader title={`${lb.number} ${lb.title}`} intro={`${lb.template_name} (${lb.template_code} version ${lb.template_version})${lb.location ? ` · ${lb.location}` : ""}`}
                  actions={<>
                    <Link to="/modules/documents/logbooks" className="btn btn-secondary">All logbooks</Link>
                    {lb.status === "open" && can("logbook.manage") && <Button onClick={() => setClosing(true)}>Close logbook</Button>}
                  </>} />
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
            {lb.status === "open" && can("logbook.enter") && (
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

function LibraryDialog({ onClose, onImported }: { onClose: () => void; onImported: (code: string) => void }) {
  const [category, setCategory] = useState("1");
  const lib = useApi<Library>(`/api/v1/logbook-library?category=${category}`);
  const [preview, setPreview] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const take = async (id: string) => {
    try { await api.post(`/api/v1/logbook-library/${id}/import`); onImported(`STD-${id.replace(".", "-")}`); }
    catch (e) { setError(e as ApiError); }
  };
  return (
    <Dialog open title="Standard logbook library" onClose={onClose} wide>
      <p className="hint">120 standard logbooks. Adding one makes a draft template in your company that you can change before approval.</p>
      <ErrorBanner error={error} />
      <SelectField label="Category" value={category} onChange={(v) => { setCategory(v); setPreview(null); }}
                   options={(lib.data?.categories ?? []).map((c) => ({ value: c.code, label: `${c.name} (${c.logbooks})` }))} />
      {!lib.data ? <Loading /> : (
        <table className="table">
          <thead><tr><th>No.</th><th>Logbook</th><th>Columns</th><th></th></tr></thead>
          <tbody>{lib.data.logbooks.map((l) => (
            <tr key={l.id}><td>{l.id}</td>
              <td><button className="link-btn" onClick={() => setPreview(preview === l.id ? null : l.id)}>{l.name}</button>
                {preview === l.id && <PaperPreview columns={l.columns} />}</td>
              <td>{l.columns.length}</td>
              <td>{l.imported_as ? <Chip tone="info">in use as {l.imported_as}</Chip> : <Button onClick={() => void take(l.id)}>Add</Button>}</td></tr>))}
          </tbody>
        </table>
      )}
    </Dialog>
  );
}
