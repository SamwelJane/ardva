// Individuals control chart: one line of values in batch order, the centre and
// control limits (dashed), the specification limits (solid), and the points
// that break a Nelson rule marked and labelled. Hover or focus a point for its
// values; a table view carries the same figures.
import { useState } from "react";

export type TrendPoint = { label: string; value: number; rules: number[] };
type Line = { y: number; label: string; kind: "spec" | "control" | "centre" };

const W = 820, H = 320, PAD = { l: 64, r: 92, t: 16, b: 64 };

function niceStep(span: number) {
  const raw = span / 5, mag = 10 ** Math.floor(Math.log10(raw)), f = raw / mag;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * mag;
}
const fmt = (v: number) => (Math.abs(v) >= 100 ? v.toFixed(0) : Number(v.toPrecision(4)).toString());

export function TrendChart({ points, lines: given, unit, title, xTitle = "Batch, in the order made", nonNegative = false, caption, noun = "batches", top, flagWords = true }:
  { points: TrendPoint[]; lines: Line[]; unit: string; title: string; xTitle?: string; nonNegative?: boolean; caption?: string; noun?: string; top?: number; flagWords?: boolean }) {
  const [hover, setHover] = useState<number | null>(null);
  const lines = given.filter((l) => (top === undefined || l.y <= top) && (!nonNegative || l.y >= 0));  // a limit no value can reach is not drawn
  const all = [...points.map((p) => p.value), ...lines.map((l) => l.y)];
  const lo0 = Math.min(...all), hi0 = Math.max(...all), span = hi0 - lo0 || Math.abs(hi0) || 1;
  const step = niceStep(span * 1.1);
  const lo = Math.max(nonNegative ? 0 : -Infinity, Math.floor((lo0 - span * 0.05) / step) * step), hi = Math.min(top ?? Infinity, Math.ceil((hi0 + span * 0.05) / step) * step);
  const ticks: number[] = [];
  for (let t = lo; t <= hi + step / 2; t += step) ticks.push(Number(t.toFixed(10)));
  const x = (i: number) => PAD.l + (points.length < 2 ? (W - PAD.l - PAD.r) / 2 : (i * (W - PAD.l - PAD.r)) / (points.length - 1));
  const y = (v: number) => PAD.t + ((hi - v) * (H - PAD.t - PAD.b)) / (hi - lo);
  const every = Math.max(1, Math.ceil(points.length / 12));
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
  const h = hover === null ? null : points[hover];
  return (
    <figure className="trend-chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}: ${points.length} ${noun}. Table view below.`}>
        {ticks.map((t) => <g key={t}>
          <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} className="grid" />
          <text x={PAD.l - 8} y={y(t) + 4} textAnchor="end" className="tick">{fmt(t)}</text>
        </g>)}
        <line x1={PAD.l} x2={PAD.l} y1={PAD.t} y2={H - PAD.b} className="axis" />
        <line x1={PAD.l} x2={W - PAD.r} y1={H - PAD.b} y2={H - PAD.b} className="axis" />
        <text transform={`translate(16 ${(H - PAD.b + PAD.t) / 2}) rotate(-90)`} textAnchor="middle" className="axis-title">{unit ? `Value (${unit})` : "Value"}</text>
        <text x={(W - PAD.r + PAD.l) / 2} y={H - 8} textAnchor="middle" className="axis-title">{xTitle}</text>
        {points.map((p, i) => (i % every === 0 || i === points.length - 1) && (
          <text key={i} x={x(i)} y={H - PAD.b + 18} textAnchor="middle" className="tick">{p.label}</text>))}
        {lines.map((l) => <g key={l.label}>
          <line x1={PAD.l} x2={W - PAD.r} y1={y(l.y)} y2={y(l.y)} className={`ref ref-${l.kind}`} />
          <text x={W - PAD.r + 6} y={y(l.y) + 4} className="ref-label">{l.label}</text>
        </g>)}
        <path d={path} className="series" fill="none" />
        {points.map((p, i) => {
          const flagged = p.rules.length > 0;
          return <g key={i} tabIndex={0} role="button" aria-label={`${p.label}: ${fmt(p.value)}${flagged ? `, breaks rule ${p.rules.join(", ")}` : ""}`}
                    onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}>
            <circle cx={x(i)} cy={y(p.value)} r={14} fill="transparent" />
            {flagged
              ? <><rect x={x(i) - 6} y={y(p.value) - 6} width={12} height={12} transform={`rotate(45 ${x(i)} ${y(p.value)})`} className="point-flag" />
                  {flagWords && <text x={i > points.length / 2 ? x(i) - 12 : x(i) + 12} y={y(p.value) + 4} textAnchor={i > points.length / 2 ? "end" : "start"}
                        className="flag-label">Rule {p.rules.join(", ")}</text>}</>
              : <circle cx={x(i)} cy={y(p.value)} r={4.5} className="point" />}
          </g>;
        })}
        {h && hover !== null && (() => {
          const tx = Math.min(Math.max(x(hover) - 80, PAD.l), W - PAD.r - 160), ty = Math.max(y(h.value) - 70, PAD.t);
          return <g className="tip" pointerEvents="none">
            <rect x={tx} y={ty} width={160} height={h.rules.length ? 54 : 38} rx={4} />
            <text x={tx + 10} y={ty + 16}>{h.label}</text>
            <text x={tx + 10} y={ty + 32} className="tip-value">{fmt(h.value)}{unit ? ` ${unit}` : ""}</text>
            {h.rules.length > 0 && <text x={tx + 10} y={ty + 48}>Breaks rule {h.rules.join(", ")}</text>}
          </g>;
        })()}
      </svg>
      <figcaption className="hint">{caption ?? "Solid lines: specification limits. Dashed: centre and control limits (±3σ) from the batches before the latest, the limits it was judged against. Diamonds break a Nelson rule."}</figcaption>
    </figure>
  );
}
