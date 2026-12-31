// One chart for KPI months, drawn to the agreed chart standards:
//   counts and bars start at zero with whole-number steps; percentages run 0 to 100%;
//   steps are 1, 2 or 5 × 10^n with 4 to 6 lines; the top step clears the largest value and the target;
//   every axis has a title with its unit; months are labelled with the year ("Jan 26") and a line marks
//   where the year changes; a month with no figure is a gap with "No data"; the current partial month is
//   hollow and labelled "to date"; hover or focus shows the month, the value with its unit and "x of y";
//   clicking a point opens that month; "Show as table" gives the same values.
import { useState } from "react";

export type MonthPoint = { month: string; value: number | null; numerator: number | null; denominator: number | null;
                           partial?: boolean; state?: string; state_note?: string | null };

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const monthLabel = (m: string) => `${MONTHS[Number(m.slice(5, 7)) - 1]} ${m.slice(2, 4)}`;
const W = 520, H = 250, PAD = { l: 52, r: 84, t: 14, b: 46 };

function niceMax(top: number, whole: boolean): { max: number; step: number } {
  // the first step above the largest value, with 4 to 6 lines (0 included); steps of 1, 2 or 5 × 10^n
  if (top <= 0) return { max: whole ? 4 : 1, step: whole ? 1 : 0.25 };
  const mag0 = 10 ** Math.floor(Math.log10(top / 5));
  for (const mag of [mag0, mag0 * 10]) {
    for (const f of [1, 2, 5]) {
      const step = f * mag;
      if (whole && step < 1) continue;
      const max = (Math.floor(top / step) + 1) * step;
      const lines = Math.round(max / step) + 1;
      if (lines >= 4 && lines <= 6) return { max, step };
    }
  }
  const step = whole ? Math.max(1, Math.ceil(top / 4)) : top / 4;
  return { max: step * 5, step };
}

