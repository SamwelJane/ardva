// One list page and one record page for every kind of record that has a spec
// (fields, list columns, facts, steps and child tables): change control,
// complaints, audits, suppliers, lots, batches, OOS, calibrations and the rest.
// The record page opens with where the record stands and the next step; the
// server checks every rule again.
import type React from "react";
import { useEffect, useState } from "react";
import { ApiError, api } from "../api/client";
import type { Department, SignatureRow } from "../api/types";
import { DataTable, textSort } from "../components/DataTable";
import { LifecyclePanel } from "../components/Lifecycle";
import { FilterBar, useListAddress, useRecordFilters, useSearch } from "../components/RecordFilters";
import { UploadField } from "../components/Files";
import { FormSteps, RecordHistory, SectionNav, StillNeeded, type Section } from "../components/RecordParts";
import { Icon } from "../components/icons";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Field, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { auditTable, isLate, kindFilters } from "../lib/recordKinds";
import { shown } from "../lib/recordLinks";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDate } from "../lib/dates";
import { formatDateTime, useApi } from "../lib/useApi";
import { SPECS, type Ctx, type FieldSpec, type KindSpec, type LinkSpec, type Rec, type StepSpec } from "./qualitySpecs";

export const base = (spec: KindSpec) => spec.base ?? { api: "/api/v1/quality", page: "/quality", list: "/modules/quality" };

type Person = { id: string; full_name: string; job_title: string | null };
type Detail = { record: Rec; children: Record<string, Rec[]>; capas: Rec[]; signatures: (SignatureRow & { id: string })[] };

// Lists to choose from: the warehouse's under their own name, those of other modules with their address.
const LOOKUPS: Record<string, string> = {
  "risk/capas": "/api/v1/capas?open_only=false",
  ...Object.fromEntries(["materials", "products", "locations", "customers", "vendors", "points", "purchase_requests", "documents"].map((x) => [x, `/api/v1/warehouse/lookups/${x}`])),
  ...Object.fromEntries(["assets", "areas", "standards", "contractors", "work_orders", "technicians", "documents", "materials"].map((x) => [`eng_${x}`, `/api/v1/engineering/lookups/${x}`])),
  ...Object.fromEntries(["mbrs", "specs", "orders", "bulk", "batches", "reagents", "lines", "equipment", "instruments", "documents"].map((x) => [`production/${x}`, `/api/v1/production/lookups/${x}`])),
  ...Object.fromEntries(["courses", "activities", "programmes", "people", "trainers", "documents", "qualification_types", "departments", "roles"].map((x) => [`training/${x}`, `/api/v1/training-records/lookups/${x}`])),
};
function useLookups(fields: FieldSpec[]) {
  const need = (t: FieldSpec["type"]) => fields.some((f) => f.type === t);
  const people = useApi<Person[]>(need("person") ? "/api/v1/people-directory" : null);
  const departments = useApi<Department[]>(need("department") ? "/api/v1/departments" : null);
  const suppliers = useApi<Rec[]>(need("supplier") ? "/api/v1/quality/suppliers?open_only=true" : null);
  const named = new Set(fields.flatMap((f) => [f, ...(f.columns ?? [])]).filter((f) => f.type === "lookup").map((f) => f.lookup));
  const lists: Record<string, Rec[] | undefined> = {};
  // a fixed list, so the same hooks run every time
  for (const [name, path] of Object.entries(LOOKUPS)) {
    const list = useApi<Rec[]>(named.has(name) ? path : null);
    lists[name] = list.data ?? (list.error ? [] : undefined);  // a list that cannot be read is no reason not to type
  }
  return { people: people.data ?? [], departments: departments.data ?? [], suppliers: suppliers.data ?? [], lists };
}

function initial(fields: FieldSpec[], rec?: Rec): Record<string, string> {
  return Object.fromEntries(fields.map((f) => [f.key, f.initial ? f.initial(rec) : f.type === "bool" ? "" : ""]));
}

