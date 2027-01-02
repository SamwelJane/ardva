// The quality command centre on Home: what needs attention across the records, and the figures of each area the person
// may read. Every figure is counted by the server from the records and opens the list behind it; nothing is estimated.
import { useState } from "react";
import type { DocumentSummary, Overview } from "../api/types";
import { PanelChart, type Panel } from "../components/PanelChart";
import { Icon, type IconName } from "../components/icons";
import { Chip, ErrorBanner, Loading } from "../components/ui";
import { Link } from "../lib/router";
import { useCan } from "../lib/session";
import type { useApi } from "../lib/useApi";
import { DocumentFigures, Figure } from "./Home";

type Item = { key: string; label: string; to: string; note?: (c: Record<string, number>) => string | undefined; late?: string; soon?: string };
type AreaCode = "quality" | "production" | "engineering" | "warehouse" | "training";
const some = (n: number, words: string) => (n > 0 ? `${n} ${words}` : undefined);
const list = (...xs: (string | undefined)[]) => xs.filter(Boolean).join(", ") || undefined;

/** late, soon: the count behind a red or amber word on the figure. */
const AREAS: { code: AreaCode; label: string; acts: string[]; items: Item[] }[] = [
  { code: "quality", label: "Quality", acts: ["deviation.triage", "deviation.approve", "capa.manage", "capa.verify", "change.approve", "change.assess", "audit.manage", "supplier.approve"], items: [
    { key: "deviations_open", label: "Open deviations", to: "/modules/quality", late: "deviations_overdue", note: (c) => list(some(c.deviations_critical, "critical"), some(c.deviations_to_classify, "to classify"), some(c.deviations_to_approve, "to approve")) },
    { key: "capas_open", label: "CAPAs to do", to: "/modules/quality/capas?status=open", late: "capas_overdue" },
    { key: "capas_to_check", label: "CAPA effectiveness checks", to: "/modules/quality/capas?status=implemented", soon: "capas_check_due" },
    { key: "changes_open", label: "Open changes", to: "/modules/quality/changes", note: (c) => list(some(c.changes_to_assess, "to assess"), some(c.changes_to_decide, "to decide")) },
    { key: "findings_open", label: "Open audit findings", to: "/modules/quality/audits?status=reported", late: "findings_overdue" },
    { key: "audits_upcoming", label: "Audits in the next 60 days", to: "/modules/quality/audits?status=planned", late: "audits_late" },
    { key: "complaints_open", label: "Open complaints", to: "/modules/quality/complaints", late: "complaints_overdue" },
    { key: "suppliers_review_due", label: "Suppliers due for review", to: "/modules/quality/suppliers?view=late", soon: "suppliers_review_due" }] },
  { code: "production", label: "Production and laboratory", acts: ["batch.execute", "batch.release", "sample.manage", "result.enter", "result.review", "oos.investigate", "oos.approve"], items: [
    { key: "batches_running", label: "Batches in progress", to: "/modules/production/batches?status=in_progress", note: (c) => some(c.batches_planned, "waiting for line clearance") },
    { key: "batches_to_release", label: "Batches awaiting QA", to: "/modules/production/batches?status=completed" },
    { key: "samples_testing", label: "Samples in testing", to: "/modules/production/samples?status=testing", note: (c) => some(c.samples_to_review, "awaiting review") },
    { key: "oos_open", label: "Open OOS investigations", to: "/modules/production/oos", note: (c) => some(c.oos_to_approve, "awaiting QA") },
    { key: "oot_open", label: "Open out-of-trend results", to: "/modules/production/oot" },
    { key: "pulls_overdue", label: "Stability pulls overdue", to: "/modules/production/studies?view=late", late: "pulls_overdue" }] },
  { code: "engineering", label: "Engineering", acts: ["calibration.perform", "calibration.review", "maintenance.perform", "maintenance.verify", "asset.manage", "em.manage"], items: [
    { key: "assets_active", label: "Assets in service", to: "/modules/engineering/assets?status=active", note: (c) => some(c.assets_not_fit, "not fit for use") },
    { key: "calibrations_overdue", label: "Calibrations overdue", to: "/modules/engineering/assets?view=late", late: "calibrations_overdue" },
    { key: "maintenance_overdue", label: "Maintenance tasks overdue", to: "/modules/engineering/assets?view=maintenance_overdue", late: "maintenance_overdue" },
    { key: "work_open", label: "Open work orders", to: "/modules/engineering/work_orders", note: (c) => list(some(c.breakdowns_open, "breakdowns"), some(c.work_to_verify, "more to verify")) },
    { key: "excursions_open", label: "Open excursions", to: "/modules/engineering/points?view=excursion" }] },
  { code: "warehouse", label: "Warehouse", acts: ["stock.receive", "stock.move", "lot.release", "dispatch.manage", "material.manage"], items: [
    { key: "lots_quarantine", label: "Lots in quarantine", to: "/modules/warehouse/lots?status=quarantine" },
    { key: "lots_blocked", label: "Blocked lots", to: "/modules/warehouse/lots?status=blocked" },
    { key: "lots_expired", label: "Expired lots with stock", to: "/modules/warehouse/lots?view=late", late: "lots_expired" },
    { key: "dispatches_open", label: "Orders to ship", to: "/modules/warehouse/dispatches?status=open" }] },
  { code: "training", label: "Training", acts: ["training.manage", "training.assess", "training.qualify"], items: [
    { key: "overdue", label: "Overdue training", to: "/modules/training/matrix?state=late", late: "overdue" },
    { key: "pending", label: "Training still to do", to: "/modules/training/matrix?state=open" },
    { key: "done", label: "Completed on current versions", to: "/modules/training/matrix?state=done", note: (c) => `of ${c.assigned} assigned${c.assigned ? ` (${Math.floor((100 * c.done) / c.assigned)}%)` : ""}` }] },
];

