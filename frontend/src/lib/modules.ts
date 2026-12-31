// How the system is classified: the seven modules in their order, each with the
// sub-modules of the approved design (numbered 1.1 to 7.11), and the screens
// that carry them, in the groups of the design's menu. The sidebar, the module
// overview pages and docs/modules.md are all made from this one list.
//
// A screen keeps the module its records belong to (`data`), which must be on
// for it to show. It is listed where the design places it; if that module is
// off in a company, it is listed under its own module instead, so it is never
// lost from the menu.

export type Screen = {
  to: string;                       // where the link goes
  label: string;
  subs: string[];                   // sub-module numbers it carries
  data?: string;                    // module the records belong to, if not the one it is listed in
  permission?: string | string[];   // any one of them is enough
  match?: string[];                 // record pages that belong to this screen (path prefixes)
};
export type MenuGroup = { label: string; screens: Screen[] };
export type SubModule = { no: string; name: string };
export type ModuleClass = { code: string; no: number; name: string; summary: string; subs: SubModule[]; groups: MenuGroup[] };

const DASHBOARDS: [string, string][] = [["executive", "Executive"], ["quality", "Quality assurance"], ["manufacturing", "Manufacturing"],
  ["laboratory", "Laboratory and QC"], ["engineering", "Engineering and assets"], ["maintenance", "Maintenance"], ["reliability", "Reliability"],
  ["validation", "Validation and compliance"], ["warehouse", "Warehouse and supply"], ["ai", "AI and models"]];