/** Form values as the API wants them: numbers, booleans, lists and nulls. */
function payload(fields: FieldSpec[], values: Record<string, string>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const f of fields) {
    if (f.showIf && !f.showIf(values)) { out[f.key] = f.type === "check" ? false : null; continue; }
    if (f.type === "rows") {
      const rows = JSON.parse(values[f.key] || "[]") as Record<string, string>[];
      out[f.key] = rows.map((r) => payload(f.columns ?? [], r));
      continue;
    }
    const v = (values[f.key] ?? "").trim();
    if (f.type === "bool") out[f.key] = v === "" ? null : v === "yes";
    else if (f.type === "check") out[f.key] = v === "yes";
    else if (f.lines) out[f.key] = v.split("\n").map((x) => x.trim()).filter(Boolean);
    else if (f.type === "list") out[f.key] = v.split(/[,\s]+/).filter(Boolean);
    else if (f.type === "datetime") out[f.key] = v ? new Date(v).toISOString() : null;
    else out[f.key] = v === "" ? null : v;
  }
  return out;
}

/** The labels of what is still to be filled in. */
function missing(fields: FieldSpec[], values: Record<string, string>): string[] {
  const lacks = (f: FieldSpec): boolean => {
    if (f.showIf && !f.showIf(values)) return false;
    if (f.type === "rows") {
      const rows = JSON.parse(values[f.key] || "[]") as Record<string, string>[];
      return (!f.optional && rows.length === 0) || rows.some((x) => missing(f.columns ?? [], x).length > 0);
    }
    return !f.optional && f.type !== "check" && !(values[f.key] ?? "").trim();
  };
  return fields.filter(lacks).map((f) => f.label);
}

const CHOICES: FieldSpec["type"][] = ["select", "bool", "person", "department", "supplier", "lookup"];
function choices(f: FieldSpec, lookups: ReturnType<typeof useLookups>): [string, string][] {
  return f.type === "bool" ? [["yes", "Yes"], ["no", "No"]]
    : f.type === "person" ? lookups.people.map((p) => [p.id, p.full_name + (p.job_title ? ` (${p.job_title})` : "")])
    : f.type === "department" ? lookups.departments.map((d) => [d.id, d.name])
    : f.type === "supplier" ? lookups.suppliers.map((s) => [String(s.id), `${s.number} ${s.name}`])
    : f.type === "lookup" ? (lookups.lists[f.lookup ?? ""] ?? []).map((x) => [String(f.byId ? x.id : x.value), String(x.label ?? `${x.number} ${x.action}`)]) : f.options ?? [];
}
/** Typed as before until the company has registered what there is to choose from. */
const typedFreely = (f: FieldSpec, lookups: ReturnType<typeof useLookups>) => f.type === "lookup" && f.free === true && lookups.lists[f.lookup ?? ""]?.length === 0;

