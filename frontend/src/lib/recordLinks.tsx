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
  production_orders: { label: "Production order", to: (id) => `/production/orders/${id}` }, reagents: { label: "Reagent or standard", to: (id) => `/production/reagents/${id}` },
  oos: { label: "OOS investigation", to: (id) => `/production/oos/${id}` }, oot: { label: "Out-of-trend result", to: (id) => `/production/oot/${id}` },
  lots: { label: "Lot", to: (id) => `/warehouse/lots/${id}` }, assets: { label: "Asset", to: (id) => `/engineering/assets/${id}` },
  work_orders: { label: "Work order", to: (id) => `/engineering/work_orders/${id}` },
  calibrations: { label: "Calibration", to: (id) => `/engineering/calibrations/${id}` },
  qualifications: { label: "Qualification", to: (id) => `/engineering/qualifications/${id}` },
  points: { label: "Monitoring point", to: (id) => `/engineering/points/${id}` },
  stations: { label: "Pest control station", to: (id) => `/engineering/stations/${id}` },
  cleanings: { label: "Cleaning", to: (id) => `/engineering/cleanings/${id}` },
  waste: { label: "Waste", to: (id) => `/engineering/waste/${id}` },
  areas: { label: "Area", to: (id) => `/engineering/areas/${id}` },
  standards: { label: "Reference standard", to: (id) => `/engineering/standards/${id}` },
  impacts: { label: "Impact assessment", to: (id) => `/engineering/impacts/${id}` },
  permits: { label: "Permit to work", to: (id) => `/engineering/permits/${id}` },
  receipts: { label: "Goods receipt", to: (id) => `/warehouse/receipts/${id}` },
  requisitions: { label: "Requisition", to: (id) => `/warehouse/requisitions/${id}` },
  purchase_requests: { label: "Purchase request", to: (id) => `/warehouse/purchase_requests/${id}` },
  purchase_orders: { label: "Purchase order", to: (id) => `/warehouse/purchase_orders/${id}` },
  stocktakes: { label: "Stocktake", to: (id) => `/warehouse/stocktakes/${id}` },
  customers: { label: "Customer", to: (id) => `/warehouse/customers/${id}` },
  quotations: { label: "Quotation", to: (id) => `/warehouse/quotations/${id}` },
  orders: { label: "Sales order", to: (id) => `/warehouse/orders/${id}` },
  invoices: { label: "Invoice", to: (id) => `/warehouse/invoices/${id}` },
  dispatches: { label: "Dispatch", to: (id) => `/warehouse/dispatches/${id}` },
  materials: { label: "Material", to: (id) => `/warehouse/materials/${id}` },
  courses: { label: "Course", to: (id) => `/training/courses/${id}` }, sessions: { label: "Training session", to: (id) => `/training/sessions/${id}` },
  activities: { label: "Activity", to: (id) => `/training/activities/${id}` }, practicals: { label: "Practical training", to: (id) => `/training/practicals/${id}` },
  authorisations: { label: "Authorisation", to: (id) => `/training/authorisations/${id}` }, waivers: { label: "Training exception", to: (id) => `/training/waivers/${id}` },
  needs: { label: "Training need", to: (id) => `/training/needs/${id}` }, people: { label: "Training file", to: (id) => `/training/people/${id}` },
  effectiveness: { label: "Effectiveness check", to: () => "/modules/training/effectiveness" },
  locations: { label: "Location", to: (id) => `/warehouse/locations/${id}` },
};

// The prefixes of the standard numbering: yearly record numbers, and controlled documents by type.
const NUMBER = /\b((?:DEV|CAPA|CC|CMP|RET|RCL|AUD|OOS|OOT|LOT|GRN|MRQ|PO|SO|DSP|S|WO|CAL|QUAL|IMP|PTW|TS|OJT|AUT|TW|TN)-\d{4}-\d{2,5}|(?:SOP|BMR|SMF|POL|QM|PRT|SPEC|WI|STP|FRM|LBF|CUS|STD)-\d{3,5})\b/g;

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
