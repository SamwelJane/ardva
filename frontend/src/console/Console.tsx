// The Ardva console: a workspace of its own, with its own accounts, for the people at Ardva who set companies up. It
// shows how a company is arranged, never what it records, and nothing here approves anything for a company.
import { ROLE, type Role } from "./types";
import React, { useCallback, useContext, useEffect, useRef, useState } from "react";
import { ApiError, api, onSignedOut } from "../api/client";
import { Banner, Button, Empty, ErrorBanner, Loading, PageInfoContext, type PageInfo, TextField } from "../components/ui";
import { Link, Router, pathOnly, useRouter } from "../lib/router";
import { Companies, CompanyPage } from "./Companies";
import { AdaptationPage, Adaptations, LibraryItem, LibraryList, NewLibraryItem } from "./Library";
import { Administration, ModulesPage, Overview, Reports, StaffPage } from "./Pages";
import { RequestPage, Requests } from "./Requests";

export type Staff = { id: string; email: string; full_name: string; role: Role; must_change_password: boolean };
const StaffContext = React.createContext<Staff | null>(null);
export const useStaff = () => useContext(StaffContext)!;
const MANAGE: Role[] = ["super_admin", "operations"];

export function Console() { return <Router><Gate /></Router>; }

function Gate() {
  const [staff, setStaff] = useState<Staff | null>(null);
  const [stage, setStage] = useState<"loading" | "password" | "code" | "own" | "in">("loading");
  const [notice, setNotice] = useState("");
  const load = useCallback(async () => {
    try { const me = await api.get<Staff>("/platform/v1/me"); setStaff(me); setStage(me.must_change_password ? "own" : "in"); }
    catch (e) { setStaff(null); setStage((e as ApiError).code === "stage_mfa" ? "code" : "password"); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => onSignedOut((e) => { setStaff(null); setStage("password"); if (e.code === "session_expired") setNotice("Your session ended. Sign in again."); }), []);
  const out = async () => { try { await api.post("/platform/v1/sign-out"); } finally { setStaff(null); setStage("password"); } };
  if (stage === "loading") return <Loading />;
  if (stage === "in" && staff) return <StaffContext.Provider value={staff}><Frame onSignOut={out}><Screens /></Frame></StaffContext.Provider>;
  return <main className="auth-page"><div className="auth-card"><div className="brand-mark" aria-hidden="true">A</div><p className="brand-name">Ardva console</p>
    {notice && <Banner tone="warning">{notice}</Banner>}
    {stage === "password" ? <Credentials onDone={(s) => { setNotice(""); setStage(s); }} /> : stage === "code" ? <Code onDone={load} onBack={() => void out()} /> : <><h1>Choose your own password</h1><OwnPassword onDone={load} /></>}</div></main>;
}

function useSend(fn: () => Promise<unknown>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const send = async (e: React.FormEvent) => { e.preventDefault(); setBusy(true); setError(null); try { await fn(); } catch (x) { setError(x as ApiError); } finally { setBusy(false); } };
  return { busy, error, send };
}

function Credentials({ onDone }: { onDone: (s: "code") => void }) {
  const [email, setEmail] = useState(""), [password, setPassword] = useState(""), [blocked, setBlocked] = useState(false);
  const f = useSend(async () => { const o = await api.post<{ stage: string }>("/platform/v1/sign-in", { email, password }); setPassword(""); if (o.stage === "mfa") onDone("code"); else setBlocked(true); });
  return <><h1>Sign in</h1><p className="intro">For Ardva staff. Company accounts sign in <a href="/">on their own page</a>.</p>
    {blocked && <Banner tone="warning">Your authenticator is not set up. A super administrator gives you one.</Banner>}
    <form className="stack" onSubmit={f.send}><ErrorBanner error={f.error} /><TextField label="E-mail" type="email" autoComplete="username" required value={email} onChange={setEmail} />
      <TextField label="Password" type="password" autoComplete="current-password" required value={password} onChange={setPassword} /><Button type="submit" variant="primary" busy={f.busy}>Continue</Button></form></>;
}

function Code({ onDone, onBack }: { onDone: () => Promise<void>; onBack: () => void }) {
  const [code, setCode] = useState("");
  const f = useSend(async () => { await api.post("/platform/v1/mfa", { code }); await onDone(); });
  return <><h1>Authenticator code</h1><form className="stack" onSubmit={f.send}><ErrorBanner error={f.error} />
    <TextField label="Code" inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} required value={code} onChange={setCode} hint="The 6-digit code from your authenticator app." />
    <Button type="submit" variant="primary" busy={f.busy} disabled={!/^\d{6}$/.test(code)}>Sign in</Button><Button variant="ghost" onClick={onBack}>Use another account</Button></form></>;
}

export function OwnPassword({ onDone }: { onDone: () => unknown }) {
  const [current, setCurrent] = useState(""), [next, setNext] = useState(""), [again, setAgain] = useState("");
  const f = useSend(async () => { await api.post("/platform/v1/password", { current, new: next }); setCurrent(""); setNext(""); setAgain(""); await onDone(); });
  return <form className="stack" onSubmit={f.send}><ErrorBanner error={f.error} /><TextField label="Current password" type="password" autoComplete="current-password" required value={current} onChange={setCurrent} />
    <TextField label="New password" type="password" autoComplete="new-password" required value={next} onChange={setNext} hint="At least 14 characters." />
    <TextField label="New password again" type="password" autoComplete="new-password" required value={again} onChange={setAgain} error={again && again !== next ? "The two are not the same." : undefined} />
    <Button type="submit" variant="primary" busy={f.busy} disabled={next.length < 14 || next !== again}>Save password</Button></form>;
}

const MENU: { to: string; label: string; roles?: Role[] }[] = [{ to: "/console", label: "Overview" }, { to: "/console/companies", label: "Companies" }, { to: "/console/requests", label: "Logbook requests" }, { to: "/console/library", label: "Logbook library" },
  { to: "/console/modules", label: "Modules" }, { to: "/console/reports", label: "Reports" }, { to: "/console/people", label: "People", roles: MANAGE }, { to: "/console/administration", label: "Administration" }];

function Frame({ children, onSignOut }: { children: React.ReactNode; onSignOut: () => void }) {
  const staff = useStaff();
  const path = pathOnly(useRouter().path).replace(/\/$/, "");
  const [info, setInfo] = useState<PageInfo | null>(null);
  const main = useRef<HTMLElement>(null), first = useRef(true);
  useEffect(() => { document.title = info ? `${info.title} · Ardva console` : "Ardva console"; }, [info]);
  useEffect(() => { if (first.current) { first.current = false; return; } main.current?.focus({ preventScroll: true }); }, [path]);
  const here = (to: string) => (to === "/console" ? path === to : path.startsWith(to) || (to.endsWith("requests") && path.startsWith("/console/adaptations")) ? true : undefined) || undefined;
  return <div className="console-shell"><a className="skip" href="#main">Skip to the page</a>
    <header className="topbar"><Link to="/console" className="brand"><span className="brand-mark small" aria-hidden="true">A</span> <span className="brand-text">Ardva console</span></Link><span className="spacer" />
      <span className="company">{staff.full_name} · {ROLE[staff.role]}</span><Button variant="ghost" icon="signout" onClick={onSignOut}>Sign out</Button></header>
    <nav className="console-nav" aria-label="Console">{MENU.filter((m) => !m.roles || m.roles.includes(staff.role)).map((m) => <Link key={m.to} to={m.to} aria-current={here(m.to) ? "page" : undefined}>{m.label}</Link>)}</nav>
    <main id="main" className="console-page" ref={main} tabIndex={-1}><PageInfoContext.Provider value={setInfo}>{children}</PageInfoContext.Provider></main></div>;
}

function Screens() {
  const path = pathOnly(useRouter().path).replace(/\/$/, ""), id = path.split("/")[3];
  const staff = useStaff();
  if (path === "/console") return <Overview />;
  if (path === "/console/companies") return <Companies />;
  if (path.startsWith("/console/companies/")) return <CompanyPage key={id} id={id} />;
  if (path === "/console/requests") return <Requests />;
  if (path.startsWith("/console/requests/")) return <RequestPage key={id} id={id} />;
  if (path === "/console/adaptations") return <Adaptations />;
  if (path.startsWith("/console/adaptations/")) return <AdaptationPage key={id} id={id} />;
  if (path === "/console/library") return <LibraryList />;
  if (path === "/console/library/new") return <NewLibraryItem />;
  if (path.startsWith("/console/library/")) return <LibraryItem key={id} id={id} />;
  if (path === "/console/modules") return <ModulesPage />;
  if (path === "/console/reports") return <Reports />;
  if (path === "/console/people" && MANAGE.includes(staff.role)) return <StaffPage />;
  if (path === "/console/administration") return <Administration />;
  return <Empty title="Page not found"><Link to="/console">Go to the overview</Link></Empty>;
}
