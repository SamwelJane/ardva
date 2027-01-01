// Per kind of record (its page and kind): what its list can be filtered on, and where the audit trail keeps it.
import type { Rec } from "../pages/qualitySpecs";

const KINDS: Record<string, { table: string; filters?: [string, string][] }> = {
  "/quality/changes": { table: "quality.change_request", filters: [["risk", "Risk"], ["change_type", "Kind of change"], ["proposed_by_name", "Proposed by"]] },
  "/quality/complaints": { table: "quality.complaint", filters: [["classification", "Class"], ["category", "Kind"], ["investigator_name", "Investigator"]] },
  "/quality/returns": { table: "quality.product_return", filters: [["disposition", "Decision"], ["customer", "Returned by"]] },
  "/quality/recalls": { table: "quality.recall", filters: [["recall_class", "Class"], ["recall_level", "Down to"]] },
  "/quality/suppliers": { table: "quality.supplier", filters: [["kind", "Supplies"], ["risk", "Risk"]] },
  "/quality/audits": { table: "quality.audit", filters: [["kind", "Kind"], ["department_name", "Department"]] },
  "/quality/reviews": { table: "quality.management_review" },
  "/warehouse/materials": { table: "stock.material", filters: [["kind", "Kind"]] },
  "/warehouse/lots": { table: "stock.lot", filters: [["material_name", "Material"], ["supplier_name", "Supplier"]] },
  "/warehouse/dispatches": { table: "stock.dispatch", filters: [["customer", "Customer"]] },
  "/production/mbrs": { table: "prod.mbr", filters: [["product", "Product"]] },
  "/production/batches": { table: "prod.batch", filters: [["product", "Product"]] },
  "/production/specs": { table: "lab.spec" },
  "/production/methods": { table: "lab.method", filters: [["technique", "Technique"], ["basis", "Basis"]] },
  "/production/samples": { table: "lab.sample", filters: [["source_kind", "Sample of"], ["spec_number", "Specification"]] },
  "/production/oos": { table: "lab.oos", filters: [["outcome", "Outcome"], ["test_key", "Test"]] },
  "/production/oot": { table: "lab.oot", filters: [["source", "Found by"]] },
  "/production/studies": { table: "lab.stability_study", filters: [["product", "Product"], ["study_type", "Study"]] },
  "/engineering/assets": { table: "eng.asset", filters: [["kind", "Kind"], ["fit_for_use", "Fit for use"], ["qualification", "Qualification"], ["location", "Location"]] },
  "/engineering/calibrations": { table: "eng.calibration", filters: [["result", "Result"], ["asset_number", "Asset"]] },
  "/engineering/qualifications": { table: "eng.qualification", filters: [["stage", "Stage"], ["asset_number", "Asset"]] },
  "/engineering/work_orders": { table: "eng.work_order", filters: [["kind", "Kind"], ["asset_number", "Asset"], ["assigned_to_name", "Technician"]] },
  "/engineering/points": { table: "eng.monitoring_point", filters: [["area", "Area"], ["kind", "Kind"], ["grade", "Grade"]] },
  "/engineering/cleanings": { table: "eng.cleaning", filters: [["asset_number", "Asset"], ["cleaning_type", "Kind"]] },
  "/engineering/stations": { table: "eng.pest_station", filters: [["kind", "Kind"], ["zone", "Zone"]] },
  "/engineering/waste": { table: "eng.waste", filters: [["category", "Category"], ["contractor", "Contractor"]] },
  "/governance/systems": { table: "gov.system", filters: [["gamp_category", "GAMP category"], ["owner_name", "Owner"]] },
  "/governance/vmp": { table: "gov.vmp_item", filters: [["kind", "Kind"]] },
  "/governance/models": { table: "gov.ai_model" },
  "/governance/imports": { table: "gov.import_run", filters: [["source", "Source"]] },
  "/governance/reports": { table: "analytics.report", filters: [["kind", "Report"]] },
  "/governance/runs": { table: "migration.run", filters: [["kind", "Records"]] },
  "/validation/protocols": { table: "val.protocol" },
  "/validation/test_deviations": { table: "val.test_deviation", filters: [["classification", "Class"]] },
};

const ABBREVIATIONS = new Set(["dq", "iq", "oq", "pq", "hplc", "uv", "gc"]);
const word = (v: string) => (v === "true" ? "yes" : v === "false" ? "no" : ABBREVIATIONS.has(v) ? v.toUpperCase() : v.replace(/_/g, " "));
export const auditTable = (key: string) => KINDS[key]?.table;
export const kindFilters = (key: string) => (KINDS[key]?.filters ?? []).map(([field, label]) => ({
  key: field, label, word, of: (r: Rec) => (r[field] === null || r[field] === undefined ? null : String(r[field])) }));
const today = () => new Date().toISOString().slice(0, 10);
/** Overdue, by whichever of these the kind of record has: its own mark, a calibration, or an expiry with stock left. */
export const isLate = (r: Rec) => r.overdue === true || r.review_overdue === true || r.review_due === true
  || (r.status === "active" && Boolean(r.calibration_days) && (!r.calibration_due || String(r.calibration_due) < today()))
  || (r.status === "active" && Boolean(r.next_due) && String(r.next_due) < today())
  || (r.status === "released" && Boolean(r.expiry_date) && String(r.expiry_date) < today() && Number(r.balance ?? 0) > 0);
