// The signed-in frame: the top bar (find, reminders, tasks, help, the person), the sidebar with one group open at a
// time, breadcrumbs, the page, and the idle-session warning. Each switched-on module is a group of its own, in the
// order of the design (document management first, training and personnel last), with its screens under the headings of
// its sub-modules; the foundation's own screens sit under Administration and Audit trail.
import { PlatformLogo } from "./Brand";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, pathOnly, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { dueText } from "../lib/dates";
import { menuFor, placeOf, subTitle, type NavModule } from "../lib/modules";
import { useTasks, type Task } from "../lib/tasks";
import { picture } from "../lib/theme";
import { Icon, type IconName } from "./icons";
import { QuickFind } from "./QuickFind";
import { Banner, PageInfoContext, type Crumb, type PageInfo } from "./ui";

type Item = { to: string; label: string; permission?: string | string[]; title?: string };  // any one of them is enough
export function allowed(i: { permission?: string | string[] }, can: (p: string) => boolean): boolean {
  if (!i.permission) return true;
  return (Array.isArray(i.permission) ? i.permission : [i.permission]).some((p) => can(p));
}

type Group = { id: string; label: string; icon: IconName; items: Item[]; folds?: boolean; sections?: { label: string; items: Item[] }[] };
const ICONS: Record<string, IconName> = { documents: "documents", quality: "quality", warehouse: "warehouse", production: "production",
  engineering: "engineering", analytics: "analytics", training: "training" };

const asGroup = (m: NavModule): Group => ({
  id: m.code, label: m.name, icon: ICONS[m.code] ?? "documents", items: m.groups.flatMap((g) => g.screens), folds: m.folds,
  sections: m.groups.map((g) => ({ label: g.label, items: g.screens.map((s) => ({ to: s.to, label: s.label, title: subTitle(s.subs) })) })),
});

const NARROW = "ardva.sidebar";  // a preference of this browser, not a record
const readNarrow = () => { try { return window.localStorage.getItem(NARROW); } catch { return null; } };
const writeNarrow = (v: string) => { try { window.localStorage.setItem(NARROW, v); } catch { /* the preference is just not kept */ } };

