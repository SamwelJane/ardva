// What the Data analytics screens share: the words for a state, links to records, periods and downloads.
import { Icon, type IconName } from "../components/icons";
import { monthLabel, type MonthPoint } from "../components/MonthChart";
import { Chip, SelectField } from "../components/ui";
import { RECORD_KINDS } from "./recordLinks";
import { Link } from "./router";

export type Tier = "on_target" | "at_risk" | "below_target" | "critical" | "no_data";
export type Target = { kind: "min" | "max" | "falling" | "rising"; value: number | null; reason: string | null; standard: boolean; set_by_name: string | null };
export type RecordRef = { rid: string; ref: string; kind: string; detail: string };
export type Dept = { id: string; name: string };
export type ScoreRow = {
  id: string; name: string; area: string; unit: string; calculation: string; measured: string; available: boolean; not_measured: string | null; target: Target; higher_is_better: boolean;
  value: number | null; numerator: number | null; denominator: number | null; partial: boolean; state: string; tier: Tier; state_note: string | null; variance: number | null;
  previous: { month: string; value: number | null; state: string; tier: Tier }; owner: string | null; owner_department: string | null; purpose: string | null; version: number | null;
  warning: number | null; critical: number | null; definition_changed: boolean; thresholds_fit: boolean; by_department: boolean; points?: (MonthPoint & { tier: Tier })[];
};

export const TIERS: Record<Tier, { label: string; tone: "good" | "warn" | "bad" | "neutral"; icon: IconName }> = {
  on_target: { label: "On target", tone: "good", icon: "check" }, at_risk: { label: "At risk", tone: "warn", icon: "clock" },
  below_target: { label: "Below target", tone: "bad", icon: "down" }, critical: { label: "Critical", tone: "bad", icon: "alert" }, no_data: { label: "No data", tone: "neutral", icon: "dash" } };
export const TierChip = ({ tier }: { tier: Tier }) => <Chip tone={TIERS[tier].tone} icon={TIERS[tier].icon}>{TIERS[tier].label}</Chip>;

const EXTRA: Record<string, (id: string) => string> = {
  users: () => "/admin/people", systems: (id) => `/governance/systems/${id}`, models: (id) => `/governance/models/${id}`, vmp: (id) => `/governance/vmp/${id}`,
  imports: (id) => `/governance/imports/${id}`, runs: (id) => `/governance/runs/${id}`, points: (id) => `/engineering/points/${id}`, logbooks: (id) => `/logbooks/${id}` };
export const recordPath = (kind: string | null, id: string | null): string | null => (kind && id ? (RECORD_KINDS[kind]?.to ?? EXTRA[kind])?.(id) ?? null : null);
export function RecordLink({ r }: { r: { rid: string; ref: string; kind: string } }) {
  const to = recordPath(r.kind, r.rid);
  return to ? <Link to={to}>{r.ref}</Link> : <strong>{r.ref}</strong>;
}
export const RecordList = ({ records }: { records: RecordRef[] }) => <ul className="plain task-list">{records.map((r) => (
  <li key={`${r.kind}-${r.rid}-${r.ref}`}><span><RecordLink r={r} /> <span className="hint">{r.detail}</span></span></li>))}</ul>;

const word = (v: number, unit: string) => (v === 1 && unit.endsWith("s") ? unit.slice(0, -1) : unit);
export const show = (v: number | null, unit: string) => (v === null ? "No data" : unit === "%" ? `${Number(v.toFixed(1))}%` : `${Number(v.toFixed(Math.abs(v) < 10 ? 2 : 1))} ${word(v, unit)}`);
export const signed = (v: number, unit: string) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Number(Math.abs(v).toFixed(2))}${unit === "%" ? " points" : ` ${word(Math.abs(v), unit)}`}`;
export const targetWords = (t: Target, unit: string) => (t.kind === "min" ? `At least ${show(t.value, unit)}` : t.kind === "max" ? `At most ${show(t.value, unit)}`
  : t.kind === "falling" ? "Falling, against the 6 months before" : "Rising, against the 6 months before");

/** The change on the month before in words: which way, and whether that is better. */
export function changeWords(r: ScoreRow): string {
  if (r.value === null || r.previous.value === null) return `Nothing to compare with ${monthLabel(r.previous.month)}`;
  const d = Number((r.value - r.previous.value).toFixed(2));
  return d === 0 ? `Same as ${monthLabel(r.previous.month)}` : `${signed(d, r.unit)} on ${monthLabel(r.previous.month)}, ${(d > 0) === r.higher_is_better ? "better" : "worse"}`;
}

export function months(n: number): string[] {
  const d = new Date();
  return Array.from({ length: n + 1 }, (_, i) => { const x = new Date(d.getFullYear(), d.getMonth() - i, 1); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}`; });
}
export const lastMonth = () => months(1)[1];

export function PeriodFilter({ month, onMonth, department, onDepartment, departments, children }:
  { month: string; onMonth: (m: string) => void; department?: string; onDepartment?: (d: string) => void; departments?: Dept[]; children?: React.ReactNode }) {
  const list = months(13);
  return <div className="filters" role="group" aria-label="Filters">
    <SelectField label="Period" value={month} onChange={onMonth} options={list.map((m, i) => ({ value: m, label: i ? monthLabel(m) : `${monthLabel(m)}, month to date (partial)` }))} />
    {onDepartment && <SelectField label="Department" value={department ?? ""} onChange={onDepartment} options={[{ value: "", label: "All departments" }, ...(departments ?? []).map((d) => ({ value: d.id, label: d.name }))]} />}
    {children}</div>;
}
export const query = (o: Record<string, string | number | null | undefined>) => Object.entries(o).filter(([, v]) => v !== "" && v != null).map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");
export const Download = ({ href, children }: { href: string; children: React.ReactNode }) => <a className="btn btn-secondary" href={href}><Icon name="download" /> {children}</a>;
