// Home: the figures of the areas the person works in, what waits for them and what needs attention, then where to go. What is shown follows
// from the person's permissions; every figure is counted by the server from the records and opens the records behind it.
import type React from "react";
import type { DocumentRow, DocumentSummary, Overview } from "../api/types";
import { currentStatus } from "../components/QuickFind";
import { TaskWhen, allowed } from "../components/Shell";
import { Icon, type IconName } from "../components/icons";
import { Chip, ErrorBanner, Loading, PageHeader } from "../components/ui";
import { daysUntil, dueText, formatDate } from "../lib/dates";
import { docStatus } from "../lib/docStatus";
import { menuFor } from "../lib/modules";
import { Link } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { areaOf, useTasks, type Task } from "../lib/tasks";
import { useApi } from "../lib/useApi";
import { Areas, NeedsAttention } from "./Overview";

const SHOWN = 8;
const MODULE_ICON: Record<string, IconName> = { documents: "documents", quality: "quality", warehouse: "warehouse", production: "production",
  engineering: "engineering", analytics: "analytics", training: "training" };

export function Home() {
  const { me } = useSession();
  const can = useCan();
  const on = (code: string) => me.modules.some((m) => m.code === code);
  const docs = on("documents") && can("docs.read");
  const overview = useApi<Overview>(me.modules.length > 0 ? "/api/v1/overview" : null);
  const documents = useApi<DocumentSummary>(docs ? "/api/v1/documents/summary" : null);
  const links = [
    { to: "/admin/people", label: "People", perm: "users.read" },
    { to: "/admin/modules", label: "Module switches", perm: "modules.manage" },
    { to: "/audit", label: "Audit trail", perm: "audit.read" },
    { to: "/admin/settings", label: "Security settings", perm: "settings.manage" },
  ].filter((l) => can(l.perm));
  // Only what the person may do, the most specific first.
  const actions = ([
    [on("documents") && can("docs.author"), "/modules/documents?new=1", "Create a document", "plus"],
    [on("quality") && can("deviation.report"), "/modules/quality?new=1", "Report a deviation", "alert"],
    [on("documents") && can("logbook.enter"), "/modules/documents/logbooks", "Open a logbook", "pencil"],
    [on("training"), "/modules/training", "My training", "training"],
    [on("training") && can("training.read"), "/modules/training/overview", "Training overview", "tasks"],
    [on("analytics") && can("analytics.read"), "/modules/analytics", "Dashboards", "analytics"],
    [docs, "/modules/documents", "Browse documents", "documents"],
  ] as [boolean, string, string, IconName][]).filter(([ok]) => ok).slice(0, 5);
  // Only modules with a screen this person may open: a tile never leads to a closed door.
  const menu = menuFor(new Set(me.modules.map((m) => m.code)), (s) => allowed(s, can));
  const open = me.modules.filter((m) => menu.some((x) => x.code === m.code));
  const figures = overview.data && typeof overview.data === "object" && Object.keys(overview.data).length > 0 ? overview.data : undefined;
  return (
    <>
      <PageHeader title={`Welcome, ${me.user.full_name.split(" ")[0]}`} intro={me.tenant.name} />
      {me.modules.length > 0 && actions.length > 0 && <div className="quick" role="group" aria-label="Quick actions">
        {actions.map(([, to, label, icon]) => <Link key={to + label} to={to} className="btn btn-secondary"><Icon name={icon} size={18} />{label}</Link>)}</div>}
      {me.modules.length > 0 && <div className={docs || figures ? "home-grid" : ""}>
        <WaitingForYou />
        {(docs || figures) && <div className="home-side">{figures && <NeedsAttention data={figures} documents={docs ? documents : undefined} />}{docs && !figures && <DocumentNews />}</div>}
      </div>}
      {me.modules.length > 0 && <Areas overview={overview} docs={docs} />}
      {docs && figures && <DocumentNews />}
      <section aria-label="Modules">
        {me.modules.length > 0 && <h2>Modules</h2>}
        <div className="tiles module-tiles">
          {me.modules.length === 0
            ? <div className="tile"><h2>No modules switched on yet</h2><p>A company administrator switches modules on once they are validated for your company.</p></div>
            : open.map((m) => <Link key={m.code} to={`/modules/${m.code}`} className="tile module-tile"><Icon name={MODULE_ICON[m.code] ?? "documents"} /><h3>{m.name}</h3></Link>)}
        </div>
      </section>
      {links.length > 0 && <section><h2>Quick links</h2><ul className="plain link-row">{links.map((l) => <li key={l.to}><Link to={l.to}>{l.label}</Link></li>)}</ul></section>}
      <p className="hint"><Link to="/profile/password">Change your password</Link> · <Link to="/profile/company-account">Company account</Link></p>
    </>
  );
}

export function TaskItem({ task, zone }: { task: Task; zone: string }) {
  const area = areaOf(task);
  return (
    <li className={task.overdue ? "late" : undefined}>
      <div><Link to={task.to}>{task.text}</Link>{task.hint && task.group !== "returned" && <span className="hint"> {task.hint}</span>}
        {area && <span className="task-area">{area.module}{area.screen !== area.module && ` · ${area.screen}`}</span>}</div>
      <TaskWhen task={task} zone={zone} />
    </li>
  );
}