const FOLDED = "ardva.sidebar.folded";
const readFolded = (): string[] => { try { const v = JSON.parse(window.localStorage.getItem(FOLDED) ?? "null"); return Array.isArray(v) ? v : ["Validation and data integrity", "Data and integrations"]; } catch { return []; } };

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, signOut } = useSession();
  const can = useCan();
  const { path: full } = useRouter();
  const path = pathOnly(full);
  const { tasks } = useTasks();
  const [menuOpen, setMenuOpen] = useState(false);
  const [finding, setFinding] = useState(false);
  const [narrow, setNarrow] = useState(() => { const kept = readNarrow(); return kept ? kept === "narrow" : window.innerWidth < 1100; });
  const [info, setInfo] = useState<PageInfo | null>(null);
  const main = useRef<HTMLElement>(null);

  const menu = menuFor(new Set(me.modules.map((m) => m.code)), (s) => allowed(s, can),
                       Object.fromEntries(me.modules.map((m) => [m.code, m.name])));
  const groups: Group[] = [
    ...menu.map(asGroup),
    // Codes stand for records of every module, so they are not part of one. Anybody may scan.
    { id: "codes", label: "Codes and labels", icon: "codes" as IconName, items: [
      { to: "/scan", label: "Scan a code" }, { to: "/codes", label: "Overview", permission: "code.read" }, { to: "/codes/make", label: "Make codes", permission: "code.generate" },
      { to: "/codes/register", label: "Register of codes", permission: "code.read" }, { to: "/codes/prints", label: "Labels made", permission: "code.read" }, { to: "/codes/scans", label: "Scans" },
      { to: "/codes/templates", label: "Label templates", permission: ["code.settings", "code.generate"] }, { to: "/codes/settings", label: "What the public sees", permission: ["code.settings", "code.read"] }].filter((i) => allowed(i, can)) },
    {
      id: "admin", label: "Administration", icon: "admin" as IconName, items: [
        { to: "/admin/people", label: "People", permission: "users.read" },
        { to: "/admin/roles", label: "Roles", permission: "users.read" },
        { to: "/admin/company", label: "Company identity", permission: ["config.read", "config.propose", "config.review", "config.approve", "settings.manage"] },
        { to: "/admin/qms", label: "QMS settings", permission: ["config.read", "config.propose", "config.review", "config.approve", "settings.manage"] },
        { to: "/admin/departments", label: "Sites and departments" },
        { to: "/admin/deputies", label: "Deputies" },
        { to: "/admin/denials", label: "Refused attempts", permission: "audit.read" },
        { to: "/admin/ardva", label: "Arrangements with Ardva", permission: "settings.manage" },
        { to: "/admin/branding", label: "Branding", permission: "settings.manage" },
        { to: "/admin/settings", label: "Security settings", permission: "settings.manage" },
        { to: "/admin/sso", label: "Single sign-on", permission: "settings.manage" },
        { to: "/admin/modules", label: "Module switches", permission: "modules.manage" },
        { to: "/admin/numbering", label: "Record numbering", permission: "numbering.manage" },
        { to: "/admin/support", label: "Support access", permission: "support.grant" },
        ...(me.modules.some((m) => m.code === "documents") ? [{ to: "/admin/layout", label: "Document layout", permission: "settings.manage" }] : []),
      ].filter((i) => allowed(i, can)),
    },
    { id: "audit", label: "Audit trail", icon: "audit" as IconName, items: can("audit.read") ? [{ to: "/audit", label: "Audit trail" }] : [] },
  ].filter((g) => g.items.length > 0);

  const bare = path.match(/^\/modules\/([a-z]+)/)?.[1];
  const docGroup = new URLSearchParams(full.split("?")[1] ?? "").get("group");  // the menu lists the document groups one by one
  const place = placeOf(menu, docGroup ? `${path}?group=${docGroup}` : path) ?? placeOf(menu, path);
  const activeGroup = place?.module.code ?? (bare && menu.some((m) => m.code === bare) ? bare : null)
    ?? groups.find((g) => !g.sections && g.items.some((i) => path.startsWith(i.to)))?.id ?? null;
  const [open, setOpen] = useState<string | null>(activeGroup);
  useEffect(() => { if (activeGroup) setOpen(activeGroup); }, [activeGroup]);
  // A new page: the menu closes, and the keyboard and screen readers continue at its start.
  const first = useRef(true);
  useEffect(() => {
    setMenuOpen(false); setFinding(false);
    if (first.current) { first.current = false; return; }
    main.current?.focus({ preventScroll: true });
  }, [path]);
  useEffect(() => { document.title = info?.title ? `${info.title} · Ardva Solutions` : "Ardva Solutions"; }, [info]);
  const tell = useCallback((i: PageInfo | null) => setInfo(i), []);
  const [folded, setFolded] = useState(readFolded);
  const fold = (label: string) => { const next = folded.includes(label) ? folded.filter((x) => x !== label) : [...folded, label]; setFolded(next); try { window.localStorage.setItem(FOLDED, JSON.stringify(next)); } catch { /* not kept */ } };
  const setWidth = (n: boolean) => { setNarrow(n); writeNarrow(n ? "narrow" : "wide"); };

  const here = (to: string) => (place && place.screen.to === to ? "page" as const : undefined);
  const trail = crumbsFor(path, info, place, groups);

  return (
    <div className={`shell${narrow ? " nav-narrow" : ""}`}>
      <a className="skip" href="#main">Skip to the page</a>
      <header className="topbar">
        <button className="icon-btn menu-btn" aria-label="Menu" aria-expanded={menuOpen}
                onClick={() => setMenuOpen((v) => !v)}><Icon name={menuOpen ? "close" : "menu"} /></button>
        <Link to="/" className="brand">{me.branding?.logo_file_id
          ? <><img className="brand-logo" src={picture(me.branding.logo_file_id)} alt="" /><span className="sr-only">Ardva Solutions, home</span></>
          : <PlatformLogo alt="Ardva Solutions, home" />}</Link>
        <span className="company">{me.tenant.name}{me.tenant.is_demo && <span className="chip chip-info">Demo data</span>}</span>
        <span className="spacer" />
        <div className={`find-slot${finding ? " open" : ""}`}><QuickFind menu={menu} onDone={() => setFinding(false)} focus={finding} /></div>
        <button className="tb-btn find-btn" aria-label="Find a document, record or screen" aria-expanded={finding} onClick={() => setFinding((v) => !v)}><Icon name="search" /></button>
        <Link to="/scan" className="tb-btn scan-btn" title="Scan a code" aria-label="Scan a code"><Icon name="codes" /></Link>
        <Reminders />
        <Link to="/tasks" className="tb-btn tasks-btn" title="My tasks" aria-label={`My tasks: ${tasks.length}`}><Icon name="tasks" />{tasks.length > 0 && <Count n={tasks.length} />}</Link>
        <Link to="/help" className="tb-btn help-btn" title="Help" aria-label="Help"><Icon name="help" /></Link>
        <Popover label={`Your account: ${me.user.full_name}`} className="who-btn"
                 face={<><span className="avatar" aria-hidden="true">{initials(me.user.full_name)}</span><span className="who" aria-hidden="true">{me.user.full_name}</span></>}>
          <div className="pop-head"><strong>{me.user.username}</strong><span className="hint">{me.tenant.name}</span></div>
          <Link to="/profile/password" className="pop-link">Change your password</Link>
          <Link to="/profile/company-account" className="pop-link">Company account</Link>
        </Popover>
        <button type="button" className="btn btn-ghost sign-out" title="Sign out" onClick={() => void signOut()}><Icon name="signout" /><span>Sign out</span></button>
      </header>
      <IdleWarning minutes={me.session_idle_minutes} />
      <div className="frame">
        {menuOpen && <div className="scrim" onClick={() => setMenuOpen(false)} />}
        <nav className={`sidebar${menuOpen ? " open" : ""}`} aria-label="Main">
          <Link to="/" className="nav-home" title={narrow ? "Home" : undefined}><Icon name="home" /><span className="nav-text">Home</span></Link>
          <Link to="/tasks" className="nav-home" title={narrow ? "My tasks" : undefined}><Icon name="tasks" /><span className="nav-text">My tasks</span>
            {tasks.length > 0 && <span className="nav-count nav-text">{tasks.length}</span>}</Link>
          <div className="nav-rule" />
          {groups.map((g) => (
            <div key={g.id} className={`nav-group${g.id === activeGroup ? " active" : ""}`}>
              <button className="nav-group-head" aria-expanded={open === g.id} aria-controls={`nav-${g.id}`} title={narrow ? g.label : undefined}
                      onClick={() => { if (narrow && !menuOpen) { setWidth(false); setOpen(g.id); } else setOpen(open === g.id ? null : g.id); }}>
                <Icon name={g.icon} /><span className="nav-text">{g.label}</span><Icon name="chevron" size={14} className="nav-arrow" />
              </button>
              {g.sections
                ? <div id={`nav-${g.id}`} className="nav-items" hidden={open !== g.id}>
                    {g.sections.map((sec) => {
                      const head = `nav-${g.id}-${sec.label.replace(/\W+/g, "-")}`, shut = g.folds === true && folded.includes(sec.label), current = sec.items.find((i) => here(i.to));
                      return <div key={sec.label} className="nav-section">
                        {g.folds ? <button type="button" className="nav-section-head nav-fold" id={head} aria-expanded={!shut} aria-controls={`${head}-list`} onClick={() => fold(sec.label)}>{sec.label}<Icon name="chevron" size={12} className="nav-arrow" /></button>
                          : <div className="nav-section-head" id={head}>{sec.label}</div>}
                        <ul id={`${head}-list`} aria-labelledby={head} hidden={shut && !current}>
                          {(shut && current ? [current] : sec.items).map((i) => <li key={i.to}><Link to={i.to} title={i.title} aria-current={here(i.to)}>{i.label}</Link></li>)}
                        </ul>
                      </div>;
                    })}
                  </div>
                : <ul id={`nav-${g.id}`} className="nav-items" hidden={open !== g.id}>
                    {g.items.map((i) => <li key={i.to}><Link to={i.to}>{i.label}</Link></li>)}
                  </ul>}
            </div>
          ))}
          <button type="button" className="nav-width" onClick={() => setWidth(!narrow)} aria-pressed={narrow} title={narrow ? "Show the menu names" : "Show icons only"}>
            <Icon name={narrow ? "expand" : "collapse"} /><span className="nav-text">Show icons only</span></button>
        </nav>
        <main id="main" className="page" tabIndex={-1} ref={main}>
          {trail.length > 1 && <nav className="crumbs" aria-label="Breadcrumb"><ol>{trail.map((c, i) => (
            <li key={`${i}-${c.label}`}>{c.to && i < trail.length - 1 ? <Link to={c.to}>{c.label}</Link>
              : <span aria-current={i === trail.length - 1 ? "page" : undefined}>{c.label}</span>}</li>))}</ol></nav>}
          <PageInfoContext.Provider value={tell}>{children}</PageInfoContext.Provider>
        </main>
      </div>
    </div>
  );
}

