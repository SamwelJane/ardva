// The dashboards' own charts (see backend/app/kpi/extras.py), drawn to the same standards as MonthChart:
//   bars start at zero with whole-number steps of 1, 2 or 5 × 10^n and 4 to 6 lines; every axis has a title
//   with its unit; two or more series have a legend; series take the categorical colours in a fixed order,
//   states take the status colours with their word; hover or focus shows the value; "Show as table" gives
//   the same figures.
//   A panel with `to` opens the list behind a bar: the same records, counted in the same way. Without an exact list a
//   bar is not made to look as if it could be opened.
//   Kinds: grouped, stacked and stacked_grouped (vertical bars by month or band), stacked_h (the scorecard),
//   heat (a table of counts by month, shaded in steps of one hue with every count printed), ranked (horizontal bars, largest first), dots (one dot per batch with the product average) and control
//   (the laboratory control chart, drawn by TrendChart).
import type React from "react";
import { useState } from "react";
import { monthLabel } from "./MonthChart";
import { Link, useRouter } from "../lib/router";
import { TrendChart } from "./TrendChart";

type S = { name: string; values: number[]; tone?: string; stack?: string };
export type Panel = {
  name: string; kind: string; title: string; unit: string; period: string; note?: string; categories: string[]; series?: S[];
  to?: (string | null)[]; opens?: string;  // for each category the list behind it, and what that list is called
  months?: boolean; keep_order?: boolean; tones?: string[]; x_title?: string;
  points?: { label: string; value: number; rejected?: boolean }[][]; means?: number[];
  options?: { code: string; subject: string; test_key: string; test_name: string; unit: string | null }[];
  selected?: { code: string; test_key: string }; labels?: string[]; values?: number[]; lsl?: number | null; usl?: number | null;
  summary?: { centre: number | null; ucl: number | null; lcl: number | null; cpk: number | null; ppk: number | null; n: number;
              baseline: number; min_points: number; flags: Record<string, number[]> } | null;
};

const fill = (s: S, i: number) => (s.tone ? `fill-${s.tone}` : `fill-c${(i % 3) + 1}`);
const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);
const word = (v: number, unit: string) => (v === 1 && unit.endsWith("s") ? unit.slice(0, -1) : unit);
const num = (v: number) => (Number.isInteger(v) ? String(v) : v.toFixed(1));
const catLabel = (p: Panel, c: string) => (p.months ? monthLabel(c) : c);

function scale(top: number, whole: boolean) {
  if (top <= 0) return { max: 4, step: 1 };
  const mag0 = 10 ** Math.floor(Math.log10(top / 5));
  for (const mag of [mag0, mag0 * 10]) for (const f of [1, 2, 5]) {
    const step = f * mag;
    if (whole && step < 1) continue;
    const max = (Math.floor(top / step) + 1) * step, lines = Math.round(max / step) + 1;
    if (lines >= 4 && lines <= 6) return { max, step };
  }
  const step = Math.max(1, Math.ceil(top / 4));
  return { max: step * 5, step };
}
const ticksOf = (max: number, step: number) => Array.from({ length: Math.round(max / step) + 1 }, (_, i) => Number((i * step).toFixed(6)));

function Legend({ series }: { series: S[] }) {
  if (series.length < 2) return null;
  return <ul className="legend">{series.map((s, i) => <li key={s.name}><span className={`swatch ${fill(s, i)}`} aria-hidden="true" />{s.name}</li>)}</ul>;
}

function Table({ p }: { p: Panel }) {
  const series = p.series ?? [];
  return <table className="table"><thead><tr><th>{p.months ? "Month" : p.x_title ?? "Item"}</th>{series.map((s) => <th key={s.name}>{s.name}</th>)}</tr></thead>
    <tbody>{p.categories.map((c, i) => <tr key={c}><td>{p.to?.[i] ? <Link to={p.to[i] as string}>{catLabel(p, c)}</Link> : catLabel(p, c)}</td>{series.map((s) => <td key={s.name}>{num(s.values[i])}</td>)}</tr>)}</tbody></table>;
}

