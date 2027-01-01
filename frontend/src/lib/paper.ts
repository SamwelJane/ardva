// The measures of a printed logbook page, the same as the server's (app/domain/logbook_layout.py), so that the page on
// the screen has the proportions of the one that prints. The server checks the layout again and has the last word.
import type { Column, HeaderField } from "../api/types";

export type Layout = {
  size: "A4" | "A3" | "A5" | "Letter"; orientation: "portrait" | "landscape"; margin: number; header_fields: string[]; per_row: number; show_logo: boolean; row_height: number; rows: number;
  font_size: number; widths: Record<string, number>; break_after: string | null; entered_by: boolean; verified_by: boolean; signature_areas: { label: string }[]; print_instructions: boolean;
  footer_text: string; verify_scans: boolean;
};
export type Format = { name: string; purpose: string; header: HeaderField[]; columns: Column[]; layout: Partial<Layout>; instructions: string };
export type Identity = { company?: { legal_name?: string; trading_name?: string; print_name?: string; registered_address?: string } | null; site?: { name?: string; address?: string } | null; department?: { name?: string } | null };

export const SIZES: Record<Layout["size"], [number, number]> = { A4: [210, 297], A3: [297, 420], A5: [148, 210], Letter: [215.9, 279.4] };
export const FIELDS: Record<string, string> = { logbook_no: "Logbook no.", equipment: "Equipment", equipment_no: "Equipment no.", location: "Location", department: "Department", book_no: "Book no.", page_no: "Page no.", opened_on: "Opened on" };
export const NEEDED = ["logbook_no", "book_no", "page_no"];
const WEIGHT: Record<string, number> = { text: 2.2, number: 1, date: 1.3, time: 1, select: 1.4, boolean: 0.9, calc: 1.1 };
export const ROW_NO = 9, SIGN = 26, LEAST = 10;

export const PLAIN: Layout = { size: "A4", orientation: "landscape", margin: 12, header_fields: ["logbook_no", "equipment", "location", "department", "book_no", "page_no"], per_row: 3, show_logo: true, row_height: 9,
  rows: 0, font_size: 8, widths: {}, break_after: null, entered_by: true, verified_by: true, signature_areas: [], print_instructions: true, footer_text: "", verify_scans: true };
export const layoutOf = (f: Format): Layout => ({ ...PLAIN, ...f.layout });

export function pageSize(l: Layout): [number, number] { const [w, h] = SIZES[l.size]; return l.orientation === "landscape" ? [h, w] : [w, h]; }

export function sheets(l: Layout, columns: Column[]): Column[][] {
  const at = columns.findIndex((c) => c.key === l.break_after);
  return at >= 0 && at + 1 < columns.length ? [columns.slice(0, at + 1), columns.slice(at + 1)] : [columns];
}

/** Widths in mm for one sheet: the ones set by hand, the rest shared by the kind of value. */
export function widths(l: Layout, columns: Column[], last: boolean): number[] {
  const room = pageSize(l)[0] - 2 * l.margin - ROW_NO - (last ? (l.entered_by ? SIGN : 0) + (l.verified_by ? SIGN : 0) : 0);
  const fixed = columns.reduce((n, c) => n + (l.widths[c.key] ?? 0), 0);
  const free = columns.filter((c) => l.widths[c.key] === undefined);
  if (!free.length) return columns.map((c) => l.widths[c.key] * room / fixed);
  const total = free.reduce((n, c) => n + (WEIGHT[c.type] ?? 1.5), 0);
  return columns.map((c) => l.widths[c.key] ?? (room - fixed) * (WEIGHT[c.type] ?? 1.5) / total);
}

const headAndFoot = (l: Layout) => 29 + 5.4 * Math.ceil(l.header_fields.length / l.per_row) + 4 + 11 + (l.signature_areas.length ? 22 : 8);
export const linesThatFit = (l: Layout) => Math.max(0, Math.min(60, Math.floor((pageSize(l)[1] - 2 * l.margin - headAndFoot(l)) / l.row_height)));

/** What the server would refuse, said while the person is still working on it. */
export function problems(f: Format): string[] {
  const l = layoutOf(f), out: string[] = [];
  if (f.name.trim().length < 3) out.push("Give the logbook a title.");
  if (!f.columns.length) out.push("Add at least one column.");
  const unnamed = f.columns.filter((c) => c.label.trim().length < 2).length;
  if (unnamed) out.push(`${unnamed} ${unnamed === 1 ? "column has" : "columns have"} no name yet.`);
  f.columns.filter((c) => c.type === "select" && !(c.options ?? []).length).forEach((c) => out.push(`${c.label || "A list column"} needs its choices.`));
  const parts = sheets(l, f.columns);
  parts.forEach((p, i) => widths(l, p, i === parts.length - 1).forEach((w, j) => { if (w < LEAST) out.push(`${p[j].label || "A column"} is left with ${Math.max(0, Math.round(w))} mm; it needs ${LEAST} mm. Use a larger page, fewer columns or a second sheet.`); }));
  if (l.rows > linesThatFit(l)) out.push(`${l.rows} lines do not fit on the page; ${linesThatFit(l)} do.`);
  return out;
}

export function slug(label: string, taken: string[] = []): string {
  const base = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^(\d)/, "c_$1").slice(0, 26) || "column";
  let k = base, n = 2;
  while (taken.includes(k)) k = `${base}_${n++}`;
  return k;
}

/** Only the settings that belong to the kind of value; the server refuses others. */
export function cleanColumn(c: Column): Column {
  const out: Column = { key: c.key, label: c.label.trim(), type: c.type, required: !!c.required, critical: !!c.critical };
  if (c.type === "number" || c.type === "calc") {
    if (c.unit) out.unit = c.unit; if (c.min !== undefined) out.min = c.min; if (c.max !== undefined) out.max = c.max; if (c.decimals !== undefined) out.decimals = c.decimals;
  }
  if (c.type === "text" && c.max_length) out.max_length = c.max_length;
  if (c.type === "select") out.options = c.options ?? [];
  if (c.type === "calc") { out.calc = c.calc; out.required = false; }
  return out;
}
export const cleanFormat = (f: Format): Format => ({ name: f.name.trim(), purpose: f.purpose.trim(), instructions: f.instructions.trim(), columns: f.columns.map(cleanColumn), header: f.header.filter((h) => h.label.trim()), layout: layoutOf(f) });