function Fields({ fields, values, onChange, errors, lookups }: { fields: FieldSpec[]; values: Record<string, string>;
  onChange: (v: Record<string, string>) => void; errors: Record<string, string>; lookups: ReturnType<typeof useLookups> }) {
  const set = (k: string, v: string) => onChange({ ...values, [k]: v });
  return <div className="two-col">{fields.filter((f) => !f.showIf || f.showIf(values)).map((f) => {
    const common = { label: f.label + (f.optional ? " (optional)" : ""), hint: f.hint };
    const v = values[f.key] ?? "";
    const wide = f.type === "textarea" || f.type === "rows" ? " span-2" : "";
    let input;
    if (f.type === "rows") input = <RowsField field={f} value={v} onChange={(x) => set(f.key, x)} lookups={lookups} />;
    else if (f.file) input = <><FileText onRead={(name, text) => onChange({ ...values, [f.file!]: name, [f.key]: text })} /><TextArea {...common} value={v} onChange={(x) => set(f.key, x)} error={errors[f.key]} /></>;
    else if (f.type === "upload") input = <UploadField label={common.label} hint={f.hint} value={v} onChange={(x) => set(f.key, x)} error={errors[f.key]} />;
    else if (f.type === "textarea") input = <TextArea {...common} value={v} onChange={(x) => set(f.key, x)} error={errors[f.key]} />;
    else if (f.type === "check") input = <Checkbox label={f.label} hint={f.hint} checked={v === "yes"} onChange={(x) => set(f.key, x ? "yes" : "")} />;
    else if (CHOICES.includes(f.type) && !typedFreely(f, lookups)) {
      input = <SelectField {...common} value={v} onChange={(x) => set(f.key, x)} find={f.type === "person" || f.type === "supplier" || f.type === "lookup"} error={errors[f.key]}
                           options={[{ value: "", label: f.optional ? "None" : "Choose" }, ...choices(f, lookups).map(([value, label]) => ({ value, label }))]} />;
    } else {
      const type = f.type === "date" ? "date" : f.type === "datetime" ? "datetime-local" : f.type === "number" ? "number" : "text";
      input = <TextField {...common} type={type} value={v} onChange={(x) => set(f.key, x)} error={errors[f.key]} step={f.type === "number" ? "any" : undefined} />;
    }
    const ownError = f.type !== "rows" && f.type !== "upload" && f.type !== "check";
    return <div key={f.key} className={`field-wrap${wide}`}>{input}{!ownError && errors[f.key] && <p className="error-text">{errors[f.key]}</p>}</div>;
  })}</div>;
}

const MAX_FILE = 5_000_000;
/** A text file read in the browser; its text is then shown and sent like typed text. */
function FileText({ onRead }: { onRead: (name: string, text: string) => void }) {
  const [problem, setProblem] = useState("");
  const read = async (file?: File) => {
    if (!file) return;
    setProblem("");
    if (file.size > MAX_FILE) { setProblem("The file is larger than 5 MB. Split it."); return; }
    try { onRead(file.name, new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer()).replace(/^\uFEFF/, "")); }
    catch { setProblem("This is not a UTF-8 text file. In Excel, save it as CSV UTF-8."); }
  };
  return <Field label="Choose a CSV file" error={problem || undefined}>{(id, by) => <input id={id} aria-describedby={by} type="file" accept=".csv,text/csv" onChange={(e) => void read(e.target.files?.[0])} />}</Field>;
}

function RowsField({ field, value, onChange, lookups }: { field: FieldSpec; value: string; onChange: (v: string) => void;
  lookups: ReturnType<typeof useLookups> }) {
  const rows = JSON.parse(value || "[]") as Record<string, string>[];
  const cols = field.columns ?? [];
  const save = (next: Record<string, string>[]) => onChange(JSON.stringify(next));
  return (
    <fieldset className="rows-field">
      <legend>{field.label}</legend>
      {field.hint && <p className="hint">{field.hint}</p>}
      {rows.map((r, i) => (
        <fieldset key={i} className="rows-row">
          <legend>{field.itemLabel ?? "Row"} {i + 1}</legend>
          <Fields fields={cols} values={r} errors={{}} lookups={lookups}
                  onChange={(x) => save(rows.map((y, j) => (j === i ? x : y)))} />
          <Button variant="ghost" onClick={() => save(rows.filter((_, j) => j !== i))} aria-label={`Remove ${(field.itemLabel ?? "row").toLowerCase()} ${i + 1}`}>Remove</Button>
        </fieldset>
      ))}
      <Button onClick={() => save([...rows, initial(cols)])}>{field.addLabel ?? "Add"}</Button>
    </fieldset>
  );
}

/** A field with `step` starts a step of a long form. */
function formSteps(fields: FieldSpec[]): { name: string; fields: FieldSpec[] }[] {
  const steps: { name: string; fields: FieldSpec[] }[] = [];
  for (const f of fields) { if (f.step) steps.push({ name: f.step, fields: [f] }); else steps[steps.length - 1]?.fields.push(f); }
  return steps;
}

