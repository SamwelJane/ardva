// Integrations: API keys for client systems, webhooks, email and SMS notification rules, and what was sent.
// A key or a signing secret is shown once, when made.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { ReasonDialog } from "../components/ReasonDialog";
import { Banner, Button, Chip, Dialog, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

type Key = { id: string; name: string; prefix: string; scopes: string[]; expires_on: string; usable: boolean; revoked_at: string | null;
             revoke_reason: string | null; last_used_at: string | null; calls_30_days: number; row_version: number; created_by_name: string };
type Hook = { id: string; name: string; url: string; events: string[]; active: boolean; pending: number; dead: number; row_version: number };
type Rule = { id: string; event: string; channel: string; role_code: string; role_name: string | null; active: boolean; row_version: number };
type Sent = { id: string; channel: string; target: string; event: string; status: string; attempts: number; last_error: string | null; created_at: string };
type Role = { code: string; name: string };

const SCOPES: [string, string][] = [["kpis.read", "KPIs"], ["batches.read", "Batches"], ["deviations.read", "Deviations"], ["lots.read", "Lots and stock"]];
const EVENTS: [string, string][] = [["deviation.reported", "Deviation reported"], ["deviation.critical", "Deviation classified critical"],
  ["deviation.closed", "Deviation closed"], ["batch.released", "Batch released"], ["batch.rejected", "Batch rejected"],
  ["excursion.action", "Monitoring at action level"], ["asset.breakdown", "Breakdown of a GMP-critical asset"], ["calibration.failed", "Calibration out of tolerance"], ["report.approved", "Report approved"], ["approval.overdue", "Approval of a document past its date"], ["training.overdue", "Training overdue"], ["training.need_raised", "Training need raised"]];
const label = (list: [string, string][], v: string) => list.find(([k]) => k === v)?.[1] ?? v;
const inDays = (n: number) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);

function Picks({ legend, options, chosen, onChange }: { legend: string; options: [string, string][]; chosen: string[]; onChange: (v: string[]) => void }) {
  return <fieldset className="picks"><legend>{legend}</legend>{options.map(([v, l]) => <label key={v} className="check">
    <input type="checkbox" checked={chosen.includes(v)} onChange={(e) => onChange(e.target.checked ? [...chosen, v] : chosen.filter((x) => x !== v))} /> {l}</label>)}</fieldset>;
}

