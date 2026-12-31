// The signed-in frame: header, accordion sidebar (one group open at a time),
// the page, and the idle-session warning. Each switched-on module is a group of
// its own, in the order of the design (document management first, training and
// personnel last), with its screens under the headings of its sub-modules; the
// foundation's own screens sit under Administration and Audit trail.
import React, { useEffect, useState } from "react";
import { Link, pathOnly, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { menuFor, moduleOfPath, subTitle, type NavModule } from "../lib/modules";
import { Banner, Button } from "./ui";

type Item = { to: string; label: string; permission?: string | string[]; title?: string };  // any one of them is enough
function allowed(i: { permission?: string | string[] }, can: (p: string) => boolean): boolean {
  if (!i.permission) return true;
  return (Array.isArray(i.permission) ? i.permission : [i.permission]).some((p) => can(p));
}

type Group = { id: string; label: string; items: Item[]; sections?: { label: string; items: Item[] }[] };

const asGroup = (m: NavModule): Group => ({
  id: m.code, label: m.name, items: m.groups.flatMap((g) => g.screens),
  sections: m.groups.map((g) => ({ label: g.label, items: g.screens.map((s) => ({ to: s.to, label: s.label, title: subTitle(s.subs) })) })),
});

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, signOut } = useSession();
  const can = useCan();
  const { path: full } = useRouter();
  const path = pathOnly(full);
  const [menuOpen, setMenuOpen] = useState(false);

  const menu = menuFor(new Set(me.modules.map((m) => m.code)), (s) => allowed(s, can),
                       Object.fromEntries(me.modules.map((m) => [m.code, m.name])));
  const groups: Group[] = [
    ...menu.map(asGroup),
    {
      id: "admin", label: "Administration", items: [
        { to: "/admin/people", label: "People", permission: "users.read" },
        { to: "/admin/roles", label: "Roles", permission: "users.read" },
        { to: "/admin/departments", label: "Sites and departments" },
        { to: "/admin/settings", label: "Security settings", permission: "settings.manage" },
        { to: "/admin/sso", label: "Single sign-on", permission: "settings.manage" },
        { to: "/admin/modules", label: "Module switches", permission: "modules.manage" },
        { to: "/admin/numbering", label: "Record numbering", permission: "numbering.manage" },
        { to: "/admin/support", label: "Support access", permission: "support.grant" },
        ...(me.modules.some((m) => m.code === "documents") ? [{ to: "/admin/layout", label: "Document layout", permission: "settings.manage" }] : []),
      ].filter((i) => allowed(i, can)),
    },
    { id: "audit", label: "Audit trail", items: can("audit.read") ? [{ to: "/audit", label: "Audit trail" }] : [] },
  ].filter((g) => g.items.length > 0);

  const bare = path.match(/^\/modules\/([a-z]+)/)?.[1];
  const activeGroup = moduleOfPath(menu, path) ?? (bare && menu.some((m) => m.code === bare) ? bare : null)
    ?? groups.find((g) => g.items.some((i) => path.startsWith(i.to)))?.id ?? null;
  const [open, setOpen] = useState<string | null>(activeGroup);
  useEffect(() => { if (activeGroup) setOpen(activeGroup); }, [activeGroup]);
  useEffect(() => { setMenuOpen(false); }, [path]);

  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to the page</a>
      <header className="topbar">
        <button className="icon-btn menu-btn" aria-label="Menu" aria-expanded={menuOpen}
                onClick={() => setMenuOpen((v) => !v)}>☰</button>
        <Link to="/" className="brand"><span className="brand-mark small" aria-hidden="true">A</span> Ad Solutions</Link>
        <span className="company">{me.tenant.name}{me.tenant.is_demo && <span className="chip chip-info">Demo data</span>}</span>
        <span className="spacer" />
        <span className="who">{me.user.full_name}</span>
        <Button variant="ghost" onClick={() => void signOut()}>Sign out</Button>
      </header>
      <IdleWarning minutes={me.session_idle_minutes} />
      <div className="frame">
        <nav className={`sidebar${menuOpen ? " open" : ""}`} aria-label="Main">
          <Link to="/" className="nav-home">Home</Link>
          {groups.map((g) => (
            <div key={g.id} className="nav-group">
              <button className="nav-group-head" aria-expanded={open === g.id} aria-controls={`nav-${g.id}`}
                      onClick={() => setOpen(open === g.id ? null : g.id)}>
                {g.label}<span aria-hidden="true">{open === g.id ? "▾" : "▸"}</span>
              </button>
              {g.sections
                ? <div id={`nav-${g.id}`} hidden={open !== g.id}>
                    {g.sections.map((sec) => (
                      <div key={sec.label} className="nav-section">
                        <div className="nav-section-head" id={`nav-${g.id}-${sec.label.replace(/\W+/g, "-")}`}>{sec.label}</div>
                        <ul aria-labelledby={`nav-${g.id}-${sec.label.replace(/\W+/g, "-")}`}>
                          {sec.items.map((i) => <li key={i.to}><Link to={i.to} title={i.title}>{i.label}</Link></li>)}
                        </ul>
                      </div>
                    ))}
                  </div>
                : <ul id={`nav-${g.id}`} hidden={open !== g.id}>
                    {g.items.map((i) => <li key={i.to}><Link to={i.to}>{i.label}</Link></li>)}
                  </ul>}
            </div>
          ))}
        </nav>
        <main id="main" className="page" tabIndex={-1}>{children}</main>
      </div>
    </div>
  );
}

function IdleWarning({ minutes }: { minutes: number }) {
  const [last, setLast] = useState(Date.now());
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const bump = () => setLast(Date.now());
    const events = ["keydown", "pointerdown"];
    events.forEach((e) => window.addEventListener(e, bump));
    const t = window.setInterval(() => setNow(Date.now()), 15000);
    return () => { events.forEach((e) => window.removeEventListener(e, bump)); window.clearInterval(t); };
  }, []);
  const left = minutes * 60000 - (now - last);
  if (left > 120000) return null;
  return (
    <Banner tone="warning">
      {left > 0
        ? "You will be signed out soon because nothing has happened for a while. Save your work and continue."
        : "Your session has probably ended. The next action will ask you to sign in again."}
    </Banner>
  );
}
