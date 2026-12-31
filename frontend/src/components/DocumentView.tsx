// The content of one document version, on the screen as on paper: its state in words above it and, when it is not the
// version in use, across it. Reading here does not print: the PDF button does, and only that is recorded as a print.
import { useEffect, useMemo, useRef, useState } from "react";
import { diffLines } from "../lib/diff";
import { docStatus } from "../lib/docStatus";
import { Icon } from "./icons";
import { PdfView } from "./PdfView";

export type Shown = { number: string; version_no: number; title: string; status: string; body: string; file_id?: string | null; file_name?: string | null;
  effective?: string | null; company: string };

type Block = { kind: "h1" | "h2" | "li" | "p"; text: string };
/** The same light marks as the PDF: "# " and "## " headings, "- " bullets, blank lines between paragraphs. A numbered
 *  line in capitals ("1 PURPOSE") is shown as a heading too; its words are not changed. */
export function blocks(body: string): Block[] {
  const out: Block[] = [];
  let para: string[] = [];
  const flush = () => { if (para.length) { out.push({ kind: "p", text: para.join("\n") }); para = []; } };
  for (const raw of body.split(/\r?\n/)) {
    const line = raw.trimEnd();
    if (!line.trim()) flush();
    else if (line.startsWith("## ")) { flush(); out.push({ kind: "h2", text: line.slice(3) }); }
    else if (line.startsWith("# ")) { flush(); out.push({ kind: "h1", text: line.slice(2) }); }
    else if (/^\d+(\.\d+)*\.?\s+[A-Z][A-Z0-9 ,/&()'-]{2,}$/.test(line)) { flush(); out.push({ kind: "h1", text: line }); }
    else if (line.trimStart().startsWith("- ")) { flush(); out.push({ kind: "li", text: line.trimStart().slice(2) }); }
    else para.push(line);
  }
  flush();
  return out;
}

export function DocumentBody({ body, file }: { body: string; file?: boolean }) {
  const parts = useMemo(() => blocks(body), [body]);
  return <div className="doc-body">{parts.length === 0 ? <p className="hint">{file ? "The content of this version is in the attached file." : "(content in the attached file)"}</p>
    : parts.map((b, i) => (b.kind === "h1" ? <h3 key={i} data-head={i}>{b.text}</h3> : b.kind === "h2" ? <h4 key={i} data-head={i}>{b.text}</h4>
      : <p key={i} className={b.kind === "li" ? "bullet" : undefined}>{b.text}</p>))}</div>;
}

const STAMP: Record<string, string> = { draft: "DRAFT - NOT FOR USE", in_review: "IN REVIEW - NOT FOR USE", in_approval: "IN APPROVAL - NOT FOR USE",
  approved: "NOT YET EFFECTIVE", released: "NOT YET EFFECTIVE", superseded: "SUPERSEDED", retired: "OBSOLETE" };
const ZOOMS = [75, 90, 100, 115, 130, 150, 200];

export function DocumentView({ doc, compare, onCompare, others = [] }: { doc: Shown; compare?: { version_no: number; body: string } | null;
  onCompare?: (n: number | null) => void; others?: number[] }) {
  const [zoom, setZoom] = useState(100);
  const [outline, setOutline] = useState(false);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(0);
  const [full, setFull] = useState(false);
  const box = useRef<HTMLElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const heads = useMemo(() => blocks(doc.body).flatMap((b, i) => (b.kind === "h1" || b.kind === "h2" ? [{ i, ...b }] : [])), [doc.body]);
  const name = (doc.file_name ?? "").toLowerCase();
  const url = doc.file_id ? `/api/v1/files/${doc.file_id}` : "";
  const isPdf = Boolean(url) && name.endsWith(".pdf"), isImage = Boolean(url) && /\.(png|jpe?g)$/.test(name);
  const st = docStatus(doc.status);
  const stamp = STAMP[doc.status];
  useEffect(() => {
    const on = () => setFull(document.fullscreenElement === box.current);
    document.addEventListener("fullscreenchange", on);
    return () => document.removeEventListener("fullscreenchange", on);
  }, []);
  useEffect(() => { setPage(1); scroller.current?.scrollTo(0, 0); }, [doc.number, doc.version_no]);
  const step = (d: 1 | -1) => setZoom(ZOOMS[Math.max(0, Math.min(ZOOMS.length - 1, ZOOMS.indexOf(zoom) + d))]);
  const jump = (i: number) => {
    const el = scroller.current?.querySelector(`[data-head="${i}"]`);
    if (el && scroller.current) scroller.current.scrollTop += el.getBoundingClientRect().top - scroller.current.getBoundingClientRect().top - 12;
  };
  return (
    <section className={`doc-view${full ? " full" : ""}`} ref={box} aria-label={`Content of ${doc.number} version ${doc.version_no}`}>
      <h2 className="sr-only">Content of version {doc.version_no}</h2>
      <div className="doc-tools" role="toolbar" aria-label="Reading tools">
        {heads.length > 1 && !compare && <button type="button" className="tool" aria-pressed={outline} onClick={() => setOutline(!outline)} title="Sections"><Icon name="outline" /><span>Sections</span></button>}
        {pages > 0 && <span className="tool-group"><button type="button" className="tool" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><Icon name="back" /></button>
          <span className="tool-text" role="status">Page {page} of {pages}</span>
          <button type="button" className="tool" aria-label="Next page" disabled={page >= pages} onClick={() => setPage(page + 1)}><Icon name="chevron" /></button></span>}
        <span className="spacer" />
        {onCompare && others.length > 0 && <label className="tool-select"><Icon name="compare" /><span>Compare</span>
          <select value={compare?.version_no ?? ""} onChange={(e) => onCompare(e.target.value ? Number(e.target.value) : null)} aria-label="Compare with another version">
            <option value="">Off</option>{others.map((n) => <option key={n} value={n}>with version {n}</option>)}</select></label>}
        <span className="tool-group"><button type="button" className="tool" aria-label="Smaller" disabled={zoom === ZOOMS[0]} onClick={() => step(-1)}><Icon name="zoomout" /></button>
          <span className="tool-text" aria-live="polite">{zoom}%</span>
          <button type="button" className="tool" aria-label="Larger" disabled={zoom === ZOOMS[ZOOMS.length - 1]} onClick={() => step(1)}><Icon name="zoomin" /></button></span>
        {document.fullscreenEnabled && <button type="button" className="tool" aria-pressed={full} aria-label={full ? "Leave full screen" : "Full screen"} title={full ? "Leave full screen" : "Full screen"}
          onClick={() => void (full ? document.exitFullscreen() : box.current?.requestFullscreen())}><Icon name="fullscreen" /></button>}
      </div>
      <div className={`doc-state state-${st.tone}`}><Icon name={st.icon} size={18} /><span><strong>Version {doc.version_no}: {st.text}.</strong> {st.meaning}</span></div>
      <div className="doc-area">
        {outline && !compare && <nav className="doc-outline" aria-label="Sections of the document"><ol>{heads.map((h) => (
          <li key={h.i} className={h.kind}><button type="button" onClick={() => jump(h.i)}>{h.text}</button></li>))}</ol></nav>}
        <div className="doc-scroll" ref={scroller} tabIndex={0} role="region" aria-label="Document text">
          <article className="doc-paper" style={{ fontSize: `${zoom}%` }}>
            {stamp && !isPdf && <div className="doc-stamp" aria-hidden="true">{[0, 1, 2].map((i) => <span key={i}>{stamp}</span>)}</div>}
            <header className="doc-paper-head"><div><span>{doc.company}</span><strong>{doc.title}</strong></div>
              <div><span>{doc.number}</span><span>Version {doc.version_no}</span>{doc.effective && <span>Effective {doc.effective}</span>}</div></header>
            {compare ? <Changes before={compare.body} after={doc.body} from={compare.version_no} to={doc.version_no} file={Boolean(url)} /> : <>
              {(doc.body.trim() || !url) && <DocumentBody body={doc.body} file={Boolean(url)} />}
              {isImage && <img className="doc-image" src={url} alt={`Attached file ${doc.file_name}`} style={{ width: `${zoom}%` }} />}
              {url && !isPdf && !isImage && <div className="doc-file"><Icon name="documents" size={28} /><p><strong>{doc.file_name}</strong><br />This kind of file is not shown here. Download it to read it.</p></div>}
            </>}
          </article>
          {isPdf && !compare && <PdfView url={url} zoom={zoom} page={page} onPage={setPage} onPages={setPages} />}
        </div>
      </div>
    </section>
  );
}

function Changes({ before, after, from, to, file }: { before: string; after: string; from: number; to: number; file: boolean }) {
  const lines = useMemo(() => diffLines(before, after), [before, after]);
  const added = lines.filter((l) => l.kind === "added").length, removed = lines.filter((l) => l.kind === "removed").length;
  return (
    <div className="diff">
      <p className="diff-sum"><strong>From version {from} to version {to}:</strong> {added + removed === 0 ? "the text is the same." : `${added} ${added === 1 ? "line" : "lines"} added, ${removed} removed.`}
        {file && " Attached files are not compared."}</p>
      {lines.map((l, i) => <p key={i} className={`diff-${l.kind}`}><span className="diff-mark" aria-hidden="true">{l.kind === "added" ? "+" : l.kind === "removed" ? "−" : ""}</span>
        {l.kind !== "same" && <span className="sr-only">{l.kind}: </span>}<span>{l.text || "\u00a0"}</span></p>)}
    </div>
  );
}