const initials = (name: string) => { const p = name.split(/[\s,]+/).filter(Boolean); return ((p[0]?.[0] ?? "") + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase(); };

/** Home, the module, the screen, and on a record its number. A page can give its own levels. */
function crumbsFor(path: string, info: PageInfo | null, place: ReturnType<typeof placeOf>, groups: Group[]): Crumb[] {
  const home = { label: "Home", to: "/" };
  if (path === "/" || !info) return [home];
  const name = info.title.split(" ")[0];
  const last = { label: /\d/.test(name) ? name : info.title };
  if (info.crumbs) return [home, ...info.crumbs, last];
  if (place) {
    const module = { label: place.module.name, to: place.module.groups[0].screens[0].to };
    return place.isScreen ? [home, module, { label: place.screen.label }] : [home, module, { label: place.screen.label, to: place.screen.to }, last];
  }
  const group = groups.find((g) => !g.sections && g.items.some((i) => path.startsWith(i.to)));
  const module = groups.find((g) => g.sections && path.startsWith(`/modules/${g.id}`));
  if (module && module.label !== info.title) return [home, { label: module.label }, last];
  return [home, ...(group && group.items.length > 1 ? [{ label: group.label }] : []), last];
}

function Count({ n, urgent }: { n: number; urgent?: boolean }) {
  return <span className={`count${urgent ? " urgent" : ""}`} aria-hidden="true">{n > 99 ? "99+" : n}</span>;
}

/** A button with a small panel. Escape, a click elsewhere or following a link closes it. */
function Popover({ label, face, className, children }: { label: string; face: React.ReactNode; className?: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const { path } = useRouter();
  useEffect(() => { setOpen(false); }, [path]);
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); box.current?.querySelector("button")?.focus(); } };
    document.addEventListener("pointerdown", away); document.addEventListener("keydown", key);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", key); };
  }, [open]);
  return (
    <div className="pop" ref={box}>
      <button type="button" className={`tb-btn ${className ?? ""}`} aria-expanded={open} title={label} onClick={() => setOpen((v) => !v)}><span className="sr-only">{label}</span>{face}</button>
      {open && <div className="pop-panel">{children}</div>}
    </div>
  );
}

