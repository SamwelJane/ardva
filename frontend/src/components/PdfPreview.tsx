// The page as it will print, drawn by the server from what is on the screen.
import { useState } from "react";
import { ApiError } from "../api/client";
import { PdfView } from "./PdfView";
import { Button, ErrorBanner } from "./ui";

export function PdfPreview({ make, url, label = "Show the printed page" }: { make?: () => Promise<ArrayBuffer>; url?: string; label?: string }) {
  const [data, setData] = useState<ArrayBuffer | null>(null);
  const [open, setOpen] = useState(!!url);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(0);
  const [zoom, setZoom] = useState(1);
  const draw = async () => {
    setBusy(true); setError(null);
    try { setData(await make!()); setPage(1); setOpen(true); } catch (e) { setError(e as ApiError); setOpen(false); } finally { setBusy(false); }
  };
  return (
    <div className="pdf-preview">
      <div className="action-row">
        {make && <Button icon="documents" busy={busy} onClick={() => void draw()}>{open ? "Draw again" : label}</Button>}
        {open && <><Button variant="ghost" icon="zoomout" aria-label="Smaller" disabled={zoom <= 0.6} onClick={() => setZoom((z) => z - 0.2)} /><Button variant="ghost" icon="zoomin" aria-label="Larger" disabled={zoom >= 2.4} onClick={() => setZoom((z) => z + 0.2)} />
          {pages > 0 && <span className="hint">Page {page} of {pages}</span>}{make && <Button variant="ghost" onClick={() => setOpen(false)}>Hide</Button>}</>}
      </div>
      <ErrorBanner error={error} />
      {open && (url || data) && <div className="doc-scroll pdf-box" tabIndex={0} aria-label="Printed page"><PdfView url={url} data={data ?? undefined} zoom={zoom} page={page} onPage={setPage} onPages={setPages} /></div>}
    </div>
  );
}
