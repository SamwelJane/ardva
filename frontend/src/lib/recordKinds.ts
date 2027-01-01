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
  "/warehouse/lots": { table: "stock.lot", filters: [["material_name", "Material"], ["supplier_name", "Supplier"], ["location", "Location"]] },
  "/warehouse/locations": { table: "stock.location", filters: [["zone", "Zone"], ["storage_class", "Storage"]] },
  "/warehouse/receipts": { table: "stock.goods_receipt", filters: [["supplier_name", "Supplier"]] },
  "/warehouse/requisitions": { table: "stock.requisition", filters: [["purpose", "For"], ["requested_by_name", "Requested by"]] },
  "/warehouse/stocktakes": { table: "stock.stocktake" },
  "/warehouse/purchase_requests": { table: "stock.purchase_request", filters: [["material_name", "Material"], ["requested_by_name", "Requested by"]] },
  "/warehouse/purchase_orders": { table: "stock.purchase_order", filters: [["supplier_name", "Supplier"]] },
  "/warehouse/customers": { table: "stock.customer", filters: [["kind", "Kind"]] },
  "/warehouse/quotations": { table: "stock.quotation", filters: [["customer_name", "Customer"]] },
  "/warehouse/orders": { table: "stock.sales_order", filters: [["customer_name", "Customer"]] },
  "/warehouse/invoices": { table: "stock.invoice", filters: [["customer_name", "Customer"]] },
  "/warehouse/dispatches": { table: "stock.dispatch", filters: [["customer", "Customer"]] },
  "/production/mbrs": { table: "prod.mbr", filters: [["product", "Product"]] },
  "/production/orders": { table: "prod.production_order", filters: [["product", "Product"], ["priority", "Priority"]] },
  "/production/batches": { table: "prod.batch", filters: [["product", "Product"], ["line", "Line"], ["kind", "Kind"]] },
  "/production/reagents": { table: "lab.reagent", filters: [["kind", "Kind"]] },
  "/production/specs": { table: "lab.spec" },
  "/production/methods": { table: "lab.method", filters: [["technique", "Technique"], ["basis", "Basis"]] },
  "/production/samples": { table: "lab.sample", filters: [["source_kind", "Sample of"], ["sample_type", "Kind of sample"], ["spec_number", "Specification"], ["priority", "Priority"]] },
  "/production/oos": { table: "lab.oos", filters: [["outcome", "Outcome"], ["test_key", "Test"]] },
  "/production/oot": { table: "lab.oot", filters: [["source", "Found by"]] },
  "/production/studies": { table: "lab.stability_study", filters: [["product", "Product"], ["study_type", "Study"]] },
  "/engineering/assets": { table: "eng.asset", filters: [["kind", "Kind"], ["fit_for_use", "Fit for use"], ["condition", "Condition"], ["criticality", "Criticality"], ["qualification", "Qualification"], ["location", "Location"]] },
  "/engineering/calibrations": { table: "eng.calibration", filters: [["result", "Result"], ["asset_number", "Asset"]] },
  "/engineering/qualifications": { table: "eng.qualification", filters: [["stage", "Stage"], ["asset_number", "Asset"]] },
  "/engineering/work_orders": { table: "eng.work_order", filters: [["stage", "Stage"], ["kind", "Kind"], ["priority", "Priority"], ["asset_number", "Asset"], ["assigned_to_name", "Technician"]] },
  "/engineering/points": { table: "eng.monitoring_point", filters: [["area", "Area"], ["kind", "Kind"], ["grade", "Grade"]] },
  "/engineering/cleanings": { table: "eng.cleaning", filters: [["asset_number", "Asset"], ["cleaning_type", "Kind"]] },
  "/engineering/stations": { table: "eng.pest_station", filters: [["kind", "Kind"], ["zone", "Zone"]] },
  "/engineering/waste": { table: "eng.waste", filters: [["category", "Category"], ["contractor", "Contractor"]] },
  "/engineering/areas": { table: "eng.area", filters: [["kind", "Kind"], ["grade", "Grade"]] },
  "/engineering/standards": { table: "eng.standard", filters: [["measures", "Measures"]] },
  "/engineering/impacts": { table: "eng.impact", filters: [["source", "Because of"], ["conclusion", "Conclusion"], ["asset_number", "Asset"]] },
  "/engineering/permits": { table: "eng.permit", filters: [["kind", "Kind"], ["asset_number", "Asset"]] },
  "/training/courses": { table: "training.course", filters: [["category", "Kind"], ["format", "How"]] },
  "/training/sessions": { table: "training.session", filters: [["course_title", "Course"], ["trainer_name", "Trainer"]] },
  "/training/activities": { table: "training.activity", filters: [["kind", "Kind of work"], ["risk", "Risk"], ["department_name", "Department"]] },
  "/training/practicals": { table: "training.practical", filters: [["activity_title", "Activity"], ["person_name", "Person"], ["trainer_name", "Trainer"]] },
  "/training/authorisations": { table: "training.authorisation", filters: [["activity_title", "Activity"], ["person_name", "Person"]] },
  "/training/waivers": { table: "training.waiver", filters: [["kind", "Kind"], ["person_name", "Person"]] },
  "/training/needs": { table: "training.need", filters: [["source", "Because of"]] },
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
export const isLate = (r: Rec) => r.overdue === true || r.review_overdue === true || r.review_due === true || r.licence_expired === true
  || (r.status === "active" && Boolean(r.calibration_days) && (!r.calibration_due || String(r.calibration_due) < today()))
  || (r.status === "active" && Boolean(r.next_due) && String(r.next_due) < today())
  || (r.status === "released" && Boolean(r.expiry_date) && String(r.expiry_date) < today() && Number(r.balance ?? 0) > 0);
