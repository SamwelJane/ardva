// Find a document, a quality, production, warehouse or engineering record, or a screen, from anywhere. Arrow keys and
// Enter choose; Enter without a choice opens the page with everything found. The "/" key goes to the box.
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { query } from "../api/client";
import type { DocumentRow } from "../api/types";
import { docStatus } from "../lib/docStatus";
import type { NavModule } from "../lib/modules";
import { RECORD_KINDS, type Found } from "../lib/recordLinks";
import { useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { useApi } from "../lib/useApi";
import { Icon } from "./icons";
import { Chip } from "./ui";

export function useDebounced<T>(value: T, ms = 250): T {
  const [late, setLate] = useState(value);
  useEffect(() => { const t = window.setTimeout(() => setLate(value), ms); return () => window.clearTimeout(t); }, [value, ms]);
  return late;
}

export const currentStatus = (d: DocumentRow) => (d.status === "retired" ? "retired" : d.effective_version ? "effective" : d.open_status ?? "new");

export function QuickFind({ menu, onDone, focus }: { menu: NavModule[]; onDone: () => void; focus: boolean }) {
  const { me } = useSession();
  const can = useCan();
  const { navigate } = useRouter();
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState(-1);
  const input = useRef<HTMLInputElement>(null);
  const list = useId();
  const docsOn = me.modules.some((m) => m.code === "documents") && can("docs.read");
  const words = useDebounced(text.trim());
  const found = useApi<DocumentRow[]>(docsOn && words.length > 1 ? `/api/v1/documents${query({ search: words, limit: 6 })}` : null);
  // An address without records to search (none of those modules, no permission) simply finds none.
  const kept = useApi<Found[]>(words.length > 1 && me.modules.length > 0 ? `/api/v1/find${query({ words })}` : null);
  const screens = useMemo(() => {
    const t = text.trim().toLowerCase();
    if (t.length < 2) return [];
    return menu.flatMap((m) => m.groups.flatMap((g) => g.screens.map((s) => ({ to: s.to, label: s.label, where: m.name }))))
      .filter((s) => s.label.toLowerCase().includes(t)).slice(0, 5);
  }, [text, menu]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable || document.querySelector("dialog[open]")) return;
      e.preventDefault(); input.current?.focus();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  useEffect(() => { if (focus) input.current?.focus(); }, [focus]);

  const docs = words.length > 1 && words === text.trim() && Array.isArray(found.data) ? found.data : [];
  const records = words.length > 1 && words === text.trim() && Array.isArray(kept.data) ? kept.data.filter((f) => RECORD_KINDS[f.kind]).slice(0, 6) : [];
  const all = [...records.map((f) => RECORD_KINDS[f.kind].to(f.id)), ...docs.map((d) => `/documents/${d.id}`), ...screens.map((s) => s.to)];
  const everything = text.trim().length > 1 ? `/find${query({ words: text.trim() })}` : null;
  const go = (to: string) => { setText(""); setOpen(false); setAt(-1); onDone(); input.current?.blur(); navigate(to); };
  const option = (i: number) => ({ id: `${list}-${i}`, role: "option", "aria-selected": at === i, className: at === i ? "on" : undefined,
    onPointerDown: (e: React.PointerEvent) => { e.preventDefault(); go(all[i]); } });
  const show = open && text.trim().length > 1;
  return (
    <div className="find" role="search">
      <Icon name="search" size={18} />
      <input ref={input} type="text" role="combobox" aria-label="Find a document, record or screen" aria-expanded={show} aria-controls={list} aria-autocomplete="list"
             aria-activedescendant={at >= 0 ? `${list}-${at}` : undefined} placeholder={"Find a number, name, product or batch"} autoComplete="off" value={text}
             onChange={(e) => { setText(e.target.value); setOpen(true); setAt(-1); }} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
             onKeyDown={(e) => {
               if (e.key === "ArrowDown") { e.preventDefault(); setAt(Math.min(at + 1, all.length - 1)); }
               else if (e.key === "ArrowUp") { e.preventDefault(); setAt(Math.max(at - 1, -1)); }
               else if (e.key === "Escape") { if (open && text) setText(""); else { input.current?.blur(); onDone(); } }
               else if (e.key === "Enter") { if (at >= 0 && all[at]) go(all[at]); else if (everything) go(everything); }
             }} />
      <kbd aria-hidden="true">/</kbd>
      {show && <div className="find-panel">
        <ul id={list} role="listbox" aria-label="Found">
          {records.map((f, i) => <li key={f.kind + f.id} {...option(i)}><Icon name="quality" size={18} /><span className="find-what"><strong>{f.number}</strong> {f.title}<span className="hint"> {RECORD_KINDS[f.kind].label}</span></span><Chip>{f.status.replace(/_/g, " ")}</Chip></li>)}
          {docs.map((d, i) => { const st = docStatus(currentStatus(d));
            return <li key={d.id} {...option(records.length + i)}><Icon name="documents" size={18} /><span className="find-what"><strong>{d.number}</strong> {d.title}</span><Chip tone={st.tone} icon={st.icon}>{st.text}</Chip></li>; })}
          {screens.map((s, i) => <li key={s.to + s.where} {...option(records.length + docs.length + i)}><Icon name="chevron" size={18} /><span className="find-what">{s.label}<span className="hint"> {s.where}</span></span></li>)}
        </ul>
        {found.error && <p className="pop-empty">The documents could not be searched. {found.error.message}</p>}
        {!found.error && all.length === 0 && (found.loading || kept.loading || words !== text.trim() ? <p className="pop-empty">Looking…</p> : <p className="pop-empty">Nothing matches.</p>)}
        {everything && <p className="find-foot">Press Enter to see everything found.</p>}
      </div>}
    </div>
  );
}
