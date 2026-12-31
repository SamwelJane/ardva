// Calculated logbook columns. The server computes and stores the value; this
// shows the same result while the person types, and the formula in headers.
import type { Calc, Column } from "../api/types";

export const CALC_OPS: { value: Calc["op"]; label: string }[] = [
  { value: "duration", label: "Time between two times (minutes)" },
  { value: "difference", label: "Difference of two numbers" },
  { value: "sum", label: "Sum of numbers" },
  { value: "average", label: "Average of numbers" },
];

function minutes(t: unknown): number | null {
  if (typeof t !== "string" || !/^\d{1,2}:\d{2}/.test(t)) return null;
  const [h, m] = t.split(":").map(Number);
  return h * 60 + m;
}

export function calcValue(c: Column, values: Record<string, unknown>): number | null {
  const calc = c.calc;
  if (!calc) return null;
  let result: number;
  if (calc.op === "duration") {
    const a = minutes(values[calc.from ?? ""]), b = minutes(values[calc.to ?? ""]);
    if (a === null || b === null) return null;
    return b - a < 0 ? b - a + 1440 : b - a;
  }
  if (calc.op === "difference") {
    const a = values[calc.a ?? ""], b = values[calc.b ?? ""];
    if (typeof a !== "number" || typeof b !== "number") return null;
    result = a - b;
  } else {
    const items = (calc.of ?? []).map((k) => values[k]);
    if (items.length === 0 || items.some((v) => typeof v !== "number")) return null;
    const total = (items as number[]).reduce((x, y) => x + y, 0);
    result = calc.op === "sum" ? total : total / items.length;
  }
  const f = 10 ** (c.decimals ?? 6);
  return Math.round(result * f) / f;
}

export function calcText(c: Column, columns: Column[]): string {
  const calc = c.calc;
  if (!calc) return "";
  const name = (k?: string) => columns.find((x) => x.key === k)?.label || k || "?";
  if (calc.op === "duration") return `= ${name(calc.to)} − ${name(calc.from)}`;
  if (calc.op === "difference") return `= ${name(calc.a)} − ${name(calc.b)}`;
  const parts = (calc.of ?? []).map(name).join(" + ");
  return calc.op === "sum" ? `= ${parts}` : `= average of ${(calc.of ?? []).map(name).join(", ")}`;
}

/** The values a person typed, without calculated columns (the server refuses typed ones). */
export function typedOnly(columns: Column[], values: Record<string, unknown>): Record<string, unknown> {
  const calc = new Set(columns.filter((c) => c.type === "calc").map((c) => c.key));
  return Object.fromEntries(Object.entries(values).filter(([k]) => !calc.has(k)));
}
