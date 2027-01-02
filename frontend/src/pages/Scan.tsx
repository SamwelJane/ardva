// One place to scan anything: with the camera, a handheld reader (it types and presses Enter) or by typing. The answer says
// first whether the thing may be used, as the records stand now; then what it is, and what can be done next.
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "../api/client";
import { Camera } from "../components/Camera";
import { Icon } from "../components/icons";
import { Banner, Button, Checkbox, Chip, ErrorBanner, PageHeader, TextField } from "../components/ui";
import { type Answer, CODES, type Found, keepWaiting, type Method, noConnection, OUTCOME, readWaiting, type Waiting } from "../lib/codes";
import { RECORD_KINDS, shown } from "../lib/recordLinks";
import { Link, useRouter } from "../lib/router";
import { useSession } from "../lib/session";
import { formatDateTime } from "../lib/useApi";

export const recordPath = (kind: string, id: string) => (kind === "documents" ? `/documents/${id}` : RECORD_KINDS[kind]?.to(id));
type Done = { key: number; text: string; method: Method; answer?: Answer; waiting?: boolean };
let next = 1;

/** start: a code that came with the address (a label read with the phone's own camera). */
export function ScanPage({ start }: { start?: string }) {
  const { navigate } = useRouter();
  const { me } = useSession();
  const form = useRef<HTMLFormElement>(null), typing = useRef<{ first: number; keys: number }>({ first: 0, keys: 0 });
  const [code, setCode] = useState(""), [busy, setBusy] = useState(false), [camera, setCamera] = useState(false), [many, setMany] = useState(false);
  const [now, setNow] = useState<Done | null>(null), [list, setList] = useState<Done[]>([]);
  const [error, setError] = useState<ApiError | null>(null), [waiting, setWaiting] = useState<Waiting[]>(readWaiting);
  const running = useRef(false);
  // A handheld reader types into whatever has the focus: after the frame of the page has put it at the start, it belongs in the box.
  const toBox = () => form.current?.querySelector("input")?.focus();
  useEffect(() => { const t = window.setTimeout(toBox, 0); return () => window.clearTimeout(t); }, []);

  const ask = useCallback(async (text: string, method: Method) => {
    if (running.current) return;
    running.current = true;
    setBusy(true); setError(null); setNow(null);
    const done: Done = { key: next++, text, method };
    try {
      done.answer = await api.post<Answer>(`${CODES}/scan`, { code: text, method });
    } catch (e) {
      const err = e as ApiError;
      if (!noConnection(err)) { setError(err); return; }
      done.waiting = true;
      setWaiting((w) => { const all = [...w, { text, method, at: new Date().toISOString() }]; keepWaiting(all); return all; });
    } finally { running.current = false; setBusy(false); }
    setNow(done);
    setList((l) => [done, ...l].slice(0, 50));
    navigator.vibrate?.(done.answer?.outcome === "ok" ? 60 : [120, 80, 120]);
  }, []);
  useEffect(() => { if (start) { void ask(start, "link"); navigate("/scan", { replace: true }); } }, [start]);

  const check = async () => {
    setError(null);
    for (const w of readWaiting()) {
      try {
        const answer = await api.post<Answer>(`${CODES}/scan`, { code: w.text, method: w.method });
        const left = readWaiting().slice(1); keepWaiting(left); setWaiting(left);
        const done = { key: next++, text: w.text, method: w.method, answer };
        setNow(done); setList((l) => [done, ...l.filter((x) => !(x.waiting && x.text === w.text))].slice(0, 50));
      } catch (e) { setError(e as ApiError); return; }
    }
  };
  const submit = () => {
    const text = code.trim(), t = typing.current;
    if (text.length < 2) return;
    // A handheld reader types much faster than a person. This only says in the scan record how the code came in.
    const fast = t.keys > 5 && (Date.now() - t.first) / t.keys < 35;
    setCode(""); typing.current = { first: 0, keys: 0 };
    void ask(text, fast ? "reader" : "typed").then(toBox);
  };
  return <>
    <PageHeader title="Scan a code" intro="Point the camera at a label, scan with a handheld reader, or type the number. Our labels, GS1 codes on packs, and the numbers of records, suppliers' lots and serial plates are understood." />
    <div className="scan-page">
      <section className="card scan-in">
        <form ref={form} className="inline-form" onSubmit={(e) => { e.preventDefault(); submit(); }}>
          <TextField label="Code" value={code.replace(/\x1d/g, "␝")} onChange={(v) => setCode(v.replace(/␝/g, "\x1d"))} maxLength={400} autoFocus autoComplete="off" spellCheck={false}
            onKeyDown={(e) => {
              const t = typing.current; if (!code) { t.first = Date.now(); t.keys = 0; } t.keys++;
              // Readers send the separator of GS1 codes as Ctrl and ]; a text field would drop it, and two fields would run together.
              if (e.key === "\x1d" || (e.ctrlKey && (e.key === "]" || e.code === "BracketRight"))) { e.preventDefault(); setCode((c) => `${c}\x1d`); }
            }} />
          <Button variant="primary" type="submit" disabled={code.trim().length < 2} busy={busy}>Find</Button>
          {!camera && <Button icon="camera" onClick={() => setCamera(true)}>Use the camera</Button>}
        </form>
        {camera && <><div hidden={!many && now !== null}><Camera paused={busy || (!many && now !== null)} onClose={() => setCamera(false)} onRead={(t) => void ask(t, "camera")} /></div>
          <Checkbox label="Keep scanning" hint="one code after the other, without pressing anything" checked={many} onChange={setMany} />
          {!many && now && <Button variant="primary" icon="camera" onClick={() => setNow(null)}>Scan the next one</Button>}</>}
      </section>
      {waiting.length > 0 && <Banner tone="warning"><strong>{waiting.length === 1 ? "One code is not checked yet" : `${waiting.length} codes are not checked yet`}</strong>: there was no connection. Nothing is known about them until they are checked.
        {" "}<Button onClick={() => void check()}>Check them now</Button></Banner>}
      <ErrorBanner error={error} />
      <div aria-live="assertive" className={camera ? "scan-first" : undefined}>{now && (now.answer ? <Result answer={now.answer} /> : <section className="scan-verdict verdict-wait"><Icon name="clock" size={32} /><div><h2>Not checked</h2>
        <p>There is no connection, so the records could not be asked about <code>{now.text.replace(/\x1d/g, " ")}</code>. Do not use the item because of this scan.</p></div></section>)}</div>
      {list.length > 1 && <section className="card"><div className="card-head"><h2>Scanned just now</h2><span className="hint">{list.length} {list.length === 50 ? "last codes" : "codes"}</span></div>
        <ul className="plain scan-list">{list.map((d) => { const a = d.answer, r = a?.records[0], [word, tone] = a ? OUTCOME[a.outcome] : ["Not checked", "warn" as const];
          return <li key={d.key}><Chip tone={tone}>{word}</Chip><button type="button" className="link-btn" onClick={() => setNow(d)}>{r ? `${r.number} ${r.title}` : d.text.replace(/\x1d/g, " ")}</button>
            <span className="hint">{a ? formatDateTime(a.scanned_at, me.tenant.time_zone) : "no connection"}</span></li>; })}</ul></section>}
    </div>
  </>;
}