/** What was typed, for a last look before it is saved. */
function Answers({ fields, values, lookups }: { fields: FieldSpec[]; values: Record<string, string>; lookups: ReturnType<typeof useLookups> }) {
  return <dl className="facts">{fields.filter((f) => !f.showIf || f.showIf(values)).flatMap((f) => {
    const v = values[f.key] ?? "";
    const text = f.type === "check" ? (v === "yes" ? "Yes" : "No") : !v.trim() ? "left empty"
      : CHOICES.includes(f.type) ? choices(f, lookups).find(([x]) => x === v)?.[1] ?? v
      : f.type === "upload" ? "a file" : f.type === "rows" ? `${(JSON.parse(v) as unknown[]).length} entered`
      : f.type === "datetime" ? formatDateTime(new Date(v).toISOString()) : f.type === "date" ? formatDate(v) : v;
    return [<dt key={`${f.key}-l`}>{f.label}</dt>, <dd key={`${f.key}-v`} className="pre">{text}</dd>];
  })}</dl>;
}

/** The form for a new record: one page when it is short, steps with a last look when it is long. */
function CreateDialog({ spec, given, open, onClose, onSave }: { spec: KindSpec; given: Record<string, string>; open: boolean; onClose: () => void; onSave: (body: Record<string, unknown>) => Promise<void> }) {
  const [values, setValues] = useState<Record<string, string>>(() => ({ ...initial(spec.create), ...given }));
  const [error, setError] = useState<ApiError | null>(null);
  const [saving, setSaving] = useState(false);
  const [at, setAt] = useState(0);
  const [tried, setTried] = useState(false);
  const lookups = useLookups(open ? spec.create : []);
  const steps = formSteps(spec.create);
  const guided = steps.length > 0, last = steps.length;
  const lacking = missing(spec.create, values);
  const now = guided && at < last ? steps[at].fields : spec.create;
  const lackingNow = guided && at < last ? missing(now, values) : [];
  const server = (error?.details.fields as Record<string, string> | undefined) ?? {};
  const own = tried ? Object.fromEntries(now.filter((f) => lackingNow.includes(f.label)).map((f) => [f.key, CHOICES.includes(f.type) ? "Choose one." : "Fill this in."])) : {};
  const save = async () => {
    setError(null); setSaving(true);
    try { await onSave(payload(spec.create, values)); } catch (e) {
      setError(e as ApiError);
      // back to the step with the field the server did not accept
      const bad = Object.keys(((e as ApiError).details?.fields as Record<string, string> | undefined) ?? {});
      const step = steps.findIndex((s) => s.fields.some((f) => bad.includes(f.key)));
      if (step >= 0) setAt(step);
    } finally { setSaving(false); }
  };
  const next = () => { if (lackingNow.length) { setTried(true); return; } setTried(false); setAt(at + 1); };
  return (
    <Dialog open={open} wide title={spec.createLabel} onClose={onClose} footer={!guided
      ? <><StillNeeded labels={lacking} /><Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={saving} disabled={lacking.length > 0} onClick={() => void save()}>Save</Button></>
      : <><Button onClick={onClose}>Cancel</Button>{at > 0 && <Button onClick={() => setAt(at - 1)}>Back</Button>}
          {at < last ? <Button variant="primary" onClick={next}>Continue</Button>
            : <Button variant="primary" busy={saving} disabled={lacking.length > 0} onClick={() => void save()}>Save</Button>}</>}>
      <ErrorBanner error={error} />
      {guided && <FormSteps names={[...steps.map((s) => s.name), "Check and save"]} at={at} />}
      {guided && at === last ? <><p>Check what you entered. Go back to correct it.</p><Answers fields={spec.create} values={values} lookups={lookups} /></>
        : <Fields key={at} fields={now} values={values} onChange={setValues} lookups={lookups} errors={{ ...server, ...own }} />}
    </Dialog>
  );
}

