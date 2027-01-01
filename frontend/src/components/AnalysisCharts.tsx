// The charts of the analysis screens, to the same standards as MonthChart and PanelChart: titled axes with units, values on
// hover and focus, one hue for one series, and a table with the same figures beside every chart.
import { useState } from "react";
import { monthLabel, type MonthPoint } from "./MonthChart";

export const short = (v: number) => (Math.abs(v) >= 1000 ? v.toFixed(0) : Number(v.toPrecision(3)).toString());

/** Steps of 1, 2 or 5 × 10^n that cover lo to hi. */
export function axis(lo: number, hi: number, lines = 5) {
  const span = hi - lo || Math.abs(hi) || 1;
  const raw = span / lines, mag = 10 ** Math.floor(Math.log10(raw)), f = raw / mag;
  const step = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * mag;
  const from = Math.floor(lo / step + 1e-9) * step, to = Math.ceil(hi / step - 1e-9) * step || step;
  const ticks: number[] = [];
  for (let t = from; t <= to + step / 2; t += step) ticks.push(Number(t.toFixed(10)));
  return { from, to: ticks[ticks.length - 1], ticks };
}

/** The last months of a figure as a small line, with its last point marked. The words beside it carry the meaning. */
export function Sparkline({ points, label }: { points: MonthPoint[]; label: string }) {
  const known = points.map((p, i) => ({ i, v: p.value })).filter((p): p is { i: number; v: number } => p.v !== null);
  if (known.length < 2) return <span className="hint spark-none">No trend yet</span>;
  const lo = Math.min(...known.map((p) => p.v)), hi = Math.max(...known.map((p) => p.v)), W = 120, H = 30;
  const x = (i: number) => 4 + (i * (W - 8)) / Math.max(1, points.length - 1), y = (v: number) => (hi === lo ? H / 2 : 4 + ((hi - v) * (H - 8)) / (hi - lo));
  const parts: string[] = [];
  known.forEach((p, k) => parts.push(`${k && known[k - 1].i === p.i - 1 ? "L" : "M"}${x(p.i).toFixed(1)},${y(p.v).toFixed(1)}`));
  const last = known[known.length - 1];
  return <svg className="spark" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${label}: ${known.length} months from ${short(known[0].v)} to ${short(last.v)}, lowest ${short(lo)}, highest ${short(hi)}`}>
    <path d={parts.join("")} fill="none" /><circle cx={x(last.i)} cy={y(last.v)} r={3} /></svg>;
}

type Tip = { x: number; lines: string[] } | null;
function TipBox({ tip, W, y = 16 }: { tip: Tip; W: number; y?: number }) {
  if (!tip) return null;
  const width = Math.max(...tip.lines.map((l) => l.length)) * 7 + 20, tx = Math.min(Math.max(tip.x - width / 2, 2), W - width - 2);
  return <g className="tip" pointerEvents="none"><rect x={tx} y={y} width={width} height={tip.lines.length * 16 + 10} rx={4} />
    {tip.lines.map((l, i) => <text key={l} x={tx + 10} y={y + 18 + i * 16} className={i === tip.lines.length - 1 ? "tip-value" : undefined}>{l}</text>)}</g>;
}

export function Histogram({ bins, unit, noun }: { bins: { from: number; to: number; n: number }[]; unit: string; noun: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 520, H = 250, L = 52, R = 14, T = 14, B = 46;
  const a = axis(0, Math.max(...bins.map((b) => b.n)), 4), ticks = a.ticks.filter(Number.isInteger);
  const w = (W - L - R) / bins.length, y = (v: number) => T + ((a.to - v) * (H - T - B)) / a.to;
  const every = Math.ceil(bins.length / 8);
  const range = (b: { from: number; to: number }) => (b.from === b.to ? short(b.from) : `${short(b.from)} to ${short(b.to)}`);
  return <div className="panel-chart"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="How often each value occurs; the figures are in the table below">
    {ticks.map((t) => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid" /><text x={L - 8} y={y(t) + 4} textAnchor="end" className="tick">{t}</text></g>)}
    {bins.map((b, i) => <g key={b.from}>
      <rect x={L + i * w + 1} width={Math.max(1, w - 2)} y={y(b.n)} height={y(0) - y(b.n)} className="fill-c1" rx={b.n ? 3 : 0} />
      {i % every === 0 && <text x={L + i * w} y={H - B + 16} textAnchor="middle" className="tick">{short(b.from)}</text>}
      <rect x={L + i * w} width={w} y={T} height={H - T - B} fill="transparent" tabIndex={0} role="button" aria-label={`${range(b)} ${unit}: ${b.n}`}
            onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} /></g>)}
    <text x={W - R} y={H - B + 16} textAnchor="end" className="tick">{short(bins[bins.length - 1].to)}</text>
    <line x1={L} x2={W - R} y1={y(0)} y2={y(0)} className="axis" />
    <text transform={`translate(14 ${(H - B + T) / 2}) rotate(-90)`} textAnchor="middle" className="axis-title">{noun}</text>
    <text x={(W + L - R) / 2} y={H - 8} textAnchor="middle" className="axis-title">Value{unit ? ` (${unit})` : ""}</text>
    <TipBox W={W} tip={hover === null ? null : { x: L + (hover + .5) * w, lines: [`${range(bins[hover])} ${unit}`, `${bins[hover].n} ${noun.toLowerCase()}`] }} />
  </svg></div>;
}

export function Scatter({ pairs, xTitle, yTitle }: { pairs: { label: string; x: number; y: number }[]; xTitle: string; yTitle: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 520, H = 320, L = 60, R = 16, T = 14, B = 50;
  const ax = axis(Math.min(...pairs.map((p) => p.x)), Math.max(...pairs.map((p) => p.x))), ay = axis(Math.min(...pairs.map((p) => p.y)), Math.max(...pairs.map((p) => p.y)));
  const x = (v: number) => L + ((v - ax.from) * (W - L - R)) / (ax.to - ax.from), y = (v: number) => T + ((ay.to - v) * (H - T - B)) / (ay.to - ay.from);
  const h = hover === null ? null : pairs[hover];
  return <div className="panel-chart"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${yTitle} against ${xTitle}, ${pairs.length} months; the figures are in the table below`}>
    {ay.ticks.map((t) => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid" /><text x={L - 8} y={y(t) + 4} textAnchor="end" className="tick">{short(t)}</text></g>)}
    {ax.ticks.map((t) => <text key={t} x={x(t)} y={H - B + 16} textAnchor="middle" className="tick">{short(t)}</text>)}
    <line x1={L} x2={W - R} y1={H - B} y2={H - B} className="axis" /><line x1={L} x2={L} y1={T} y2={H - B} className="axis" />
    {pairs.map((p, i) => <g key={p.label} tabIndex={0} role="button" aria-label={`${monthLabel(p.label)}: ${short(p.x)} and ${short(p.y)}`}
                          onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}>
      <circle cx={x(p.x)} cy={y(p.y)} r={13} fill="transparent" /><circle cx={x(p.x)} cy={y(p.y)} r={5} className="fill-c1 dot" /></g>)}
    <text transform={`translate(14 ${(H - B + T) / 2}) rotate(-90)`} textAnchor="middle" className="axis-title">{yTitle}</text>
    <text x={(W + L - R) / 2} y={H - 8} textAnchor="middle" className="axis-title">{xTitle}</text>
    <TipBox W={W} y={h && y(h.y) < 80 ? 90 : 16} tip={h && { x: x(h.x), lines: [monthLabel(h.label), `${short(h.x)} and ${short(h.y)}`] }} />
  </svg></div>;
}