/** Tasks that are overdue, due within a week or returned. They are worked out from the open tasks, so a reminder goes away
 *  when its task is done, never by being clicked away. */
function Reminders() {
  const { reminders, failed } = useTasks();
  const { me } = useSession();
  const late = reminders.some((t) => t.overdue);
  return (
    <Popover label={`Reminders: ${reminders.length}`} className="bell" face={<><Icon name="bell" />{reminders.length > 0 && <Count n={reminders.length} urgent={late} />}</>}>
      <div className="pop-head"><strong>Reminders</strong><span className="hint">Overdue, due within 7 days, or returned to you</span></div>
      {failed ? <p className="pop-empty">Your reminders could not be loaded.</p>
        : reminders.length === 0 ? <p className="pop-empty">Nothing is overdue or due this week.</p>
        : <ul className="pop-list">{reminders.slice(0, 8).map((t) => <li key={t.id}><Link to={t.to}>{t.text}</Link><TaskWhen task={t} zone={me.tenant.time_zone} /></li>)}</ul>}
      <Link to="/tasks" className="pop-link pop-all">See all my tasks</Link>
    </Popover>
  );
}

export function TaskWhen({ task, zone }: { task: Task; zone: string }) {
  if (task.group === "returned") return <span className="when returned"><Icon name="returned" size={14} />{task.hint ?? "returned to you"}</span>;
  if (!task.due) return null;
  return <span className={`when${task.overdue ? " late" : ""}`}><Icon name={task.overdue ? "alert" : "clock"} size={14} />{dueText(task.due, zone)}</span>;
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
