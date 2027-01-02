// What the screens for codes share: the shapes of the answers, and the scans that wait while there is no connection.
import type { ApiError } from "../api/client";

export const CODES = "/api/v1/codes";
export type KindInfo = { code: string; label: string; plural: string; fields: { code: string; label: string; changes: boolean }[]; usual: string[]; symbologies: string[]; public: boolean };
export type Catalogue = { kinds: KindInfo[]; symbologies: { code: string; label: string; linear: boolean; gs1: boolean }[]; layout: Layout; dpi: number[]; public_url: string | null;
  generate_at_once: number; labels_at_once: number; can: Record<"read" | "generate" | "control" | "settings", boolean> };
export type Layout = { width: number; height: number; dpi: number; show_company: boolean; show_logo: boolean; fields?: string[] };
export type Template = { id: string; name: string; kind: string; width_mm: number; height_mm: number; dpi: number; symbology: string; fields: string[]; show_company: boolean; show_logo: boolean; active: boolean; row_version: number };
export type CodeRow = { id: string; kind: string; record_id: string; symbology: string; content: string; number: string; title: string; status: string; status_reason: string | null; status_at: string | null; public: boolean;
  created_at: string; created_by_name: string; row_version: number; labels: number; last_printed: string | null; scans: number; last_scan: string | null };
export type PrintRow = { id: string; code_id: string; kind: string; record_id: string; number: string; title: string; symbology: string; layout: { width: number; height: number; dpi: number; sheet: boolean }; format: string; copies: number; serials: number;
  again: boolean; reason: string | null; sha256: string; printed_by_name: string; printed_at: string };
export type ScanRow = { id: string; code_id: string | null; kind: string | null; record_id: string | null; number: string | null; text: string; outcome: Outcome; finding: string | null; method: string; scanned_by_name: string | null; scanned_at: string };
export type CodeDetail = CodeRow & { symbology_name: string; symbol: { modules: [number, number]; least_module_mm: number; least_width_mm: number; quiet_zone: number }; out_of_date: string | null; replaced_by: string | null; status_by_name: string | null;
  prints?: PrintRow[]; scans: ScanRow[]; serials?: { commissioned: number; printed: number } };

export type Outcome = "ok" | "attention" | "stop" | "unknown" | "no_access";
export type Finding = { level: "attention" | "stop"; code: string; text: string };
export type Found = { kind: string; kind_label: string; id: string; number: string; title: string; status: string | null; facts: { label: string; value: string }[]; findings: Finding[]; actions: { label: string; to: string }[] };
export type Answer = { outcome: Outcome; text: string; read: { kind: string; parts: { ai: string; name: string; value: string }[]; number: string | null }; findings: Finding[]; records: Found[];
  pack: { serial: string; found: boolean; status: string | null; lot_number: string | null } | null; code: { id: string; status: string; symbology: string } | null;
  earlier: { times: number; last_at: string; last_by: string | null } | null; scanned_at: string; note: string | null };
export type Method = "camera" | "reader" | "typed" | "link";

export const OUTCOME: Record<Outcome, [string, "good" | "warn" | "bad" | "neutral"]> = {
  ok: ["Nothing against it", "good"], attention: ["Take note", "warn"], stop: ["Stop", "bad"], unknown: ["Not known", "bad"], no_access: ["No access", "warn"] };
export const CODE_STATUS: Record<string, [string, "good" | "warn" | "bad" | "neutral"]> = { active: ["in use", "good"], suspended: ["suspended", "warn"], revoked: ["revoked", "bad"], replaced: ["replaced", "neutral"] };
export const METHOD: Record<string, string> = { camera: "camera", reader: "handheld reader", typed: "typed", link: "link", public: "public page" };

/** Separators of GS1 fields, made visible: a person cannot see them and a text field would lose them. */
export const visible = (text: string) => text.replace(/\x1d/g, "<GS>");

// Scans made without a connection. They stay in this browser window only, and nothing is claimed about them until the
// server has answered: no record is kept on the device, so there is nothing old to show by mistake.
export type Waiting = { text: string; method: Method; at: string };
const KEY = "ardva.scans.waiting";
export function readWaiting(): Waiting[] { try { const v = JSON.parse(window.sessionStorage.getItem(KEY) ?? "[]"); return Array.isArray(v) ? v : []; } catch { return []; } }
export function keepWaiting(list: Waiting[]) { try { if (list.length) window.sessionStorage.setItem(KEY, JSON.stringify(list.slice(-200))); else window.sessionStorage.removeItem(KEY); } catch { /* shown while the page is open */ } }
export const noConnection = (e: ApiError) => e.code === "unreachable" && e.status === 0;