const HEAD: Record<Answer["outcome"], string> = { ok: "Nothing in the records speaks against it", attention: "Take note before you use it", stop: "Do not use or supply it", unknown: "No record has this number", no_access: "You may not see this record" };

function Result({ answer: a }: { answer: Answer }) {
  const { me } = useSession();
  const [, tone] = OUTCOME[a.outcome];
  return <section className={`scan-verdict verdict-${tone}`} aria-label="What the scan says">
    <Icon name={a.outcome === "ok" ? "check" : a.outcome === "attention" ? "info" : "ban"} size={32} />
    <div className="scan-body">
      <h2>{HEAD[a.outcome]}</h2>
      {a.findings.length > 0 && <ul className="scan-findings">{a.findings.map((f) => <li key={f.text} className={f.level}>{f.text}</li>)}</ul>}
      {a.records.map((r) => <Record key={`${r.kind}-${r.id}`} r={r} several={a.records.length > 1} code={a.code?.id} />)}
      {a.pack?.found && <p>Pack {a.pack.serial}: {a.pack.status}, lot {a.pack.lot_number}.</p>}
      {a.read.parts.length > 0 && <details open={a.outcome === "stop" || a.outcome === "unknown"}><summary>What the code says</summary>
        <dl className="facts">{a.read.parts.flatMap((p) => [<dt key={p.ai}>{p.name}</dt>, <dd key={`${p.ai}-v`}>{shown(p.value, false)}</dd>])}</dl></details>}
      {a.records.length === 0 && a.read.parts.length === 0 && <p>The code says <code>{a.text}</code></p>}
      {a.earlier && a.earlier.times > 0 && <p className="hint">Scanned {a.earlier.times} {a.earlier.times === 1 ? "time" : "times"} before in the last year, last on {formatDateTime(a.earlier.last_at, me.tenant.time_zone)}{a.earlier.last_by ? ` by ${a.earlier.last_by}` : " on the public page"}.</p>}
      <p className="hint">As the records stood on {formatDateTime(a.scanned_at, me.tenant.time_zone)}. {a.note}</p>
    </div></section>;
}

function Record({ r, several, code }: { r: Found; several: boolean; code?: string }) {
  const to = recordPath(r.kind, r.id);
  return <div className="scan-record">
    <h3>{r.kind_label} {to ? <Link to={to}>{r.number}</Link> : r.number} {r.title}</h3>
    {several && r.findings.length > 0 && <ul className="scan-findings">{r.findings.map((f) => <li key={f.text} className={f.level}>{f.text}</li>)}</ul>}
    {r.facts.length > 0 && <dl className="facts">{r.facts.flatMap((f) => [<dt key={f.label}>{f.label}</dt>, <dd key={`${f.label}-v`}>{shown(f.value)}</dd>])}</dl>}
    <div className="scan-actions">{to && <Link className="btn btn-primary" to={to}>Open the record</Link>}{r.actions.map((x) => <Link key={x.to} className="btn btn-secondary" to={x.to}>{x.label}</Link>)}
      {code && <Link className="btn btn-ghost" to={`/codes/${code}`}>About this label</Link>}</div>
  </div>;
}
