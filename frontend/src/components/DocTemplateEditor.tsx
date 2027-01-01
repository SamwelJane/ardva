// The designer of a document template: the page on the screen with its header, sections and signatures, the panel that
// changes the part that was picked, and the real PDF and Word file drawn by the server from the same definition.
import { useState } from "react";
import { type ApiError, api } from "../api/client";
import type { Department } from "../api/types";
import type { DocTemplate, Section, SectionKind } from "../lib/company";
import { SIZES } from "../lib/paper";
import { useSession } from "../lib/session";
import { useApi } from "../lib/useApi";
import { Icon } from "./icons";
import { Choices, moved } from "./Lists";
import { PdfPreview } from "./PdfPreview";
import { typeOptions } from "./SettingsEditor";
import { Banner, Button, Checkbox, ErrorBanner, SelectField, TextArea, TextField } from "./ui";

const KINDS: Record<SectionKind, string> = { text: "Text", table: "A table", abbreviations: "Abbreviations", references: "References", revision_history: "Revision history", annexures: "List of annexures", signatures: "Signatures", distribution: "Distribution list" };
const opts = (o: Record<string, string>) => Object.entries(o).map(([value, label]) => ({ value, label }));
const roman = (n: number, t: DocTemplate) => (t.numbering === "none" ? "" : t.numbering === "letter" ? `${String.fromCharCode(64 + n)}. ` : t.numbering === "decimal_dot" ? `${n}. ` : `${n} `);

export function templateProblems(t: DocTemplate): string[] {
  const out: string[] = [], titles = t.sections.map((s) => s.title.trim().toLowerCase());
  if (t.name.trim().length < 3) out.push("Give the template a name.");
  if (!t.doc_types.length) out.push("Choose at least one document type.");
  if (!t.sections.length) out.push("Add at least one section.");
  if (titles.some((x) => x.length < 2)) out.push("A section has no title yet.");
  titles.forEach((x, i) => { if (x && titles.indexOf(x) !== i) out.push(`Two sections are called “${t.sections[i].title}”.`); });
  for (const [k, n] of [["number", "document number"], ["title", "title"], ["page", "page number"]]) if (!t.header.fields.includes(k)) out.push(`The header needs the ${n}, so that a loose page can be identified.`);
  t.sections.forEach((s) => { if (s.kind === "table" && !(s.table?.columns ?? []).filter(Boolean).length) out.push(`The table in “${s.title}” has no columns.`); });
  if (!t.signature_rows.length) out.push("There is no place for signatures.");
  const [w] = SIZES[t.page.size], wide = t.page.orientation === "landscape" ? SIZES[t.page.size][1] : w;
  if (wide - t.page.left - t.page.right < 100) out.push("The margins leave less than 100 mm for the text.");
  return [...new Set(out)];
}

