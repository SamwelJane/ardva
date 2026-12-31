// One list page and one record page for change control, complaints, returns,
// recalls, suppliers, audits and management reviews. Each kind is described by
// a spec (fields, list columns, facts, steps and child tables) in
// qualitySpecs.tsx; the server checks every rule again.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { Department, SignatureRow } from "../api/types";
import { DataTable, textSort } from "../components/DataTable";
import { useDebounced } from "../components/QuickFind";
import { Icon } from "../components/icons";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Checkbox, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";
import { SPECS, type Ctx, type FieldSpec, type KindSpec, type Rec, type StepSpec } from "./qualitySpecs";

export const base = (spec: KindSpec) => spec.base ?? { api: "/api/v1/quality", page: "/quality", list: "/modules/quality" };

type Person = { id: string; full_name: string; job_title: string | null };
type Detail = { record: Rec; children: Record<string, Rec[]>; capas: Rec[]; signatures: (SignatureRow & { id: string })[] };

function useLookups(fields: FieldSpec[]) {
  const need = (t: FieldSpec["type"]) => fields.some((f) => f.type === t);
  const people = useApi<Person[]>(need("person") ? "/api/v1/people-directory" : null);
  const departments = useApi<Department[]>(need("department") ? "/api/v1/departments" : null);
  const suppliers = useApi<Rec[]>(need("supplier") ? "/api/v1/quality/suppliers?open_only=true" : null);
  return { people: people.data ?? [], departments: departments.data ?? [], suppliers: suppliers.data ?? [] };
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
    else if (f.type === "list") out[f.key] = v.split(/[,\s]+/).filter(Boolean);
    else if (f.type === "datetime") out[f.key] = v ? new Date(v).toISOString() : null;
    else out[f.key] = v === "" ? null : v;
  }
  return out;
}

function missing(fields: FieldSpec[], values: Record<string, string>): boolean {
  const rowsMissing = (f: FieldSpec): boolean => {
    const rows = JSON.parse(values[f.key] || "[]") as Record<string, string>[];
    return (!f.optional && rows.length === 0) || rows.some((x) => missing(f.columns ?? [], x));
  };
  return fields.some((f) => (f.type === "rows" ? rowsMissing(f)
    : !f.optional && f.type !== "check" && (!f.showIf || f.showIf(values)) && !(values[f.key] ?? "").trim()));
}

