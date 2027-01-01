// The calendar of a module: what is planned and what falls due, day by day, from the records of that module.
import type React from "react";
import { useState } from "react";
import { formatDate } from "../lib/dates";
import { useSession } from "../lib/session";
import { useApi } from "../lib/useApi";
import { DataTable } from "./DataTable";
import { openRecord } from "./ModuleTools";
import { useListAddress } from "./RecordFilters";
import { Button, Chip, ErrorBanner, Loading, PageHeader, SelectField } from "./ui";

export type CalendarItem = { kind: string; record: string; id: string; ref: string; title: string; on_date: string; at_time?: string | null; late: boolean };
type Item = CalendarItem;
const w = (s: unknown) => String(s ?? "").replace(/_/g, " ");
const iso = (d: Date) => d.toISOString().slice(0, 10);
const day = (s: string, add = 0) => { const d = new Date(`${s}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + add); return iso(d); };
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const SHOWN = 4;
type Calendar = { items: Item[]; late: Item[] };

/** One list of days: a month grid on a wide screen, an agenda of the days that have something on a phone. */
export function CalendarPage({ apiBase, kinds: words, title: name, intro, actions }: { apiBase: string; kinds: Record<string, string>; title: string; intro: string; actions?: React.ReactNode }) {
  const address = useListAddress();
  const { me } = useSession();
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: me.tenant.time_zone }).format(new Date());
  const month = /^\d{4}-(0[1-9]|1[0-2])$/.test(address.get("month")) ? address.get("month") : today.slice(0, 7);
  const kind = address.get("kind");
  const [open, setOpen] = useState<string | null>(null);
  const first = `${month}-01`, lead = (new Date(`${first}T00:00:00Z`).getUTCDay() + 6) % 7;
  const next = iso(new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5)), 1))), before = day(first, -1).slice(0, 7);
  const start = day(first, -lead), cells = Math.ceil((lead + Math.round((Date.parse(next) - Date.parse(first)) / 86400000)) / 7) * 7;
  const data = useApi<Calendar>(`${apiBase}/calendar?date_from=${start}&date_to=${day(start, cells - 1)}`);
  const wanted = (i: Item) => !kind || i.kind === kind;
  const items = (data.data?.items ?? []).filter(wanted), late = (data.data?.late ?? []).filter(wanted);
  const kinds = [...new Set([...(data.data?.items ?? []), ...(data.data?.late ?? [])].map((i) => i.kind))].sort();
  const title = new Date(`${first}T00:00:00Z`).toLocaleString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
  const go = (m: string) => { setOpen(null); address.set({ month: m }); };
  return (
    <>
      <PageHeader title={name} intro={intro} actions={actions} />
      <div className="filters">
        <SelectField label="Kind" value={kind} onChange={(v) => address.set({ kind: v })} options={[{ value: "", label: "All" }, ...[...new Set([...kinds, ...(kind ? [kind] : [])])].map((k) => ({ value: k, label: words[k] ?? w(k) }))]} />
        <div className="cal-nav" role="group" aria-label="Month"><Button onClick={() => go(before)}>Earlier month</Button><Button onClick={() => go(today.slice(0, 7))}>This month</Button><Button onClick={() => go(next.slice(0, 7))}>Later month</Button></div>
      </div>
      <ErrorBanner error={data.error} />
      {!data.data ? !data.error && <Loading /> : <>
        {late.length > 0 && <section className="card"><details><summary><strong>{late.length} late</strong> <Chip tone="bad">overdue</Chip></summary>
          <DataTable quiet label="Late" rows={late} rowKey={(r) => `${r.kind}-${r.id}-${r.title}`} columns={[{ key: "d", label: "Was due", sort: (r) => r.on_date, cell: (r) => formatDate(r.on_date) },
            { key: "t", label: "What", sort: (r) => r.ref, cell: (r) => <>{openRecord(r.record, r.id, r.ref)}<div className="hint">{r.title}</div></> }, { key: "k", label: "Kind", sort: (r) => r.kind, cell: (r) => words[r.kind] ?? w(r.kind) }]} /></details></section>}
        <h2 id="cal-title" aria-live="polite">{title}</h2>
        <div className="cal-days" aria-hidden="true">{DAYS.map((d) => <span key={d}>{d}</span>)}</div>
        <ol className="cal" aria-labelledby="cal-title">{Array.from({ length: cells }, (_, i) => day(start, i)).map((d, i) => {
          const here = items.filter((x) => x.on_date === d), all = open === d;
          return <li key={d} className={`${d.slice(0, 7) === month ? "" : "cal-other "}${d === today ? "cal-today " : ""}${here.length ? "" : "cal-none"}`.trim() || undefined}>
            <h3><span className="cal-long">{DAYS[i % 7]} {formatDate(d)}</span><span className="cal-short" aria-hidden="true">{Number(d.slice(8))}</span>{d === today && <span className="chip chip-info">today</span>}</h3>
            {here.length > 0 && <ul className="plain">{(all ? here : here.slice(0, SHOWN)).map((x) => <li key={`${x.kind}-${x.id}-${x.title}`} className={x.late ? "cal-late" : undefined} title={x.title}>
              {x.at_time && `${x.at_time} `}{openRecord(x.record, x.id, x.ref)} <span className="hint">{words[x.kind] ?? w(x.kind)}{x.late && ", overdue"}</span><span className="cal-title hint">{x.title}</span></li>)}</ul>}
            {here.length > SHOWN && <Button variant="ghost" aria-expanded={all} aria-label={all ? `Show less on ${formatDate(d)}` : `${here.length - SHOWN} more on ${formatDate(d)}`} onClick={() => setOpen(all ? null : d)}>{all ? "Less" : `${here.length - SHOWN} more`}</Button>}</li>;
        })}</ol>
        {items.length === 0 && <p>Nothing is planned in these weeks.</p>}</>}
    </>
  );
}
