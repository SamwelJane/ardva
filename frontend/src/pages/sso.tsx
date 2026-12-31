// Single sign-on: coming back from the company's directory, linking one's own account, and the company's settings.
import { useEffect, useState } from "react";
import { ApiError, api } from "../api/client";
import type { SsoLink, SsoSettings, Stage } from "../api/types";
import { ReasonDialog } from "../components/ReasonDialog";
import { Banner, Button, Checkbox, ErrorBanner, Loading, PageHeader, TextField } from "../components/ui";
import { useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

export const CALLBACK_PATH = "/sso/callback";

// Finishes the sign-in or the link. The code works once, so this is called once per page load (see App).
export async function finishSso(search: string): Promise<{ stage: Stage; linked: boolean }> {
  const q = new URLSearchParams(search);
  const code = q.get("code"), state = q.get("state");
  if (!code || !state) {
    throw new ApiError(401, { code: "sign_in_failed", message: q.get("error") === "access_denied"
      ? "Your company's directory did not let you in, or you cancelled."
      : "Signing in with your company account did not work. Try again, or use your user name and password." });
  }
  return api.post("/api/v1/auth/sso/complete", { code, state });
}

export function CompanyAccount({ justLinked }: { justLinked: boolean }) {
  const { me } = useSession();
  const link = useApi<SsoLink>("/api/v1/auth/sso/link");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const start = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      window.location.assign((await api.post<{ url: string }>("/api/v1/auth/sso/link", { password })).url);
    } catch (err) {
      setError(err as ApiError);
      setPassword("");
      setBusy(false);
    }
  };
  return (
    <>
      <PageHeader title="Company account" intro="Sign in with the account your company gave you for e-mail and other systems." />
      {justLinked && <Banner tone="success">Your company account is linked. You can use it the next time you sign in.</Banner>}
      <ErrorBanner error={error ?? link.error} />
      {!link.data ? <Loading /> : link.data.linked ? (
        <p>Linked since {formatDateTime(link.data.linked_at, me.tenant.time_zone)}. An administrator can unlink it.</p>
      ) : !link.data.offered ? <p>Your company has not set up this way of signing in.</p> : (
        <form onSubmit={start} className="stack">
          <p>You will be sent to <strong>{new URL(link.data.issuer ?? "").host}</strong> to sign in once, and then back here.</p>
          <TextField label="Your password here" type="password" autoComplete="current-password" value={password} onChange={setPassword} required />
          <div className="action-row"><Button type="submit" variant="primary" busy={busy} disabled={!password}>Link my company account</Button></div>
        </form>
      )}
      <p className="hint">Keep your password for this system: every electronic signature asks for it.</p>
    </>
  );
}

export function SsoSettingsPage() {
  const current = useApi<SsoSettings>("/api/v1/settings/sso");
  const [form, setForm] = useState<SsoSettings | null>(null);
  const [secret, setSecret] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (current.data) setForm(current.data); }, [current.data]);
  if (!form) return <><PageHeader title="Single sign-on" /><ErrorBanner error={current.error} /><Loading /></>;
  const kept = form.has_secret && form.issuer === current.data?.issuer && form.client_id === current.data?.client_id;
  return (
    <>
      <PageHeader title="Single sign-on" intro="Let people sign in with your company's directory (OpenID Connect: Microsoft Entra ID, Google, Keycloak and others)." />
      {saved && <Banner tone="success">Settings saved.</Banner>}
      {form.redirect_uri
        ? <p>Register this redirect address in the directory: <code>{form.redirect_uri}</code></p>
        : <Banner tone="warning">This installation has no public address set, so single sign-on cannot be switched on. Ask Ardva operations.</Banner>}
      <TextField label="Issuer" value={form.issuer} onChange={(v) => setForm({ ...form, issuer: v.trim() })}
                 hint="Exactly as the directory gives it, e.g. https://login.microsoftonline.com/<tenant id>/v2.0" />
      <TextField label="Client ID" value={form.client_id} onChange={(v) => setForm({ ...form, client_id: v.trim() })} />
      <TextField label="Client secret" type="password" autoComplete="off" value={secret} onChange={setSecret}
                 hint={kept ? "One is stored. Leave empty to keep it." : "Stored encrypted and never shown again."} />
      <Checkbox label="Accept the directory's second factor" checked={form.trust_mfa} onChange={(v) => setForm({ ...form, trust_mfa: v })}
                hint="Only when the directory says it used one (amr: mfa). Otherwise the authenticator code is still asked here." />
      <Checkbox label="People can sign in with their company account" checked={form.enabled} onChange={(v) => setForm({ ...form, enabled: v })} />
      <p className="hint">Each person links their own account first, under Company account on the home page. Signatures still ask for the password of this system.</p>
      <div className="action-row"><Button variant="primary" onClick={() => setConfirm(true)} disabled={!form.issuer || !form.client_id}>Save settings</Button></div>
      <ReasonDialog open={confirm} title="Save single sign-on settings" onClose={() => setConfirm(false)} onConfirm={async (reason) => {
        await api.put("/api/v1/settings/sso", { issuer: form.issuer, client_id: form.client_id, client_secret: secret || null,
          trust_mfa: form.trust_mfa, enabled: form.enabled, row_version: form.row_version, reason });
        setConfirm(false); setSecret(""); setSaved(true); void current.reload();
      }} />
    </>
  );
}