export function QualityList({ kind, specs = SPECS }: { kind: string; specs?: Record<string, KindSpec> }) {
  const spec = specs[kind];
  const can = useCan();
  const { me } = useSession();
  const { navigate } = useRouter();
  const b = base(spec);
  const address = useListAddress();
  const search = useSearch(!spec.showAll);
  const { typed, openOnly } = search;
  const list = useApi<Rec[]>(`${b.api}/${kind}?open_only=${openOnly}${typed ? `&search=${encodeURIComponent(typed)}` : ""}`);
  const permitted = [spec.createPermission].flat().some(can);
  const leads = useApi<{ leads: boolean }>(!permitted && spec.leadersCreate ? spec.leadersCreate : null).data?.leads;
  const mayCreate = permitted || Boolean(leads);
  const [creating, setCreating] = useState(false);
  const wanted = address.get("new") === "1";
  useEffect(() => { if (wanted && mayCreate) setCreating(true); }, [wanted, mayCreate]);
  // a page can open the form with a field filled in: ?new=1&p_asset_number=TP-01
  const given = Object.fromEntries(spec.create.map((f) => [f.key, address.get(`p_${f.key}`)]).filter(([, v]) => v));
  const stopCreating = () => { setCreating(false); if (wanted) address.set({}); };
  const filters = useRecordFilters(list.data, { statusOf: (r) => String(r.status), statusWord: (s) => spec.status[s]?.[0] ?? s.replace(/_/g, " "),
    filters: kindFilters(`${b.page}/${kind}`), views: [{ key: "late", label: spec.lateLabel ?? "overdue", test: isLate }, ...(spec.views ?? [])] });
  const plural = spec.plural.toLowerCase();
  return (
    <>
      <PageHeader title={spec.plural} intro={spec.intro}
                  actions={mayCreate && <Button variant="primary" icon="plus" onClick={() => setCreating(true)}>{spec.createLabel}</Button>} />
      <FilterBar search={search} hint={spec.searchHint} openLabel={spec.openLabel} state={filters} label={spec.plural} />
      <ErrorBanner error={list.error} />
      {list.error ? null : !list.data ? <Loading /> : list.data.length === 0
        ? <Empty title={typed ? `No ${plural} match "${typed}"` : `No ${plural}`}>
            {typed ? <Button onClick={() => search.setText("")}>Clear the search</Button> : openOnly && spec.openLabel !== "" && <Button onClick={() => search.setOpenOnly(false)}>Show closed ones too</Button>}</Empty>
        : filters.shown.length === 0 ? <Empty title={`No ${plural} match these filters`}><Button onClick={filters.clear}>Clear filters</Button></Empty>
        : <DataTable label={spec.plural} rows={filters.shown} rowKey={(r) => String(r.id)} busy={list.loading} rowClass={(r) => (isLate(r) ? "row-late" : undefined)} columns={[
            { key: "number", label: "Number", className: "col-id", sort: (r) => String(r.number), cell: (r) => <Link to={`${b.page}/${kind}/${r.id}`}>{String(r.number)}</Link> },
            ...spec.columns.map(([label, cell]) => ({ key: label, label, cell: (r: Rec) => shown(cell(r, me.tenant.time_zone), false), sort: textSort(list.data!, (r) => cell(r, me.tenant.time_zone)) })),
            { key: "status", label: "Status", sort: (r) => (spec.status[String(r.status)] ?? [String(r.status)])[0], cell: (r) => <StatusChip spec={spec} rec={r} /> }]} />}
      {spec.below?.()}
      <CreateDialog spec={spec} given={given} open={creating} onClose={stopCreating} onSave={async (body) => {
        const out = await api.post<{ id: string }>(`${b.api}/${kind}`, spec.createBody ? spec.createBody(body) : body);
        navigate(`${b.page}/${kind}/${out.id}`);
      }} />
    </>
  );
}

// Properties of a record, not alarms.
const PLAIN_FLAGS = new Set(["GMP-critical", "GMP-critical asset", "mock recall", "controlled", "restricted"]);
function StatusChip({ spec, rec }: { spec: KindSpec; rec: Rec }) {
  const [label, tone] = spec.status[String(rec.status)] ?? [String(rec.status), "neutral"];
  return <span className="chips"><Chip tone={tone}>{label}</Chip>{spec.flags?.(rec).map((f) => <Chip key={f} tone={f === "accepted" ? "good" : PLAIN_FLAGS.has(f) ? "neutral" : "bad"}>{f}</Chip>)}</span>;
}

