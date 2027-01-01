// The designer of a logbook page: the page itself is on the screen, and its columns, fields and signature areas are
// changed on it. Everything the mouse does (drag a column, pull its edge) can also be done from the panel beside it.
import { useRef, useState } from "react";
import type { Column } from "../api/types";
import { CALC_OPS, calcText } from "../lib/calc";
import { FIELDS, NEEDED, ROW_NO, SIGN, type Format, type Identity, type Layout, layoutOf, linesThatFit, pageSize, problems, sheets, slug, widths } from "../lib/paper";
import { Icon } from "./icons";
import { PdfPreview } from "./PdfPreview";
import { Banner, Button, Checkbox, SelectField, TextArea, TextField } from "./ui";

const KINDS = [["text", "Text"], ["number", "Number"], ["date", "Date"], ["time", "Time"], ["select", "Choice from a list"], ["boolean", "Yes or no"], ["calc", "Calculated"]].map(([value, label]) => ({ value, label }));
const num = (v: string) => (v === "" ? undefined : Number(v));
const move = <T,>(a: T[], from: number, to: number) => { const b = [...a]; const [x] = b.splice(from, 1); b.splice(to, 0, x); return b; };

export function limits(c: Column): string {
  const r = c.min !== undefined && c.max !== undefined ? `${c.min}–${c.max}` : c.min !== undefined ? `≥ ${c.min}` : c.max !== undefined ? `≤ ${c.max}` : "";
  return [r, c.unit].filter(Boolean).join(" ");
}