function WaitingForYou() {
  const { me } = useSession();
  const { tasks, loaded, failed } = useTasks();
  if (failed) return <section className="card"><h2>Waiting for you</h2><p className="hint">Your tasks could not be loaded. Reload the page to try again.</p></section>;
  if (!loaded) return <section className="card"><h2>Waiting for you</h2><Loading /></section>;
  if (tasks.length === 0) return <section className="card"><h2>Waiting for you</h2><p className="all-done"><Icon name="check" />Nothing is waiting for you.</p></section>;
  const late = tasks.filter((t) => t.overdue).length;
  return (
    <section className="card">
      <div className="card-head"><h2>Waiting for you ({tasks.length})</h2>{late > 0 && <Chip tone="bad">{late} overdue</Chip>}</div>
      <ul className="plain task-list">{tasks.slice(0, SHOWN).map((t) => <TaskItem key={`${t.group}-${t.id}`} task={t} zone={me.tenant.time_zone} />)}</ul>
      {tasks.length > SHOWN && <p className="card-more"><Link to="/tasks">See all {tasks.length} tasks</Link></p>}
    </section>
  );
}

export function Figure({ to, label, value, note, mark }: { to: string; label: string; value: number | string; note?: string; mark?: React.ReactNode }) {
  return <Link to={to} className="figure"><span className="figure-label">{label}</span><span className="figure-value">{value}</span>
    {mark}{note && <span className="hint">{note}</span>}</Link>;
}

export function DocumentFigures() {
  const s = useApi<DocumentSummary>("/api/v1/documents/summary");
  if (s.error) return <ErrorBanner error={s.error} />;
  const d = s.data;
  if (!d) return <div className="figures" aria-hidden="true">{[1, 2, 3, 4].map((n) => <div key={n} className="figure bone-box" />)}</div>;
  if (typeof d.total !== "number") return null;
  const open = d.draft + d.in_review + d.in_approval + d.approved + d.released;
  const parts = ([["draft", d.draft], ["in review", d.in_review], ["in approval", d.in_approval], ["awaiting release", d.approved], ["scheduled", d.released]] as [string, number][])
    .filter(([, n]) => n > 0).map(([w, n]) => `${n} ${w}`);
  return (
    <section className="figures" aria-label="Controlled documents">
      <Figure to="/modules/documents?state=effective" label="Effective documents" value={d.effective} note={`of ${d.total} controlled documents`} />
      <Figure to="/modules/documents?state=in_progress" label="Versions in progress" value={open} note={parts.join(", ") || "none open"} />
      <Figure to="/modules/documents?state=overdue&sort=review" label="Periodic review overdue" value={d.review_overdue}
              mark={d.review_overdue > 0 ? <Chip tone="bad">needs action</Chip> : <Chip tone="good">none overdue</Chip>} />
      <Figure to="/modules/documents?due=1&sort=review" label="Review due within 30 days" value={d.review_soon}
              mark={d.review_soon > 0 ? <Chip tone="warn">coming up</Chip> : undefined} note={d.review_soon > 0 ? undefined : "nothing coming up"} />
    </section>
  );
}

function DocumentNews() {
  const { me } = useSession();
  const zone = me.tenant.time_zone;
  const news = useApi<DocumentRow[]>("/api/v1/documents?state=effective&sort=effective&descending=true&limit=5");
  const reviews = useApi<DocumentRow[]>("/api/v1/documents?due_only=true&sort=review&limit=5");
  const changed = useApi<DocumentRow[]>("/api/v1/documents?state=in_progress&sort=changed&descending=true&limit=5");
  const rows = (x: DocumentRow[] | undefined) => (Array.isArray(x) ? x : []);
  const list = (title: string, api: { data?: DocumentRow[]; error?: Error }, side: (d: DocumentRow) => React.ReactNode, none: string) => (
    <div><h3>{title}</h3>{api.error ? <p className="hint">Could not be loaded.</p> : !api.data ? <Loading />
      : rows(api.data).length === 0 ? <p className="hint">{none}</p>
      : <ul className="plain doc-list">{rows(api.data).map((d) => <li key={d.id}><Link to={`/documents/${d.id}`}><strong>{d.number}</strong> {d.title}</Link>{side(d)}</li>)}</ul>}</div>);
  return (
    <section className="card doc-news">
      <h2>Documents</h2>
      {list("Periodic review", reviews, (d) => d.review_due && <span className={`when${daysUntil(d.review_due, zone) < 0 ? " late" : ""}`}>{dueText(d.review_due, zone)}</span>, "No review is due within 30 days.")}
      {list("In progress", changed, (d) => { const st = docStatus(d.open_status ?? currentStatus(d)); return <Chip tone={st.tone} icon={st.icon}>{st.text}</Chip>; }, "No version is being written or approved.")}
      {list("Latest to become effective", news, (d) => <span className="when">{formatDate(d.effective_at, zone)}</span>, "No document is effective yet.")}
    </section>
  );
}
