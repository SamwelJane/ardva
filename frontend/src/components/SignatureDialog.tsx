// The electronic signature dialog (21 CFR 11.50, 11.200; Annex 11 §14).
// It states what is being signed and the meaning of the signature, and asks
// for the password (and the authenticator code where the company requires it)
// every time. Nothing is signed if the credentials are wrong.
import React, { useState } from "react";
import { ApiError } from "../api/client";
import { Banner, Button, Dialog, ErrorBanner, TextArea, TextField } from "./ui";

export type SignatureInput = { reason: string; signature: { password: string; code?: string } };

export function SignatureDialog({ open, title, meaning, summary, signerName, needsCode, onSign, onClose,
  reasonRequired = true, reasonLabel = "Reason", askReason = true, blocked, children }: {
  open: boolean;
  title: string;
  meaning: string;
  summary: React.ReactNode;
  signerName: string;
  needsCode: boolean;
  onSign: (input: SignatureInput) => Promise<void>;
  onClose: () => void;
  reasonRequired?: boolean;
  reasonLabel?: string;
  askReason?: boolean;  // false where the record has its own fields for it, so that nothing typed here is lost
  /** something in the dialog still has to be chosen */
  blocked?: boolean;
  children?: React.ReactNode;
}) {
  const [reason, setReason] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const close = () => {
    setReason(""); setPassword(""); setCode(""); setError(null);
    onClose();
  };

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await onSign({ reason, signature: { password, ...(needsCode ? { code } : {}) } });
      setReason(""); setPassword(""); setCode("");
    } catch (e) {
      setError(e as ApiError);
      setPassword("");
      setCode("");
    } finally {
      setBusy(false);
    }
  };

  const ready = !blocked && (!reasonRequired || reason.trim().length >= 3) && password.length > 0 && (!needsCode || /^\d{6}$/.test(code));

  return (
    <Dialog open={open} title={title} onClose={close} footer={
      <>
        <Button type="button" onClick={close}>Cancel</Button>
        <Button type="submit" variant="primary" busy={busy} disabled={!ready} onClick={submit}>Sign</Button>
      </>
    }>
      <div className="sign-summary">{summary}</div>
      <Banner tone="info">
        You are signing as <strong>{signerName}</strong>. Meaning of this signature: <strong>{meaning}</strong>.
        Your signature is linked to this record and kept in the audit trail.
      </Banner>
      <ErrorBanner error={error} />
      {children}
      {askReason && <TextArea label={reasonLabel} value={reason} onChange={setReason} required={reasonRequired} maxLength={500}
                hint={reasonRequired ? "Kept with the signature and in the audit trail." : "Optional. Kept with the signature."} />}
      <TextField label="Password" type="password" autoComplete="current-password" value={password}
                 onChange={setPassword} required />
      {needsCode && (
        <TextField label="Authenticator code" inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}"
                   maxLength={6} value={code} onChange={setCode} hint="The 6-digit code from your authenticator app." />
      )}
    </Dialog>
  );
}
