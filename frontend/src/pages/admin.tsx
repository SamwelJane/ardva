// Roles, sites and departments, security settings, module switches,
// record numbering and support access.
import { useEffect, useState } from "react";
import { ApiError, api, query } from "../api/client";
import type { CompanySettings, Department, ModuleSwitch, Numbering, Permission, Role, Site, SupportGrant } from "../api/types";
import { ReasonDialog } from "../components/ReasonDialog";
import { SignatureDialog, type SignatureInput } from "../components/SignatureDialog";
import { Banner, Button, Checkbox, Chip, Dialog, ErrorBanner, Loading, PageHeader, SelectField, TextArea, TextField } from "../components/ui";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

// ---- roles -------------------------------------------------------------------
export function Roles() {
  const can = useCan();
  const roles = useApi<Role[]>("/api/v1/roles");
  const perms = useApi<Permission[]>("/api/v1/permissions");
  const [editing, setEditing] = useState<Role | "new" | null>(null);
  return (
    <>
      <PageHeader title="Roles" intro="A role is a set of permissions. A person can hold a role for all departments or for one."
                  actions={can("roles.manage") && <Button variant="primary" onClick={() => setEditing("new")}>New role</Button>} />
      <ErrorBanner error={roles.error} />
      {!roles.data ? <Loading /> : (
        <table className="table">
          <thead><tr><th>Role</th><th>Permissions</th><th>People</th><th>Status</th></tr></thead>
          <tbody>{roles.data.map((r) => (
            <tr key={r.id}>
              <td>{can("roles.manage") ? <button className="link-btn" onClick={() => setEditing(r)}>{r.name}</button> : r.name}
                {r.is_system && <Chip tone="info">standard</Chip>}<div className="hint">{r.description}</div></td>
              <td>{r.permissions.length ? r.permissions.join(", ") : "—"}</td>
              <td>{r.holders}</td>
              <td><Chip tone={r.active ? "good" : "neutral"}>{r.active ? "active" : "inactive"}</Chip></td>
            </tr>))}
          </tbody>
        </table>
      )}
      {editing && <RoleEditor role={editing === "new" ? null : editing} permissions={perms.data ?? []}
                              onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void roles.reload(); }} />}
      {can("roles.manage") && <RoleSync onSynced={() => void roles.reload()} />}
    </>
  );
}

type RoleGap = { module: string; roles: { role_code: string; role_name: string; missing: string[]; new_role: boolean }[] };

// Permissions and roles a later release added to the standard roles of modules switched on earlier.
function RoleSync({ onSynced }: { onSynced: () => void }) {
  const gaps = useApi<RoleGap[]>("/api/v1/roles/sync");
  const [module, setModule] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  if (!gaps.data) return null;
  return (
    <section className="card role-sync"><h2>Updates to standard roles</h2>
      {done && <Banner tone="success">{done}</Banner>}
      {gaps.data.length === 0 ? <p className="hint">The standard roles of every module switched on have all the permissions of this release.</p>
        : <>{gaps.data.map((g) => <div key={g.module}>
            <h3>{g.module[0].toUpperCase() + g.module.slice(1)}</h3>
            <ul className="plain">{g.roles.map((r) => <li key={r.role_code}><strong>{r.role_name}</strong>
              {r.new_role ? <span className="hint"> new role: {r.missing.join(", ")}</span> : <span className="hint"> adds {r.missing.join(", ")}</span>}</li>)}</ul>
            <Button onClick={() => setModule(g.module)}>Add these</Button></div>)}
          <p className="hint">Only adds. Permissions your company added or removed on other roles, and roles you made, stay as they are.</p></>}
      {module && <ReasonDialog open title={`Update the standard roles of ${module}`} action="Add" onClose={() => setModule(null)} onConfirm={async (reason) => {
        const out = await api.post<{ changed: number }>("/api/v1/roles/sync", { module, reason });
        setModule(null); setDone(`${out.changed} role${out.changed === 1 ? "" : "s"} updated.`); void gaps.reload(); onSynced();
      }} />}
    </section>
  );
}

