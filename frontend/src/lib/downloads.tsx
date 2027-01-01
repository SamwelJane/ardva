// Files the server sends. A plain link to one leaves the app when the server refuses (no permission, session over, print
// failed) and shows the raw answer. Here every such link is fetched in place: the file is saved, or the reason is shown.
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { ApiError, api } from "../api/client";
import { Banner, Button } from "../components/ui";

export function saveFile(data: BlobPart, name: string, type: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([data], { type }));
  a.download = name;
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(a.href), 60_000);  // some browsers read it only after the click is over
}

type Note = { at: Element; text: string; bad: boolean };
const running = new Set<string>();  // a second click while it is made does not make, and record, a second print

/** Once for the whole app. A click with Ctrl, Shift or the middle button stays the browser's. */
export function Downloads() {
  const [note, setNote] = useState<Note | null>(null);
  useEffect(() => {
    const onClick = async (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
      const link = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!link || link.origin !== window.location.origin || !/^\/(api|platform)\//.test(link.pathname)) return;
      e.preventDefault();
      const path = link.pathname + link.search;
      if (running.has(path)) return;
      running.add(path);
      const at = link.closest("dialog") ?? document.body;  // the page behind an open dialog cannot be reached
      setNote(null);
      const wait = window.setTimeout(() => setNote({ at, text: "Preparing the file…", bad: false }), 500);
      let problem: Note | null = null;
      try {
        const file = await api.file(path);
        saveFile(file.data, file.name, file.type);
      } catch (x) {
        if (!(x instanceof ApiError && x.status === 401)) problem = { at, text: x instanceof ApiError ? x.message : "The file could not be saved. Try again.", bad: true };
      }
      window.clearTimeout(wait);
      running.delete(path);
      setNote(problem);
    };
    document.addEventListener("click", onClick);
    return () => document.removeEventListener("click", onClick);
  }, []);
  if (!note) return null;
  return createPortal(<div className="download-note"><Banner tone={note.bad ? "danger" : "info"}>{note.bad && <strong>The file was not downloaded. </strong>}{note.text}
    {note.bad && <Button onClick={() => setNote(null)}>Close</Button>}</Banner></div>, note.at);
}
