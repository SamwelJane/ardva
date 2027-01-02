// Makes the label file of one or more codes. What the server answers is the file: this page does not know whether a printer
// printed it, and says so. Labels that were made before need a reason.
import { useEffect, useState } from "react";
import { ApiError, api, fileName } from "../api/client";
import { type Catalogue, CODES, type Layout, type Template } from "../lib/codes";
import { saveFile } from "../lib/downloads";
import { useApi } from "../lib/useApi";
import { Banner, Button, Checkbox, Dialog, ErrorBanner, SelectField, TextArea, TextField } from "./ui";

export type ToPrint = { id: string; record_id: string; kind: string; symbology: string; number: string };
const FORMATS = [{ value: "pdf", label: "PDF, for office and label printers" }, { value: "zpl", label: "ZPL, for Zebra and compatible printers" }, { value: "png", label: "PNG pictures" }, { value: "svg", label: "SVG, the codes alone for artwork" }];
const SIZES = [["100x50", "100 × 50 mm"], ["100x70", "100 × 70 mm"], ["70x40", "70 × 40 mm"], ["50x25", "50 × 25 mm"], ["100x150", "100 × 150 mm"]];

async function labels(body: unknown): Promise<void> {
  const r = await fetch(`${CODES}/labels`, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Ardva-Client": "web", Accept: "application/json, */*" }, body: JSON.stringify(body) })
    .catch(() => { throw new ApiError(0, { code: "unreachable", message: "The connection was lost before the file arrived. Look at the print history of the code before you try again." }); });
  if (!r.ok) { const d = await r.json().catch(() => null); throw new ApiError(r.status, d?.error ?? { code: "error", message: "The labels could not be made." }); }
  saveFile(await r.arrayBuffer(), fileName(r.headers.get("Content-Disposition")), r.headers.get("Content-Type") ?? "application/octet-stream");
}

/** serials: how many pack serial numbers still have no label; the dialog then makes pack labels. */
export function PrintLabels({ codes, catalogue, serials, onClose, onDone }: { codes: ToPrint[]; catalogue: Catalogue; serials?: number; onClose: () => void; onDone: () => void }) {
  const kind = catalogue.kinds.find((k) => k.code === codes[0].kind)!;
  const all = useApi<Template[]>(`${CODES}/templates`);
  const mine = (all.data ?? []).filter((t) => t.active && t.kind === kind.code);
  const [template, setTemplate] = useState(""), [size, setSize] = useState("100x50"), [dpi, setDpi] = useState("203"), [fields, setFields] = useState(kind.usual), [company, setCompany] = useState(true), [logo, setLogo] = useState(false);
  const [format, setFormat] = useState("pdf"), [copies, setCopies] = useState("1"), [sheet, setSheet] = useState(false), [count, setCount] = useState(String(Math.min(serials ?? 0, catalogue.labels_at_once)));
  const [reason, setReason] = useState(""), [again, setAgain] = useState(false), [busy, setBusy] = useState(""), [error, setError] = useState<ApiError | null>(null), [picture, setPicture] = useState(""), [done, setDone] = useState(0);
  const layout: Layout | null = template ? null : { width: Number(size.split("x")[0]), height: Number(size.split("x")[1]), dpi: Number(dpi), fields, show_company: company, show_logo: logo };
  const first = codes[0], key = JSON.stringify([template, layout]);
  useEffect(() => {
    let over = false;
    const t = window.setTimeout(async () => {
      try {
        const data = await api.bytes(`${CODES}/preview`, { kind: first.kind, record_id: first.record_id, symbology: first.symbology, template_id: template || null, layout });
        // as text in the address: the site allows pictures from itself and written out, not from blob addresses
        const url = await new Promise<string>((ok) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.readAsDataURL(new Blob([data], { type: "image/png" })); });
        if (!over) { setPicture(url); setError(null); }
      } catch (e) { if (!over) { setPicture(""); setError(e as ApiError); } }
    }, 300);
    return () => { over = true; window.clearTimeout(t); };
  }, [key]);
  const parts = Math.ceil(codes.length / catalogue.labels_at_once);
  const make = async () => {
    setError(null);
    for (let i = done; i < parts; i++) {
      setBusy(parts > 1 ? `Making file ${i + 1} of ${parts}…` : "Making the labels…");
      try {
        await labels({ code_ids: codes.slice(i * catalogue.labels_at_once, (i + 1) * catalogue.labels_at_once).map((c) => c.id), template_id: template || null, layout, format, copies: Number(copies) || 1,
          sheet: format === "pdf" && sheet, reason: reason.trim() || null, ...(serials !== undefined ? { serial_count: Number(count) } : {}) });
        setDone(i + 1);
      } catch (e) { const err = e as ApiError; if (err.code === "reason_required") setAgain(true); setError(err); setBusy(""); onDone(); return; }
    }
    setBusy(""); onDone();
  };
  const ready = done >= parts;
  return <Dialog open wide title={serials !== undefined ? `Pack labels for ${first.number}` : codes.length === 1 ? `Label for ${first.number}` : `${codes.length} labels`} onClose={onClose} footer={ready ? <Button variant="primary" onClick={onClose}>Close</Button>
    : <><Button onClick={onClose}>Cancel</Button><Button variant="primary" icon={busy ? undefined : "download"} disabled={Boolean(busy) || !picture || (again && reason.trim().length < 3)} onClick={() => void make()}>{busy || (done ? "Make the rest" : "Make the file")}</Button></>}>
    {ready ? <Banner tone="success"><strong>{parts === 1 ? "The file is saved." : `${parts} files are saved.`}</strong> Print it at its real size (100 %, without "fit to page"), and scan one printed label before you use them. Whether the printer printed it is not known here.</Banner> : <div className="print-split">
      <div>
        <ErrorBanner error={error} />
        {mine.length > 0 && <SelectField label="Template" value={template} onChange={setTemplate} options={[{ value: "", label: "No template" }, ...mine.map((t) => ({ value: t.id, label: `${t.name} (${Number(t.width_mm)} × ${Number(t.height_mm)} mm)` }))]} />}
        {!template && <><div className="form-grid">
          <SelectField label="Size" value={size} onChange={setSize} options={SIZES.map(([value, label]) => ({ value, label }))} />
          <SelectField label="Printer resolution" value={dpi} onChange={setDpi} options={catalogue.dpi.map((d) => ({ value: String(d), label: `${d} dpi` }))} hint="Stands on the printer or in its manual." /></div>
          <fieldset className="checks"><legend>On the label</legend>
            {kind.fields.map((f) => <Checkbox key={f.code} label={f.label} hint={f.changes ? "can change after printing" : undefined} checked={fields.includes(f.code)} onChange={(v) => setFields(v ? kind.fields.map((x) => x.code).filter((x) => x === f.code || fields.includes(x)) : fields.filter((x) => x !== f.code))} />)}
            <Checkbox label="Name of the company" checked={company} onChange={setCompany} /><Checkbox label="Logo" hint="from the company identity" checked={logo} onChange={setLogo} /></fieldset></>}
        <div className="form-grid">
          <SelectField label="File" value={format} onChange={setFormat} options={FORMATS} />
          {serials !== undefined && <TextField label="How many packs" type="number" min={1} max={Math.min(serials, catalogue.labels_at_once)} value={count} onChange={setCount} hint={`${serials} commissioned serial numbers have no label.`} />}
          {format !== "png" && format !== "svg" && <TextField label="Copies of each" type="number" min={1} max={100} value={copies} onChange={setCopies} />}</div>
        {format === "pdf" && <Checkbox label="Several on an A4 sheet" hint="with lines to cut along" checked={sheet} onChange={setSheet} />}
        {(again || reason) && <TextArea label="Why are they needed again?" value={reason} onChange={setReason} maxLength={500} hint="Kept with the print record, for example: damaged, lost, wrong size." />}
        {parts > 1 && <p className="hint">This makes {parts} files of up to {catalogue.labels_at_once} labels.{done > 0 && ` ${done} of them are saved.`}</p>}
      </div>
      <figure className="label-preview">{picture ? <img src={picture} alt="Preview of the label" /> : <p className="hint">{error ? "No preview" : "Making the preview…"}</p>}<figcaption className="hint">How it will look at the printer's resolution. The word Preview is not on the label.</figcaption></figure>
    </div>}
  </Dialog>;
}