/** What a bar's place on the chart does: shows its figures, and opens its list when it has one. */
function useOpen(p: Panel) {
  const { navigate } = useRouter();
  return (i: number) => {
    const to = p.to?.[i];
    return to ? { role: "link", className: "opens", onClick: () => navigate(to), onKeyDown: (e: React.KeyboardEvent) => { if (e.key === "Enter") navigate(to); } } : {};
  };
}
const roleOf = (p: Panel) => (p.to?.some(Boolean) ? "group" : "img");  // a picture has no links in it, a group may

// ---- vertical bars: grouped, stacked, or stacked within groups -------------------------------------------
function Columns({ p }: { p: Panel }) {
  const open = useOpen(p);
  const [hover, setHover] = useState<number | null>(null);
  const series = p.series ?? [];
  const W = 560, H = 260, PAD = { l: 52, r: 12, t: 12, b: p.months ? 46 : 52 };
  const stacks = p.kind === "grouped" ? series.map((s) => s.name) : p.kind === "stacked" ? ["all"] : [...new Set(series.map((s) => s.stack ?? s.name))];
  const stackOf = (s: S) => (p.kind === "grouped" ? s.name : p.kind === "stacked" ? "all" : s.stack ?? s.name);
  const totals = p.categories.map((_, i) => stacks.map((k) => series.filter((s) => stackOf(s) === k).reduce((a, s) => a + s.values[i], 0)));
  const { max, step } = scale(Math.max(0, ...totals.flat()), true);
  const band = (W - PAD.l - PAD.r) / p.categories.length;
  const barW = Math.min(18, (band * 0.72) / stacks.length);
  const y = (v: number) => PAD.t + ((max - v) * (H - PAD.t - PAD.b)) / max;
  const x0 = (i: number, k: number) => PAD.l + band * i + (band - barW * stacks.length) / 2 + k * barW;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role={roleOf(p)} aria-label={`${p.title}; table view available`}>
      {ticksOf(max, step).map((t) => <g key={t}><line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} className="grid" />
        <text x={PAD.l - 8} y={y(t) + 4} textAnchor="end" className="tick">{t}</text></g>)}
      <line x1={PAD.l} x2={W - PAD.r} y1={y(0)} y2={y(0)} className="axis" />
      <text transform={`translate(14 ${(H - PAD.b + PAD.t) / 2}) rotate(-90)`} textAnchor="middle" className="axis-title">{`${cap(p.unit)} (count)`}</text>
      {p.categories.map((c, i) => <g key={c}>
        <text x={PAD.l + band * (i + 0.5)} y={H - PAD.b + 16} textAnchor="middle" className="tick">{p.months ? monthLabel(c).slice(0, 3) : c}</text>
        {p.months && (i === 0 || c.slice(5) === "01") && <text x={PAD.l + band * (i + 0.5)} y={H - PAD.b + 30} textAnchor="middle" className="tick year">20{c.slice(2, 4)}</text>}
        {p.months && i > 0 && c.slice(5) === "01" && <line x1={PAD.l + band * i} x2={PAD.l + band * i} y1={PAD.t} y2={H - PAD.b} className="year-line" />}
        {stacks.map((k, ki) => {
          let base = 0;
          const parts = series.map((s, si) => ({ s, si })).filter(({ s }) => stackOf(s) === k && s.values[i] > 0);
          return parts.map(({ s, si }, j) => {
            const v = s.values[i], top = j === parts.length - 1;
            const yTop = y(base + v), yBot = y(base);
            base += v;
            const h = Math.max(0, yBot - yTop - (j > 0 ? 2 : 0)); // a 2px surface gap between stacked segments
            const r = top ? Math.min(4, h / 2, barW / 2) : 0;
            const d = `M${x0(i, ki)},${yTop + h}V${yTop + r}q0,-${r} ${r},-${r}h${barW - 2 * r}q${r},0 ${r},${r}V${yTop + h}Z`;
            return <path key={s.name} d={d} className={`bar ${fill(s, si)}`} />;
          });
        })}
        <rect x={PAD.l + band * i} y={PAD.t} width={band} height={H - PAD.t - PAD.b} fill="transparent" tabIndex={0} {...open(i)}
              aria-label={`${catLabel(p, c)}: ${series.map((s) => `${s.name} ${num(s.values[i])}`).join(", ")}`}
              onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} />
      </g>)}
      {!p.months && p.x_title && <text x={(W + PAD.l) / 2} y={H - 8} textAnchor="middle" className="axis-title">{p.x_title}</text>}
      {hover !== null && (() => {
        const tw = 170, th = 22 + 16 * series.length, tx = Math.min(Math.max(PAD.l + band * (hover + 0.5) - tw / 2, PAD.l), W - PAD.r - tw);
        return <g className="tip" pointerEvents="none"><rect x={tx} y={PAD.t} width={tw} height={th} rx={4} />
          <text x={tx + 8} y={PAD.t + 15}>{catLabel(p, p.categories[hover])}</text>
          {series.map((s, si) => <text key={s.name} x={tx + 8} y={PAD.t + 31 + 16 * si}>{s.name}: <tspan className="tip-value">{num(s.values[hover])}</tspan></text>)}</g>;
      })()}
    </svg>
  );
}