export function Integrations() {
  const { me } = useSession();
  const keys = useApi<Key[]>("/api/v1/integrations/keys");
  const hooks = useApi<Hook[]>("/api/v1/integrations/webhooks");
  const rules = useApi<Rule[]>("/api/v1/integrations/rules");
  const sent = useApi<Sent[]>("/api/v1/integrations/outbox");
  const roles = useApi<Role[]>("/api/v1/roles");
  const [dialog, setDialog] = useState<"key" | "hook" | "rule" | null>(null);
  const [form, setForm] = useState({ name: "", url: "", expires: inDays(90), event: "deviation.critical", channel: "email", role: "", reason: "" });
  const [picked, setPicked] = useState<string[]>([]);
  const [shown, setShown] = useState<{ what: string; value: string } | null>(null);
  const [revoking, setRevoking] = useState<Key | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const reload = () => { void keys.reload(); void hooks.reload(); void rules.reload(); void sent.reload(); };
  const open = (d: "key" | "hook" | "rule") => { setError(null); setPicked([]); setForm({ ...form, name: "", url: "", reason: "" }); setDialog(d); };
  const save = async () => {
    try {
      if (dialog === "key") {
        const out = await api.post<{ key: string }>("/api/v1/integrations/keys", { name: form.name, scopes: picked, expires_on: form.expires, reason: form.reason });
        setShown({ what: "API key", value: out.key });
      } else if (dialog === "hook") {
        const out = await api.post<{ secret: string }>("/api/v1/integrations/webhooks", { name: form.name, url: form.url, events: picked, reason: form.reason });
        setShown({ what: "Signing secret", value: out.secret });
      } else {
        await api.post("/api/v1/integrations/rules", { event: form.event, channel: form.channel, role_code: form.role, reason: form.reason });
        setNotice("Notification rule added.");
      }
      setDialog(null); reload();
    } catch (e) { setError(e as ApiError); }
  };
  if (!keys.data && !keys.error) return <Loading />;
  return (
    <>
      <PageHeader title="Integrations" intro={`Client systems read ${me.tenant.name}'s figures with an API key; webhooks, email and SMS carry events as they happen. Every message names the record, not people or details.`} />
      <ErrorBanner error={keys.error} />
      {notice && <Banner tone="success">{notice}</Banner>}
      {shown && <Banner tone="warning"><strong>{shown.what}, shown once:</strong> <code className="secret one-time">{shown.value}</code>
        <div><Button onClick={() => setShown(null)}>I have copied it</Button></div></Banner>}

      <section className="card"><div className="card-head"><h2>API keys</h2><Button onClick={() => open("key")}>Make a key</Button></div>
        <p className="hint">Read only. Send as <code>Authorization: Bearer &lt;key&gt;</code> to <code>/api/ext/v1/kpis</code>, <code>/batches</code>, <code>/deviations</code> or <code>/lots</code>.</p>
        {(keys.data ?? []).length === 0 ? <p className="hint">No keys yet.</p> : <table className="table api-keys"><thead><tr><th>Key</th><th>Reads</th><th>Expires</th><th>Last 30 days</th><th></th></tr></thead>
          <tbody>{(keys.data ?? []).map((k) => <tr key={k.id}><td>{k.name}<div className="hint">ak_{k.prefix}_… · {k.created_by_name}</div></td>
            <td>{k.scopes.map((s) => label(SCOPES, s)).join(", ")}</td><td>{k.expires_on}</td>
            <td>{k.calls_30_days} calls{k.last_used_at && <div className="hint">last {formatDateTime(k.last_used_at, me.tenant.time_zone)}</div>}</td>
            <td>{k.usable ? <Button variant="danger" onClick={() => setRevoking(k)}>Revoke</Button>
              : <Chip tone="neutral">{k.revoked_at ? `revoked: ${k.revoke_reason}` : "expired"}</Chip>}</td></tr>)}</tbody></table>}
      </section>

      <section className="card"><div className="card-head"><h2>Webhooks</h2><Button onClick={() => open("hook")}>Add a webhook</Button></div>
        <p className="hint">Each request is signed: <code>X-Ardva-Signature: sha256=HMAC(secret, timestamp + "." + body)</code>. Failed deliveries are retried after 1, 5, 30, 120 and 360 minutes.</p>
        {(hooks.data ?? []).length === 0 ? <p className="hint">No webhooks yet.</p> : <table className="table"><thead><tr><th>Webhook</th><th>Events</th><th>Waiting</th><th></th></tr></thead>
          <tbody>{(hooks.data ?? []).map((h) => <tr key={h.id}><td>{h.name}<div className="hint">{h.url}</div></td><td>{h.events.map((e) => label(EVENTS, e)).join(", ")}</td>
            <td>{h.pending}{h.dead > 0 && <Chip tone="bad">{h.dead} abandoned</Chip>}</td>
            <td><Button onClick={async () => { await api.post(`/api/v1/integrations/webhooks/${h.id}/test`, {}); setNotice(`Test message queued for ${h.name}.`); reload(); }}>Send a test</Button></td></tr>)}</tbody></table>}
      </section>

      <section className="card"><div className="card-head"><h2>Email and SMS</h2><Button onClick={() => open("rule")}>Add a rule</Button></div>
        <p className="hint">A rule sends an event to everyone holding a role who has an email address or a mobile number.</p>
        {(rules.data ?? []).length === 0 ? <p className="hint">No rules yet.</p> : <ul className="plain">{(rules.data ?? []).map((r) => <li key={r.id}>
          {label(EVENTS, r.event)} → {r.channel === "sms" ? "SMS" : "email"} to {r.role_name ?? r.role_code}{!r.active && <Chip tone="neutral">off</Chip>}</li>)}</ul>}
      </section>

      <section className="card"><h2>Sent and waiting</h2>
        {(sent.data ?? []).length === 0 ? <p className="hint">Nothing sent yet.</p> : <table className="table outbox"><thead><tr><th>When</th><th>Event</th><th>To</th><th>State</th></tr></thead>
          <tbody>{(sent.data ?? []).map((m) => <tr key={m.id}><td>{formatDateTime(m.created_at, me.tenant.time_zone)}</td><td>{label(EVENTS, m.event)}</td>
            <td>{m.channel === "webhook" ? m.target : `${m.channel === "sms" ? "SMS" : "Email"} ${m.target}`}</td>
            <td><Chip tone={m.status === "sent" ? "good" : m.status === "dead" ? "bad" : "warn"}>{m.status === "dead" ? "abandoned" : m.status}</Chip>
              {m.last_error && <div className="hint">{m.attempts} tries: {m.last_error}</div>}</td></tr>)}</tbody></table>}
      </section>

      <Dialog open={dialog !== null} title={dialog === "key" ? "Make an API key" : dialog === "hook" ? "Add a webhook" : "Add a notification rule"} onClose={() => setDialog(null)}
        footer={<><Button onClick={() => setDialog(null)}>Cancel</Button><Button variant="primary" onClick={() => void save()}
          disabled={form.reason.trim().length < 3 || (dialog !== "rule" && (form.name.trim().length < 3 || picked.length === 0)) || (dialog === "hook" && !form.url.startsWith("https://"))
            || (dialog === "rule" && !form.role)}>Save</Button></>}>
        <ErrorBanner error={error} />
        {dialog !== "rule" && <TextField label="Name" value={form.name} onChange={(v) => setForm({ ...form, name: v })} />}
        {dialog === "key" && <><Picks legend="May read" options={SCOPES} chosen={picked} onChange={setPicked} />
          <TextField label="Expires on" type="date" value={form.expires} onChange={(v) => setForm({ ...form, expires: v })} hint="Within a year." /></>}
        {dialog === "hook" && <><TextField label="Address (https://)" value={form.url} onChange={(v) => setForm({ ...form, url: v })} />
          <Picks legend="Events" options={EVENTS} chosen={picked} onChange={setPicked} /></>}
        {dialog === "rule" && <><SelectField label="Event" value={form.event} onChange={(v) => setForm({ ...form, event: v })} options={EVENTS.map(([value, l]) => ({ value, label: l }))} />
          <SelectField label="Channel" value={form.channel} onChange={(v) => setForm({ ...form, channel: v })} options={[{ value: "email", label: "Email" }, { value: "sms", label: "SMS" }]} />
          <SelectField label="To the people holding" value={form.role} onChange={(v) => setForm({ ...form, role: v })}
                       options={[{ value: "", label: "Choose a role" }, ...(roles.data ?? []).map((r) => ({ value: r.code, label: r.name }))]} /></>}
        <TextField label="Reason" value={form.reason} onChange={(v) => setForm({ ...form, reason: v })} />
      </Dialog>
      {revoking && <ReasonDialog open title={`Revoke ${revoking.name}`} action="Revoke" tone="danger" onClose={() => setRevoking(null)} onConfirm={async (reason) => {
        await api.post(`/api/v1/integrations/keys/${revoking.id}/revoke`, { reason, row_version: revoking.row_version }); setRevoking(null); setNotice("Key revoked."); reload();
      }}>The client system stops reading at once.</ReasonDialog>}
    </>
  );
}