function RoleEditor({ role, permissions, onClose, onSaved }:
  { role: Role | null; permissions: Permission[]; onClose: () => void; onSaved: () => void }) {
  const [code, setCode] = useState("");
  const [name, setName] = useState(role?.name ?? "");
  const [description, setDescription] = useState(role?.description ?? "");
  const [chosen, setChosen] = useState<string[]>(role?.permissions ?? []);
  const [active, setActive] = useState(role?.active ?? true);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const toggle = (p: string, on: boolean) => setChosen(on ? [...chosen, p] : chosen.filter((x) => x !== p));
  const create = async () => {
    try {
      await api.post("/api/v1/roles", { code, name, description, permissions: chosen });
      onSaved();
    } catch (e) { setError(e as ApiError); }
  };
  const body = (
    <>
      <ErrorBanner error={error} />
      {!role && <TextField label="Code" value={code} onChange={(v) => setCode(v.toLowerCase())} hint="Lower case, e.g. qc_analyst. Cannot be changed later." />}
      <TextField label="Name" value={name} onChange={setName} />
      <TextArea label="Description" value={description} onChange={setDescription} />
      <fieldset className="checks"><legend>Permissions</legend>
        {permissions.map((p) => <Checkbox key={p.code} label={p.code} hint={p.description} checked={chosen.includes(p.code)}
                                          onChange={(on) => toggle(p.code, on)} />)}
      </fieldset>
      {role && <Checkbox label="Active" checked={active} onChange={setActive} />}
    </>
  );
  if (!role) {
    return (
      <Dialog open title="New role" onClose={onClose} wide footer={
        <><Button onClick={onClose}>Cancel</Button><Button variant="primary" onClick={() => void create()} disabled={!code || !name}>Create role</Button></>}>
        {body}
      </Dialog>
    );
  }
  return (
    <>
      <Dialog open={!confirm} title={`Edit ${role.name}`} onClose={onClose} wide footer={
        <><Button onClick={onClose}>Cancel</Button><Button variant="primary" onClick={() => setConfirm(true)}>Continue</Button></>}>
        {body}
      </Dialog>
      <ReasonDialog open={confirm} title={`Save ${role.name}`} onClose={() => setConfirm(false)} onConfirm={async (reason) => {
        await api.patch(`/api/v1/roles/${role.id}`, { name, description, permissions: chosen, active,
          row_version: role.row_version, reason });
        onSaved();
      }}><p>{role.holders} people hold this role. The change applies to them at their next action.</p></ReasonDialog>
    </>
  );
}

