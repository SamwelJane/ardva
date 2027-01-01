// The pages of an attached PDF, drawn in the page itself. The company's security policy allows no frames, so the
// browser's own reader cannot be used. A page is drawn when it comes near the screen, and let go when it is far away.
import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import { ApiError, api } from "../api/client";

declare const __PDF_VERSION__: string;
const LIBRARY = `/assets/pdf.js?v=${__PDF_VERSION__}`;
const MAX_WIDTH = 860;
const MAX_PIXELS = 16_000_000;  // a larger canvas stays blank on phones and tablets

type Size = { width: number; height: number };

function why(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  const name = (e as Error | null)?.name;
  if (name === "PasswordException") return "This PDF is protected with a password and cannot be shown here. Download the file to read it.";
  if (name === "InvalidPDFException") return "This file is damaged or is not a PDF. Download it to check it.";
  return "This PDF could not be shown here. Download the file to read it.";
}

/** zoom is in percent: 100 is the width of the page, up to 860 pixels. */
export function PdfView({ url, data, zoom, page, onPage, onPages }: { url?: string; data?: ArrayBuffer; zoom: number; page: number; onPage: (n: number) => void; onPages: (n: number) => void }) {
  const [open, setOpen] = useState<{ pdf: PDFDocumentProxy; first: Size } | null>(null);
  const [problem, setProblem] = useState("");
  const [room, setRoom] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const seen = useRef(1);
  useEffect(() => {
    let live = true;
    let close: (() => void) | undefined;
    setOpen(null); setProblem(""); seen.current = 1;
    (async () => {
      const lib = await (import(LIBRARY) as Promise<typeof import("pdfjs-dist")>);
      lib.GlobalWorkerOptions.workerSrc = `/assets/pdf.worker.js?v=${__PDF_VERSION__}`;
      const bytes = data?.slice(0) ?? (await api.file(url!)).data;  // the reader takes the buffer away, so it gets a copy
      if (!live) return;
      // The security policy allows no WebAssembly; scans (JBIG2, JPEG 2000) are read with the script versions instead.
      const at = (folder: string) => new URL(`/assets/pdfjs/${folder}/`, window.location.href).href;
      const task = lib.getDocument({ data: bytes, useWasm: false, wasmUrl: at("wasm"), cMapUrl: at("cmaps"), cMapPacked: true, standardFontDataUrl: at("standard_fonts") });
      close = () => void task.destroy();
      const pdf = await task.promise;
      const { width, height } = (await pdf.getPage(1)).getViewport({ scale: 1 });
      if (!live) return;
      setOpen({ pdf, first: { width, height } }); onPages(pdf.numPages);
    })().catch((e) => { if (live) setProblem(why(e)); });
    return () => { live = false; close?.(); onPages(0); };
  }, [url, data]);
  // The pages follow the room there is: a turned tablet, full screen, a panel that opens beside them.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    setRoom(el.clientWidth);
    let wait = 0;
    const watch = new ResizeObserver(() => { window.clearTimeout(wait); wait = window.setTimeout(() => { if (el.clientWidth) setRoom(el.clientWidth); }, 120); });
    watch.observe(el);
    return () => { window.clearTimeout(wait); watch.disconnect(); };
  }, [open]);
  // A page chosen in the toolbar is scrolled to; scrolling tells the toolbar which page is in view.
  useEffect(() => {
    if (!open || page === seen.current) return;
    seen.current = page;
    const el = box.current?.children[page - 1] as HTMLElement | undefined;
    const scroller = box.current?.closest(".doc-scroll");
    if (el && scroller) scroller.scrollTop += el.getBoundingClientRect().top - scroller.getBoundingClientRect().top - 8;
  }, [page, open]);
  if (problem) return <p className="hint doc-problem" role="alert">{problem}</p>;
  if (!open) return <p className="hint doc-problem" role="status">Opening the PDF…</p>;
  const width = Math.min(room, MAX_WIDTH) * zoom / 100;
  return <div ref={box} className="pdf-pages">{room > 0 && Array.from({ length: open.pdf.numPages }, (_, i) => (
    <PdfPage key={i} pdf={open.pdf} n={i + 1} width={width} first={open.first} onSeen={() => { if (seen.current !== i + 1) { seen.current = i + 1; onPage(i + 1); } }} />))}</div>;
}

function PdfPage({ pdf, n, width, first, onSeen }: { pdf: PDFDocumentProxy; n: number; width: number; first: Size; onSeen: () => void }) {
  const holder = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [near, setNear] = useState(false);
  const [size, setSize] = useState(first);  // until the page is read it stands as tall as the first, so nothing jumps
  const [text, setText] = useState("");
  const [failed, setFailed] = useState(false);
  const report = useRef(onSeen); report.current = onSeen;
  useEffect(() => {
    const el = holder.current;
    if (!el) return;
    const root = el.closest(".doc-scroll");
    const close = new IntersectionObserver((all) => setNear(all[all.length - 1].isIntersecting), { root, rootMargin: "1000px" });
    const middle = new IntersectionObserver((all) => { if (all[all.length - 1].isIntersecting) report.current(); }, { root, rootMargin: "-50% 0px -50% 0px" });
    close.observe(el); middle.observe(el);
    return () => { close.disconnect(); middle.disconnect(); };
  }, []);
  useEffect(() => {
    const el = canvas.current;
    if (!near || !el) return;
    let live = true;
    let stop: (() => void) | undefined;
    setFailed(false);
    (async () => {
      const page = await pdf.getPage(n);
      if (!live) return;
      const plain = page.getViewport({ scale: 1 });
      setSize({ width: plain.width, height: plain.height });
      const fit = width / plain.width;
      const sharp = Math.min(window.devicePixelRatio || 1, 2, Math.sqrt(MAX_PIXELS / (plain.width * fit * plain.height * fit)));
      const viewport = page.getViewport({ scale: fit * sharp });
      el.width = Math.max(1, Math.floor(viewport.width)); el.height = Math.max(1, Math.floor(viewport.height));
      const drawing = page.render({ canvas: el, viewport });
      stop = () => drawing.cancel();
      await drawing.promise;
      const content = await page.getTextContent();
      if (live) setText(content.items.map((i) => ("str" in i ? i.str : "")).join(" "));
    })().catch(() => { if (live) setFailed(true); });  // one cancelled by a newer drawing is no longer live
    return () => { live = false; stop?.(); };
  }, [near, width, pdf, n]);
  // A long document would otherwise keep every page it has shown in memory.
  useEffect(() => { if (!near && canvas.current) { canvas.current.width = 0; canvas.current.height = 0; } }, [near]);
  return <div ref={holder} className="pdf-page">{failed && <p className="hint doc-problem" role="alert">Page {n} could not be shown. Download the file to read it.</p>}
    <canvas ref={canvas} role="img" aria-label={`Page ${n}`} style={{ width: `${width}px`, height: `${width * size.height / size.width}px` }} /><p className="sr-only">{text}</p></div>;
}
