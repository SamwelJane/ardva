// The history of a request: every step and message, oldest first, with whose side it came from.
import { useState } from "react";
import { ApiError } from "../api/client";
import { formatDateTime } from "../lib/useApi";
import { STATUS } from "../lib/requestWords";
import type { ReqEvent } from "../console/types";
import { Button, Checkbox, ErrorBanner, TextArea } from "./ui";

export function Talk({ events, mine, zone, onSay, notes }: { events: ReqEvent[]; mine: "company" | "ardva"; zone?: string; onSay?: (message: string, internal: boolean) => Promise<unknown>; notes?: boolean }) {
  const [text, setText] = useState(""), [internal, setInternal] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState<ApiError | null>(null);
  const say = async () => { setBusy(true); setError(null); try { await onSay!(text.trim(), internal); setText(""); } catch (e) { setError(e as ApiError); } finally { setBusy(false); } };
  return <section className="card"><h2>History and messages</h2>
    {events.length === 0 && <p className="hint">Nothing yet.</p>}
    <ol className="talk">{events.map((e, i) => <li key={i} className={`${e.side === mine ? "ours" : ""}${e.internal ? " internal" : ""}`}><p className="hint">{e.actor} ({e.side === "ardva" ? "Ardva" : "company"}) · {formatDateTime(e.at, zone)}{e.internal && " · only Ardva sees this"}</p>
      {e.to_status ? <strong>{e.action}{e.action !== STATUS[e.to_status]?.[0] && <span className="hint"> ({STATUS[e.to_status]?.[0]})</span>}</strong> : e.action !== "Message" && <strong>{e.action}</strong>}{e.message && <p>{e.message}</p>}</li>)}</ol>
    {onSay && <><ErrorBanner error={error} /><TextArea label="Write a message" value={text} maxLength={8000} onChange={setText} />
      {notes && <Checkbox label="A note for Ardva only" hint="The company does not see it." checked={internal} onChange={setInternal} />}
      <Button variant="primary" busy={busy} disabled={!text.trim()} onClick={() => void say()}>{internal ? "Keep the note" : "Send"}</Button></>}
  </section>;
}