// ---- sites and departments -----------------------------------------------------
export function Departments() {
  const can = useCan();
  const sites = useApi<Site[]>("/api/v1/sites");
  const departments = useApi<Department[]>("/api/v1/departments");
  const [newSite, setNewSite] = useState({ code: "", name: "", address: "" });
  const [newDept, setNewDept] = useState({ code: "", name: "", site_id: "" });
  const [error, setError] = useState<ApiError | null>(null);
  const [editing, setEditing] = useState<Department | null>(null);
  const [edit, setEdit] = useState({ name: "", site_id: "", active: true });
  const manage = can("departments.manage");
  const addSite = async () => {
    try { await api.post("/api/v1/sites", { ...newSite, address: newSite.address || null }); setNewSite({ code: "", name: "", address: "" }); void sites.reload(); setError(null); }
    catch (e) { setError(e as ApiError); }
  };
  const addDept = async () => {
    try { await api.post("/api/v1/departments", { ...newDept, site_id: newDept.site_id || null }); setNewDept({ code: "", name: "", site_id: "" }); void departments.reload(); setError(null); }
    catch (e) { setError(e as ApiError); }
  };
  const siteOptions = [{ value: "", label: "No site" }, ...(sites.data ?? []).map((s) => ({ value: s.id, label: s.name }))];
  return (
    <>
      <PageHeader title="Sites and departments" intro="Departments limit what a person can see and do when a role is held for one department." />
      <ErrorBanner error={error ?? sites.error ?? departments.error} />
      <h2>Sites</h2>
      <table className="table"><thead><tr><th>Code</th><th>Name</th><th>Address</th></tr></thead>
        <tbody>{sites.data?.map((s) => <tr key={s.id}><td>{s.code}</td><td>{s.name}</td><td>{s.address ?? "—"}</td></tr>)}</tbody></table>
      {manage && <div className="inline-form">
        <TextField label="Code" value={newSite.code} onChange={(v) => setNewSite({ ...newSite, code: v.toUpperCase() })} />
        <TextField label="Name" value={newSite.name} onChange={(v) => setNewSite({ ...newSite, name: v })} />
        <TextField label="Address" value={newSite.address} onChange={(v) => setNewSite({ ...newSite, address: v })} />
        <Button onClick={() => void addSite()} disabled={!newSite.code || !newSite.name}>Add site</Button></div>}
      <h2>Departments</h2>
      <table className="table"><thead><tr><th>Code</th><th>Name</th><th>Site</th><th>Status</th></tr></thead>
        <tbody>{departments.data?.map((d) => (
          <tr key={d.id}><td>{d.code}</td>
            <td>{manage ? <button className="link-btn" onClick={() => { setEditing(d); setEdit({ name: d.name, site_id: d.site_id ?? "", active: d.active }); }}>{d.name}</button> : d.name}</td>
            <td>{d.site_name ?? "—"}</td><td><Chip tone={d.active ? "good" : "neutral"}>{d.active ? "active" : "inactive"}</Chip></td></tr>))}
        </tbody></table>
      {manage && <div className="inline-form">
        <TextField label="Code" value={newDept.code} onChange={(v) => setNewDept({ ...newDept, code: v.toUpperCase() })} />
        <TextField label="Name" value={newDept.name} onChange={(v) => setNewDept({ ...newDept, name: v })} />
        <SelectField label="Site" value={newDept.site_id} onChange={(v) => setNewDept({ ...newDept, site_id: v })} options={siteOptions} />
        <Button onClick={() => void addDept()} disabled={!newDept.code || !newDept.name}>Add department</Button></div>}
      {editing && <ReasonDialog open title={`Change ${editing.name}`} onClose={() => setEditing(null)} onConfirm={async (reason) => {
        await api.patch(`/api/v1/departments/${editing.id}`, { name: edit.name, site_id: edit.site_id || null, active: edit.active,
          row_version: editing.row_version, reason });
        setEditing(null); void departments.reload();
      }}>
        <TextField label="Name" value={edit.name} onChange={(v) => setEdit({ ...edit, name: v })} />
        <SelectField label="Site" value={edit.site_id} onChange={(v) => setEdit({ ...edit, site_id: v })} options={siteOptions} />
        <Checkbox label="Active" checked={edit.active} onChange={(v) => setEdit({ ...edit, active: v })} />
      </ReasonDialog>}
    </>
  );
}

// ---- security settings ----------------------------------------------------------
const NUMBERS: [keyof CompanySettings, string, string][] = [
  ["password_min_length", "Minimum password length", "8 to 64 characters"],
  ["password_max_age_days", "Password expires after (days)", "0 means never"],
  ["password_history", "Recent passwords that cannot be reused", "0 to 24"],
  ["lockout_threshold", "Failed attempts before lock-out", "3 to 10"],
  ["lockout_minutes", "Lock-out lasts (minutes)", "5 to 1440"],
  ["session_idle_minutes", "Sign out after inactivity (minutes)", "5 to 240"],
];

export function SecuritySettings() {
  const current = useApi<CompanySettings>("/api/v1/settings");
  const [form, setForm] = useState<CompanySettings | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (current.data) setForm(current.data); }, [current.data]);
  if (!form) return <><PageHeader title="Security settings" /><ErrorBanner error={current.error} /><Loading /></>;
  return (
    <>
      <PageHeader title="Security settings" intro="Rules for passwords, sign-in and signatures in your company." />
      {saved && <Banner tone="success">Settings saved.</Banner>}
      <div className="form-grid">
        {NUMBERS.map(([key, label, hint]) => (
          <TextField key={key} label={label} hint={hint} type="number" value={String(form[key])}
                     onChange={(v) => setForm({ ...form, [key]: Number(v) })} />
        ))}
      </div>
      <Checkbox label="Everyone must use an authenticator app to sign in" checked={form.mfa_required}
                onChange={(v) => setForm({ ...form, mfa_required: v })} />
      <Checkbox label="Ask for the authenticator code with every electronic signature" checked={form.signature_second_factor}
                onChange={(v) => setForm({ ...form, signature_second_factor: v })} />
      <div className="action-row"><Button variant="primary" onClick={() => setConfirm(true)}>Save settings</Button></div>
      <ReasonDialog open={confirm} title="Save security settings" onClose={() => setConfirm(false)} onConfirm={async (reason) => {
        const { row_version, ...values } = form;
        await api.patch("/api/v1/settings", { ...values, row_version, reason });
        setConfirm(false); setSaved(true); void current.reload();
      }} />
    </>
  );
}