export function MonthChart({ points, unit, kind, target, yTitle, onOpen }:
  { points: MonthPoint[]; unit: string; kind: "line" | "bars"; target?: number | null; yTitle: string; onOpen?: (month: string) => void }) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const pct = unit === "%";
  const whole = !pct && !["days", "hours"].includes(unit) && points.every((p) => p.value === null || Number.isInteger(p.value));
  const top = Math.max(0, ...points.map((p) => p.value ?? 0), target ?? 0);
  const { max, step } = pct ? { max: 100, step: 20 } : niceMax(top, whole);
  const ticks = Array.from({ length: Math.round(max / step) + 1 }, (_, i) => Number((i * step).toFixed(6)));
  const band = (W - PAD.l - PAD.r) / points.length;
  const x = (i: number) => PAD.l + band * (i + 0.5);
  const y = (v: number) => PAD.t + ((max - v) * (H - PAD.t - PAD.b)) / max;
  const fmt = (v: number) => (pct ? `${v}%` : Number.isInteger(v) ? String(v) : v.toFixed(1));
  const unitText = (v: number) => (pct ? `${v}%` : `${Number.isInteger(v) ? v : v.toFixed(2)} ${v === 1 && unit.endsWith("s") ? unit.slice(0, -1) : unit}`);
  const xOfY = (p: MonthPoint) => (pct && p.denominator !== null && p.numerator !== null ? `${p.numerator} of ${p.denominator}` : "");
  const segments: string[] = [];
  let cur = "";
  points.forEach((p, i) => {
    if (p.value === null) { if (cur) segments.push(cur); cur = ""; return; }
    cur += `${cur ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`;
  });
  if (cur) segments.push(cur);
  const h = hover === null ? null : points[hover];
  return (
    <div className="month-chart">
      <div className="chart-tools"><button type="button" className="link-btn" onClick={() => setTable(!table)} aria-pressed={table}>
        {table ? "Show as chart" : "Show as table"}</button></div>
      {table ? (
        <table className="table"><thead><tr><th>Month</th><th>{yTitle}</th>{pct && <th>Of</th>}</tr></thead>
          <tbody>{points.map((p) => <tr key={p.month}><td>{monthLabel(p.month)}{p.partial ? " (to date)" : ""}</td>
            <td>{p.value === null ? (p.state_note ?? "No data") : unitText(p.value)}</td>{pct && <td>{xOfY(p)}</td>}</tr>)}</tbody></table>
      ) : (
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${yTitle} by month; table view available`}>
          {ticks.map((t) => <g key={t}><line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} className="grid" />
            <text x={PAD.l - 8} y={y(t) + 4} textAnchor="end" className="tick">{fmt(t)}</text></g>)}
          <line x1={PAD.l} x2={W - PAD.r} y1={y(0)} y2={y(0)} className="axis" />
          <text transform={`translate(14 ${(H - PAD.b + PAD.t) / 2}) rotate(-90)`} textAnchor="middle" className="axis-title">{yTitle}</text>
          {points.map((p, i) => <g key={p.month}>
            <text x={x(i)} y={H - PAD.b + 16} textAnchor="middle" className="tick">{monthLabel(p.month).slice(0, 3)}</text>
            {(i === 0 || p.month.slice(5) === "01") && <text x={x(i)} y={H - PAD.b + 30} textAnchor="middle" className="tick year">20{p.month.slice(2, 4)}</text>}
            {i > 0 && p.month.slice(5) === "01" && <line x1={x(i) - band / 2} x2={x(i) - band / 2} y1={PAD.t} y2={H - PAD.b} className="year-line" />}
            {p.value === null && <text x={x(i)} y={y(0) - 6} textAnchor="middle" className="no-data">No data</text>}
          </g>)}
          {target !== null && target !== undefined && <g><line x1={PAD.l} x2={W - PAD.r} y1={y(target)} y2={y(target)} className="target" />
            <text x={W - PAD.r + 6} y={y(target) + 4} className="ref-label">Target {fmt(target)}</text></g>}
          {kind === "bars"
            ? points.map((p, i) => p.value !== null && <rect key={p.month} x={x(i) - band * 0.3} width={band * 0.6} y={y(p.value)}
                height={Math.max(0, y(0) - y(p.value))} rx={p.value > 0 ? 4 : 0} className={p.partial ? "bar partial" : "bar"} />)
            : segments.map((d) => <path key={d} d={d} className="series" fill="none" />)}
          {kind === "line" && points.map((p, i) => p.value !== null &&
            <circle key={p.month} cx={x(i)} cy={y(p.value)} r={4.5} className={p.partial ? "point partial" : "point"} />)}
          {points.map((p, i) => <rect key={`hit-${p.month}`} x={x(i) - band / 2} y={PAD.t} width={band} height={H - PAD.t - PAD.b}
            fill="transparent" tabIndex={0} role="button"
            aria-label={`${monthLabel(p.month)}: ${p.value === null ? "no data" : unitText(p.value)} ${xOfY(p)}`}
            onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}
            onClick={() => onOpen?.(p.month)} onKeyDown={(e) => { if (e.key === "Enter") onOpen?.(p.month); }} />)}
          {points.some((p) => p.partial) && <text x={x(points.length - 1)} y={PAD.t + 10} textAnchor="middle" className="tick">to date</text>}
          {h && hover !== null && (() => {
            const tx = Math.min(Math.max(x(hover) - 70, PAD.l), W - PAD.r - 140), ty = PAD.t + 4;
            return <g className="tip" pointerEvents="none"><rect x={tx} y={ty} width={140} height={xOfY(h) ? 52 : 38} rx={4} />
              <text x={tx + 8} y={ty + 15}>{monthLabel(h.month)}{h.partial ? " (to date)" : ""}</text>
              <text x={tx + 8} y={ty + 31} className="tip-value">{h.value === null ? "No data" : unitText(h.value)}</text>
              {xOfY(h) && <text x={tx + 8} y={ty + 46}>{xOfY(h)}</text>}</g>;
          })()}
        </svg>)}
    </div>
  );
}