const CAPA_STATE: Record<string, [string, "neutral" | "warn" | "info" | "good" | "bad"]> = { open: ["to do", "warn"], implemented: ["check pending", "info"],
  effective: ["effective", "good"], not_effective: ["not effective", "bad"], cancelled: ["cancelled", "neutral"] };
export function CapaChip({ status }: { status: string }) {
  const [label, tone] = CAPA_STATE[status] ?? [status.replace(/_/g, " "), "neutral"];
  return <Chip tone={tone}>{label}</Chip>;
}

type Open = { step: StepSpec; row?: Rec };

/** Kinds of records whose things carry a label (backend/app/domain/identification.py). */
const CODED = new Set(["materials", "lots", "locations", "dispatches", "batches", "samples", "reagents", "assets", "areas", "standards"]);

export function QualityRecord({ kind, id, specs = SPECS }: { kind: string; id: string; specs?: Record<string, KindSpec> }) {
  const spec = specs[kind];
  const { me } = useSession();
  const can = useCan();
  const b = base(spec);
  const data = useApi<Detail>(`${b.api}/${kind}/${id}`);
  const ctxOf = (d: Detail): Ctx => ({ rec: d.record, me: me.user.id, can, children: d.children, on: (m) => me.modules.some((x) => x.code === m) });
  // only the lists of the steps that this person can take now
  const now = data.data && ctxOf(data.data);
  const allFields = !now ? [] : [...spec.steps, ...(spec.children ?? []).flatMap((c) => [c.add, ...(c.rowSteps ?? []).filter((s) => (now.children[c.key] ?? []).some((row) => s.rowWhen?.(now, row)))])].filter((s) => s?.when(now))
    .flatMap((s) => [...(s?.fields ?? []), ...(s?.lookups ?? [])]);
  const lookups = useLookups(allFields);
  const [open, setOpen] = useState<Open | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [signing, setSigning] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (data.error && !data.data) return <ErrorBanner error={data.error} />;
  if (!data.data) return <Loading />;
  const { record: rec, children, capas, signatures } = data.data;
  const ctx = ctxOf(data.data);

  const start = (step: StepSpec, row?: Rec) => {
    setError(null);
    const fields = step.fieldsFor ? step.fieldsFor(row ?? rec, children) : step.fields ?? [];
    setValues(initial(fields, row ?? rec));
    if (!fields.length && step.sign) { setOpen({ step, row }); setSigning(true); return; }
    if (!fields.length) { setBusy(true); void send({ step, row }, {}).catch((e) => setError(e as ApiError)).finally(() => setBusy(false)); return; }
    setOpen({ step, row });
  };
  const send = async (o: Open, extra: Record<string, unknown>) => {
    const fields = o.step.fieldsFor ? o.step.fieldsFor(o.row ?? rec, children) : o.step.fields ?? [];
    const body = { ...(o.step.fixed ?? {}), ...payload(fields, values), ...extra };
    const [url, finalBody] = o.step.post
      ? o.step.post(rec, o.row, body)
      : [`${b.api}/${kind}/${id}/${o.step.action}`,
         o.row ? (o.step.noVersion ? { ...body, child_id: o.row.id } : { ...body, child_id: o.row.id, row_version: o.row.row_version }) : o.step.noVersion ? body : { ...body, row_version: rec.row_version }];
    setNotice(null);  // the last step's notice must not look like the answer to this one
    await api.post(url, finalBody);
    setOpen(null); setSigning(false);
    // the record is shown as it now stands before it is said to be done, so the next step offered is the right one
    await data.reload();
    setNotice(typeof o.step.done === "function" ? o.step.done(rec) : o.step.done);
  };
  const submit = async () => {
    if (!open) return;
    if (open.step.sign) { setSigning(true); return; }
    setBusy(true);
    try { await send(open, {}); } catch (e) { setError(e as ApiError); } finally { setBusy(false); }
  };
  const fieldErrors = (error?.details.fields as Record<string, string> | undefined) ?? {};
  const steps = spec.steps.filter((s) => s.when(ctx));
  const links = spec.links?.(ctx).filter(Boolean) as LinkSpec[] | undefined;
  const openFields = open ? (open.step.fieldsFor ? open.step.fieldsFor(open.row ?? rec, children) : open.step.fields ?? []) : [];
  const lacking = missing(openFields, values);
  const title = open ? (typeof open.step.title === "function" ? open.step.title(rec, open.row) : open.step.title ?? open.step.label) : "";
  const zone = me.tenant.time_zone, key = `${b.page}/${kind}`, table = auditTable(key);
  const filled = ([, v]: [string, React.ReactNode]) => v !== null && v !== undefined && v !== "";
  const parts = spec.sections(rec, zone).filter(([, facts]) => facts.some(filled));
  const tables = (spec.children ?? []).filter((c) => (children[c.key] ?? []).length > 0 || c.add?.when(ctx));
  const showCapas = Boolean(spec.showCapas) && capas.length > 0;
  const hint = spec.stepHint?.(rec);
  const nav: Section[] = [...parts.map(([h], i) => ({ id: `part-${i}`, label: h })), ...tables.map((c) => ({ id: `list-${c.key}`, label: c.title, count: (children[c.key] ?? []).length })),
    ...(showCapas ? [{ id: "capas", label: "CAPAs", count: capas.length }] : []), ...(signatures.length ? [{ id: "signatures", label: "Signatures", count: signatures.length }] : []),
    ...(table && can("audit.read") ? [{ id: "history", label: "Activity history" }] : [])];

  return (
    <>
      <PageHeader title={`${rec.number} ${spec.heading(rec)}`} intro={spec.subtitle?.(rec, zone)}
                  status={<StatusChip spec={spec} rec={rec} />}
                  actions={<>{CODED.has(kind) && (can("code.read") || can("code.generate")) && <Link to={`/codes/of/${kind}/${id}`} className="btn btn-secondary">Codes</Link>}{links?.map((l) => (l.file ? <a key={l.label} href={l.to} className="btn btn-secondary">{l.label}</a> : <Link key={l.label} to={l.to} className="btn btn-secondary">{l.label}</Link>))}
                    <Link to={`${b.list}/${kind}`} className="btn btn-secondary">All {spec.plural.toLowerCase()}</Link></>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      {spec.banner?.(rec) && <Banner tone="warning">{spec.banner(rec)}</Banner>}
      <ErrorBanner error={open ? null : error} />
      {spec.top?.(rec, children)}
      <LifecyclePanel kind={key} rec={rec} records={children} zone={zone} idle="There is no step for you here now.">
        {steps.length > 0 && <>{hint && <p className="hint">{hint}</p>}
          <div className="action-row">{steps.map((s) => <Button key={`${s.action}-${s.label}`} disabled={busy} variant={s.primary ? "primary" : "secondary"} onClick={() => start(s)}>{s.label}</Button>)}</div></>}
      </LifecyclePanel>
      <SectionNav sections={nav} />
      {parts.map(([heading, facts], i) => (
        <section key={heading} id={`part-${i}`} tabIndex={-1} className="card">
          <h2>{heading}</h2>
          <dl className="facts">{facts.filter(filled).flatMap(([label, v]) => [
            <dt key={`${label}-l`}>{label}</dt>, <dd key={`${label}-v`} className="pre">{shown(v)}</dd>])}</dl>
        </section>))}
      {spec.extra?.(rec, children)}
      {tables.map((c) => {
        const rows = children[c.key] ?? [];
        const rowSteps = (row: Rec) => (c.rowSteps ?? []).filter((s) => s.rowWhen?.(ctx, row));
        const acting = rows.some((row) => rowSteps(row).length > 0);
        return (
          <section key={c.key} id={`list-${c.key}`} tabIndex={-1} className="card">
            <div className="card-head"><h2>{c.title}</h2>{c.add && c.add.when(ctx) && <Button icon="plus" onClick={() => start(c.add!)}>{c.add.label}</Button>}</div>
            {rows.length === 0 ? <p className="hint">None yet.</p>
              : <DataTable quiet label={c.title} rows={rows} rowKey={(row) => String(row.id ?? rows.indexOf(row))} columns={[
                  ...c.columns.map(([label, cell], i) => ({ key: `${i}-${label}`, label, cell: (row: Rec) => shown(cell(row, me.tenant.time_zone)) })),
                  ...(acting ? [{ key: "do", label: "Actions", className: "actions-cell", cell: (row: Rec) => rowSteps(row).map((s) =>
                    <Button key={`${s.action}-${s.label}`} disabled={busy} variant={s.primary ? "primary" : "secondary"} onClick={() => start(s, row)}>{s.label}</Button>) }] : [])]} />}
          </section>
        );
      })}
      {spec.after?.(rec, children, data.reload)}
      {showCapas && (
        <section className="card" id="capas" tabIndex={-1}><h2>CAPAs</h2>
          <DataTable quiet label="CAPAs" rows={capas} rowKey={(c) => String(c.id)} columns={[
            { key: "number", label: "Number", className: "col-id", cell: (c) => <Link to={`/capas/${c.id}`}>{String(c.number)}</Link> },
            { key: "action", label: "Action", className: "col-title", cell: (c) => String(c.action) },
            { key: "owner", label: "Owner", cell: (c) => String(c.owner_name) }, { key: "due", label: "Due", className: "col-date", cell: (c) => formatDate(String(c.due_date)) },
            { key: "status", label: "Status", cell: (c) => <CapaChip status={String(c.status)} /> }]} />
        </section>)}
      {signatures.length > 0 && (
        <section className="card" id="signatures" tabIndex={-1}><h2>Signatures</h2>
          <ul className="plain sig-list">{signatures.map((s) => <li key={s.id}><Icon name={s.meaning === "rejected" ? "ban" : "check"} size={16} /><div>{spec.signatureLabel?.(s.meaning) ?? s.meaning}{s.about ? `, ${s.about},` : ""} by {s.signer_name}
            <span className="hint"> {formatDateTime(s.signed_at, zone)}{s.reason ? ` · ${s.reason}` : ""}</span></div></li>)}</ul>
        </section>)}
      {table && <RecordHistory table={table} id={id} />}
      <Dialog open={open !== null && !signing} wide title={title} onClose={() => { if (!signing) setOpen(null); }} footer={
        <><StillNeeded labels={lacking} /><Button onClick={() => setOpen(null)}>Cancel</Button>
          <Button variant="primary" busy={busy} disabled={lacking.length > 0} onClick={() => void submit()}>{open?.step.sign ? "Sign" : "Save"}</Button></>}>
        {open?.step.explain && <p>{open.step.explain(rec, open.row)}</p>}
        <ErrorBanner error={error} />
        {open && <Fields fields={openFields} values={values} onChange={setValues} errors={fieldErrors} lookups={lookups} />}
      </Dialog>
      <SignatureDialog open={signing} title={title} meaning={open?.step.sign ?? ""} signerName={me.user.full_name}
                       needsCode={me.signature_needs_code} reasonRequired={false} reasonLabel="Comment"
                       summary={open && <p>{open.step.summary ? open.step.summary(rec, values) : `${rec.number}: ${open.step.label}.`}</p>}
                       onSign={async (input: SignatureInput) => {
                         if (!open) return;
                         try { await send(open, { signature: input.signature }); }
                         catch (e) { const err = e as ApiError; if (err.code === "signature_failed") throw err; setSigning(false); setError(err); }
                       }}
                       onClose={() => { setSigning(false); if (!openFields.length) setOpen(null); }} />
    </>
  );
}