/** The conditions that need someone now, the gravest first. */
const ALERTS: [AreaCode, string, string, string, string, IconName][] = [
  ["quality", "recalls_open", "recall open", "recalls open", "/modules/quality/recalls", "alert"],
  ["quality", "deviations_critical", "critical deviation open", "critical deviations open", "/modules/quality?f_class=critical", "alert"],
  ["quality", "deviations_overdue", "deviation investigation overdue", "deviation investigations overdue", "/modules/quality?view=late", "clock"],
  ["quality", "capas_overdue", "CAPA overdue", "CAPAs overdue", "/modules/quality/capas?view=late", "clock"],
  ["quality", "findings_overdue", "audit finding overdue", "audit findings overdue", "/modules/quality/audits?status=reported", "clock"],
  ["quality", "complaints_overdue", "complaint overdue", "complaints overdue", "/modules/quality/complaints?view=late", "clock"],
  ["quality", "audits_late", "planned audit past its date", "planned audits past their date", "/modules/quality/audits?status=planned", "clock"],
  ["quality", "returns_to_decide", "returned product to decide on", "returned products to decide on", "/modules/quality/returns?status=quarantine", "info"],
  ["production", "oos_open", "OOS investigation open", "OOS investigations open", "/modules/production/oos", "alert"],
  ["production", "pulls_overdue", "stability pull overdue", "stability pulls overdue", "/modules/production/studies?view=late", "clock"],
  ["engineering", "assets_not_fit", "asset in service not fit for use", "assets in service not fit for use", "/modules/engineering/assets?status=active&f_fit_for_use=false", "alert"],
  ["engineering", "calibrations_overdue", "calibration overdue", "calibrations overdue", "/modules/engineering/assets?view=late", "clock"],
  ["engineering", "maintenance_overdue", "maintenance task overdue", "maintenance tasks overdue", "/modules/engineering/assets?view=maintenance_overdue", "clock"],
  ["engineering", "excursions_open", "monitoring excursion open", "monitoring excursions open", "/modules/engineering/points?view=excursion", "alert"],
  ["warehouse", "lots_expired", "expired lot still in stock", "expired lots still in stock", "/modules/warehouse/lots?view=late", "alert"],
  ["training", "overdue", "training assignment overdue", "training assignments overdue", "/modules/training/matrix?state=late", "clock"],
];

const counts = (o: Overview, code: AreaCode) => o[code]?.counts;
type OverviewApi = ReturnType<typeof useApi<Overview>>;