function Fields({ fields, values, onChange, errors, lookups }: { fields: FieldSpec[]; values: Record<string, string>;
  onChange: (v: Record<string, string>) => void; errors: Record<string, string>; lookups: ReturnType<typeof useLookups> }) {
  const set = (k: string, v: string) => onChange({ ...values, [k]: v });
  return <div className="two-col">{fields.filter((f) => !f.showIf || f.showIf(values)).map((f) => {
    const common = { label: f.label + (f.optional ? " (optional)" : ""), hint: f.hint };
    const v = values[f.key] ?? "";
    const wide = f.type === "textarea" || f.type === "rows" ? " span-2" : "";
    let input;
    if (f.type === "rows") input = <RowsField field={f} value={v} onChange={(x) => set(f.key, x)} lookups={lookups} />;
    else if (f.type === "textarea") input = <TextArea {...common} value={v} onChange={(x) => set(f.key, x)} error={errors[f.key]} />;
    else if (f.type === "check") input = <Checkbox label={f.label} hint={f.hint} checked={v === "yes"} onChange={(x) => set(f.key, x ? "yes" : "")} />;
    else if (["select", "bool", "person", "department", "supplier"].includes(f.type)) {
      const options = f.type === "bool" ? [["yes", "Yes"], ["no", "No"]]
        : f.type === "person" ? lookups.people.map((p) => [p.id, p.full_name + (p.job_title ? ` (${p.job_title})` : "")])
        : f.type === "department" ? lookups.departments.map((d) => [d.id, d.name])
        : f.type === "supplier" ? lookups.suppliers.map((s) => [String(s.id), `${s.number} ${s.name}`]) : f.options ?? [];
      input = <SelectField {...common} value={v} onChange={(x) => set(f.key, x)}
                           options={[{ value: "", label: f.optional ? "None" : "Choose" }, ...options.map(([value, label]) => ({ value, label }))]} />;
    } else {
      const type = f.type === "date" ? "date" : f.type === "datetime" ? "datetime-local" : f.type === "number" ? "number" : "text";
      input = <TextField {...common} type={type} value={v} onChange={(x) => set(f.key, x)} error={errors[f.key]} step={f.type === "number" ? "any" : undefined} />;
    }
    const ownError = ["textarea", "text", "date", "number", "datetime", "list"].includes(f.type);
    return <div key={f.key} className={`field-wrap${wide}`}>{input}{!ownError && errors[f.key] && <p className="error-text">{errors[f.key]}</p>}</div>;
  })}</div>;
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

export function QualityList({ kind, specs = SPECS }: { kind: string; specs?: Record<string, KindSpec> }) {
  const spec = specs[kind];
  const can = useCan();
  const { navigate } = useRouter();
  const [openOnly, setOpenOnly] = useState(true);
  const [search, setSearch] = useState("");
  const b = base(spec);
  const typed = useDebounced(search);
  const list = useApi<Rec[]>(`${b.api}/${kind}?open_only=${openOnly}${typed ? `&search=${encodeURIComponent(typed)}` : ""}`);
  const [creating, setCreating] = useState(false);
  const [values, setValues] = useState<Record<string, string>>(() => initial(spec.create));
  const [error, setError] = useState<ApiError | null>(null);
  const lookups = useLookups(spec.create);
  const [saving, setSaving] = useState(false);
  const create = async () => {
    setError(null); setSaving(true);
    try {
      const body = payload(spec.create, values);
      const out = await api.post<{ id: string }>(`${b.api}/${kind}`, spec.createBody ? spec.createBody(body) : body);
      navigate(`${b.page}/${kind}/${out.id}`);
    } catch (e) { setError(e as ApiError); } finally { setSaving(false); }
  };
  return (
    <>
      <PageHeader title={spec.plural} intro={spec.intro}
                  actions={can(spec.createPermission) && <Button variant="primary" icon="plus" onClick={() => setCreating(true)}>{spec.createLabel}</Button>} />
      <div className="filters">
        <TextField label="Search" value={search} onChange={setSearch} hint={spec.searchHint} />
        {spec.openLabel !== "" && <Checkbox label={spec.openLabel ?? "Open only"} checked={openOnly} onChange={setOpenOnly} />}
      </div>
      <ErrorBanner error={list.error} />
      {list.error ? null : !list.data ? <Loading /> : list.data.length === 0
        ? <Empty title={typed ? `No ${spec.plural.toLowerCase()} match "${typed}"` : `No ${spec.plural.toLowerCase()}`}>
            {typed ? <Button onClick={() => setSearch("")}>Clear the search</Button> : openOnly && spec.openLabel !== "" && <Button onClick={() => setOpenOnly(false)}>Show closed ones too</Button>}</Empty>
        : <DataTable label={spec.plural} rows={list.data} rowKey={(r) => String(r.id)} busy={list.loading} columns={[
            { key: "number", label: "Number", className: "col-id", sort: (r) => String(r.number), cell: (r) => <Link to={`${b.page}/${kind}/${r.id}`}>{String(r.number)}</Link> },
            ...spec.columns.map(([label, cell]) => ({ key: label, label, cell, sort: textSort(list.data!, cell) })),
            { key: "status", label: "Status", sort: (r) => (spec.status[String(r.status)] ?? [String(r.status)])[0], cell: (r) => <StatusChip spec={spec} rec={r} /> }]} />}
      <Dialog open={creating} wide title={spec.createLabel} onClose={() => setCreating(false)} footer={
        <><Button onClick={() => setCreating(false)}>Cancel</Button>
          <Button variant="primary" busy={saving} disabled={missing(spec.create, values)} onClick={() => void create()}>Save</Button></>}>
        <ErrorBanner error={error} />
        <Fields fields={spec.create} values={values} onChange={setValues} lookups={lookups}
                errors={(error?.details.fields as Record<string, string> | undefined) ?? {}} />
      </Dialog>
    </>
  );
}

function StatusChip({ spec, rec }: { spec: KindSpec; rec: Rec }) {
  const [label, tone] = spec.status[String(rec.status)] ?? [String(rec.status), "neutral"];
  return <span className="chips"><Chip tone={tone}>{label}</Chip>{spec.flags?.(rec).map((f) => <Chip key={f} tone="bad">{f}</Chip>)}</span>;
}

type Open = { step: StepSpec; row?: Rec };

export function QualityRecord({ kind, id, specs = SPECS }: { kind: string; id: string; specs?: Record<string, KindSpec> }) {
  const spec = specs[kind];
  const { me } = useSession();
  const can = useCan();
  const b = base(spec);
  const data = useApi<Detail>(`${b.api}/${kind}/${id}`);
  const allFields = [...spec.steps, ...(spec.children ?? []).flatMap((c) => [c.add, ...(c.rowSteps ?? [])])]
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
  const ctx: Ctx = { rec, me: me.user.id, can, children, on: (m) => me.modules.some((x) => x.code === m) };

  const start = (step: StepSpec, row?: Rec) => {
    setError(null);
    const fields = step.fieldsFor ? step.fieldsFor(row ?? rec) : step.fields ?? [];
    setValues(initial(fields, row ?? rec));
    if (!fields.length && step.sign) { setOpen({ step, row }); setSigning(true); return; }
    if (!fields.length) { setBusy(true); void send({ step, row }, {}).catch((e) => setError(e as ApiError)).finally(() => setBusy(false)); return; }
    setOpen({ step, row });
  };
  const send = async (o: Open, extra: Record<string, unknown>) => {
    const fields = o.step.fieldsFor ? o.step.fieldsFor(o.row ?? rec) : o.step.fields ?? [];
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
    setNotice(o.step.done);
  };
  const submit = async () => {
    if (!open) return;
    if (open.step.sign) { setSigning(true); return; }
    setBusy(true);
    try { await send(open, {}); } catch (e) { setError(e as ApiError); } finally { setBusy(false); }
  };
  const fieldErrors = (error?.details.fields as Record<string, string> | undefined) ?? {};
  const steps = spec.steps.filter((s) => s.when(ctx));
  const openFields = open ? (open.step.fieldsFor ? open.step.fieldsFor(open.row ?? rec) : open.step.fields ?? []) : [];
  const title = open ? (typeof open.step.title === "function" ? open.step.title(rec, open.row) : open.step.title ?? open.step.label) : "";

  return (
    <>
      <PageHeader title={`${rec.number} ${spec.heading(rec)}`} intro={spec.subtitle?.(rec, me.tenant.time_zone)}
                  status={<StatusChip spec={spec} rec={rec} />}
                  actions={<Link to={`${b.list}/${kind}`} className="btn btn-secondary">All {spec.plural.toLowerCase()}</Link>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      {spec.banner?.(rec) && <Banner tone="warning">{spec.banner(rec)}</Banner>}
      <ErrorBanner error={open ? null : error} />
      {spec.sections(rec, me.tenant.time_zone).filter(([, facts]) => facts.some(([, v]) => v !== null && v !== undefined && v !== "")).map(([heading, facts]) => (
        <section key={heading} className="card">
          <h2>{heading}</h2>
          <dl className="facts">{facts.filter(([, v]) => v !== null && v !== undefined && v !== "").flatMap(([label, v]) => [
            <dt key={`${label}-l`}>{label}</dt>, <dd key={`${label}-v`} className="pre">{v}</dd>])}</dl>
        </section>))}
      {spec.extra?.(rec, children)}
      {(spec.children ?? []).map((c) => {
        const rows = children[c.key] ?? [];
        if (!rows.length && !(c.add && c.add.when(ctx))) return null;
        return (
          <section key={c.key} className="card">
            <div className="card-head"><h2>{c.title}</h2>{c.add && c.add.when(ctx) && <Button onClick={() => start(c.add!)}>{c.add.label}</Button>}</div>
            {rows.length === 0 ? <p className="hint">None yet.</p> : (
              <table className="table">
                <thead><tr>{c.columns.map(([label]) => <th key={label}>{label}</th>)}<th></th></tr></thead>
                <tbody>{rows.map((row) => (
                  <tr key={String(row.id)}>{c.columns.map(([label, cell]) => <td key={label}>{cell(row)}</td>)}
                    <td className="actions-cell">{(c.rowSteps ?? []).filter((s) => s.rowWhen?.(ctx, row)).map((s) =>
                      <Button key={`${s.action}-${s.label}`} disabled={busy} variant={s.primary ? "primary" : "secondary"} onClick={() => start(s, row)}>{s.label}</Button>)}</td>
                  </tr>))}
                </tbody>
              </table>
            )}
          </section>
        );
      })}
      {spec.showCapas && capas.length > 0 && (
        <section className="card"><h2>CAPAs</h2>
          <table className="table"><thead><tr><th>Number</th><th>Action</th><th>Owner</th><th>Due</th><th>Status</th></tr></thead>
            <tbody>{capas.map((c) => <tr key={String(c.id)}><td>{String(c.number)}</td><td>{String(c.action)}</td><td>{String(c.owner_name)}</td>
              <td>{String(c.due_date)}</td><td>{String(c.status).replace(/_/g, " ")}</td></tr>)}</tbody></table>
        </section>)}
      {steps.length > 0 && (
        <section className="card step-card">
          <h2>Next step</h2>
          {spec.stepHint?.(rec) && <p className="hint">{spec.stepHint(rec)}</p>}
          <div className="action-row">{steps.map((s) => <Button key={`${s.action}-${s.label}`} disabled={busy} variant={s.primary ? "primary" : "secondary"} onClick={() => start(s)}>{s.label}</Button>)}</div>
        </section>)}
      {signatures.length > 0 && (
        <section className="card"><h2>Signatures</h2>
          <ul className="plain sig-list">{signatures.map((s) => <li key={s.id}><Icon name={s.meaning === "rejected" ? "ban" : "check"} size={16} /><div>{spec.signatureLabel?.(s.meaning) ?? s.meaning} by {s.signer_name}
            <span className="hint"> {formatDateTime(s.signed_at, me.tenant.time_zone)}{s.reason ? ` · ${s.reason}` : ""}</span></div></li>)}</ul>
        </section>)}
      <Dialog open={open !== null && !signing} wide title={title} onClose={() => { if (!signing) setOpen(null); }} footer={
        <><Button onClick={() => setOpen(null)}>Cancel</Button>
          <Button variant="primary" busy={busy} disabled={missing(openFields, values)} onClick={() => void submit()}>{open?.step.sign ? "Sign" : "Save"}</Button></>}>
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