export type Ahead = { month: string; value: number; low: number; high: number; trials: number };
/** Recorded months as a line; projected months as hollow points with their range, so a projection never looks like a record. */
export function ForecastChart({ history, ahead, unit, target, title }: { history: { month: string; value: number }[]; ahead: Ahead[]; unit: string; target?: number | null; title: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 520, H = 270, L = 52, R = target != null ? 84 : 14, T = 26, B = 46;
  const a = axis(0, Math.max(...history.map((p) => p.value), ...ahead.map((p) => p.high), target ?? 0), 4), top = unit === "%" ? 100 : a.to;
  const n = history.length + ahead.length, band = (W - L - R) / n, x = (i: number) => L + band * (i + .5), y = (v: number) => T + ((top - v) * (H - T - B)) / top;
  const months = [...history.map((p) => p.month), ...ahead.map((p) => p.month)], k = history.length;
  const say = (i: number) => (i < k ? [monthLabel(months[i]), `${short(history[i].value)}${unit === "%" ? "%" : ` ${unit}`}`]
    : [`${monthLabel(months[i])}, projected`, `Range ${short(ahead[i - k].low)} to ${short(ahead[i - k].high)}`, `${short(ahead[i - k].value)}${unit === "%" ? "%" : ` ${unit}`}`]);
  return <div className="month-chart forecast-chart"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}: ${k} recorded months and ${ahead.length} projected; the figures are in the table below`}>
    {(unit === "%" ? [0, 20, 40, 60, 80, 100] : a.ticks).map((t) => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid" /><text x={L - 8} y={y(t) + 4} textAnchor="end" className="tick">{unit === "%" ? `${t}%` : short(t)}</text></g>)}
    <line x1={L} x2={W - R} y1={y(0)} y2={y(0)} className="axis" />
    {months.map((m, i) => (n <= 16 || i % 2 === 0 || m.slice(5) === "01") && <g key={m}><text x={x(i)} y={H - B + 16} textAnchor="middle" className="tick">{monthLabel(m).slice(0, 3)}</text>
      {(i === 0 ? !["11", "12"].includes(m.slice(5)) : m.slice(5) === "01") && <text x={x(i)} y={H - B + 30} textAnchor="middle" className="tick year">20{m.slice(2, 4)}</text>}</g>)}
    {ahead.length > 0 && <g><line x1={L + band * k} x2={L + band * k} y1={T} y2={H - B} className="year-line" /><text x={L + band * k + 4} y={T - 10} className="tick">Projected</text></g>}
    {target != null && <g><line x1={L} x2={W - R} y1={y(target)} y2={y(target)} className="target" /><text x={W - R + 6} y={y(target) + 4} className="ref-label">Target {short(target)}</text></g>}
    <path d={history.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join("")} className="series" fill="none" />
    {history.map((p, i) => <circle key={p.month} cx={x(i)} cy={y(p.value)} r={4} className="point" />)}
    {ahead.map((p, i) => <g key={p.month} className="ahead"><line x1={x(k + i)} x2={x(k + i)} y1={y(p.high)} y2={y(p.low)} /><line x1={x(k + i) - 5} x2={x(k + i) + 5} y1={y(p.high)} y2={y(p.high)} />
      <line x1={x(k + i) - 5} x2={x(k + i) + 5} y1={y(p.low)} y2={y(p.low)} /><circle cx={x(k + i)} cy={y(p.value)} r={4.5} className="point partial" /></g>)}
    {months.map((m, i) => <rect key={m} x={L + band * i} y={T} width={band} height={H - T - B} fill="transparent" tabIndex={0} role="button" aria-label={say(i).join(", ")}
      onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} />)}
    <text transform={`translate(14 ${(H - B + T) / 2}) rotate(-90)`} textAnchor="middle" className="axis-title">{unit === "%" ? "Share (%)" : `${unit.charAt(0).toUpperCase()}${unit.slice(1)}`}</text>
    <TipBox W={W} tip={hover === null ? null : { x: x(hover), lines: say(hover) }} />
  </svg></div>;
}

/** Largest first, each bar with its count and the running share: one scale, so no second axis is needed. */
export function ParetoChart({ rows, unit, title }: { rows: { label: string; value: number; share: number; cumulative: number }[]; unit: string; title: string }) {
  const W = 760, bar = 24, gap = 10, L = 210, R = 150, H = rows.length * (bar + gap) + 26, max = Math.max(1, ...rows.map((r) => r.value));
  const cut = (t: string) => (t.length > 30 ? `${t.slice(0, 29)}…` : t).replace(/^./, (c) => c.toUpperCase());
  return <div className="panel-chart"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}, largest first; the figures are in the table below`}>
    {rows.map((r, i) => <g key={r.label}><title>{`${r.label}: ${r.value} ${unit}, ${r.share.toFixed(1)}%, running total ${r.cumulative.toFixed(1)}%`}</title>
      <text x={L - 10} y={i * (bar + gap) + bar / 2 + 5} textAnchor="end" className="row-label">{cut(r.label)}</text>
      <rect x={L} y={i * (bar + gap)} width={Math.max(2, (r.value / max) * (W - L - R))} height={bar} rx={4} className={i === 0 || rows[i - 1].cumulative < 80 ? "fill-c1" : "fill-neutral"} />
      <text x={L + (r.value / max) * (W - L - R) + 8} y={i * (bar + gap) + bar / 2 + 5} className="value-label">{r.value} · {r.cumulative.toFixed(0)}% in all</text></g>)}
    <line x1={L} x2={L} y1={0} y2={H - 26} className="axis" /><text x={L} y={H - 6} className="axis-title">{unit.charAt(0).toUpperCase() + unit.slice(1)} (count), with the running share. Blue: the groups that make up the first 80%.</text>
  </svg></div>;
}
