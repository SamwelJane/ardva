// The pages of an attached PDF, drawn in the page itself. The company's security policy allows no frames, so the
// browser's own reader cannot be used. A page is drawn when it comes near the screen.
import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";

declare const __PDF_VERSION__: string;
const LIBRARY = `/assets/pdf.js?v=${__PDF_VERSION__}`;

export function PdfView({ url, data, zoom, page, onPage, onPages }: { url?: string; data?: ArrayBuffer; zoom: number; page: number; onPage: (n: number) => void; onPages: (n: number) => void }) {
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [failed, setFailed] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const seen = useRef(1);
  useEffect(() => {
    let live = true;
    let close: (() => void) | undefined;
    setPdf(null); setFailed(false);
    (async () => {
      const lib = await (import(LIBRARY) as Promise<typeof import("pdfjs-dist")>);
      lib.GlobalWorkerOptions.workerSrc = `/assets/pdf.worker.js?v=${__PDF_VERSION__}`;
      let bytes = data?.slice(0);  // the reader takes the buffer away, so it gets a copy
      if (!bytes) {
        const answer = await fetch(url!, { credentials: "same-origin" });
        if (!answer.ok) throw new Error(String(answer.status));
        bytes = await answer.arrayBuffer();
      }
      const task = lib.getDocument({ data: bytes, useWasm: false });
      close = () => void task.destroy();
      const doc = await task.promise;
      if (!live) { close(); return; }
      setPdf(doc); onPages(doc.numPages);
    })().catch(() => { if (live) setFailed(true); });
    return () => { live = false; close?.(); onPages(0); };
  }, [url, data]);
  // A page chosen in the toolbar is scrolled to; scrolling tells the toolbar which page is in view.
  useEffect(() => {
    if (!pdf || page === seen.current) return;
    seen.current = page;
    const el = box.current?.children[page - 1] as HTMLElement | undefined;
    const scroller = box.current?.closest(".doc-scroll");
    if (el && scroller) scroller.scrollTop += el.getBoundingClientRect().top - scroller.getBoundingClientRect().top - 8;
  }, [page, pdf]);
  if (failed) return <p className="hint doc-problem" role="alert">This PDF could not be shown here. Download the file to read it.</p>;
  if (!pdf) return <p className="hint doc-problem" role="status">Opening the PDF…</p>;
  return <div ref={box} className="pdf-pages">{Array.from({ length: pdf.numPages }, (_, i) => (
    <PdfPage key={i} pdf={pdf} n={i + 1} zoom={zoom} onSeen={() => { if (seen.current !== i + 1) { seen.current = i + 1; onPage(i + 1); } }} />))}</div>;
}

function PdfPage({ pdf, n, zoom, onSeen }: { pdf: PDFDocumentProxy; n: number; zoom: number; onSeen: () => void }) {
  const holder = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [near, setNear] = useState(false);
  const [text, setText] = useState("");
  const report = useRef(onSeen); report.current = onSeen;
  useEffect(() => {
    const el = holder.current;
    if (!el) return;
    const root = el.closest(".doc-scroll");
    const close = new IntersectionObserver(([e]) => { if (e.isIntersecting) setNear(true); }, { root, rootMargin: "600px" });
    const middle = new IntersectionObserver(([e]) => { if (e.isIntersecting) report.current(); }, { root, rootMargin: "-50% 0px -50% 0px" });
    close.observe(el); middle.observe(el);
    return () => { close.disconnect(); middle.disconnect(); };
  }, []);
  useEffect(() => {
    if (!near) return;
    let live = true;
    let stop: (() => void) | undefined;
    (async () => {
      const page = await pdf.getPage(n);
      const el = canvas.current, room = holder.current?.parentElement?.clientWidth;
      if (!live || !el || !room) return;
      const plain = page.getViewport({ scale: 1 });
      const width = Math.min(room, 860) * zoom / 100;
      const viewport = page.getViewport({ scale: width / plain.width * Math.min(window.devicePixelRatio || 1, 2) });
      el.width = viewport.width; el.height = viewport.height; el.style.width = `${width}px`; el.style.height = "auto";
      const drawing = page.render({ canvas: el, viewport });
      stop = () => drawing.cancel();
      await drawing.promise;
      const content = await page.getTextContent();
      if (live) setText(content.items.map((i) => ("str" in i ? i.str : "")).join(" "));
    })().catch(() => undefined);  // a drawing cancelled by a newer one
    return () => { live = false; stop?.(); };
  }, [near, zoom, pdf, n]);
  return <div ref={holder} className="pdf-page"><canvas ref={canvas} role="img" aria-label={`Page ${n}`} /><p className="sr-only">{text}</p></div>;
}