export function PaperEditor({ value, onChange, identity, original, preview, readOnly, formatNo }: {
  value: Format; onChange?: (f: Format) => void; identity?: Identity; original?: Format; preview?: (f: Format) => Promise<ArrayBuffer>; readOnly?: boolean; formatNo?: string;
}) {
  const [tab, setTab] = useState<"column" | "header" | "page" | "words">("column");
  const [picked, setPicked] = useState(0);
  const [removed, setRemoved] = useState<Column[]>([]);
  const [dragging, setDragging] = useState<number | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const table = useRef<HTMLTableElement>(null);
  const edit = !readOnly && !!onChange;
  const l = layoutOf(value);
  const set = (p: Partial<Format>) => onChange?.({ ...value, ...p });
  const lay = (p: Partial<Layout>) => set({ layout: { ...l, ...p } });
  const cols = value.columns;
  const col = cols[picked];
  const setCol = (p: Partial<Column>) => set({ columns: cols.map((c, i) => (i === picked ? { ...c, ...p } : c)) });
  const gone = [...(original?.columns ?? []).filter((c) => !cols.some((x) => x.key === c.key)), ...removed.filter((c) => !cols.some((x) => x.key === c.key) && !original?.columns.some((x) => x.key === c.key))];
  const add = () => { const key = slug("column", cols.map((c) => c.key)); set({ columns: [...cols, { key, label: "", type: "text", required: false, critical: false }] }); setPicked(cols.length); setTab("column"); };
  const take = (i: number) => { setRemoved((r) => [...r.filter((c) => c.key !== cols[i].key), cols[i]]); const { [cols[i].key]: _w, ...rest } = l.widths; onChange?.({ ...value, columns: cols.filter((_, j) => j !== i), layout: { ...l, widths: rest, break_after: l.break_after === cols[i].key ? null : l.break_after } }); setPicked(Math.max(0, i - 1)); };
  const shift = (from: number, to: number) => { if (to < 0 || to >= cols.length || from === to) return; set({ columns: move(cols, from, to) }); setPicked(to); };
  const parts = sheets(l, cols);
  const [pw, ph] = pageSize(l);
  const bad = problems(value);
  const co = identity?.company, name = (co?.print_name === "trading" && co?.trading_name) || co?.legal_name || "Company name";
  const address = identity?.site?.address || co?.registered_address || "Registered address";
  const label = (k: string) => FIELDS[k] ?? value.header.find((h) => h.key === k)?.label ?? k;
  const shown = l.header_fields.filter((k) => FIELDS[k] || value.header.some((h) => h.key === k));
  const fields = [...shown, ...value.header.map((h) => h.key).filter((k) => !shown.includes(k))];

  const pull = (e: React.PointerEvent, c: Column, start: number) => {
    e.preventDefault(); e.stopPropagation();
    const x = e.clientX, mm = (pw - 2 * l.margin) / (table.current?.getBoundingClientRect().width || 1);
    const to = (ev: PointerEvent) => lay({ widths: { ...l.widths, [c.key]: Math.max(10, Math.round(start + (ev.clientX - x) * mm)) } });
    const end = () => { window.removeEventListener("pointermove", to); window.removeEventListener("pointerup", end); };
    window.addEventListener("pointermove", to); window.addEventListener("pointerup", end);
  };

  const page = (part: Column[], n: number) => {
    const last = n === parts.length - 1, w = widths(l, part, last), total = pw - 2 * l.margin;
    const offset = n === 0 ? 0 : parts[0].length;
    return (
      <div key={n} className="sheet" style={{ aspectRatio: `${pw} / ${ph}`, padding: `${(l.margin / pw) * 100}%` }} aria-label={parts.length > 1 ? `Sheet ${n + 1} of ${parts.length}` : "Page"}>
        <div className="sheet-head">
          {l.show_logo && <span className="sheet-logo" aria-hidden="true">Logo</span>}
          <div><strong>{name}</strong><span>{address}</span><span>{[identity?.site?.name, identity?.department?.name].filter(Boolean).join(" · ")}</span></div>
          <div className="sheet-no"><span>Format no.</span><strong>{formatNo || "given at approval"}</strong></div>
        </div>
        <p className="sheet-title">{value.name || "Untitled logbook"}{parts.length > 1 && ` (sheet ${n + 1})`}</p>
        <dl className="sheet-fields" style={{ gridTemplateColumns: `repeat(${l.per_row}, 1fr)` }}>{fields.map((k) => <div key={k}><dt>{label(k)}</dt><dd /></div>)}</dl>
        <table ref={n === 0 ? table : undefined} className="sheet-table" style={{ fontSize: `${l.font_size / 8 * 0.72}em` }}>
          <colgroup><col style={{ width: `${ROW_NO / total * 100}%` }} />{w.map((x, i) => <col key={part[i].key} style={{ width: `${Math.max(x, 2) / total * 100}%` }} />)}
            {last && l.entered_by && <col style={{ width: `${SIGN / total * 100}%` }} />}{last && l.verified_by && <col style={{ width: `${SIGN / total * 100}%` }} />}</colgroup>
          <thead><tr><th scope="col">No.</th>
            {part.map((c, j) => { const i = offset + j; return (
              <th key={c.key} scope="col" className={[i === picked && edit ? "picked" : "", over === i && dragging !== null ? "drop-here" : "", w[j] < 10 ? "too-narrow" : ""].join(" ").trim() || undefined}
                  draggable={edit} onDragStart={(e) => { setDragging(i); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", c.key); }}
                  onDragOver={(e) => { if (dragging !== null) { e.preventDefault(); setOver(i); } }} onDragEnd={() => { setDragging(null); setOver(null); }}
                  onDrop={(e) => { e.preventDefault(); if (dragging !== null) shift(dragging, i); setDragging(null); setOver(null); }}>
                {edit ? <button type="button" aria-pressed={i === picked} onClick={() => { setPicked(i); setTab("column"); }}
                                onKeyDown={(e) => { if (e.altKey && e.key === "ArrowLeft") { e.preventDefault(); shift(i, i - 1); } if (e.altKey && e.key === "ArrowRight") { e.preventDefault(); shift(i, i + 1); } }}>{c.label || "No name"}</button> : c.label}
                {limits(c) && <small>{limits(c)}</small>}{c.type === "calc" && <small>{calcText(c, cols)}</small>}
                {edit && <span className="edge" aria-hidden="true" onPointerDown={(e) => pull(e, c, w[j])} draggable={false} />}
              </th>); })}
            {last && l.entered_by && <th scope="col">Entered by</th>}{last && l.verified_by && <th scope="col">Verified by</th>}</tr></thead>
          <tbody>{Array.from({ length: 5 }, (_, r) => <tr key={r}><td>{r + 1}</td>{part.map((c) => <td key={c.key} />)}{last && l.entered_by && <td />}{last && l.verified_by && <td />}</tr>)}</tbody>
        </table>
        <p className="sheet-more">{l.rows || linesThatFit(l)} lines on the page</p>
        <div className="sheet-foot">{l.signature_areas.map((a, i) => <span key={i} className="sheet-sign">{a.label || "Signature"}</span>)}<small>{l.footer_text}</small></div>
      </div>);
  };

  return (
    <div className={`paper-editor${edit ? "" : " only-read"}`}>
      <div className="sheets">{parts.map(page)}
        {edit && <p className="hint">Click a column to change it. Drag it to move it (or Alt with the arrow keys), and pull its right edge to change its width.</p>}
        {preview && <PdfPreview make={() => preview(value)} />}
      </div>
      {edit && <aside className="paper-panel">
        {bad.length > 0 && <Banner tone="warning"><ul>{bad.slice(0, 4).map((x) => <li key={x}>{x}</li>)}</ul></Banner>}
        <div className="action-row"><Button icon="plus" onClick={add}>Add a column</Button></div>
        {gone.length > 0 && <div className="gone"><strong>Taken out</strong>{gone.map((c) => <Button key={c.key} variant="ghost" icon="returned" onClick={() => {
          const at = Math.min(original ? Math.max(0, original.columns.findIndex((x) => x.key === c.key)) : cols.length, cols.length); set({ columns: [...cols.slice(0, at), c, ...cols.slice(at)] }); setPicked(at); }}>Put back {c.label || "the column"}</Button>)}</div>}
        <div className="tabs" role="tablist" aria-label="What to change">{([["column", "Column"], ["header", "Header"], ["page", "Page"], ["words", "Title and words"]] as const).map(([k, t]) =>
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{t}</button>)}</div>
        {tab === "column" && (col ? <div key={picked}>
          <TextField label="Name of the column" value={col.label} onChange={(v) => setCol({ label: v })} maxLength={80} />
          <SelectField label="What is written in it" value={col.type} options={KINDS} onChange={(v) => setCol(v === "calc" ? { type: "calc", calc: col.calc ?? { op: "difference" } } : { type: v as Column["type"] })} />
          {(col.type === "number" || col.type === "calc") && <div className="two-col"><TextField label="Unit" value={col.unit ?? ""} onChange={(v) => setCol({ unit: v || undefined })} />
            <TextField label="Decimals" type="number" min={0} max={6} value={col.decimals?.toString() ?? ""} onChange={(v) => setCol({ decimals: num(v) })} />
            <TextField label="Lower limit" type="number" step="any" value={col.min?.toString() ?? ""} onChange={(v) => setCol({ min: num(v) })} />
            <TextField label="Upper limit" type="number" step="any" value={col.max?.toString() ?? ""} onChange={(v) => setCol({ max: num(v) })} /></div>}
          {col.type === "select" && <TextArea label="Choices, one on each line" value={(col.options ?? []).join("\n")} onChange={(v) => setCol({ options: v.split("\n").map((x) => x.trimStart()).filter((x, i, a) => x || i === a.length - 1) })}
                                              onBlur={() => setCol({ options: (col.options ?? []).map((x) => x.trim()).filter(Boolean) })} />}
          {col.type === "calc" && <Calculation col={col} cols={cols} onChange={(calc) => setCol({ calc })} />}
          {col.type !== "calc" && <Checkbox label="Must be filled in" checked={!!col.required} onChange={(v) => setCol({ required: v })} />}
          <Checkbox label="Checked by a second person" checked={!!col.critical} onChange={(v) => setCol({ critical: v })} />
          <div className="two-col"><TextField label="Width in mm" type="number" min={10} max={300} value={l.widths[col.key]?.toString() ?? ""} placeholder="shared" onChange={(v) => { const { [col.key]: _o, ...rest } = l.widths; lay({ widths: num(v) ? { ...rest, [col.key]: Number(v) } : rest }); }} />
            <div className="move-row"><Button aria-label="Move the column to the left" disabled={picked === 0} onClick={() => shift(picked, picked - 1)}>←</Button><Button aria-label="Move the column to the right" disabled={picked === cols.length - 1} onClick={() => shift(picked, picked + 1)}>→</Button></div></div>
          <Checkbox label="The columns after this one go on a second sheet" checked={l.break_after === col.key} onChange={(v) => lay({ break_after: v ? col.key : null })} />
          {cols.length > 1 && <Button variant="danger" onClick={() => take(picked)}>Take the column out</Button>}
        </div> : <p className="hint">Add a column to begin.</p>)}
        {tab === "header" && <div>
          <p className="hint">These fields identify every page. Logbook, book and page number always stay, so that a loose page can be put back.</p>
          <ol className="order-list">{fields.map((k, i) => { const own = value.header.findIndex((h) => h.key === k); return (
            <li key={k}>{own >= 0 ? <input aria-label={`Name of field ${i + 1}`} value={value.header[own].label} onChange={(e) => set({ header: value.header.map((h, j) => (j === own ? { ...h, label: e.target.value } : h)) })} /> : <span>{FIELDS[k]}</span>}
              <button type="button" className="icon-btn" aria-label={`Move ${label(k)} up`} disabled={i === 0} onClick={() => lay({ header_fields: move(fields, i, i - 1) })}><Icon name="up" size={16} /></button>
              <button type="button" className="icon-btn" aria-label={`Move ${label(k)} down`} disabled={i === fields.length - 1} onClick={() => lay({ header_fields: move(fields, i, i + 1) })}><Icon name="down" size={16} /></button>
              <button type="button" className="icon-btn" aria-label={`Take ${label(k)} out`} disabled={NEEDED.includes(k)}
                      onClick={() => onChange?.({ ...value, header: value.header.filter((h) => h.key !== k), layout: { ...l, header_fields: fields.filter((x) => x !== k) } })}><Icon name="close" size={16} /></button></li>); })}</ol>
          {Object.keys(FIELDS).filter((k) => !fields.includes(k)).map((k) => <Button key={k} variant="ghost" icon="plus" onClick={() => lay({ header_fields: [...fields, k] })}>{FIELDS[k]}</Button>)}
          <Button icon="plus" onClick={() => { const key = slug("field", [...Object.keys(FIELDS), ...value.header.map((h) => h.key)]); onChange?.({ ...value, header: [...value.header, { key, label: "New field" }], layout: { ...l, header_fields: [...fields, key] } }); }}>A field of your own</Button>
          <SelectField label="Fields in a row" value={String(l.per_row)} options={["2", "3", "4"].map((v) => ({ value: v, label: v }))} onChange={(v) => lay({ per_row: Number(v) })} />
          <Checkbox label="Show the company logo" checked={l.show_logo} onChange={(v) => lay({ show_logo: v })} />
        </div>}
        {tab === "page" && <div>
          <div className="two-col"><SelectField label="Paper" value={l.size} options={["A4", "A3", "A5", "Letter"].map((v) => ({ value: v, label: v }))} onChange={(v) => lay({ size: v as Layout["size"] })} />
            <SelectField label="Direction" value={l.orientation} options={[{ value: "landscape", label: "Landscape" }, { value: "portrait", label: "Portrait" }]} onChange={(v) => lay({ orientation: v as Layout["orientation"] })} />
            <TextField label="Margin in mm" type="number" min={8} max={30} value={String(l.margin)} onChange={(v) => lay({ margin: Number(v) })} />
            <TextField label="Height of a line in mm" type="number" min={6} max={30} value={String(l.row_height)} onChange={(v) => lay({ row_height: Number(v), rows: 0 })} />
            <TextField label="Lines on a page" type="number" min={1} max={60} value={l.rows ? String(l.rows) : ""} placeholder={`${linesThatFit(l)} fit`} onChange={(v) => lay({ rows: Number(v) || 0 })} />
            <TextField label="Size of the letters" type="number" min={6.5} max={12} step={0.5} value={String(l.font_size)} onChange={(v) => lay({ font_size: Number(v) })} /></div>
          <Checkbox label="A column for who made the entry" checked={l.entered_by} onChange={(v) => lay({ entered_by: v })} />
          <Checkbox label="A column for who checked it" checked={l.verified_by} onChange={(v) => lay({ verified_by: v })} />
          <h3>Signatures at the foot of the page</h3>
          {l.signature_areas.map((a, i) => <div key={i} className="inline-form"><TextField label={`Signature ${i + 1}`} value={a.label} onChange={(v) => lay({ signature_areas: l.signature_areas.map((x, j) => (j === i ? { label: v } : x)) })} />
            <Button variant="ghost" onClick={() => lay({ signature_areas: l.signature_areas.filter((_, j) => j !== i) })}>Take out</Button></div>)}
          {l.signature_areas.length < 4 && <Button icon="plus" onClick={() => lay({ signature_areas: [...l.signature_areas, { label: "Reviewed by" }], rows: 0 })}>Add a signature</Button>}
          <TextField label="Words in the footer" value={l.footer_text} maxLength={200} onChange={(v) => lay({ footer_text: v })} />
          <Checkbox label="Compare scanned pages with this format" hint="A page that does not fit is set aside for a person." checked={l.verify_scans} onChange={(v) => lay({ verify_scans: v })} />
        </div>}
        {tab === "words" && <div>
          <TextField label="Title" value={value.name} maxLength={160} onChange={(v) => set({ name: v })} />
          <TextArea label="Purpose" value={value.purpose} maxLength={2000} onChange={(v) => set({ purpose: v })} />
          <TextArea label="Instructions for the person who fills it in" rows={6} value={value.instructions} maxLength={8000} onChange={(v) => set({ instructions: v })} />
          <Checkbox label="Print the instructions before the first page" checked={l.print_instructions} onChange={(v) => lay({ print_instructions: v })} />
        </div>}
      </aside>}
    </div>
  );
}

function Calculation({ col, cols, onChange }: { col: Column; cols: Column[]; onChange: (c: NonNullable<Column["calc"]>) => void }) {
  const c = col.calc ?? { op: "difference" as const };
  const from = cols.filter((x) => x.key !== col.key && x.type === (c.op === "duration" ? "time" : "number"));
  const options = [{ value: "", label: "Choose a column" }, ...from.map((x) => ({ value: x.key, label: x.label || x.key }))];
  const [a, b] = c.op === "duration" ? (["from", "to"] as const) : (["a", "b"] as const);
  return <>
    <SelectField label="Calculation" value={c.op} options={CALC_OPS} onChange={(op) => onChange({ op: op as typeof c.op })} />
    {c.op === "duration" || c.op === "difference" ? <><SelectField label={c.op === "duration" ? "Start" : "From"} value={c[a] ?? ""} options={options} onChange={(v) => onChange({ ...c, [a]: v })} />
      <SelectField label={c.op === "duration" ? "End" : "Take away"} value={c[b] ?? ""} options={options} onChange={(v) => onChange({ ...c, [b]: v })} /></>
      : from.map((x) => <Checkbox key={x.key} label={x.label} checked={(c.of ?? []).includes(x.key)} onChange={(on) => onChange({ ...c, of: on ? [...(c.of ?? []), x.key] : (c.of ?? []).filter((k) => k !== x.key) })} />)}
  </>;
}

const WORD: Record<string, string> = { added: "Added", removed: "Taken out", changed: "Changed", order: "New order" };
export type Change = { what: string; change: string; name: string; detail: string };
/** What is different, line by line: the same list for the library, an adaptation and a new version of a format. */
export function ChangeList({ changes, none = "Nothing is different." }: { changes: Change[]; none?: string }) {
  if (!changes.length) return <p className="hint">{none}</p>;
  return <ul className="change-list">{changes.map((c, i) => <li key={i} className={`change-${c.change}`}><strong>{WORD[c.change] ?? c.change}</strong> {c.what.toLowerCase()} {c.name && <em>{c.name}</em>}{c.detail && <span> {c.detail}</span>}</li>)}</ul>;
}
