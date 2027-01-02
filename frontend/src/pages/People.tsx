// People: list, add, edit, status, password and authenticator resets, badge, roles.
import React, { useState } from "react";
import { ApiError, api, query } from "../api/client";
import type { Department, Role, User } from "../api/types";
import { DataTable } from "../components/DataTable";
import { Some } from "../components/Lists";
import { ReasonDialog } from "../components/ReasonDialog";
import { Banner, Button, Chip, Dialog, Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { useCan, useSession } from "../lib/session";
import { formatDateTime, useApi } from "../lib/useApi";

const STATUS_TONE = { active: "good", locked: "warn", disabled: "bad" } as const;

export function People() {
  const can = useCan();
  const { me } = useSession();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const users = useApi<User[]>(`/api/v1/users${query({ search, status, limit: 200 })}`);
  const departments = useApi<Department[]>("/api/v1/departments");
  const roles = useApi<Role[]>("/api/v1/roles");
  const [adding, setAdding] = useState(false);
  const [selected, setSelected] = useState<User | null>(null);
  const [notice, setNotice] = useState<React.ReactNode>(null);

  return (
    <>
      <PageHeader title="People" intro="Everyone who can sign in to your company's system."
                  actions={can("users.manage") && <Button variant="primary" onClick={() => setAdding(true)}>Add a person</Button>} />
      {notice && <Banner tone="success">{notice}</Banner>}
      <div className="filters">
        <TextField label="Search" value={search} onChange={setSearch} placeholder="Name or user name" />
        <SelectField label="Status" value={status} onChange={setStatus} options={[
          { value: "", label: "All" }, { value: "active", label: "Active" },
          { value: "locked", label: "Locked" }, { value: "disabled", label: "Disabled" }]} />
      </div>
      <ErrorBanner error={users.error} />
      {users.loading && !users.data ? <Loading /> : users.data && users.data.length === 0 ? (
        <Empty title="No one matches these filters">Clear the search or choose another status.</Empty>
      ) : (
        <DataTable label="People" rows={users.data ?? []} rowKey={(u) => u.id} busy={users.loading} columns={[
          { key: "name", label: "Name", sort: (u) => u.full_name, cell: (u) => <><button className="link-btn" onClick={() => setSelected(u)}>{u.full_name}</button>{u.id === me.user.id && <span className="hint"> (you)</span>}</> },
          { key: "user", label: "User name", sort: (u) => u.username, cell: (u) => u.username },
          { key: "department", label: "Department", sort: (u) => u.department_name ?? "", cell: (u) => u.department_name ?? "—" },
          { key: "roles", label: "Roles", cell: (u) => <Some words={u.roles.map((r) => r.role_name)} /> },
          { key: "status", label: "Status", sort: (u) => u.status, cell: (u) => <span className="chips"><Chip tone={STATUS_TONE[u.status]}>{u.status}</Chip>{!u.mfa_enabled && <Chip tone="info">no authenticator</Chip>}</span> },
          { key: "seen", label: "Last sign-in", className: "col-date", sort: (u) => u.last_sign_in_at, cell: (u) => formatDateTime(u.last_sign_in_at, me.tenant.time_zone) || "Never" }]} />
      )}
      <AddPerson open={adding} onClose={() => setAdding(false)} departments={departments.data ?? []}
                 roles={roles.data ?? []} onDone={(name, temp) => {
                   setAdding(false);
                   setNotice(<>Added {name}. Temporary password: <code className="secret">{temp}</code> — give it to them
                     in person; it is shown only once and must be changed at first sign-in.</>);
                   void users.reload();
                 }} />
      {selected && (
        <PersonDialog user={selected} departments={departments.data ?? []} roles={roles.data ?? []}
                      canManage={can("users.manage") && selected.id !== me.user.id}
                      onClose={() => setSelected(null)}
                      onChanged={(msg) => { setNotice(msg); setSelected(null); void users.reload(); }} />
      )}
    </>
  );
}

function AddPerson({ open, onClose, departments, roles, onDone }: {
  open: boolean; onClose: () => void; departments: Department[]; roles: Role[];
  onDone: (name: string, temporaryPassword: string) => void;
}) {
  const [form, setForm] = useState({ username: "", full_name: "", email: "", job_title: "", department_id: "", role_id: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const set = (k: keyof typeof form) => (v: string) => setForm({ ...form, [k]: v });
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await api.post<{ temporary_password: string }>("/api/v1/users", {
        username: form.username, full_name: form.full_name, email: form.email || null, job_title: form.job_title || null,
        department_id: form.department_id || null, role_ids: form.role_id ? [form.role_id] : [],
      });
      onDone(form.full_name, out.temporary_password);
      setForm({ username: "", full_name: "", email: "", job_title: "", department_id: "", role_id: "" });
    } catch (e) {
      setError(e as ApiError);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} title="Add a person" onClose={onClose} footer={
      <><Button onClick={onClose}>Cancel</Button>
        <Button variant="primary" busy={busy} onClick={save} disabled={!form.username || !form.full_name}>Add person</Button></>}>
      <ErrorBanner error={error} />
      <TextField label="Full name" value={form.full_name} onChange={set("full_name")} required />
      <TextField label="User name" value={form.username} onChange={(v) => set("username")(v.toLowerCase())} required
                 hint="Lower-case letters, digits, dots or hyphens. It cannot be reused for someone else." />
      <TextField label="E-mail" type="email" value={form.email} onChange={set("email")} />
      <TextField label="Job title" value={form.job_title} onChange={set("job_title")} />
      <SelectField label="Department" value={form.department_id} onChange={set("department_id")}
                   options={[{ value: "", label: "None" }, ...departments.map((d) => ({ value: d.id, label: d.name }))]} />
      <SelectField label="First role" value={form.role_id} onChange={set("role_id")}
                   hint="Everyone also gets the Staff member role."
                   options={[{ value: "", label: "None" }, ...roles.filter((r) => r.active && r.code !== "staff")
                     .map((r) => ({ value: r.id, label: r.name }))]} />
    </Dialog>
  );
}

type Action = null | "edit" | "disable" | "enable" | "reset-password" | "reset-mfa" | "badge" | "mobile" | "unlink-sso" | "role" | { end: string };

function PersonDialog({ user, departments, roles, canManage, onClose, onChanged }: {
  user: User; departments: Department[]; roles: Role[]; canManage: boolean;
  onClose: () => void; onChanged: (message: React.ReactNode) => void;
}) {
  const [action, setAction] = useState<Action>(null);
  const [edit, setEdit] = useState({ full_name: user.full_name, email: user.email ?? "", job_title: user.job_title ?? "",
    department_id: user.department_id ?? "" });
  const [badge, setBadge] = useState({ badge: "", pin: "" });
  const [mobile, setMobile] = useState(user.mobile ?? "");
  const [role, setRole] = useState({ role_id: "", department_id: "", valid_to: "" });

  const run = async (reason: string) => {
    if (action === "edit") {
      await api.patch(`/api/v1/users/${user.id}`, { ...edit, email: edit.email || null, job_title: edit.job_title || null,
        department_id: edit.department_id || null, row_version: user.row_version, reason });
      onChanged(`Saved the changes to ${user.full_name}.`);
    } else if (action === "disable" || action === "enable") {
      await api.post(`/api/v1/users/${user.id}/status`, { status: action === "disable" ? "disabled" : "active",
        row_version: user.row_version, reason });
      onChanged(`${user.full_name} is now ${action === "disable" ? "disabled" : "active"}.`);
    } else if (action === "reset-password") {
      const out = await api.post<{ temporary_password: string }>(`/api/v1/users/${user.id}/reset-password`, { reason });
      onChanged(<>New temporary password for {user.full_name}: <code className="secret">{out.temporary_password}</code> —
        shown only once.</>);
    } else if (action === "reset-mfa") {
      await api.post(`/api/v1/users/${user.id}/reset-mfa`, { reason });
      onChanged(`${user.full_name} will set up a new authenticator at the next sign-in.`);
    } else if (action === "badge") {
      await api.post(`/api/v1/users/${user.id}/badge`, { ...badge, reason });
      onChanged(`Badge and PIN saved for ${user.full_name}.`);
    } else if (action === "mobile") {
      await api.post(`/api/v1/users/${user.id}/mobile`, { mobile: mobile.trim() || null, reason });
      onChanged(mobile.trim() ? `Mobile number saved for ${user.full_name}.` : `Mobile number removed for ${user.full_name}.`);
    } else if (action === "unlink-sso") {
      await api.post(`/api/v1/users/${user.id}/sso/unlink`, { reason });
      onChanged(`${user.full_name}'s company account is unlinked.`);
    } else if (action && typeof action === "object") {
      await api.post(`/api/v1/role-assignments/${action.end}/end`, { reason });
      onChanged(`Role ended for ${user.full_name}.`);
    }
  };

  const assign = async () => {
    await api.post(`/api/v1/users/${user.id}/roles`, { role_id: role.role_id, department_id: role.department_id || null,
      valid_to: role.valid_to || null });
    onChanged(`Role added for ${user.full_name}.`);
  };

  const titles: Record<string, string> = { edit: "Save changes", disable: "Disable account", enable: "Enable account",
    "reset-password": "Reset password", "reset-mfa": "Reset authenticator", badge: "Save badge and PIN",
    mobile: "Save mobile number", "unlink-sso": "Unlink company account" };

  return (
    <>
      <Dialog open={action === null || action === "role"} title={user.full_name} onClose={onClose} wide>
        <dl className="facts">
          <dt>User name</dt><dd>{user.username}</dd>
          <dt>Status</dt><dd><Chip tone={STATUS_TONE[user.status]}>{user.status}</Chip></dd>
          <dt>Authenticator</dt><dd>{user.mfa_enabled ? "Set up" : "Not set up"}</dd>
          <dt>Mobile number</dt><dd>{user.mobile ?? "—"}</dd>
          <dt>Company account</dt><dd>{user.sso_linked ? "Linked" : "Not linked"}</dd>
        </dl>
        <h3>Roles</h3>
        <ul className="plain">
          {user.roles.map((r) => (
            <li key={r.id}>{r.role_name}{r.department_id && <> — {departments.find((d) => d.id === r.department_id)?.name}</>}
              {r.valid_to && <span className="hint"> until {r.valid_to}</span>}
              {canManage && r.role_code !== "staff" && <Button variant="ghost" onClick={() => setAction({ end: r.id })}>End</Button>}
            </li>
          ))}
        </ul>
        {canManage && (action === "role" ? (
          <div className="inline-form">
            <SelectField label="Role" value={role.role_id} onChange={(v) => setRole({ ...role, role_id: v })}
                         options={[{ value: "", label: "Choose a role" }, ...roles.filter((r) => r.active)
                           .map((r) => ({ value: r.id, label: r.name }))]} />
            <SelectField label="Limited to department" value={role.department_id}
                         onChange={(v) => setRole({ ...role, department_id: v })}
                         options={[{ value: "", label: "All departments" }, ...departments.map((d) => ({ value: d.id, label: d.name }))]} />
            <TextField label="Until (optional)" type="date" value={role.valid_to} onChange={(v) => setRole({ ...role, valid_to: v })} />
            <Button variant="primary" disabled={!role.role_id} onClick={() => void assign()}>Add role</Button>
            <Button onClick={() => setAction(null)}>Cancel</Button>
          </div>
        ) : <Button onClick={() => setAction("role")}>Add a role</Button>)}
        {canManage ? (
          <div className="action-row">
            <Button onClick={() => setAction("edit")}>Edit details</Button>
            {user.status === "disabled"
              ? <Button onClick={() => setAction("enable")}>Enable</Button>
              : <Button variant="danger" onClick={() => setAction("disable")}>Disable</Button>}
            {user.status === "locked" && <Button onClick={() => setAction("enable")}>Unlock</Button>}
            <Button onClick={() => setAction("reset-password")}>Reset password</Button>
            {user.mfa_enabled && <Button onClick={() => setAction("reset-mfa")}>Reset authenticator</Button>}
            <Button onClick={() => setAction("badge")}>Badge and PIN</Button>
            <Button onClick={() => setAction("mobile")}>Mobile number</Button>
            {user.sso_linked && <Button onClick={() => setAction("unlink-sso")}>Unlink company account</Button>}
          </div>
        ) : <p className="hint">You can change other people's accounts, not your own, and only with the users.manage permission.</p>}
      </Dialog>
      <ReasonDialog open={action !== null && action !== "role"} onClose={() => setAction(null)} onConfirm={run}
                    title={typeof action === "string" ? titles[action] : "End role"}
                    tone={action === "disable" ? "danger" : "primary"}>
        {action === "edit" && <>
          <TextField label="Full name" value={edit.full_name} onChange={(v) => setEdit({ ...edit, full_name: v })} />
          <TextField label="E-mail" value={edit.email} onChange={(v) => setEdit({ ...edit, email: v })} />
          <TextField label="Job title" value={edit.job_title} onChange={(v) => setEdit({ ...edit, job_title: v })} />
          <SelectField label="Department" value={edit.department_id} onChange={(v) => setEdit({ ...edit, department_id: v })}
                       options={[{ value: "", label: "None" }, ...departments.map((d) => ({ value: d.id, label: d.name }))]} />
        </>}
        {action === "badge" && <>
          <TextField label="Badge" value={badge.badge} onChange={(v) => setBadge({ ...badge, badge: v })} />
          <TextField label="PIN" type="password" inputMode="numeric" maxLength={8} value={badge.pin}
                     onChange={(v) => setBadge({ ...badge, pin: v })} hint="4 to 8 digits." />
        </>}
        {action === "mobile" && <TextField label="Mobile number" type="tel" value={mobile} maxLength={20} onChange={setMobile}
          hint="With the country code, e.g. +254700000000. SMS notifications go to it. Leave empty to remove it." />}
        {action === "unlink-sso" && <p>{user.full_name} will be signed out and signs in with their password until they link an account again.</p>}
        {action === "disable" && <p>{user.full_name} will be signed out and cannot sign in until enabled again.</p>}
        {action === "reset-password" && <p>{user.full_name} will be signed out and must choose a new password.</p>}
      </ReasonDialog>
    </>
  );
}