/** documents: the count of the document register, when the person may read it. */
export function NeedsAttention({ data, documents }: { data: Overview; documents?: ReturnType<typeof useApi<DocumentSummary>> }) {
  const [all, setAll] = useState(false);
  if (!AREAS.some((a) => counts(data, a.code))) return null;
  const items = ALERTS.map(([area, key, one, many, to, icon]) => ({ key: area + key, n: counts(data, area)?.[key] ?? 0, one, many, to, icon })).filter((x) => x.n > 0);
  const reviews = documents?.data?.review_overdue ?? 0;
  if (reviews > 0) items.push({ key: "documents", n: reviews, one: "document past its periodic review", many: "documents past their periodic review", to: "/modules/documents?state=overdue&sort=review", icon: "clock" });
  return (
    <section className="card attention">
      <h2>Needs attention</h2>
      {items.length === 0 && documents && !documents.data ? (documents.error ? <p className="hint">Nothing in the quality records. The documents could not be counted; reload the page to try again.</p> : <Loading />)
        : items.length === 0 ? <p className="all-done"><Icon name="check" />Nothing is overdue or critical in the records you may read.</p>
        : <ul className="plain">{(all ? items : items.slice(0, 7)).map((x) => <li key={x.key}><Link to={x.to}><Icon name={x.icon} size={18} /><strong>{x.n}</strong> {x.n === 1 ? x.one : x.many}</Link></li>)}</ul>}
      {items.length > 7 && <p className="card-more"><button type="button" className="link-btn" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${items.length}`}</button></p>}
    </section>
  );
}

export function Areas({ overview, docs }: { overview: OverviewApi; docs: boolean }) {
  const can = useCan();
  const [chosen, setChosen] = useState<string | null>(null);
  // An answer without figures (nothing to read) or no answer at all leaves the document figures as they are.
  const data = overview.data && typeof overview.data === "object" ? overview.data : undefined;
  if (overview.loading && !data) return <div className="figures" aria-hidden="true">{[1, 2, 3, 4].map((n) => <div key={n} className="figure bone-box" />)}</div>;
  const areas = data ? AREAS.filter((a) => counts(data, a.code)) : [];
  if (!data || areas.length === 0) return <>{overview.error && overview.error.status !== 404 && <ErrorBanner error={overview.error} />}{docs && <DocumentFigures />}</>;
  const tabs = [...areas.map((a) => ({ code: a.code as string, label: a.label })), ...(docs ? [{ code: "documents", label: "Documents" }] : [])];
  // First the area the person works in, then quality.
  const own = areas.find((a) => a.acts.some((p) => can(p)))?.code ?? (docs && can("docs.author") ? "documents" : areas[0].code);
  const at = tabs.some((t) => t.code === chosen) ? chosen : own;
  const area = areas.find((a) => a.code === at), c = area && counts(data, area.code);
  return (
    <section aria-label="Figures">
      {tabs.length > 1 && <div className="tabs" role="tablist" aria-label="Area">{tabs.map((t) => (
        <button key={t.code} role="tab" aria-selected={t.code === at} onClick={() => setChosen(t.code)}>{t.label}</button>))}</div>}
      {at === "documents" ? <DocumentFigures /> : area && c && <>
        <div className="figures">{area.items.map((i) => { const late = i.late ? c[i.late] ?? 0 : 0, soon = i.soon ? c[i.soon] ?? 0 : 0; return (
          <Figure key={i.key} to={i.to} label={i.label} value={c[i.key] ?? 0} note={i.note?.(c)}
                  mark={late > 0 ? <Chip tone="bad">{i.late === i.key ? "needs action" : `${late} overdue`}</Chip> : soon > 0 ? <Chip tone="warn">{i.soon === i.key ? "coming up" : `${soon} due now`}</Chip> : undefined} />); })}</div>
        {area.code === "quality" && data.quality && <QualityCharts q={data.quality} />}
      </>}
    </section>
  );
}

const words = (s: string) => s.replace(/_/g, " ");
/** The register of deviations with the filters that give exactly what the bar counts: the charts leave out cancelled ones. */
const ofMonth = (m: { month: string; reported: number }) => (m.reported > 0 ? `/modules/quality?all=1&view=valid&f_month=${m.month}` : null);
const ofDepartment = (name: string) => `/modules/quality?f_department=${encodeURIComponent(name)}`;
function QualityCharts({ q }: { q: NonNullable<Overview["quality"]> }) {
  const dev = q.deviation_months, capa = q.capa_months;
  const span = "last 12 months";
  const panels: Panel[] = [
    { name: "home-deviations", kind: "stacked", months: true, title: "Deviations reported, by class", unit: "deviations", period: span, categories: dev.map((m) => m.month), to: dev.map(ofMonth), opens: "deviations", series: [
      { name: "Minor", values: dev.map((m) => m.minor), tone: "c1" }, { name: "Major", values: dev.map((m) => m.major), tone: "warning" },
      { name: "Critical", values: dev.map((m) => m.critical), tone: "critical" }, { name: "Not classified yet", values: dev.map((m) => m.unclassified), tone: "neutral" }] },
    { name: "home-capas", kind: "grouped", months: true, title: "CAPAs done, and checked for effect", unit: "CAPAs", period: span, categories: capa.map((m) => m.month), series: [
      { name: "Recorded as done", values: capa.map((m) => m.implemented), tone: "c1" }, { name: "Found effective", values: capa.map((m) => m.effective), tone: "good" },
      { name: "Not effective", values: capa.map((m) => m.not_effective), tone: "critical" }] },
    { name: "home-departments", kind: "ranked", title: "Open deviations by department", unit: "deviations", period: "today", categories: q.open_by_department.map((d) => d.label), to: q.open_by_department.map((d) => ofDepartment(d.label)), opens: "deviations", series: [{ name: "Open", values: q.open_by_department.map((d) => d.n) }] },
    { name: "home-recurring", kind: "ranked", title: "Recurring deviations", unit: "deviations", period: span, note: "The same kind with the same kind of root cause, more than once", categories: q.recurring.map((r) => `${words(r.category)}: ${words(r.root_cause_category)}`),
      series: [{ name: "Deviations", values: q.recurring.map((r) => r.n) }] },
  ];
  return <div className="chart-grid home-charts">{panels.map((p) => <PanelChart key={p.name} p={p} />)}</div>;
}