export const MODULES: ModuleClass[] = [
  {
    code: "documents", no: 1, name: "Document management",
    summary: "Controlled documents, templates, e-logbooks, batch record masters, issuance and SOP coverage.",
    subs: [
      { no: "1.1", name: "SOPs and controlled documents" }, { no: "1.2", name: "Templates and forms library" },
      { no: "1.3", name: "eLogbooks" }, { no: "1.4", name: "Historical paper logbooks" }, { no: "1.5", name: "Master batch records" },
      { no: "1.6", name: "Issuance and reconciliation" }, { no: "1.7", name: "Distribution and read-and-understood" },
      { no: "1.8", name: "Revision history" }, { no: "1.9", name: "Quality manual and site master file" },
      { no: "1.10", name: "Artwork and labels" }, { no: "1.11", name: "SOP coverage register" },
    ],
    groups: [
      { label: "Site documents", screens: [
        { to: "/modules/documents?group=site", label: "Quality manual and site master file", subs: ["1.9"] }] },
      { label: "SOPs and batch records", screens: [
        { to: "/modules/documents", label: "SOPs and controlled documents", subs: ["1.1", "1.6", "1.7", "1.8"], match: ["/documents/"] },
        { to: "/modules/production/mbrs", label: "Master batch records", subs: ["1.5"], data: "production", permission: "production.read", match: ["/production/mbrs/"] }] },
      { label: "Protocols and specifications", screens: [
        { to: "/modules/documents?group=protocols", label: "Protocols and test procedures", subs: ["1.1"] },
        { to: "/modules/production/specs", label: "Specifications", subs: ["1.1"], data: "production", permission: "production.read", match: ["/production/specs/"] }] },
      { label: "Logbooks and records", screens: [
        { to: "/modules/documents/logbooks", label: "Logbooks", subs: ["1.3", "1.4"], match: ["/logbooks/", "/paper-pages/"] },
        { to: "/modules/documents/templates", label: "Logbook templates", subs: ["1.2"] },
        { to: "/modules/documents?group=records", label: "Records and forms", subs: ["1.2"] }] },
    ],
  },
  {
    code: "quality", no: 2, name: "Quality management",
    summary: "Deviations, CAPA, change control, risk, audits, market complaints, returns, recalls and notifications.",
    subs: [
      { no: "2.1", name: "Deviations" }, { no: "2.2", name: "Data integrity incidents" }, { no: "2.3", name: "CAPA" },
      { no: "2.4", name: "Change control" }, { no: "2.5", name: "Risk assessment" }, { no: "2.6", name: "Audits and inspections" },
      { no: "2.7", name: "Market complaints" }, { no: "2.8", name: "Product returns" }, { no: "2.9", name: "Recalls" },
      { no: "2.10", name: "Market and regulatory notifications" }, { no: "2.11", name: "Lessons learned" },
      { no: "2.12", name: "Product registrations and variations" }, { no: "2.13", name: "Pharmacovigilance" },
    ],
    groups: [
      { label: "Events and change", screens: [
        { to: "/modules/quality", label: "Deviations", subs: ["2.1"], permission: ["deviation.report", "quality.read"], match: ["/deviations/"] },
        { to: "/modules/quality/capas", label: "CAPAs", subs: ["2.3"], match: ["/capas/"] },
        { to: "/modules/quality/changes", label: "Change control", subs: ["2.4"], permission: ["quality.read", "change.propose"], match: ["/quality/changes/"] },
        { to: "/modules/quality/audits", label: "Audits and inspections", subs: ["2.6"], permission: "quality.read", match: ["/quality/audits/"] }] },
      { label: "Market and product", screens: [
        { to: "/modules/quality/complaints", label: "Complaints", subs: ["2.7"], permission: "quality.read", match: ["/quality/complaints/"] },
        { to: "/modules/quality/returns", label: "Returned product", subs: ["2.8"], permission: "quality.read", match: ["/quality/returns/"] },
        { to: "/modules/quality/recalls", label: "Recalls", subs: ["2.9"], permission: "quality.read", match: ["/quality/recalls/"] }] },
    ],
  },
  {
    code: "warehouse", no: 3, name: "Warehouse, materials and sales",
    summary: "Suppliers, receipt, sampling, release, stock, dispensing, sales and distribution with lot traceability.",
    subs: [
      { no: "3.1", name: "Vendor and contractor management" }, { no: "3.2", name: "Material master" }, { no: "3.3", name: "Goods receipt" },
      { no: "3.4", name: "Quarantine and status labels" }, { no: "3.5", name: "Sampling" }, { no: "3.6", name: "Approval, rejection and release" },
      { no: "3.7", name: "Stock and storage" }, { no: "3.8", name: "Dispensing and issue to production" }, { no: "3.9", name: "Finished goods" },
      { no: "3.10", name: "Customers" }, { no: "3.11", name: "Sales orders and invoices" }, { no: "3.12", name: "Dispatch and distribution records" },
      { no: "3.13", name: "Customer returns" }, { no: "3.14", name: "Rejected materials and destruction" },
      { no: "3.15", name: "Controlled substances" }, { no: "3.16", name: "Serialisation and track and trace" },
    ],
    groups: [
      { label: "Inbound", screens: [
        { to: "/modules/quality/suppliers", label: "Suppliers and contractors", subs: ["3.1"], data: "quality", permission: "quality.read", match: ["/quality/suppliers/"] },
        { to: "/modules/warehouse/materials", label: "Material master", subs: ["3.2"], permission: "stock.read", match: ["/warehouse/materials/"] }] },
      { label: "Lots and stock", screens: [
        { to: "/modules/warehouse/lots", label: "Lots: receipt, quarantine, sampling and release", subs: ["3.3", "3.4", "3.5", "3.6", "3.7", "3.9", "3.15"], permission: "stock.read", match: ["/warehouse/lots/"] }] },
      { label: "Sales and distribution", screens: [
        { to: "/modules/warehouse/dispatches", label: "Dispatches", subs: ["3.12"], permission: "stock.read", match: ["/warehouse/dispatches/"] },
        { to: "/modules/warehouse/verify", label: "Serialisation: check a pack", subs: ["3.16"], permission: "stock.read" }] },
    ],
  },
  {
    code: "production", no: 4, name: "Production and QC laboratory",
    summary: "Batch planning and execution, QC testing, release, and process, cleaning and method validation.",
    subs: [
      { no: "4.1", name: "Production planning" }, { no: "4.2", name: "Batch record execution" }, { no: "4.3", name: "Line clearance and in-process checks" },
      { no: "4.4", name: "Room and equipment status" }, { no: "4.5", name: "QC samples and tests" }, { no: "4.6", name: "QC results and review" },
      { no: "4.7", name: "OOS and OOT" }, { no: "4.8", name: "Stability studies" }, { no: "4.9", name: "Reference standards, reagents and glassware" },
      { no: "4.10", name: "Retention samples" }, { no: "4.11", name: "Batch release" }, { no: "4.12", name: "Rework, reprocessing and recovery" },
      { no: "4.13", name: "Process and packaging validation" }, { no: "4.14", name: "Cleaning validation" }, { no: "4.15", name: "Hold-time studies" },
      { no: "4.16", name: "Technology transfer and new products" }, { no: "4.17", name: "Microbiology laboratory" },
      { no: "4.18", name: "Analytical method validation and transfer" }, { no: "4.19", name: "Contamination control strategy" },
      { no: "4.20", name: "Aseptic process simulation" }, { no: "4.21", name: "Sterilisation and filter integrity" },
      { no: "4.22", name: "Closure integrity and visual inspection" },
    ],
    groups: [
      { label: "Manufacturing", screens: [
        { to: "/modules/production/batches", label: "Batch records and release", subs: ["4.2", "4.3", "4.11"], permission: "production.read", match: ["/production/batches/"] }] },
      { label: "QC laboratory", screens: [
        { to: "/modules/production/samples", label: "QC samples and results", subs: ["4.5", "4.6"], permission: "production.read", match: ["/production/samples/"] },
        { to: "/modules/production/oos", label: "OOS investigations", subs: ["4.7"], permission: "production.read", match: ["/production/oos/"] },
        { to: "/modules/production/oot", label: "Out-of-trend results", subs: ["4.7"], permission: "production.read", match: ["/production/oot/"] },
        { to: "/modules/production/studies", label: "Stability studies", subs: ["4.8"], permission: "production.read", match: ["/production/studies/"] }] },
      { label: "Validation", screens: [
        { to: "/modules/production/methods", label: "Analytical methods", subs: ["4.18"], permission: "production.read", match: ["/production/methods/"] }] },
    ],
  },
  {
    code: "engineering", no: 5, name: "Facility and engineering",
    summary: "Assets, calibration, qualification, maintenance, reliability, utilities, cleanroom monitoring and premises.",
    subs: [
      { no: "5.1", name: "Asset management" }, { no: "5.2", name: "Tagging and status labels" }, { no: "5.3", name: "Calibration" },
      { no: "5.4", name: "Equipment qualification" }, { no: "5.5", name: "Preventive maintenance and inspections" },
      { no: "5.6", name: "Breakdowns and corrective maintenance" }, { no: "5.7", name: "Equipment performance" },
      { no: "5.8", name: "Batch failures linked to equipment" }, { no: "5.9", name: "Commissioning and decommissioning" },
      { no: "5.10", name: "Critical utilities" }, { no: "5.11", name: "Cleanroom environmental monitoring" },
      { no: "5.12", name: "Cleaning and disinfection of premises" }, { no: "5.13", name: "Pest control" }, { no: "5.14", name: "Waste management" },
      { no: "5.15", name: "Tooling and change parts" }, { no: "5.16", name: "Temperature mapping and transport validation" },
    ],
    groups: [
      { label: "Equipment", screens: [
        { to: "/modules/engineering/assets", label: "Assets and status labels", subs: ["5.1", "5.2"], permission: "eng.read", match: ["/engineering/assets/"] },
        { to: "/modules/engineering/calibrations", label: "Calibration", subs: ["5.3"], permission: "eng.read", match: ["/engineering/calibrations/"] },
        { to: "/modules/engineering/qualifications", label: "Qualification", subs: ["5.4"], permission: "eng.read", match: ["/engineering/qualifications/"] }] },
      { label: "Maintenance", screens: [
        { to: "/modules/engineering/work_orders", label: "Work orders", subs: ["5.5", "5.6"], permission: "eng.read", match: ["/engineering/work_orders/"] },
        { to: "/modules/engineering/reliability", label: "Equipment performance", subs: ["5.7"], permission: "eng.read" }] },
      { label: "Facilities and utilities", screens: [
        { to: "/modules/engineering/points", label: "Utilities and environmental monitoring", subs: ["5.10", "5.11"], permission: "eng.read", match: ["/engineering/points/"] },
        { to: "/modules/engineering/cleanings", label: "Cleaning and disinfection", subs: ["5.12"], permission: "eng.read", match: ["/engineering/cleanings/"] },
        { to: "/modules/engineering/stations", label: "Pest control", subs: ["5.13"], permission: "eng.read", match: ["/engineering/stations/"] },
        { to: "/modules/engineering/waste", label: "Waste", subs: ["5.14"], permission: "eng.read", match: ["/engineering/waste/"] }] },
    ],
  },
  {
    code: "analytics", no: 6, name: "Data analytics",
    summary: "Dashboards, KPIs, reports, product reviews, system validation, data integrity, AI governance and integrations.",
    subs: [
      { no: "6.1", name: "Dashboards" }, { no: "6.2", name: "Quality KPIs and management review (QSR)" }, { no: "6.3", name: "CQA and process trends" },
      { no: "6.4", name: "Product quality review" }, { no: "6.5", name: "Computerised system validation" }, { no: "6.6", name: "Data integrity programme" },
      { no: "6.7", name: "AI and model governance" }, { no: "6.8", name: "Reports and reporting framework" }, { no: "6.9", name: "Integrations" },
      { no: "6.10", name: "Validation master plan and status" }, { no: "6.11", name: "KPI dictionary" }, { no: "6.12", name: "Data refresh, quality and access" },
    ],
    groups: [
      { label: "Dashboards", screens: DASHBOARDS.map(([code, label]) => (
        { to: `/modules/analytics/${code}`, label, subs: ["6.1"], permission: "analytics.read" })) },
      { label: "Quality performance", screens: [
        { to: "/modules/analytics/kpis", label: "KPI catalogue", subs: ["6.2", "6.11"], permission: "analytics.read", match: ["/analytics/kpis/"] },
        { to: "/modules/quality/reviews", label: "Management reviews", subs: ["6.2"], data: "quality", permission: "quality.read", match: ["/quality/reviews/"] },
        { to: "/modules/production/trends", label: "Process trends", subs: ["6.3"], data: "production", permission: "production.read" },
        { to: "/modules/analytics/reports", label: "Numbered reports", subs: ["6.8"], permission: "analytics.read", match: ["/governance/reports/"] }] },
      { label: "Validation and data integrity", screens: [
        { to: "/modules/analytics/systems", label: "Computerised systems and data integrity", subs: ["6.5", "6.6"], permission: "analytics.read", match: ["/governance/systems/"] },
        { to: "/modules/analytics/vmp", label: "Validation master plan", subs: ["6.10"], permission: "analytics.read", match: ["/governance/vmp/"] },
        { to: "/modules/analytics/protocols", label: "Validation protocols", subs: ["6.5"], permission: "analytics.read", match: ["/validation/"] },
        { to: "/modules/analytics/test_deviations", label: "Test deviations", subs: ["6.5"], permission: "analytics.read" },
        { to: "/modules/analytics/models", label: "AI register", subs: ["6.7"], permission: "analytics.read", match: ["/governance/models/"] }] },
      { label: "Integrations and data", screens: [
        { to: "/modules/analytics/integrations", label: "Integrations", subs: ["6.9"], permission: "integration.manage" },
        { to: "/modules/analytics/imports", label: "Imports", subs: ["6.9"], permission: "analytics.read", match: ["/governance/imports/"] },
        { to: "/modules/analytics/runs", label: "Migration loads", subs: ["6.9"], permission: "analytics.read", match: ["/governance/runs/"] }] },
    ],
  },
  {
    code: "training", no: 7, name: "Training and personnel",
    summary: "Training topics, material, schedules, assessments, qualification, and personnel hygiene, gowning and visitors.",
    subs: [
      { no: "7.1", name: "Training topics from SOPs" }, { no: "7.2", name: "Training material" }, { no: "7.3", name: "Training schedule" },
      { no: "7.4", name: "Question banks" }, { no: "7.5", name: "Assessments and automatic marking" },
      { no: "7.6", name: "Curricula and qualification by role" }, { no: "7.7", name: "Training records and certificates" },
      { no: "7.8", name: "Effectiveness and retraining" }, { no: "7.9", name: "Organisation, job descriptions and delegation" },
      { no: "7.10", name: "Personnel hygiene, health and gowning" }, { no: "7.11", name: "Visitors, contractors and site access" },
    ],
    groups: [
      { label: "Training programme", screens: [
        { to: "/modules/training", label: "My training", subs: ["7.1", "7.4", "7.5"], match: ["/training/"] },
        { to: "/modules/training/curricula", label: "Curricula by role", subs: ["7.6"], permission: "training.read" },
        { to: "/modules/training/qualifications", label: "Qualifications", subs: ["7.6"], permission: "training.read" }] },
      { label: "Records and effectiveness", screens: [
        { to: "/modules/training/matrix", label: "Training records", subs: ["7.7"], permission: "training.read" },
        { to: "/modules/training/effectiveness", label: "Effectiveness checks", subs: ["7.8"], permission: "training.read" }] },
      { label: "People and site", screens: [
        { to: "/modules/training/visitors", label: "Visitors and contractors", subs: ["7.11"], permission: "visitors.manage" }] },
    ],
  },
];

