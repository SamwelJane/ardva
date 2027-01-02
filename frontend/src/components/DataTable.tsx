// The one table for lists of records: sortable columns, pages, and on a phone one card per record, so the status is
// never off the screen. A list the server pages (documents) passes `server`; the others are sorted and paged here.
import React, { useEffect, useState } from "react";
import { Icon } from "./icons";
import { Button, TextField } from "./ui";

export type Column<T> = {
  key: string;
  label: string;
  cell: (row: T) => React.ReactNode;
  /** What to sort on: a value for lists sorted here, true where the server sorts. */
  sort?: ((row: T) => string | number | null | undefined) | true;
  className?: string;
};
export type Sorting = { key: string; descending: boolean };
type ServerSide = { sorting: Sorting; onSort: (s: Sorting) => void; page: number; onPage: (p: number) => void; total: number };

const PAGE = 25;

function compare(a: string | number | null | undefined, b: string | number | null | undefined, descending: boolean): number {
  const none = (v: unknown) => v === null || v === undefined || v === "" || v === "—";
  if (none(a) || none(b)) return none(a) && none(b) ? 0 : none(a) ? 1 : -1;  // records without a value stay last
  const d = typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), "en", { numeric: true, sensitivity: "base" });
  return descending ? -d : d;
}

export function DataTable<T>({ label, rows, columns, rowKey, rowClass, className, server, pageSize = PAGE, busy, quiet, find }: {
  label: string; rows: T[]; columns: Column<T>[]; rowKey: (row: T) => string; rowClass?: (row: T) => string | undefined; className?: string;
  server?: ServerSide; pageSize?: number; busy?: boolean;
  /** a table inside a record: no count under it while it fits on one page */
  quiet?: boolean;
  /** The words of a row to search in: a list of more than fifteen then gets a search box of its own. */
  find?: (row: T) => (string | null | undefined)[];
}) {
  const [own, setOwn] = useState<Sorting | null>(null);
  const [ownPage, setOwnPage] = useState(0), [words, setWords] = useState("");
  useEffect(() => { setOwnPage(0); }, [rows.length, words]);
  const all = rows.length, wanted = words.trim().toLowerCase();
  if (find && wanted) rows = rows.filter((r) => find(r).some((v) => v?.toLowerCase().includes(wanted)));
  const sorting = server ? server.sorting : own;
  const by = !server && own ? columns.find((c) => c.key === own.key)?.sort : undefined;
  const sorted = typeof by === "function" && own ? [...rows].sort((a, b) => compare(by(a), by(b), own.descending)) : rows;
  const total = server ? server.total : rows.length;
  const page = server ? server.page : Math.min(ownPage, Math.max(0, Math.ceil(total / pageSize) - 1));
  const shown = server ? rows : sorted.slice(page * pageSize, (page + 1) * pageSize);
  const pick = (key: string) => {
    const next = { key, descending: sorting?.key === key ? !sorting.descending : false };
    if (server) server.onSort(next); else { setOwn(next); setOwnPage(0); }
  };
  const go = (p: number) => { if (server) server.onPage(p); else setOwnPage(p); };
  return (
    <div className="data" aria-busy={busy || undefined}>
      {find && (all > 15 || words) && <div className="table-find"><TextField label="Search in this list" type="search" value={words} onChange={setWords} /></div>}
      {wanted && rows.length === 0 ? <div className="empty"><h2>Nothing in this list matches “{words.trim()}”</h2><Button onClick={() => setWords("")}>Clear the search</Button></div> : <>
      <div className="table-scroll">
        <table className={`table data-table${className ? ` ${className}` : ""}`} role="table" aria-label={label}>
          <thead role="rowgroup"><tr role="row">{columns.map((c) => {
            const on = sorting?.key === c.key;
            return (
              <th key={c.key} scope="col" role="columnheader" className={c.className} aria-sort={!c.sort ? undefined : on ? (sorting.descending ? "descending" : "ascending") : "none"}>
                {c.sort ? <button type="button" className="sort" onClick={() => pick(c.key)} title={`Sort by ${c.label.toLowerCase()}`}>
                  {c.label}<Icon name={on ? (sorting.descending ? "down" : "up") : "sort"} size={14} /></button> : c.label}
              </th>);
          })}</tr></thead>
          <tbody role="rowgroup">{shown.map((r) => (
            <tr key={rowKey(r)} role="row" className={rowClass?.(r)}>{columns.map((c) => (
              <td key={c.key} role="cell" data-label={c.label} className={c.className}>{c.cell(r)}</td>))}
            </tr>))}
          </tbody>
        </table>
      </div>
      {!(quiet && total <= pageSize) && <Pages page={page} pageSize={pageSize} total={total} onPage={go} whole={!server} />}</>}
    </div>
  );
}

// The server cuts its unpaged lists at one of these sizes: a list of exactly that length may not be the whole of it.
export const CUT_AT = [200, 500, 1000];

function Pages({ page, pageSize, total, onPage, whole }: { page: number; pageSize: number; total: number; onPage: (p: number) => void; whole: boolean }) {
  const last = Math.max(0, Math.ceil(total / pageSize) - 1);
  const from = total === 0 ? 0 : page * pageSize + 1, to = Math.min(total, (page + 1) * pageSize);
  return (
    <div className="pages">
      <p className="hint" role="status">{last === 0 ? `${total} ${total === 1 ? "record" : "records"}` : `${from} to ${to} of ${total} records`}
        {whole && CUT_AT.includes(total) && ". There may be more: search or filter to find others."}</p>
      {last > 0 && <nav className="page-buttons" aria-label="Pages">
        <Button disabled={page === 0} onClick={() => onPage(page - 1)}>Previous</Button>
        <span className="hint">Page {page + 1} of {last + 1}</span>
        <Button disabled={page >= last} onClick={() => onPage(page + 1)}>Next</Button>
      </nav>}
    </div>
  );
}

/** For lists whose cells are described elsewhere: sort on the text a cell shows, when every row shows plain text. */
export function textSort<T>(rows: T[], cell: (row: T) => React.ReactNode): Column<T>["sort"] {
  const plain = (v: React.ReactNode) => v === null || v === undefined || typeof v === "string" || typeof v === "number" || v === false;
  if (!rows.length || !rows.every((r) => plain(cell(r)))) return undefined;
  return (r) => {
    const v = cell(r);
    if (typeof v !== "string") return typeof v === "number" ? v : null;
    const day = /^(\d{2} [A-Z][a-z]{2})[a-z]? (\d{4})(?:, (\d{2}:\d{2}))?/.exec(v);
    const date = day ? Date.parse(`${day[1]} ${day[2]} ${day[3] ?? "00:00"}`) : NaN;
    return Number.isNaN(date) ? v : date;
  };
}