// ---- horizontal bars: ranked lists and the scorecard -----------------------------------------------------
function Rows({ p }: { p: Panel }) {
  const open = useOpen(p);
  const series = p.series ?? [];
  const order = p.categories.map((_, i) => i);
  if (p.kind === "ranked" && !p.keep_order) order.sort((a, b) => series[0].values[b] - series[0].values[a]);
  const totals = p.categories.map((_, i) => series.reduce((a, s) => a + s.values[i], 0));
  const whole = series.every((s) => s.values.every(Number.isInteger));
  const { max, step } = scale(Math.max(0, ...totals), whole);
  const label = Math.min(200, Math.max(90, ...p.categories.map((c) => c.length * 7)));
  const W = 560, row = 30, PAD = { l: label + 8, r: 44, t: 8, b: 40 }, H = PAD.t + PAD.b + row * p.categories.length;
  const x = (v: number) => PAD.l + (v * (W - PAD.l - PAD.r)) / max;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role={roleOf(p)} aria-label={`${p.title}; table view available`}>
      {ticksOf(max, step).map((t) => <g key={t}><line x1={x(t)} x2={x(t)} y1={PAD.t} y2={H - PAD.b} className="grid" />
        <text x={x(t)} y={H - PAD.b + 16} textAnchor="middle" className="tick">{num(t)}</text></g>)}
      <line x1={x(0)} x2={x(0)} y1={PAD.t} y2={H - PAD.b} className="axis" />
      <text x={(W + PAD.l - PAD.r) / 2} y={H - 6} textAnchor="middle" className="axis-title">
        {p.unit === "hours" ? "Breakdown hours" : `${cap(p.unit)} (count)`}</text>
      {order.map((ci, r) => {
        const yy = PAD.t + row * r + 7, bh = row - 14;
        let base = 0;
        const parts = series.map((s, si) => ({ s, si })).filter(({ s }) => s.values[ci] > 0);
        return <g key={p.categories[ci]}>
          <text x={PAD.l - 8} y={yy + bh / 2 + 4} textAnchor="end" className="row-label">{p.categories[ci]}</text>
          {parts.map(({ s, si }, j) => {
            const v = s.values[ci], last = j === parts.length - 1;
            const x1 = x(base) + (j > 0 ? 2 : 0), w = Math.max(0, x(base + v) - x1);
            base += v;
            const rr = last ? Math.min(4, w / 2, bh / 2) : 0;
            const tone = p.tones ? `fill-${p.tones[ci]}` : fill(s, si);
            return <path key={s.name} className={`bar ${tone}`}
                         d={`M${x1},${yy}H${x1 + w - rr}q${rr},0 ${rr},${rr}V${yy + bh - rr}q0,${rr} -${rr},${rr}H${x1}Z`}>
              <title>{`${p.categories[ci]}: ${series.length > 1 ? `${s.name} ` : ""}${num(v)} ${word(v, p.unit)}`}</title></path>;
          })}
          <text x={x(totals[ci]) + 6} y={yy + bh / 2 + 4} className="value-label">{num(totals[ci])}</text>
          {p.to?.[ci] && <rect x={0} y={PAD.t + row * r} width={W} height={row} fill="transparent" tabIndex={0} {...open(ci)}
                               aria-label={`${p.categories[ci]}: ${num(totals[ci])} ${word(totals[ci], p.unit)}`}><title>{`${p.categories[ci]}: ${num(totals[ci])} ${word(totals[ci], p.unit)}`}</title></rect>}
        </g>;
      })}
    </svg>
  );
}

