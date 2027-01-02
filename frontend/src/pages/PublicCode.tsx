// What a person without an account sees after reading a code with a phone: only what the company made public about its own
// product or batch, in plain words, and never that something is genuine.
import { useEffect, useState } from "react";
import { ApiError, api } from "../api/client";
import { Button, ErrorBanner, Loading } from "../components/ui";
import { Icon } from "../components/icons";
import { formatDate } from "../lib/dates";

type Public = { known: boolean; message: string; note: string; state?: string; company?: string; rows?: { label: string; value: string }[]; contact?: string; company_note?: string };
export const isCodeAddress = (path: string) => /^\/(c\/[0-9A-Za-z]{16}|01\/\d{8,14}(\/|\?|$))/.test(path);

export function PublicCode({ address, onSignIn }: { address: string; onSignIn: () => void }) {
  const [out, setOut] = useState<Public | null>(null), [error, setError] = useState<ApiError | null>(null);
  useEffect(() => { document.title = "About this code"; api.get<Public>(`/api/v1/public/code?text=${encodeURIComponent(window.location.origin + address)}`).then(setOut, setError); }, [address]);
  const good = out?.state === "known" || out?.state === "product";
  return <main className="auth-page"><div className="auth-card public-code">
    <h1>{out?.company ?? "About this code"}</h1>
    <ErrorBanner error={error} />
    {!out && !error && <Loading />}
    {out && <>
      <div className={`scan-verdict verdict-${!out.known ? "neutral" : good ? "good" : "bad"}`}><Icon name={!out.known ? "info" : good ? "check" : "ban"} size={32} /><p>{out.message}</p></div>
      {out.rows && <dl className="facts">{out.rows.flatMap((r) => [<dt key={r.label}>{r.label}</dt>, <dd key={`${r.label}-v`}>{/^\d{4}-\d{2}-\d{2}$/.test(r.value) ? formatDate(r.value) : r.value}</dd>])}</dl>}
      {out.company_note && <p className="pre">{out.company_note}</p>}
      {out.contact && <p>Contact: {out.contact}</p>}
      <p className="hint">{out.note}</p></>}
    <p className="public-staff"><span className="hint">You work for the company?</span> <Button onClick={onSignIn}>Sign in to see the record</Button></p>
  </div></main>;
}
