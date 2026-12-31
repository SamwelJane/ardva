// Confirms a change that needs a reason for the audit trail.
import React, { useState } from "react";
import { ApiError } from "../api/client";
import { Button, Dialog, ErrorBanner, TextArea } from "./ui";

export function ReasonDialog({ open, title, children, action = "Save", tone = "primary", onConfirm, onClose }: {
  open: boolean;
  title: string;
  children?: React.ReactNode;
  action?: string;
  tone?: "primary" | "danger";
  onConfirm: (reason: string) => Promise<void>;
  onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const close = () => { setReason(""); setError(null); onClose(); };
  const confirm = async () => {
    setBusy(true);
    setError(null);
    try {
      await onConfirm(reason.trim());
      setReason("");
    } catch (e) {
      setError(e as ApiError);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} title={title} onClose={close} footer={
      <>
        <Button type="button" onClick={close}>Cancel</Button>
        <Button type="submit" variant={tone} busy={busy} disabled={reason.trim().length < 3} onClick={confirm}>{action}</Button>
      </>
    }>
      {children}
      <ErrorBanner error={error} />
      <TextArea label="Reason" value={reason} onChange={setReason} required maxLength={500}
                hint="Kept in the audit trail with this change." />
    </Dialog>
  );
}
