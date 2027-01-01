// Document management: the register of controlled documents. Filters, sorting and pages are worked out by the server and
// kept in the address, so a view can be shared and comes back with Back.
import { useEffect, useRef, useState } from "react";
import { query } from "../api/client";
import type { Department, DocumentRow } from "../api/types";
import { DataTable, type Column } from "../components/DataTable";
import { currentStatus, useDebounced } from "../components/QuickFind";
import { Icon } from "../components/icons";
import { Button, Checkbox, Chip, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { docStatus } from "../lib/docStatus";
import { GROUPS, TYPES } from "../lib/documentTypes";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { useApi } from "../lib/useApi";
import { NewDocument } from "./NewDocument";

const PAGE = 25;
const STATES: { value: string; label: string }[] = [{ value: "", label: "Any status" }, { value: "effective", label: "Effective" },
  { value: "in_progress", label: "Any version in progress" }, { value: "draft", label: "Draft" }, { value: "in_review", label: "In review" },
  { value: "in_approval", label: "In approval" }, { value: "approved", label: "Approved, to release" }, { value: "released", label: "Released for a later date" },
  { value: "overdue", label: "Periodic review overdue" }, { value: "new", label: "Not yet effective" }, { value: "retired", label: "Retired (obsolete)" }];
const KEYS = ["group", "search", "state", "type", "department", "due", "content", "sort", "desc", "page"] as const;
type View = Record<(typeof KEYS)[number], string>;

function useView(): [View, (change: Partial<View>) => void, URLSearchParams] {
  const { path, navigate } = useRouter();
  const q = new URLSearchParams(path.split("?")[1] ?? "");
  const view = Object.fromEntries(KEYS.map((k) => [k, q.get(k) ?? ""])) as View;
  return [view, (change) => navigate(`/modules/documents${query({ ...view, page: "", ...change })}`, { replace: true }), q];
}

export function Documents() {
  const can = useCan();
  const { me } = useSession();
  const { navigate } = useRouter();
  const [v, set, q] = useView();
  const zone = me.tenant.time_zone;
  const [words, setWords] = useState(v.search);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const typed = useDebounced(words);
  const sent = useRef(v.search);
  // What is typed goes to the address after a moment; an address from elsewhere (the box at the top) fills the field.
  useEffect(() => { if (typed !== v.search && typed === words) { sent.current = typed; set({ search: typed }); } }, [typed]);
  useEffect(() => { if (v.search !== sent.current) { sent.current = v.search; setWords(v.search); } }, [v.search]);
  const departments = useApi<Department[]>("/api/v1/departments");
  const page = Math.max(0, Number(v.page || 1) - 1);
  const sort = v.sort || "number";
  const docs = useApi<DocumentRow[]>(`/api/v1/documents${query({ group: v.group, search: v.search, state: v.state, doc_type: v.type, department_id: v.department,
    due_only: v.due ? "true" : "", in_content: v.content && v.search ? "true" : "", sort, descending: v.desc ? "true" : "", limit: PAGE, offset: page * PAGE })}`);
  const group = GROUPS.find((g) => g.code === v.group);
  const creating = q.get("new") === "1" && can("docs.author");
  const setCreating = (on: boolean) => navigate(`/modules/documents${query({ ...v, ...(on ? { new: "1" } : {}) })}`, { replace: true });
  const dept = departments.data?.find((d) => d.id === v.department);
  const chips = ([["state", STATES.find((s) => s.value === v.state)?.label], ["type", TYPES[v.type]?.[1]], ["department", v.department && (dept?.name ?? "Department")],
    ["due", v.due && "Review due within 30 days"], ["search", v.search && `"${v.search}"${v.content ? ", also in the text" : ""}`]] as [keyof View, string][]).filter(([k, l]) => v[k] && l);
  const clear = () => { sent.current = ""; setWords(""); set({ search: "", state: "", type: "", department: "", due: "", content: "" }); };
  const rows = docs.data ?? [];
  const total = rows[0]?.total_count ?? (page > 0 && rows.length === 0 ? 0 : page * PAGE + rows.length);

  const columns: Column<DocumentRow>[] = [
    { key: "number", label: "Number", sort: true, className: "col-id", cell: (d) => <Link to={`/documents/${d.id}`}>{d.number}</Link> },
    { key: "title", label: "Title", sort: true, className: "col-title", cell: (d) => <>{d.title}<div className="hint">{TYPES[d.doc_type]?.[1] ?? d.doc_type}</div></> },
    { key: "status", label: "Status", cell: (d) => { const st = docStatus(currentStatus(d)); const open = d.open_version && d.effective_version ? docStatus(d.open_status ?? "draft") : null;
      return <><Chip tone={st.tone} icon={st.icon}>{st.text}</Chip>{open && <div className="hint">version {d.open_version} {open.text}</div>}</>; } },
    { key: "version", label: "Version", cell: (d) => d.effective_version ?? d.open_version ?? "—" },
    { key: "department", label: "Department", sort: true, cell: (d) => d.department_name ?? "All" },
    { key: "effective", label: "Effective", sort: true, className: "col-date", cell: (d) => formatDate(d.effective_at, zone) },
    { key: "review", label: "Review due", sort: true, className: "col-date", cell: (d) => <>{formatDate(d.review_due)}{d.review_overdue ? <div><Chip tone="bad">overdue</Chip></div>
      : d.review_due_soon && <div><Chip tone="warn">due soon</Chip></div>}</> },
    { key: "changed", label: "Changed", sort: true, className: "col-date", cell: (d) => formatDate(d.changed_at, zone) },
  ];
  return (
    <>
      <PageHeader title="Documents" intro="Controlled documents. Only the effective version of each is in use."
                  crumbs={[{ label: me.modules.find((m) => m.code === "documents")?.name ?? "Document management", to: "/modules/documents" }]}
                  actions={can("docs.author") && <Button variant="primary" icon="plus" onClick={() => setCreating(true)}>New document</Button>} />
      <div className="tabs" role="tablist" aria-label="Document groups">
        <button role="tab" aria-selected={!group} onClick={() => set({ group: "", type: "" })}>All documents</button>
        {GROUPS.map((g) => (
          <button key={g.code} role="tab" aria-selected={v.group === g.code} onClick={() => set({ group: g.code, type: TYPES[v.type]?.[0] === g.code ? v.type : "" })}>{g.name}</button>
        ))}
      </div>
      <div className="filter-bar">
        <div className="filter-search"><TextField label="Search" value={words} onChange={setWords} placeholder="Number, title or department" type="search" />
          <Checkbox label="Also search the text of effective documents" checked={Boolean(v.content)} onChange={(on) => set({ content: on ? "1" : "" })} /></div>
        <button type="button" className="btn btn-secondary filter-toggle" aria-expanded={filtersOpen} onClick={() => setFiltersOpen(!filtersOpen)}><Icon name="filter" size={18} />Filters</button>
        <div className={`filter-fields${filtersOpen ? " open" : ""}`}>
          <SelectField label="Status" value={v.state} onChange={(state) => set({ state })} options={STATES} />
          <SelectField label="Type" value={v.type} onChange={(type) => set({ type })} options={[{ value: "", label: "Any type" },
            ...Object.entries(TYPES).filter(([, [g]]) => !group || g === group.code).map(([value, [, label]]) => ({ value, label }))]} />
          <SelectField label="Department" value={v.department} onChange={(department) => set({ department })}
                       options={[{ value: "", label: "Any department" }, ...(departments.data ?? []).map((d) => ({ value: d.id, label: d.name }))]} />
          <Checkbox label="Due for periodic review within 30 days" checked={Boolean(v.due)} onChange={(on) => set({ due: on ? "1" : "" })} />
        </div>
      </div>
      {chips.length > 0 && <div className="filter-chips" aria-label="Filters in use">{chips.map(([k, label]) => (
        <button key={k} type="button" onClick={() => { if (k === "search") { sent.current = ""; setWords(""); set({ search: "", content: "" }); } else set({ [k]: "" }); }} aria-label={`Remove the filter ${label}`}>{label}<Icon name="close" size={14} /></button>))}
        <button type="button" className="link-btn" onClick={clear}>Clear all filters</button></div>}
      <ErrorBanner error={docs.error} />
      {docs.error ? null : !docs.data ? <Loading /> : rows.length === 0 ? (page > 0
        ? <Empty title="There are no more documents"><Button onClick={() => set({})}>Back to the first page</Button></Empty>
        : chips.length > 0 ? <Empty title="No document matches these filters"><p>Try fewer words or remove a filter.</p><Button onClick={clear}>Clear all filters</Button></Empty>
        : <Empty title="No documents in this group yet">{can("docs.author") ? "Create the first one with New document." : ""}</Empty>
      ) : <DataTable label="Controlled documents" className="register" rows={rows} columns={columns} rowKey={(d) => d.id} busy={docs.loading} pageSize={PAGE}
                     rowClass={(d) => (d.status === "retired" ? "row-out" : undefined)}
                     server={{ sorting: { key: sort, descending: Boolean(v.desc) }, onSort: (s) => set({ sort: s.key === "number" ? "" : s.key, desc: s.descending ? "1" : "" }),
                       page, onPage: (p) => set({ page: p ? String(p + 1) : "" }), total }} />}
      {creating && <NewDocument group={v.group} onClose={() => setCreating(false)} onCreated={(id, laid) => navigate(`/documents/${id}${laid ? "/write" : ""}`)} />}
    </>
  );
}