export const MODULE_ORDER = MODULES.map((m) => m.code);
const SUB_NAME: Record<string, string> = Object.fromEntries(MODULES.flatMap((m) => m.subs.map((s) => [s.no, s.name])));
export const subTitle = (subs: string[]) => subs.map((n) => `${n} ${SUB_NAME[n] ?? ""}`.trim()).join(", ");

export type NavModule = { code: string; name: string; groups: MenuGroup[] };

// The menu for one person: the modules that are on, in their order, with the
// screens they may open.
export function menuFor(on: Set<string>, allowed: (s: Screen) => boolean, names: Record<string, string> = {}): NavModule[] {
  const placed: Record<string, MenuGroup[]> = {};
  const other: Record<string, Screen[]> = {};
  for (const m of MODULES) {
    for (const g of m.groups) {
      for (const s of g.screens) {
        const data = s.data ?? m.code;
        if (!on.has(data) || !allowed(s)) continue;
        if (on.has(m.code)) {
          const groups = (placed[m.code] ??= []);
          let group = groups.find((x) => x.label === g.label);
          if (!group) { group = { label: g.label, screens: [] }; groups.push(group); }
          group.screens.push(s);
        } else {
          (other[data] ??= []).push(s);
        }
      }
    }
  }
  return MODULES.filter((m) => on.has(m.code)).map((m) => ({
    code: m.code, name: names[m.code] ?? m.name,
    groups: [...(placed[m.code] ?? []), ...(other[m.code] ? [{ label: "Other screens", screens: other[m.code] }] : [])],
  })).filter((m) => m.groups.length > 0);
}

// Where a page is in the menu: the screen whose link or record pages match it best. A link with a query string (one
// group of documents) counts only when the whole address is the same.
export type Place = { module: NavModule; group: MenuGroup; screen: Screen; isScreen: boolean };
export function placeOf(menu: NavModule[], full: string): Place | null {
  const path = full.split("?")[0];
  let best: [number, Place] | null = null;
  for (const m of menu) for (const g of m.groups) for (const s of g.screens) {
    for (const p of [s.to, ...(s.match ?? [])]) {
      const hit = p.includes("?") ? full === p : p.endsWith("/") ? path.startsWith(p) : path === p;
      if (hit && (!best || p.length > best[0])) best = [p.length, { module: m, group: g, screen: s, isScreen: !p.endsWith("/") }];
    }
  }
  return best ? best[1] : null;
}
export const moduleOfPath = (menu: NavModule[], full: string): string | null => placeOf(menu, full)?.module.code ?? null;
