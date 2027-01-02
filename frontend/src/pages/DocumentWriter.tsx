// Writing a document on its template: one box for each section, the annexures, and the page as it will print. What the
// system fills in itself (revision history, signatures, distribution) is said, not asked.
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { DocumentDetail, Template, VersionFull } from "../api/types";
import { UploadField } from "../components/Files";
import { PdfPreview } from "../components/PdfPreview";
import { ReasonDialog } from "../components/ReasonDialog";
import type { ContextData } from "../components/SopContext";
import { Icon } from "../components/icons";
import { Banner, Button, Chip, Dialog, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import type { DocTemplate, Section } from "../lib/company";
import { Link, useRouter } from "../lib/router";
import { useApi } from "../lib/useApi";
import { useTry } from "../lib/useTry";

export type Annexure = { id: string; seq: number; label: string; title: string; kind: "text" | "file" | "form" | "logbook"; body: string; file_id: string | null; file_name?: string | null; form_code: string | null; template_code: string | null; row_version: number };
type Part = { title: string; text?: string; rows?: string[][] };
export type Laid = VersionFull & { document_id: string; edition: string | null; template: DocTemplate | null; template_code: string | null; template_version: number | null; content: { sections: Part[] } | null; annexures: Annexure[]; missing?: string[]; steps?: unknown[] };
const AUTO: Record<string, string> = { revision_history: "Filled in from the earlier editions.", annexures: "Filled in from the annexures below.", signatures: "Filled in from the signatures.", distribution: "Filled in from the controlled copies." };
const width = (s?: Section) => (s?.kind === "abbreviations" ? ["Abbreviation", "Meaning"] : s?.table?.columns ?? []);

export function DocumentWriter({ id }: { id: string }) {
  const detail = useApi<DocumentDetail>(`/api/v1/documents/${id}`);
  const draft = detail.data?.versions.find((v) => v.status === "draft");
  const v = useApi<Laid>(draft ? `/api/v1/document-versions/${draft.id}` : null);
  if (detail.data && !draft) return <Banner tone="info">This document has no draft. <Link to={`/documents/${id}`}>Back to the document</Link></Banner>;
  if (!v.data) return detail.error || v.error ? <ErrorBanner error={detail.error ?? v.error} /> : <Loading />;
  return <Writer key={`${v.data.id}-${v.data.row_version}`} id={id} v={v.data} reload={v.reload} editable={!!draft?.editable} />;
}

function Writer({ id, v, reload, editable }: { id: string; v: Laid; reload: () => Promise<void>; editable: boolean }) {
  const { navigate } = useRouter();
  const t = v.template, [title, setTitle] = useState(v.title), [why, setWhy] = useState(v.change_summary), [parts, setParts] = useState<Part[]>(v.content?.sections ?? []), [dirty, setDirty] = useState(false), [saving, setSaving] = useState(false), [extra, setExtra] = useState("");
  useEffect(() => { if (!dirty) return; const w = (e: BeforeUnloadEvent) => e.preventDefault(); window.addEventListener("beforeunload", w); return () => window.removeEventListener("beforeunload", w); }, [dirty]);
  if (!t) return <Banner tone="info">This version was not written on a template. <Link to={`/documents/${id}`}>Back to the document</Link></Banner>;
  const rule = (p: Part) => t.sections.find((s) => s.title.toLowerCase() === p.title.toLowerCase());
  const set = (i: number, p: Partial<Part>) => { setParts(parts.map((x, j) => (j === i ? { ...x, ...p } : x))); setDirty(true); };
  const out = t.sections.filter((s) => !s.required && !parts.some((p) => p.title.toLowerCase() === s.title.toLowerCase()));
  const back = (s: Section) => { const at = parts.findIndex((p) => { const r = rule(p); return r && t.sections.indexOf(r) > t.sections.indexOf(s); }), row = { title: s.title, text: "", rows: [] }; setParts(at < 0 ? [...parts, row] : [...parts.slice(0, at), row, ...parts.slice(at)]); setDirty(true); };
  const content = () => ({ sections: parts.map((p) => { const r = rule(p); return r && r.kind in AUTO ? { title: p.title } : r && ["table", "abbreviations"].includes(r.kind) ? { title: p.title, rows: p.rows ?? [] } : { title: p.title, text: p.text ?? "" }; }) });
  const open = parts.filter((p) => { const r = rule(p); return r?.required && !(r.kind in AUTO) && !(["table", "abbreviations"].includes(r.kind) ? (p.rows ?? []).some((x) => x.some((c) => c.trim())) : (p.text ?? "").trim()); });
  const around = useApi<ContextData>(`/api/v1/sop/documents/${id}/context`), missing = (p: Part) => open.includes(p), anchor = (i: number) => `part-${i + 1}`;
  // The regulations of the required SOP, as lines of its References section: only those not named there yet.
  const refAt = parts.findIndex((p) => p.title.toLowerCase() === "references"), refText = refAt < 0 ? "" : `${parts[refAt].text ?? ""} ${(parts[refAt].rows ?? []).flat().join(" ")}`.toLowerCase();
  const toCite = refAt < 0 ? [] : (around.data?.references ?? []).filter((g) => g.kind !== "body" && !refText.includes(g.reference_no.toLowerCase()));
  const cite = () => { const p = parts[refAt], cols = width(rule(p)); set(refAt, cols.length ? { rows: [...(p.rows ?? []).filter((x) => x.some((c) => c.trim())), ...toCite.map((g) => cols.map((_, i) => (i === 0 ? g.reference_no : i === 1 ? g.title : "")))] } : { text: [p.text?.trim(), ...toCite.map((g) => `- ${g.reference_no}${g.clause ? ` (${g.clause})` : ""}: ${g.title}`)].filter(Boolean).join("\n") }); };
  return <><PageHeader title={`Write ${v.number}`} status={<Chip>Draft</Chip>} crumbs={[{ label: "Document management", to: "/modules/documents" }, { label: v.number, to: `/documents/${id}` }]} intro={`${v.edition ? `Edition ${v.edition}, ` : ""}on the template “${t.name}” version ${v.template_version}.`}
      actions={<><Button onClick={() => navigate(`/documents/${id}`)}>Back to the document</Button>{editable && <Button variant="primary" disabled={!dirty || title.trim().length < 3 || why.trim().length < 3} onClick={() => setSaving(true)}>Save the draft</Button>}</>} />
    {!editable && <Banner tone="info">You can read this draft; its author edits it.</Banner>}
    {open.length > 0 && <Banner tone="info">Still to write before it can be submitted: {open.map((p) => p.title).join(", ")}.</Banner>}
    <div className="writer"><div><fieldset className="bare" disabled={!editable}><section className="card"><TextField label="Title" value={title} maxLength={200} onChange={(x) => { setTitle(x); setDirty(true); }} /><TextField label="What changed in this edition" value={why} maxLength={500} onChange={(x) => { setWhy(x); setDirty(true); }} /></section>
      {parts.map((p, i) => { const r = rule(p), cols = width(r); return <section key={p.title} id={anchor(i)} tabIndex={-1} className="card write-part" aria-label={p.title}><div className="card-head"><h2>{i + 1}. {p.title} {r?.required && !(r.kind in AUTO) && <span className="required-mark">required</span>}</h2>{(!r || !r.required) && editable && <Button variant="ghost" onClick={() => { setParts(parts.filter((_, j) => j !== i)); setDirty(true); }}>Leave it out</Button>}</div>
          {r?.guidance && <p className="hint">{r.guidance}</p>}
          {r && r.kind in AUTO ? <p className="hint">{AUTO[r.kind]}</p> : r && cols.length ? <RowTable name={p.title} columns={cols} rows={p.rows ?? []} onChange={(rows) => set(i, { rows })} />
            : <TextArea label={`Text of ${p.title}`} rows={Math.min(18, Math.max(4, (p.text ?? "").split("\n").length + 2))} value={p.text ?? ""} onChange={(x) => set(i, { text: x })} hint={i === 0 ? "Start a line with “+ ” for a numbered clause, “++ ” for a clause under it, “- ” for a bullet, “## ” for a small heading." : undefined} />}</section>; })}
      {editable && <div className="action-row">{out.map((s) => <Button key={s.title} icon="plus" onClick={() => back(s)}>{s.title}</Button>)}
        {t.extra_sections && <div className="inline-form"><TextField label="A section of your own" value={extra} maxLength={120} onChange={setExtra} /><Button disabled={extra.trim().length < 2 || parts.some((p) => p.title.toLowerCase() === extra.trim().toLowerCase())} onClick={() => { const end = parts.findIndex((p) => { const r = rule(p); return r && r.kind in AUTO; }), row = { title: extra.trim(), text: "" }; setParts(end < 0 ? [...parts, row] : [...parts.slice(0, end), row, ...parts.slice(end)]); setExtra(""); setDirty(true); }}>Add it</Button></div>}</div>}</fieldset>
      <Annexures v={v} editable={editable} reload={reload} blocked={dirty} /></div>
      <aside className="writer-side"><nav className="card" aria-label="Sections"><h2>Sections</h2><ol className="section-list">{parts.map((p, i) => { const r = rule(p), auto = r && r.kind in AUTO, miss = missing(p); return <li key={p.title} className={miss ? "miss" : "ok"}><button type="button" className="link-btn" onClick={() => { const e = document.getElementById(anchor(i)); e?.scrollIntoView({ block: "start" }); e?.focus({ preventScroll: true }); }}>{i + 1}. {p.title}</button><span className="hint">{auto ? "filled in by the system" : miss ? <><Icon name="alert" size={14} /> to write</> : r?.required ? <><Icon name="check" size={14} /> written</> : (p.text ?? "").trim() || (p.rows ?? []).length ? <><Icon name="check" size={14} /> written</> : "optional, empty"}</span></li>; })}</ol><p className="hint">{open.length ? `${open.length} required ${open.length === 1 ? "section is" : "sections are"} empty. The draft cannot be submitted yet.` : "Every required section has text. Save, go back to the document and submit it for review."}</p></nav>
        {around.data && around.data.lines.length > 0 && <section className="card"><h2>What it has to answer</h2><ul className="plain">{around.data.lines.map((l) => <li key={l.id}>{l.code} {l.title}</li>)}</ul>{around.data.references.length > 0 && <><h3>Regulatory basis</h3><ul className="plain">{around.data.references.map((g) => <li key={g.code}>{g.reference_no}{g.clause && ` ${g.clause}`}<div className="hint">{g.title}</div></li>)}</ul></>}{editable && toCite.length > 0 && <Button icon="plus" onClick={cite}>{`Put ${toCite.length} in the References section`}</Button>}</section>}<section className="card"><h2>The page</h2><p className="hint">Drawn from what is on the screen, also before you save.</p><PdfPreview label="Show the page" make={() => api.bytes(`/api/v1/sop/versions/${v.id}/preview`, { title, content: content() })} /></section></aside></div>
    <ReasonDialog open={saving} title="Save the draft" onClose={() => setSaving(false)} onConfirm={async (reason) => { await api.patch(`/api/v1/document-versions/${v.id}`, { title: title.trim(), body: "", change_summary: why.trim(), file_id: v.file_id, content: content(), row_version: v.row_version, reason }); await reload(); setSaving(false); setDirty(false); }} /></>; // the page starts afresh when the reload arrives: nothing may be opened or typed before it
}

function RowTable({ name, columns, rows, onChange }: { name: string; columns: string[]; rows: string[][]; onChange: (r: string[][]) => void }) {
  const fit = (r: string[]) => columns.map((_, i) => r[i] ?? "");
  return <><div className="table-scroll"><table className="table write-table"><thead><tr>{columns.map((c) => <th key={c} scope="col">{c}</th>)}<th><span className="sr-only">Actions</span></th></tr></thead><tbody>{rows.map((r, i) => <tr key={i}>{fit(r).map((c, j) => <td key={j}><textarea aria-label={`${columns[j]}, line ${i + 1} of ${name}`} rows={1} value={c} maxLength={2000} onChange={(e) => onChange(rows.map((x, k) => (k === i ? fit(x).map((y, m) => (m === j ? e.target.value : y)) : x)))} /></td>)}
    <td><Button variant="ghost" aria-label={`Take out line ${i + 1}`} icon="close" onClick={() => onChange(rows.filter((_, k) => k !== i))} /></td></tr>)}</tbody></table></div><Button icon="plus" onClick={() => onChange([...rows, columns.map(() => "")])}>Add a line</Button></>;
}

const KIND: Record<Annexure["kind"], string> = { text: "Text", file: "A file", form: "A standard form", logbook: "A logbook format" };
export function AnnexureList({ rows, may }: { rows: Annexure[]; may?: boolean }) {
  return <ul className="plain">{rows.map((a) => <li key={a.id}><strong>{a.label}</strong> {a.title} <span className="hint">{a.kind === "text" ? "" : a.kind === "file" ? (a.file_id && may !== false ? <a href={`/api/v1/files/${a.file_id}`}>{a.file_name ?? "file"}</a> : a.file_name) : a.kind === "form" ? `form ${a.form_code}` : `logbook format ${a.template_code}`}</span></li>)}</ul>;
}

function Annexures({ v, editable, reload, blocked }: { v: Laid; editable: boolean; reload: () => Promise<void>; blocked: boolean }) {
  const blank = { title: "", kind: "text" as Annexure["kind"], body: "", file_id: "", form_code: "", template_code: "" };
  const [edit, setEdit] = useState<(typeof blank & { id?: string; row_version?: number }) | null>(null);
  const forms = useApi<{ forms: { code: string; title: string; adopted: boolean }[] }>(edit ? "/api/v1/sop/forms" : null), logs = useApi<Template[]>(edit ? "/api/v1/logbook-templates?status=effective" : null);
  const go = useTry(reload), base = `/api/v1/sop/versions/${v.id}/annexures`, rows = v.annexures;
  const order = (ids: string[], remove?: string) => go.run(() => api.post(`${base}/order`, { ids, remove: remove ?? null }));
  const shift = (i: number, d: number) => { const ids = rows.map((a) => a.id); const [x] = ids.splice(i, 1); ids.splice(i + d, 0, x); void order(ids); };
  const save = () => go.run(async () => { const e = edit!, body = { title: e.title.trim(), kind: e.kind, body: e.body, file_id: e.file_id || null, form_code: e.form_code || null, template_code: e.template_code || null }; if (e.id) await api.patch(`${base}/${e.id}`, { ...body, row_version: e.row_version }); else await api.post(base, body); setEdit(null); });
  const ready = edit && edit.title.trim().length >= 3 && (edit.kind === "text" ? edit.body.trim() : edit.kind === "file" ? edit.file_id : edit.kind === "form" ? edit.form_code : edit.template_code);
  return <section className="card"><div className="card-head"><h2>Annexures</h2>{editable && <Button icon="plus" disabled={blocked} title={blocked ? "Save the draft first" : undefined} onClick={() => setEdit(blank)}>Add an annexure</Button>}</div>{blocked && editable && <p className="hint">Save the draft before changing its annexures.</p>}<ErrorBanner error={go.error} />
    {rows.length === 0 ? <p className="hint">None.</p> : <ol className="order-list">{rows.map((a, i) => <li key={a.id}><span><strong>{a.label}</strong> {a.title} <span className="hint">{KIND[a.kind]}</span></span>{editable && !blocked && <><Button variant="ghost" icon="up" aria-label={`Move ${a.label} up`} disabled={i === 0 || go.busy} onClick={() => shift(i, -1)} /><Button variant="ghost" icon="down" aria-label={`Move ${a.label} down`} disabled={i === rows.length - 1 || go.busy} onClick={() => shift(i, 1)} />
      <Button variant="ghost" icon="pencil" aria-label={`Change ${a.label}`} onClick={() => setEdit({ id: a.id, row_version: a.row_version, title: a.title, kind: a.kind, body: a.body, file_id: a.file_id ?? "", form_code: a.form_code ?? "", template_code: a.template_code ?? "" })} /><Button variant="ghost" icon="close" aria-label={`Take out ${a.label}`} disabled={go.busy} onClick={() => void order(rows.filter((x) => x.id !== a.id).map((x) => x.id), a.id)} /></>}</li>)}</ol>}
    {edit && <Dialog open wide title={edit.id ? "Change the annexure" : "Add an annexure"} onClose={() => setEdit(null)} footer={<><Button onClick={() => setEdit(null)}>Cancel</Button><Button variant="primary" busy={go.busy} disabled={!ready} onClick={() => void save()}>Save</Button></>}><ErrorBanner error={go.error} />
      <TextField label="Title" value={edit.title} maxLength={200} onChange={(x) => setEdit({ ...edit, title: x })} /><SelectField label="What it is" value={edit.kind} options={Object.entries(KIND).map(([value, label]) => ({ value, label }))} onChange={(x) => setEdit({ ...edit, kind: x as "text" })} />
      {edit.kind === "text" && <TextArea label="Text" rows={10} value={edit.body} onChange={(x) => setEdit({ ...edit, body: x })} />}{edit.kind === "file" && <UploadField label="File" value={edit.file_id} onChange={(x) => setEdit((e) => e && { ...e, file_id: x })} />}
      {edit.kind === "form" && <SelectField find label="Form" value={edit.form_code} onChange={(x) => setEdit({ ...edit, form_code: x })} options={[{ value: "", label: "Choose one your company adopted" }, ...(forms.data?.forms ?? []).filter((f) => f.adopted).map((f) => ({ value: f.code, label: `${f.code} ${f.title}` }))]} />}
      {edit.kind === "logbook" && <SelectField find label="Logbook format" value={edit.template_code} onChange={(x) => setEdit({ ...edit, template_code: x })} options={[{ value: "", label: "Choose an approved one" }, ...(logs.data ?? []).map((f) => ({ value: f.code, label: `${f.code} ${f.name}` }))]} />}</Dialog>}</section>;
}
