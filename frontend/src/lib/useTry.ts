import { useState } from "react";
import type { ApiError } from "../api/client";
/** Runs one change: a busy button, the server's answer when it refuses, and the fresh record after it. */
export function useTry(reload?: () => unknown) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const run = async (fn: () => Promise<unknown>, again = true) => { setBusy(true); setError(null); try { await fn(); if (again) await reload?.(); return true; } catch (e) { setError(e as ApiError); return false; } finally { setBusy(false); } };
  return { busy, error, run, setError };
}