// ---- module switches (signed) ---------------------------------------------------
export function ModuleSwitches() {
  const { me, reload } = useSession();
  const modules = useApi<ModuleSwitch[]>("/api/v1/modules");
  const [target, setTarget] = useState<ModuleSwitch | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const sign = async (input: SignatureInput) => {
    if (!target) return;
    await api.put(`/api/v1/modules/${target.code}`, { enabled: !target.enabled, row_version: target.row_version, ...input });
    setDone(`${target.name} is now ${target.enabled ? "off" : "on"}. Your signature is recorded.`);
    setTarget(null);
    await Promise.all([modules.reload(), reload()]);
  };
  return (
    <>
      <PageHeader title="Module switches"
                  intro="The platform foundation (sign-in, people, roles, signatures, audit trail) is always on. Switch modules on as your company validates them." />
      {done && <Banner tone="success">{done}</Banner>}
      <ErrorBanner error={modules.error} />
      {!modules.data ? <Loading /> : (
        <table className="table">
          <thead><tr><th>Module</th><th>What it covers</th><th>Status</th><th></th></tr></thead>
          <tbody>{modules.data.map((m) => (
            <tr key={m.code}><td>{m.name}</td><td className="hint">{m.description}</td>
              <td><Chip tone={m.enabled ? "good" : "neutral"}>{m.enabled ? "on" : "off"}</Chip></td>
              <td><Button onClick={() => setTarget(m)}>{m.enabled ? "Switch off" : "Switch on"}</Button></td></tr>))}
          </tbody>
        </table>
      )}
      <SignatureDialog open={target !== null} title={target ? `${target.enabled ? "Switch off" : "Switch on"} ${target.name}` : ""}
                       meaning="Approved" signerName={me.user.full_name} needsCode={me.signature_needs_code}
                       summary={target && <p>{target.name} will be switched <strong>{target.enabled ? "off" : "on"}</strong> for {me.tenant.name}.</p>}
                       onSign={sign} onClose={() => setTarget(null)} />
    </>
  );
}

// ---- record numbering --------------------------------------------------------------
export function NumberingPage() {
  const list = useApi<Numbering[]>("/api/v1/numbering");
  const [form, setForm] = useState({ key: "", pattern: "", reset_yearly: true });
  const [preview, setPreview] = useState<string>("");
  const [error, setError] = useState<ApiError | null>(null);
  useEffect(() => {
    if (form.pattern.length < 6) { setPreview(""); return; }
    const t = window.setTimeout(() => {
      api.get<{ example: string }>(`/api/v1/numbering/preview${query({ pattern: form.pattern })}`)
        .then((r) => setPreview(`First number: ${r.example}`)).catch((e: ApiError) => setPreview(e.message));
    }, 300);
    return () => window.clearTimeout(t);
  }, [form.pattern]);
  const add = async () => {
    try { await api.post("/api/v1/numbering", form); setForm({ key: "", pattern: "", reset_yearly: true }); setError(null); void list.reload(); }
    catch (e) { setError(e as ApiError); }
  };
  return (
    <>
      <PageHeader title="Record numbering" intro="How each kind of record is numbered. Numbers are issued by the database and never repeat." />
      <ErrorBanner error={error ?? list.error} />
      <table className="table"><thead><tr><th>Key</th><th>Pattern</th><th>Next</th><th>Restarts each year</th></tr></thead>
        <tbody>{list.data?.map((n) => <tr key={n.key}><td>{n.key}</td><td><code>{n.pattern}</code></td><td>{n.next_value}</td><td>{n.reset_yearly ? "Yes" : "No"}</td></tr>)}</tbody></table>
      <div className="inline-form">
        <TextField label="Key" value={form.key} onChange={(v) => setForm({ ...form, key: v.toLowerCase() })} hint="e.g. quality.deviation" />
        <TextField label="Pattern" value={form.pattern} onChange={(v) => setForm({ ...form, pattern: v })}
                   hint={preview || "Parts: {YYYY} {YY} {MM} {SEQ:4}"} />
        <Checkbox label="Restart at 1 each year" checked={form.reset_yearly} onChange={(v) => setForm({ ...form, reset_yearly: v })} />
        <Button onClick={() => void add()} disabled={!form.key || !form.pattern}>Add numbering</Button>
      </div>
    </>
  );
}