// ---- counts by row and month, shaded in five steps of one hue ----------------------------------------------
function Heat({ p }: { p: Panel }) {
  const series = p.series ?? [], top = Math.max(1, ...series.flatMap((s) => s.values));
  const step = (v: number) => (v === 0 ? 0 : Math.min(4, Math.ceil((v / top) * 4)));
  return <div className="heat-scroll" tabIndex={0} role="region" aria-label={p.title}><table className="heat"><thead><tr><td />{p.categories.map((c) => <th key={c} scope="col">{p.months ? monthLabel(c) : c}</th>)}<th scope="col">All</th></tr></thead>
    <tbody>{series.map((s) => <tr key={s.name}><th scope="row">{s.name}</th>{s.values.map((v, i) => <td key={p.categories[i]} className={`heat-${step(v)}`} title={`${s.name}, ${catLabel(p, p.categories[i])}: ${v} ${word(v, p.unit)}`}>{v || "·"}</td>)}
      <td>{s.values.reduce((a, b) => a + b, 0)}</td></tr>)}</tbody></table></div>;
}

// ---- one dot per batch, a bar for each product's average --------------------------------------------------
function Dots({ p }: { p: Panel }) {
  const all = (p.points ?? []).flat().map((d) => d.value);
  if (!all.length) return <p className="hint">No released batches in the period.</p>;
  const lo0 = Math.min(...all), hi0 = Math.max(...all, 100);
  const step = [0.5, 1, 2, 5, 10, 20].find((s) => (Math.ceil(hi0 / s) - Math.floor(lo0 / s)) <= 6) ?? 20;
  const lo = Math.floor((lo0 - step / 4) / step) * step, hi = Math.ceil(hi0 / step) * step;
  const ticks: number[] = [];
  for (let t = lo; t <= hi + step / 2; t += step) ticks.push(Number(t.toFixed(6)));
  const label = Math.min(200, Math.max(90, ...p.categories.map((c) => c.length * 7)));
  const W = 560, row = 34, PAD = { l: label + 8, r: 16, t: 8, b: 40 }, H = PAD.t + PAD.b + row * p.categories.length;
  const x = (v: number) => PAD.l + ((v - lo) * (W - PAD.l - PAD.r)) / (hi - lo);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${p.title}; table view available`}>
      {ticks.map((t) => <g key={t}><line x1={x(t)} x2={x(t)} y1={PAD.t} y2={H - PAD.b} className={t === 100 ? "ref-100" : "grid"} />
        <text x={x(t)} y={H - PAD.b + 16} textAnchor="middle" className="tick">{num(t)}%</text></g>)}
      <text x={(W + PAD.l - PAD.r) / 2} y={H - 6} textAnchor="middle" className="axis-title">Yield, actual ÷ planned (%)</text>
      {p.categories.map((c, r) => {
        const cy = PAD.t + row * r + row / 2;
        return <g key={c}>
          <text x={PAD.l - 8} y={cy + 4} textAnchor="end" className="row-label">{c}</text>
          {(p.points?.[r] ?? []).map((d) => d.rejected
            ? <rect key={d.label} x={x(d.value) - 5} y={cy - 5} width={10} height={10} transform={`rotate(45 ${x(d.value)} ${cy})`} className="dot fill-critical">
                <title>{`${d.label}: ${d.value}%, rejected`}</title></rect>
            : <circle key={d.label} cx={x(d.value)} cy={cy} r={5} className="dot fill-c1"><title>{`${d.label}: ${d.value}%`}</title></circle>)}
          {p.means && <line x1={x(p.means[r])} x2={x(p.means[r])} y1={cy - 11} y2={cy + 11} className="mean-mark">
            <title>{`${c} average: ${p.means[r]}%`}</title></line>}
        </g>;
      })}
    </svg>
  );
}

function Control({ p, onPick }: { p: Panel; onPick?: (code: string, test: string) => void }) {
  const opts = p.options ?? [];
  const s = p.summary;
  const lines = [
    ...(p.usl != null ? [{ y: p.usl, label: `USL ${p.usl}`, kind: "spec" as const }] : []),
    ...(p.lsl != null ? [{ y: p.lsl, label: `LSL ${p.lsl}`, kind: "spec" as const }] : []),
    ...(s?.ucl != null ? [{ y: s.ucl, label: `UCL ${Number(s.ucl.toPrecision(4))}`, kind: "control" as const }] : []),
    ...(s?.centre != null ? [{ y: s.centre, label: `Mean ${Number(s.centre.toPrecision(4))}`, kind: "centre" as const }] : []),
    ...(s?.lcl != null ? [{ y: s.lcl, label: `LCL ${Number(s.lcl.toPrecision(4))}`, kind: "control" as const }] : []),
  ];
  const sel = p.selected ? `${p.selected.code}|${p.selected.test_key}` : "";
  return <>
    {opts.length > 0 && <label className="field inline-field"><span>Product and test</span>
      <select value={sel} onChange={(e) => { const [c, t] = e.target.value.split("|"); onPick?.(c, t); }}>
        {opts.map((o) => <option key={`${o.code}|${o.test_key}`} value={`${o.code}|${o.test_key}`}>{o.subject}: {o.test_name}</option>)}</select></label>}
    {!p.values?.length ? <p className="hint">{p.note ?? "No results yet."}</p>
      : <TrendChart title={p.title} unit={p.unit} lines={lines}
                    points={p.values.map((v, i) => ({ label: p.labels?.[i] ?? String(i + 1), value: v, rules: s?.flags[String(i)] ?? [] }))} />}
    {s && <p className="hint">{s.n} results. {s.baseline >= s.min_points ? `Cpk ${s.cpk ?? "–"}, Ppk ${s.ppk ?? "–"}.` : `Control limits need ${s.min_points} results.`}</p>}
  </>;
}

export function PanelChart({ p, onPick }: { p: Panel; onPick?: (code: string, test: string) => void }) {
  const [table, setTable] = useState(false);
  const series = p.series ?? [];
  const tabular = ["grouped", "stacked", "stacked_grouped", "stacked_h", "ranked", "heat"].includes(p.kind);
  const empty = tabular && series.every((s) => s.values.every((v) => v === 0));
  return (
    <section className={`card chart-card panel-chart${["control", "heat"].includes(p.kind) ? " wide" : ""}`} data-panel={p.name}>
      <h2>{p.title}</h2>
      <p className="hint">{/^\d{4}-\d{2}$/.test(p.period) ? monthLabel(p.period) : cap(p.period)}{p.note ? `. ${p.note}` : ""}</p>
      {tabular && !empty && p.kind !== "heat" && <div className="chart-tools"><button type="button" className="link-btn" onClick={() => setTable(!table)} aria-pressed={table}>
        {table ? "Show as chart" : "Show as table"}</button></div>}
      {p.kind === "control" ? <Control p={p} onPick={onPick} />
        : p.kind === "dots" ? <Dots p={p} />
        : empty ? <p className="hint">Nothing to show for the period.</p>
        : p.kind === "heat" ? <Heat p={p} />
        : table ? <Table p={p} />
        : <>{p.kind === "ranked" || p.kind === "stacked_h" ? <Rows p={p} /> : <Columns p={p} />}{!p.tones && <Legend series={series} />}{p.to?.some(Boolean) && <p className="hint opens-hint">Choose a bar to open its {p.opens ?? "records"}.</p>}</>}
    </section>
  );
}
