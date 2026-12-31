// Records of every kind: where each opens and what it is called; and numbers such as DEV-2026-0004 or SOP-0001 inside
// text, which open the record or document they name. The text itself is always shown exactly as it was recorded.
import React from "react";
import { formatDate } from "./dates";
import { Link } from "./router";

export type Found = { kind: string; id: string; number: string; title: string; status: string };
export const RECORD_KINDS: Record<string, { label: string; to: (id: string) => string }> = {
  deviations: { label: "Deviation", to: (id) => `/deviations/${id}` }, capas: { label: "CAPA", to: (id) => `/capas/${id}` },
  changes: { label: "Change", to: (id) => `/quality/changes/${id}` }, complaints: { label: "Complaint", to: (id) => `/quality/complaints/${id}` },
  returns: { label: "Returned product", to: (id) => `/quality/returns/${id}` }, recalls: { label: "Recall", to: (id) => `/quality/recalls/${id}` },
  audits: { label: "Audit", to: (id) => `/quality/audits/${id}` }, suppliers: { label: "Supplier", to: (id) => `/quality/suppliers/${id}` },
  batches: { label: "Batch", to: (id) => `/production/batches/${id}` }, samples: { label: "Sample", to: (id) => `/production/samples/${id}` },
  oos: { label: "OOS investigation", to: (id) => `/production/oos/${id}` }, oot: { label: "Out-of-trend result", to: (id) => `/production/oot/${id}` },
  lots: { label: "Lot", to: (id) => `/warehouse/lots/${id}` }, assets: { label: "Asset", to: (id) => `/engineering/assets/${id}` },
  work_orders: { label: "Work order", to: (id) => `/engineering/work_orders/${id}` },
};

// The prefixes of the standard numbering: yearly record numbers, and controlled documents by type.
const NUMBER = /\b((?:DEV|CAPA|CC|CMP|RET|RCL|AUD|OOS|OOT|LOT|S)-\d{4}-\d{2,5}|(?:SOP|BMR|SMF|POL|QM|PRT|SPEC|WI|STP|FRM|LBF)-\d{3,5})\b/g;

export function linkNumbers(text: string): React.ReactNode {
  const parts = text.split(NUMBER);
  if (parts.length === 1) return text;
  return <>{parts.map((p, i) => (i % 2 ? <Link key={i} to={`/find?number=${encodeURIComponent(p)}`}>{p}</Link> : p))}</>;
}

/** A value as people read it: a lone date in words, numbers of records as links. Anything else is left as it is. */
export function shown(v: React.ReactNode, links = true): React.ReactNode {
  if (typeof v !== "string") return React.isValidElement(v) ? readable(v, links) : v;
  if (/^\d{4}-\d{2}-\d{2}$/.test(v)) return formatDate(v);
  return links ? linkNumbers(v) : v;
}

// Cells such as <>{due_date}<chip/></>: the dates inside a fragment or a plain element, never inside another component.
function readable(el: React.ReactElement, links: boolean): React.ReactNode {
  const kids = (el.props as { children?: React.ReactNode }).children;
  if (kids === undefined || (typeof el.type !== "string" && el.type !== React.Fragment)) return el;
  const each = (k: React.ReactNode): React.ReactNode => (Array.isArray(k) ? k.map(each) : shown(k, links && el.type !== "a"));
  const next = Array.isArray(kids) ? kids.map(each) : [each(kids)];
  return React.cloneElement(el, undefined, ...next);
}