// ---- support access -----------------------------------------------------------------
export function SupportAccess() {
  const { me } = useSession();
  const grants = useApi<SupportGrant[]>("/api/v1/support-grants");
  const [form, setForm] = useState({ clause_ref: "", purpose: "", days: "3" });
  const [error, setError] = useState<ApiError | null>(null);
  const [revoking, setRevoking] = useState<SupportGrant | null>(null);
  const grant = async () => {
    try { await api.post("/api/v1/support-grants", { ...form, days: Number(form.days) }); setForm({ clause_ref: "", purpose: "", days: "3" }); setError(null); void grants.reload(); }
    catch (e) { setError(e as ApiError); }
  };
  return (
    <>
      <PageHeader title="Support access" intro="Ardva support can look at your records only while a grant you make here is in force. Every view they make is in your audit trail." />
      <ErrorBanner error={error ?? grants.error} />
      <table className="table"><thead><tr><th>Purpose</th><th>Contract clause</th><th>From</th><th>Until</th><th>Granted by</th><th>Status</th><th></th></tr></thead>
        <tbody>{grants.data?.map((g) => (
          <tr key={g.id}><td>{g.purpose}</td><td>{g.clause_ref}</td><td>{formatDateTime(g.valid_from, me.tenant.time_zone)}</td>
            <td>{formatDateTime(g.valid_to, me.tenant.time_zone)}</td><td>{g.granted_by_name}</td>
            <td><Chip tone={g.in_force ? "warn" : "neutral"}>{g.in_force ? "in force" : g.revoked_at ? "revoked" : "ended"}</Chip></td>
            <td>{g.in_force && <Button variant="ghost" onClick={() => setRevoking(g)}>Revoke</Button>}</td></tr>))}
        </tbody></table>
      <div className="inline-form">
        <TextField label="Purpose" value={form.purpose} onChange={(v) => setForm({ ...form, purpose: v })} hint="e.g. the support ticket number" />
        <TextField label="Contract clause" value={form.clause_ref} onChange={(v) => setForm({ ...form, clause_ref: v })} />
        <SelectField label="For" value={form.days} onChange={(v) => setForm({ ...form, days: v })}
                     options={["1", "3", "7", "14", "30"].map((d) => ({ value: d, label: `${d} day${d === "1" ? "" : "s"}` }))} />
        <Button onClick={() => void grant()} disabled={form.purpose.length < 5 || form.clause_ref.length < 2}>Grant access</Button>
      </div>
      {revoking && <ReasonDialog open title="Revoke support access" tone="danger" action="Revoke" onClose={() => setRevoking(null)}
                                 onConfirm={async (reason) => { await api.post(`/api/v1/support-grants/${revoking.id}/revoke`, { reason }); setRevoking(null); void grants.reload(); }} />}
    </>
  );
}

// ---- document layout -------------------------------------------------------------------
type LayoutRow = { display_name: string; address: string; footer_text: string; row_version: number; time_zone: string };

export function DocumentLayout() {
  const current = useApi<LayoutRow>("/api/v1/document-layout");
  const [form, setForm] = useState<LayoutRow | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (current.data) setForm(current.data); }, [current.data]);
  if (!form) return <><PageHeader title="Document layout" /><ErrorBanner error={current.error} /><Loading /></>;
  return (
    <>
      <PageHeader title="Document layout" intro="The company name, address and footer printed on every page of a controlled document." />
      {saved && <Banner tone="success">Layout saved. New prints use it.</Banner>}
      <TextField label="Company name on documents" value={form.display_name} onChange={(v) => setForm({ ...form, display_name: v })} />
      <TextField label="Address" value={form.address} onChange={(v) => setForm({ ...form, address: v })} />
      <TextField label="Footer text" value={form.footer_text} onChange={(v) => setForm({ ...form, footer_text: v })}
                 hint="For example the form number of your document template." />
      <p className="hint">Dates on documents are shown in {form.time_zone} with UTC.</p>
      <div className="action-row"><Button variant="primary" onClick={() => setConfirm(true)}>Save layout</Button></div>
      <ReasonDialog open={confirm} title="Save document layout" onClose={() => setConfirm(false)} onConfirm={async (reason) => {
        await api.patch("/api/v1/document-layout", { display_name: form.display_name, address: form.address,
          footer_text: form.footer_text, row_version: form.row_version, reason });
        setConfirm(false); setSaved(true); void current.reload();
      }} />
    </>
  );
}
