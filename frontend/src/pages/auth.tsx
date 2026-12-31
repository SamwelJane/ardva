// Sign-in, authenticator set-up, authenticator code and password change.
import React, { useEffect, useState } from "react";
import { ApiError, api } from "../api/client";
import type { Stage } from "../api/types";
import { Banner, Button, ErrorBanner, TextField } from "../components/ui";

function AuthCard({ title, intro, children }: { title: string; intro?: string; children: React.ReactNode }) {
  return (
    <main className="auth-page">
      <div className="auth-card">
        <div className="brand-mark" aria-hidden="true">A</div>
        <p className="brand-name">Ad Solutions</p>
        <h1>{title}</h1>
        {intro && <p className="intro">{intro}</p>}
        {children}
      </div>
    </main>
  );
}

export function SignIn({ onStage, notice }: { onStage: (s: Stage) => void; notice?: string }) {
  const [mode, setMode] = useState<"password" | "badge" | "sso">("password");
  const [company, setCompany] = useState(() => localStorageGet("ardva.company") ?? "");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [badge, setBadge] = useState("");
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "sso") {
        const { url } = await api.post<{ url: string }>("/api/v1/auth/sso/start", { company_code: company });
        localStorageSet("ardva.company", company);
        window.location.assign(url);
        return;
      }
      const out = mode === "password"
        ? await api.post<{ stage: Stage }>("/api/v1/auth/sign-in", { company_code: company, username, password })
        : await api.post<{ stage: Stage }>("/api/v1/auth/badge-sign-in", { company_code: company, badge, pin });
      localStorageSet("ardva.company", company);
      onStage(out.stage);
    } catch (err) {
      setError(err as ApiError);
      setPassword("");
      setPin("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthCard title="Sign in">
      {notice && <Banner tone="warning">{notice}</Banner>}
      <div className="segmented" role="tablist" aria-label="How to sign in">
        <button type="button" role="tab" aria-selected={mode === "password"} onClick={() => setMode("password")}>
          User name and password
        </button>
        <button type="button" role="tab" aria-selected={mode === "badge"} onClick={() => setMode("badge")}>
          Badge and PIN
        </button>
        <button type="button" role="tab" aria-selected={mode === "sso"} onClick={() => setMode("sso")}>
          Company account
        </button>
      </div>
      <form onSubmit={submit} className="stack">
        <ErrorBanner error={error} />
        <TextField label="Company code" value={company} onChange={(v) => setCompany(v.toUpperCase())}
                   autoComplete="organization" required maxLength={20} />
        {mode === "password" ? (
          <>
            <TextField label="User name" value={username} onChange={setUsername} autoComplete="username" required />
            <TextField label="Password" type="password" value={password} onChange={setPassword}
                       autoComplete="current-password" required />
          </>
        ) : mode === "sso" ? (
          <p className="hint">You will sign in at your company's own directory. Link your account first, from the home page.</p>
        ) : (
          <>
            <TextField label="Badge" value={badge} onChange={setBadge} autoComplete="off" required
                       hint="Scan your badge or type its number." />
            <TextField label="PIN" type="password" inputMode="numeric" value={pin} onChange={setPin}
                       autoComplete="off" required maxLength={8} />
          </>
        )}
        <Button type="submit" variant="primary" busy={busy}>{mode === "sso" ? "Continue" : "Sign in"}</Button>
      </form>
      <p className="fineprint">Use only your own account. Every sign-in is recorded.</p>
    </AuthCard>
  );
}

export function MfaEnrol({ onStage }: { onStage: (s: Stage) => void }) {
  const [setup, setSetup] = useState<{ secret: string; uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    api.post<{ secret: string; uri: string }>("/api/v1/auth/mfa/enrol/start")
      .then(setSetup).catch((e) => setError(e as ApiError));
  }, []);

  const confirm = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onStage((await api.post<{ stage: Stage }>("/api/v1/auth/mfa/enrol/confirm", { code })).stage);
    } catch (err) {
      setError(err as ApiError);
      setCode("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthCard title="Set up your authenticator"
              intro="Your company asks for a code from an authenticator app each time you sign in.">
      <ErrorBanner error={error} />
      {setup && (
        <ol className="steps">
          <li>Open your authenticator app and add an account.</li>
          <li>Enter this set-up key: <code className="secret" aria-label="set-up key">{setup.secret.match(/.{1,4}/g)?.join(" ")}</code>
            <a className="small-link" href={setup.uri}>Open in an authenticator app on this device</a></li>
          <li>Type the 6-digit code the app shows.</li>
        </ol>
      )}
      <form onSubmit={confirm} className="stack">
        <TextField label="Code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code}
                   onChange={setCode} required />
        <Button type="submit" variant="primary" busy={busy} disabled={!/^\d{6}$/.test(code)}>Confirm</Button>
      </form>
    </AuthCard>
  );
}

export function MfaVerify({ onStage }: { onStage: (s: Stage) => void }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onStage((await api.post<{ stage: Stage }>("/api/v1/auth/mfa/verify", { code })).stage);
    } catch (err) {
      setError(err as ApiError);
      setCode("");
    } finally {
      setBusy(false);
    }
  };
  return (
    <AuthCard title="Enter your code" intro="Open your authenticator app and type the 6-digit code.">
      <form onSubmit={submit} className="stack">
        <ErrorBanner error={error} />
        <TextField label="Code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code}
                   onChange={setCode} required autoFocus />
        <Button type="submit" variant="primary" busy={busy} disabled={!/^\d{6}$/.test(code)}>Continue</Button>
      </form>
    </AuthCard>
  );
}

export function ChangePassword({ onStage, forced }: { onStage: (s: Stage) => void; forced: boolean }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const mismatch = again.length > 0 && again !== next;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onStage((await api.post<{ stage: Stage }>("/api/v1/auth/password",
        { current_password: current, new_password: next })).stage);
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(false);
    }
  };
  return (
    <AuthCard title={forced ? "Choose a new password" : "Change your password"}
              intro={forced ? "Your password is temporary or has expired. Choose a new one to continue." : undefined}>
      <form onSubmit={submit} className="stack">
        <ErrorBanner error={error} />
        <TextField label="Current password" type="password" autoComplete="current-password" value={current}
                   onChange={setCurrent} required />
        <TextField label="New password" type="password" autoComplete="new-password" value={next} onChange={setNext}
                   required hint="At least 12 characters. A few unrelated words work well. Do not use your name." />
        <TextField label="New password again" type="password" autoComplete="new-password" value={again}
                   onChange={setAgain} required error={mismatch ? "The two passwords are different." : undefined} />
        <Button type="submit" variant="primary" busy={busy} disabled={!current || !next || next !== again}>
          Save password
        </Button>
      </form>
    </AuthCard>
  );
}

// Only the company code is remembered on the device, for convenience.
function localStorageGet(key: string): string | null {
  try { return window.localStorage.getItem(key); } catch { return null; }
}
function localStorageSet(key: string, value: string): void {
  try { window.localStorage.setItem(key, value); } catch { /* storage unavailable */ }
}