export function DocTemplateEditor({ value: t, onChange, layouts, headerFields, footerFields, errors, readOnly }: { value: DocTemplate; onChange: (t: DocTemplate) => void; layouts: Record<string, DocTemplate>; headerFields: Record<string, string>; footerFields: Record<string, string>; errors: Record<string, string>; readOnly?: boolean }) {
  const { me } = useSession();
  const departments = useApi<Department[]>("/api/v1/departments");
  const [tab, setTab] = useState<"section" | "header" | "page" | "signatures" | "use">("section"), [picked, setPicked] = useState(0), [drag, setDrag] = useState<number | null>(null), [over, setOver] = useState<number | null>(null), [layout, setLayout] = useState("");
  const [word, setWord] = useState<{ busy: boolean; error: ApiError | null }>({ busy: false, error: null });
  const set = (p: Partial<DocTemplate>) => onChange({ ...t, ...p }), sec = t.sections[picked], setSec = (p: Partial<Section>) => set({ sections: t.sections.map((s, i) => (i === picked ? { ...s, ...p } : s)) });
  const shift = (from: number, to: number) => { if (to < 0 || to >= t.sections.length || from === to) return; set({ sections: moved(t.sections, from, to) }); setPicked(to); };
  const [w0, h0] = SIZES[t.page.size], [pw, ph] = t.page.orientation === "landscape" ? [h0, w0] : [w0, h0], bad = templateProblems(t), edit = !readOnly;
  const name = (k: string) => t.header.labels[k] || (k === "edition" ? t.edition_label : headerFields[k]) || k;
  const sample: Record<string, string> = { company: me.tenant.name, site: "Site", address: "Address of the site", department: "Department", title: "Title of the document", number: "SOP-0001", edition: "001", effective: "01 Jan 2027", review: "01 Jan 2029", supersedes: "000", page: "1 of 5", type: "SOP", template: t.name };
  const toWord = async () => {
    setWord({ busy: true, error: null });
    try { const url = URL.createObjectURL(new Blob([await api.bytes("/api/v1/sop/template-preview", { content: t, word: true })], { type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" })); const a = document.createElement("a"); a.href = url; a.download = "template-preview.docx"; a.click(); window.setTimeout(() => URL.revokeObjectURL(url), 10_000); setWord({ busy: false, error: null }); }
    catch (e) { setWord({ busy: false, error: e as ApiError }); }
  };
  const signatures = t.signature_rows.length > 0 && <table className="sheet-table sign-table"><tbody><tr>{t.signature_rows.map((r, i) => <th key={i} scope="col">{r.label || "Signature"}</th>)}</tr><tr>{t.signature_rows.map((_, i) => <td key={i}>Name<br />Signature<br />Date</td>)}</tr></tbody></table>;
  const pick = (k: typeof tab) => (edit ? { onClick: () => setTab(k), className: "pickable" } : {});
  return <div className={`designer${edit ? "" : " only-read"}`}>
    <div className="sheets"><div className={`sheet doc-sheet ${t.font.family}`} style={{ aspectRatio: `${pw} / ${ph}`, padding: `${t.page.top / pw * 100}% ${t.page.right / pw * 100}% ${t.page.bottom / pw * 100}% ${t.page.left / pw * 100}%`, lineHeight: t.font.line_spacing, maxWidth: t.page.orientation === "portrait" ? 800 : 1100 }} aria-label="The page">
        <div {...pick("header")}><div className="doc-head">{t.header.logo === "left" && <span className="sheet-logo">Logo</span>}<dl style={{ gridTemplateColumns: `repeat(${t.header.per_row}, 1fr)` }}>{t.header.fields.map((k) => <div key={k}><dt>{name(k)}</dt><dd>{sample[k]}</dd></div>)}</dl>{t.header.logo === "right" && <span className="sheet-logo">Logo</span>}</div></div>
        {t.signatures_at === "first_page" && <div {...pick("signatures")}>{signatures}</div>}
        <ol className="doc-sections">{t.sections.map((s, i) => <li key={i} draggable={edit} className={[i === picked && edit && tab === "section" ? "picked" : "", over === i && drag !== null ? "drop-here" : ""].join(" ").trim() || undefined}
            onDragStart={(e) => { setDrag(i); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", s.title); }} onDragOver={(e) => { if (drag !== null) { e.preventDefault(); setOver(i); } }} onDragEnd={() => { setDrag(null); setOver(null); }} onDrop={(e) => { e.preventDefault(); if (drag !== null) shift(drag, i); setDrag(null); setOver(null); }}>
          {s.page_break_before && <span className="page-break">new page</span>}
          {edit ? <button type="button" aria-pressed={i === picked} style={{ fontSize: `${t.font.heading_size / 10}em` }} onClick={() => { setPicked(i); setTab("section"); }} onKeyDown={(e) => { if (e.altKey && e.key === "ArrowUp") { e.preventDefault(); shift(i, i - 1); } if (e.altKey && e.key === "ArrowDown") { e.preventDefault(); shift(i, i + 1); } }}>{roman(i + 1, t)}{s.title || "No title"}</button>
            : <strong style={{ fontSize: `${t.font.heading_size / 10}em` }}>{roman(i + 1, t)}{s.title}</strong>}{!s.required && <span className="hint"> may be left out</span>}
          {s.kind === "table" ? <table className={`sheet-table borders-${s.table?.borders ?? "all"}${s.table?.header_shade === false ? " plain" : ""}`}><thead><tr>{(s.table?.columns ?? []).map((c, j) => <th key={j} scope="col">{c}</th>)}</tr></thead><tbody><tr>{(s.table?.columns ?? []).map((_, j) => <td key={j} />)}</tr></tbody></table>
            : <p>{s.guidance || (s.kind === "text" ? "…" : KINDS[s.kind])}</p>}</li>)}</ol>
        {t.signatures_at === "end" && <div {...pick("signatures")}>{signatures}</div>}{t.end_line && <p className="end-line">{t.end_line}</p>}
        <div className="sheet-foot"><small>{t.footer.fields.map((k) => (k === "text" ? t.footer.text : footerFields[k])).filter(Boolean).join("  ·  ")}</small></div></div>
      {edit && <p className="hint">Click a section to change it. Drag it to move it, or press Alt with the arrow keys.</p>}
      <PdfPreview label="Show the real PDF" make={() => api.bytes("/api/v1/sop/template-preview", { content: t, word: false })} /><div className="action-row"><Button icon="download" busy={word.busy} onClick={() => void toWord()}>The same page in Word</Button></div><ErrorBanner error={word.error} /></div>
    {edit && <aside className="designer-panel">{(bad.length > 0 || Object.keys(errors).length > 0) && <Banner tone="warning"><ul>{[...bad, ...Object.entries(errors).map(([k, m]) => `${k.replaceAll(".", " ")}: ${m}`)].slice(0, 6).map((x) => <li key={x}>{x}</li>)}</ul></Banner>}
      <div className="inline-form"><SelectField label="Start again from a ready-made layout" value={layout} options={[{ value: "", label: "Choose one" }, ...Object.entries(layouts).map(([v, l]) => ({ value: v, label: l.name }))]} onChange={setLayout} /><Button disabled={!layout} onClick={() => { onChange({ ...layouts[layout], name: t.name, description: t.description, department_ids: t.department_ids }); setLayout(""); setPicked(0); }}>Use it</Button></div>
      <div className="tabs" role="tablist" aria-label="What to change">{([["section", "Sections"], ["header", "Header and footer"], ["page", "Page"], ["signatures", "Signatures"], ["use", "Use"]] as const).map(([k, x]) => <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{x}</button>)}</div>
      {tab === "section" && <><Button icon="plus" onClick={() => { set({ sections: [...t.sections, { title: "", kind: "text", required: true, guidance: "", page_break_before: false, table: null }] }); setPicked(t.sections.length); }}>Add a section</Button>{sec && <div key={picked}>
        <TextField label="Title" value={sec.title} maxLength={120} onChange={(v) => setSec({ title: v })} /><SelectField label="What stands in it" value={sec.kind} options={opts(KINDS)} onChange={(v) => setSec({ kind: v as SectionKind, table: v === "table" ? sec.table ?? { columns: ["Column 1", "Column 2"], rows: 3, borders: "all", header_shade: true } : null })} />
        {sec.kind === "table" && sec.table && <><TextArea label="Columns, one on each line" value={sec.table.columns.join("\n")} onChange={(v) => setSec({ table: { ...sec.table!, columns: v.split("\n").slice(0, 12) } })} onBlur={() => setSec({ table: { ...sec.table!, columns: sec.table!.columns.map((c) => c.trim()).filter(Boolean) } })} />
          <div className="two-col"><TextField label="Lines to start with" type="number" min={1} max={40} value={String(sec.table.rows)} onChange={(v) => setSec({ table: { ...sec.table!, rows: Number(v) || 1 } })} /><SelectField label="Borders" value={sec.table.borders} options={opts({ all: "All", horizontal: "Lines only", none: "None" })} onChange={(v) => setSec({ table: { ...sec.table!, borders: v as "all" } })} /></div><Checkbox label="Shade the heading" checked={sec.table.header_shade} onChange={(v) => setSec({ table: { ...sec.table!, header_shade: v } })} /></>}
        <TextArea label="Guidance for the author" hint="Shown while writing. It is not printed in a document." value={sec.guidance} maxLength={1000} onChange={(v) => setSec({ guidance: v })} /><Checkbox label="Must be written" checked={sec.required} onChange={(v) => setSec({ required: v })} /><Checkbox label="Starts on a new page" checked={sec.page_break_before} onChange={(v) => setSec({ page_break_before: v })} />
        <div className="move-row"><Button aria-label="Move the section up" disabled={picked === 0} onClick={() => shift(picked, picked - 1)}>↑</Button><Button aria-label="Move the section down" disabled={picked === t.sections.length - 1} onClick={() => shift(picked, picked + 1)}>↓</Button>{t.sections.length > 1 && <Button variant="danger" onClick={() => { set({ sections: t.sections.filter((_, i) => i !== picked) }); setPicked(Math.max(0, picked - 1)); }}>Take it out</Button>}</div></div>}
        <SelectField label="Numbering" value={t.numbering} options={opts({ decimal: "1  1.1  1.1.1", decimal_dot: "1.  1.1.  1.1.1.", letter: "A.  A.1", none: "None" })} onChange={(v) => set({ numbering: v as "decimal" })} /><SelectField label="Bullets" value={t.bullets} options={opts({ disc: "• Dot", dash: "– Dash", square: "▪ Square" })} onChange={(v) => set({ bullets: v as "disc" })} /><Checkbox label="An author may add sections" checked={t.extra_sections} onChange={(v) => set({ extra_sections: v })} /></>}
      {tab === "header" && <><FieldOrder value={t.header.fields} all={headerFields} needed={["number", "title", "page"]} labels={t.header.labels} onLabels={(labels) => set({ header: { ...t.header, labels } })} onChange={(f) => set({ header: { ...t.header, fields: f } })} />
        <div className="two-col"><SelectField label="Fields in a row" value={String(t.header.per_row)} options={["1", "2", "3", "4"].map((v) => ({ value: v, label: v }))} onChange={(v) => set({ header: { ...t.header, per_row: Number(v) } })} /><SelectField label="Logo" value={t.header.logo} options={opts({ left: "Left", right: "Right", none: "None" })} onChange={(v) => set({ header: { ...t.header, logo: v as "left" } })} /></div>
        <TextField label="Word for an edition" value={t.edition_label} maxLength={30} onChange={(v) => set({ edition_label: v })} /><h3>Footer</h3><FieldOrder value={t.footer.fields} all={footerFields} needed={[]} onChange={(f) => set({ footer: { ...t.footer, fields: f } })} /><TextField label="Words in the footer" value={t.footer.text} maxLength={300} onChange={(v) => set({ footer: { ...t.footer, text: v } })} /><TextField label="Line at the end of the document" value={t.end_line} maxLength={80} onChange={(v) => set({ end_line: v })} /></>}
      {tab === "page" && <div className="two-col"><SelectField label="Paper" value={t.page.size} options={["A4", "A5", "A3", "Letter"].map((v) => ({ value: v, label: v }))} onChange={(v) => set({ page: { ...t.page, size: v as "A4" } })} /><SelectField label="Direction" value={t.page.orientation} options={opts({ portrait: "Portrait", landscape: "Landscape" })} onChange={(v) => set({ page: { ...t.page, orientation: v as "portrait" } })} />
        {(["top", "right", "bottom", "left"] as const).map((k) => <TextField key={k} label={`Margin ${k} (mm)`} type="number" min={5} max={k === "left" ? 60 : 50} value={String(t.page[k])} error={errors[`page.${k}`]} onChange={(v) => set({ page: { ...t.page, [k]: Number(v) } })} />)}
        <SelectField label="Letters" value={t.font.family} options={opts({ sans: "Without serifs", serif: "With serifs" })} onChange={(v) => set({ font: { ...t.font, family: v as "sans" } })} /><TextField label="Size of the text" type="number" min={8} max={14} step={0.5} value={String(t.font.size)} error={errors["font.size"]} onChange={(v) => set({ font: { ...t.font, size: Number(v) } })} /><TextField label="Size of the headings" type="number" min={9} max={20} step={0.5} value={String(t.font.heading_size)} error={errors["font.heading_size"]} onChange={(v) => set({ font: { ...t.font, heading_size: Number(v) } })} /><TextField label="Space between lines" type="number" min={1} max={2} step={0.05} value={String(t.font.line_spacing)} error={errors["font.line_spacing"]} onChange={(v) => set({ font: { ...t.font, line_spacing: Number(v) } })} /></div>}
      {tab === "signatures" && <><SelectField label="Where they stand" value={t.signatures_at} options={opts({ first_page: "On the first page", end: "At the end" })} onChange={(v) => set({ signatures_at: v as "end" })} />{t.signature_rows.map((r, i) => <div key={i} className="edit-row"><TextField label={`Words of signature ${i + 1}`} value={r.label} maxLength={60} onChange={(v) => set({ signature_rows: t.signature_rows.map((x, j) => (j === i ? { ...x, label: v } : x)) })} />
          <SelectField label="Whose signature" value={String(r.step)} options={[{ value: "0", label: "The author" }, ...[1, 2, 3, 4, 5, 6, 7, 8].map((n) => ({ value: String(n), label: `Step ${n} of the approval chain` }))]} onChange={(v) => set({ signature_rows: t.signature_rows.map((x, j) => (j === i ? { ...x, step: Number(v) } : x)) })} /><Button variant="ghost" onClick={() => set({ signature_rows: t.signature_rows.filter((_, j) => j !== i) })}>Take out</Button></div>)}
        {t.signature_rows.length < 9 && <Button icon="plus" onClick={() => set({ signature_rows: [...t.signature_rows, { label: "Reviewed by", step: Math.min(8, t.signature_rows.length) }] })}>Add a signature</Button>}</>}
      {tab === "use" && <><TextField label="Name of the template" value={t.name} error={errors.name} maxLength={120} onChange={(v) => set({ name: v })} /><TextArea label="Description" value={t.description} maxLength={400} onChange={(v) => set({ description: v })} /><Choices label="Document types" value={t.doc_types} options={[...typeOptions, { value: "report", label: "Report" }].filter((o, i, a) => a.findIndex((x) => x.value === o.value) === i)} onChange={(v) => set({ doc_types: v })} />
        <Choices label="Departments" none="All departments." value={t.department_ids} options={(departments.data ?? []).map((d) => ({ value: d.id, label: d.name }))} onChange={(v) => set({ department_ids: v })} /></>}</aside>}</div>;
}

function FieldOrder({ value, all, needed, onChange, labels, onLabels }: { value: string[]; all: Record<string, string>; needed: string[]; onChange: (v: string[]) => void; labels?: Record<string, string>; onLabels?: (l: Record<string, string>) => void }) {
  return <><ol className="order-list">{value.map((k, i) => <li key={k}>{labels && onLabels ? <input aria-label={`Words for ${all[k]}`} placeholder={all[k]} maxLength={60} value={labels[k] ?? ""} onChange={(e) => { const { [k]: _o, ...rest } = labels; onLabels(e.target.value ? { ...rest, [k]: e.target.value } : rest); }} /> : <span>{all[k]}</span>}
      <button type="button" className="icon-btn" aria-label={`Move ${all[k]} up`} disabled={i === 0} onClick={() => onChange(moved(value, i, i - 1))}><Icon name="up" size={16} /></button><button type="button" className="icon-btn" aria-label={`Move ${all[k]} down`} disabled={i === value.length - 1} onClick={() => onChange(moved(value, i, i + 1))}><Icon name="down" size={16} /></button>
      <button type="button" className="icon-btn" aria-label={`Take ${all[k]} out`} disabled={needed.includes(k)} onClick={() => onChange(value.filter((x) => x !== k))}><Icon name="close" size={16} /></button></li>)}</ol>
    {Object.keys(all).filter((k) => !value.includes(k)).map((k) => <Button key={k} variant="ghost" icon="plus" onClick={() => onChange([...value, k])}>{all[k]}</Button>)}</>;
}
