// The filters of a list of records: how many stand at each status (press one to see only those), views such as
// overdue, and a choice for each field that can be filtered. The figures are counted from the list itself. The choices
// are in the address, so a filtered list can be bookmarked, shared, and come back to.
import type React from "react";
import { useEffect, useRef, useState } from "react";
import { query } from "../api/client";
import { pathOnly, useRouter } from "../lib/router";
import { Icon } from "./icons";
import { CUT_AT } from "./DataTable";
import { useDebounced } from "./QuickFind";
import { Button, Checkbox, SelectField, TextField } from "./ui";

export type Filter<T> = { key: string; label: string; of: (row: T) => string | null | undefined; word?: (value: string) => string };
export type View<T> = { key: string; label: string; test: (row: T) => boolean; quiet?: boolean };

/** The parts of the address a list keeps: search words, open only, status, view and field filters. */
export function useListAddress() {
  const { path, navigate } = useRouter();
  const q = new URLSearchParams(path.split("?")[1] ?? "");
  const get = (k: string) => q.get(k) ?? "";
  const set = (changes: Record<string, string>) => {
    const next = Object.fromEntries(q.entries());
    for (const k of Object.keys(next)) if (k === "new" || k.startsWith("p_")) delete next[k];  // the form that was open
    navigate(pathOnly(path) + query({ ...next, ...changes }), { replace: true });
  };
  return { get, set };
}

/** Search box and open-only box, kept in the address. Search waits until the typing stops. */
export function useSearch(openByDefault = true) {
  const { get, set } = useListAddress();
  const [text, setText] = useState(get("q"));
  const typed = useDebounced(text.trim());
  const asked = get("q"), last = useRef(asked);
  useEffect(() => { if (typed !== last.current) { last.current = typed; set({ q: typed }); } }, [typed]);
  // The address changed by itself (the menu, Back): the box follows it.
  useEffect(() => { if (asked !== last.current) { last.current = asked; setText(asked); } }, [asked]);
  const all = get("all") === "1";
  return { text, setText, typed, openOnly: openByDefault ? !all : get("open") === "1",
    setOpenOnly: (v: boolean) => set({ ...(openByDefault ? { all: v ? "" : "1" } : { open: v ? "1" : "" }), status: "", view: "" }) };
}

const words = (s: string) => s.replace(/_/g, " ");

export function useRecordFilters<T>(rows: T[] | undefined, { statusOf, statusWord, filters = [], views = [] }:
  { statusOf: (row: T) => string; statusWord: (status: string) => string; filters?: Filter<T>[]; views?: View<T>[] }) {
  const { get, set } = useListAddress();
  const all = rows ?? [];
  const status = get("status"), view = get("view");
  const chosen = filters.map((f) => ({ f, value: get(`f_${f.key}`) }));
  const byField = all.filter((r) => chosen.every(({ f, value }) => !value || (f.of(r) ?? "") === value));
  const shown = byField.filter((r) => (!status || statusOf(r) === status) && (!view || (views.find((v) => v.key === view)?.test(r) ?? true)));
  const active = Boolean(status || view || chosen.some((c) => c.value));
  const clear = () => set({ status: "", view: "", ...Object.fromEntries(filters.map((f) => [`f_${f.key}`, ""])) });
  return { shown, byField, status, view, chosen, active, clear, set, views, all, statusOf, statusWord };
}

export function FilterBar<T>({ search, hint, openLabel, state, label, children }: {
  search?: ReturnType<typeof useSearch>; hint?: string; openLabel?: string; label: string; children?: React.ReactNode; state: ReturnType<typeof useRecordFilters<T>> }) {
  const [more, setMore] = useState(false);
  const { byField, status, view, chosen, active, clear, set, views, all, statusOf, statusWord } = state;
  const statuses = [...new Set(all.map(statusOf))];
  const tallies = [
    { key: "", label: "All", n: byField.length, on: !status && !view, pick: () => set({ status: "", view: "" }) },
    ...statuses.map((s) => ({ key: s, label: statusWord(s), n: byField.filter((r) => statusOf(r) === s).length, on: status === s, pick: () => set({ status: status === s ? "" : s, view: "" }) })),
    ...views.map((v) => ({ key: `v-${v.key}`, label: v.label, n: byField.filter(v.test).length, on: view === v.key, quiet: v.quiet, pick: () => set({ view: view === v.key ? "" : v.key, status: "" }) })).filter((v) => (v.n > 0 && !v.quiet) || v.on),
  ];
  // Only the values the listed records have; a field with nothing to choose between is not offered.
  const fields = chosen.map(({ f, value }) => ({ f, value, options: [...new Set(all.map((r) => f.of(r) ?? "").filter(Boolean))].sort((a, b) => a.localeCompare(b, "en")) }))
    .filter((x) => x.options.length > 1 || x.value);
  const used = fields.filter((x) => x.value).length;
  return (
    <div className="list-tools">
      <div className="filters">
        {search && <TextField label="Search" value={search.text} onChange={search.setText} hint={hint} />}
        {fields.length > 0 && <button type="button" className="btn btn-secondary filter-toggle" aria-expanded={more} onClick={() => setMore(!more)}><Icon name="filter" size={18} />Filters{used > 0 && ` (${used})`}</button>}
        {fields.length > 0 && <div className={`filter-fields field-row${more ? " open" : ""}`}>{fields.map(({ f, value, options }) => (
          <SelectField key={f.key} label={f.label} value={value} onChange={(v) => set({ [`f_${f.key}`]: v })}
                       options={[{ value: "", label: "Any" }, ...[...new Set([...options, ...(value ? [value] : [])])].map((o) => ({ value: o, label: (f.word ?? words)(o) }))]} />))}</div>}
        {search && openLabel !== "" && <Checkbox label={openLabel ?? "Open only"} checked={search.openOnly} onChange={search.setOpenOnly} />}
        {children}
      </div>
      {all.length > 0 && <div className="tallies" role="group" aria-label={`${label} by status`}>
        {tallies.map((t) => <button key={t.key} type="button" aria-pressed={t.on} className={`tally${t.key.startsWith("v-") ? " tally-view" : ""}`} onClick={t.pick}>
          {t.key.startsWith("v-") && <Icon name="alert" size={14} />}<span>{t.label}</span> <strong>{t.n}</strong></button>)}
        {active && <Button variant="ghost" onClick={clear}>Clear filters</Button>}
      </div>}
      {active && CUT_AT.includes(all.length) && <p className="hint" role="status">Only {all.length} records were loaded, and these counts and filters cover those. Search to find others.</p>}
    </div>
  );
}
