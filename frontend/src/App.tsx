import { useCallback, useEffect, useState } from "react";
import { ApiError, api, onSignedOut } from "./api/client";
import type { Me, Stage } from "./api/types";
import { Shell } from "./components/Shell";
import { Banner, Empty, Loading, PageHeader } from "./components/ui";
import { Link, Router, pathOnly, useRouter } from "./lib/router";
import { useApi } from "./lib/useApi";
import { SessionContext, useCan, useSession } from "./lib/session";
import { People } from "./pages/People";
import { Departments, DocumentLayout, ModuleSwitches, NumberingPage, Roles, SecuritySettings, SupportAccess } from "./pages/admin";
import { AuditTrail } from "./pages/Audit";
import { CALLBACK_PATH, CompanyAccount, SsoSettingsPage, finishSso } from "./pages/sso";
import { ChangePassword, MfaEnrol, MfaVerify, SignIn } from "./pages/auth";
import { DocumentPage, Documents } from "./pages/Documents";
import { LogbookPage, LogbookTemplates, Logbooks } from "./pages/Logbooks";
import { Curricula, MyTraining, TrainingAssignment, TrainingMatrix } from "./pages/Training";
import { EffectivenessChecks, Qualifications, Visitors } from "./pages/Personnel";
import { PaperPage } from "./pages/PaperPages";
import { Capas, DeviationPage, Deviations } from "./pages/Quality";
import { QualityList, QualityRecord } from "./pages/QualityRecords";
import { SPECS, type Rec } from "./pages/qualitySpecs";
import { STREAM_C } from "./pages/streamCSpecs";
import { CheckPack, ProcessTrends } from "./pages/StreamCPages";
import { ENG } from "./pages/engSpecs";
import { Reliability } from "./pages/EngPages";
import { DASHBOARD_LIST, DashboardPage, KpiCatalogue, KpiDetail } from "./pages/Analytics";
import { Integrations } from "./pages/Integrations";
import { VAL } from "./pages/valSpecs";
import { ValidationRun } from "./pages/ValidationRun";
import { GOV } from "./pages/govSpecs";

export function App() {
  return <Router><Session /></Router>;
}

// Back from the company's directory: taken once, before anything renders, because the code works only once.
const ssoReturn = window.location.pathname === CALLBACK_PATH ? finishSso(window.location.search) : null;
// The code leaves the address bar and the history at once.
if (ssoReturn) { ssoReturn.catch(() => undefined); window.history.replaceState(null, "", "/"); }

function Session() {
  const [me, setMe] = useState<Me | null>(null);
  const [state, setState] = useState<"loading" | "signed-out" | "ready">("loading");
  const [notice, setNotice] = useState<string | undefined>();
  const [linkProblem, setLinkProblem] = useState<string | undefined>();
  const { navigate } = useRouter();

  const load = useCallback(async () => {
    try {
      const m = await api.get<Me>("/api/v1/auth/me");
      setMe(m);
      setState("ready");
    } catch (e) {
      setMe(null);
      setState("signed-out");
      if (e instanceof ApiError && e.code === "session_expired") setNotice("Your session ended. Sign in again.");
    }
  }, []);

  useEffect(() => {
    if (!ssoReturn) { void load(); return; }
    ssoReturn.then(async (out) => { if (out.linked) navigate("/profile/company-account?linked=1"); await load(); },
      async (e: ApiError) => { await load(); setNotice(e.message); setLinkProblem(e.message); });
  }, [load]);
  useEffect(() => onSignedOut((e) => {
    setMe(null);
    setState("signed-out");
    setNotice(e.code === "session_expired" ? "Your session ended. Sign in again." : undefined);
  }), []);

  const onStage = (_s: Stage) => { setNotice(undefined); setLinkProblem(undefined); void load(); };
  const signOut = async () => {
    try { await api.post("/api/v1/auth/sign-out"); } finally { setMe(null); setState("signed-out"); }
  };

  if (state === "loading") return <Loading />;
  if (state === "signed-out" || !me) return <SignIn onStage={onStage} notice={notice} />;
  if (me.stage === "mfa_enrol") return <MfaEnrol onStage={onStage} />;
  if (me.stage === "mfa") return <MfaVerify onStage={onStage} />;
  if (me.stage === "change_password") return <ChangePassword onStage={onStage} forced />;
  return (
    <SessionContext.Provider value={{ me, reload: load, signOut }}>
      <Shell>{linkProblem && <Banner tone="warning">{linkProblem}</Banner>}<Pages /></Shell>
    </SessionContext.Provider>
  );
}

function Pages() {
  const { path: full } = useRouter();
  const path = pathOnly(full);
  const can = useCan();
  const { me } = useSession();
  if (path === "/") return <Home />;
  if (me.modules.some((m) => m.code === "analytics") && can("analytics.read")) {
    if (path === "/modules/analytics" || path === "/modules/analytics/executive") return <DashboardPage key="executive" code="executive" />;
    if (path === "/modules/analytics/kpis") return <KpiCatalogue />;
    if (path === "/modules/analytics/integrations") return <Integrations />;
    const dash = path.startsWith("/modules/analytics/") ? path.split("/")[3] : "";
    if (DASHBOARD_LIST.some(([c]) => c === dash)) return <DashboardPage key={dash} code={dash} />;
    if (path.startsWith("/analytics/kpis/")) return <KpiDetail key={full} id={path.split("/")[3]} />;
    const parts = path.split("/");
    if (parts[1] === "modules" && parts[2] === "analytics" && GOV[parts[3]]) return <QualityList key={parts[3]} kind={parts[3]} specs={GOV} />;
    if (parts[1] === "governance" && GOV[parts[2]] && parts[3]) return <QualityRecord key={path} kind={parts[2]} id={parts[3]} specs={GOV} />;
    if (parts[1] === "modules" && parts[2] === "analytics" && VAL[parts[3]]) return <QualityList key={parts[3]} kind={parts[3]} specs={VAL} />;
    if (parts[1] === "validation" && parts[2] === "runs" && parts[3]) return <ValidationRun key={path} id={parts[3]} />;
    if (parts[1] === "validation" && VAL[parts[2]] && parts[3]) return <QualityRecord key={path} kind={parts[2]} id={parts[3]} specs={VAL} />;
  }
  if (path === "/admin/people" && can("users.read")) return <People />;
  if (path === "/admin/roles" && can("users.read")) return <Roles />;
  if (path === "/admin/departments") return <Departments />;
  if (path === "/admin/settings" && can("settings.manage")) return <SecuritySettings />;
  if (path === "/admin/modules" && can("modules.manage")) return <ModuleSwitches />;
  if (path === "/admin/numbering" && can("numbering.manage")) return <NumberingPage />;
  if (path === "/admin/support" && can("support.grant")) return <SupportAccess />;
  if (path === "/admin/layout" && can("settings.manage") && me.modules.some((m) => m.code === "documents")) return <DocumentLayout />;
  if (path === "/audit" && can("audit.read")) return <AuditTrail />;
  if (path === "/admin/sso" && can("settings.manage")) return <SsoSettingsPage />;
  if (path === "/profile/company-account") return <CompanyAccount justLinked={full.includes("linked=1")} />;
  if (path === "/profile/password") return <ChangePassword forced={false} onStage={() => window.history.back()} />;
  const docsOn = me.modules.some((m) => m.code === "documents");
  if (docsOn && path === "/modules/documents") return <Documents key={full} initialGroup={new URLSearchParams(full.split("?")[1] ?? "").get("group") ?? undefined} />;
  if (docsOn && path === "/modules/documents/logbooks") return <Logbooks />;
  if (docsOn && path === "/modules/documents/templates") return <LogbookTemplates />;
  if (docsOn && path.startsWith("/documents/")) return <DocumentPage key={path} id={path.split("/")[2]} />;
  if (docsOn && path.startsWith("/paper-pages/")) return <PaperPage key={path} id={path.split("/")[2]} />;
  if (docsOn && path.startsWith("/logbooks/")) return <LogbookPage key={path} id={path.split("/")[2]} />;
  const qualityOn = me.modules.some((m) => m.code === "quality");
  if (qualityOn && path === "/modules/quality" && (can("deviation.report") || can("quality.read"))) return <Deviations />;
  if (qualityOn && path === "/modules/quality/capas") return <Capas />;
  const qKind = path.split("/")[path.startsWith("/quality/") ? 2 : 3];
  if (qualityOn && path === `/modules/quality/${qKind}` && SPECS[qKind]) return <QualityList key={qKind} kind={qKind} />;
  if (qualityOn && path.startsWith("/quality/") && SPECS[qKind]) return <QualityRecord key={path} kind={qKind} id={path.split("/")[3]} />;
  if (path === "/modules/production/trends" && me.modules.some((m) => m.code === "production")) return <ProcessTrends />;
  if (path === "/modules/warehouse/verify" && me.modules.some((m) => m.code === "warehouse")) return <CheckPack />;
  if (path === "/modules/engineering/reliability" && me.modules.some((m) => m.code === "engineering")) return <Reliability />;
  for (const [mod, first, specs] of [["warehouse", "lots", STREAM_C], ["production", "batches", STREAM_C], ["engineering", "assets", ENG]] as const) {
    if (!me.modules.some((m) => m.code === mod)) continue;
    const parts = path.split("/");
    if (path === `/modules/${mod}`) return <QualityList key={first} kind={first} specs={specs} />;
    if (parts[1] === "modules" && parts[2] === mod && specs[parts[3]]?.base?.page === `/${mod}`)
      return <QualityList key={parts[3]} kind={parts[3]} specs={specs} />;
    if (parts[1] === mod && specs[parts[2]]?.base?.page === `/${mod}` && parts[3])
      return <QualityRecord key={path} kind={parts[2]} id={parts[3]} specs={specs} />;
  }
  if (qualityOn && path.startsWith("/deviations/")) return <DeviationPage key={path} id={path.split("/")[2]} />;
  const trainingOn = me.modules.some((m) => m.code === "training");
  if (trainingOn && path === "/modules/training") return <MyTraining />;
  if (trainingOn && path === "/modules/training/curricula" && can("training.read")) return <Curricula />;
  if (trainingOn && path === "/modules/training/matrix" && can("training.read")) return <TrainingMatrix />;
  if (trainingOn && path === "/modules/training/qualifications" && can("training.read")) return <Qualifications />;
  if (trainingOn && path === "/modules/training/effectiveness" && can("training.read")) return <EffectivenessChecks />;
  if (trainingOn && path === "/modules/training/visitors" && can("visitors.manage")) return <Visitors />;
  if (trainingOn && path.startsWith("/training/")) return <TrainingAssignment key={path} id={path.split("/")[2]} />;
  if (path.startsWith("/modules/")) return <ModulePending code={path.split("/")[2]} />;
  return <Empty title="Page not found">This page does not exist or you do not have permission to see it. <Link to="/">Go home</Link></Empty>;
}

type Q = { id: string; number: string; title?: string; product?: string; name?: string; status: string; batch?: string };

const Q_TASKS: [keyof Tasks, string, string][] = [
  ["changes_to_assess", "changes", "Assess change"], ["changes_to_decide", "changes", "Decide on change"],
  ["complaints_to_handle", "complaints", "Handle complaint"], ["complaints_to_approve", "complaints", "Approve complaint"],
  ["returns_to_decide", "returns", "Decide on returned product"], ["recalls_to_decide", "recalls", "Decide on recall"],
  ["suppliers_to_review", "suppliers", "Approve or review supplier"], ["reviews_to_approve", "reviews", "Approve management review"],
];

type Tasks = {
  documents_to_sign: { version_id: string; document_id: string; number: string; title: string; version_no: number; status: string }[];
  drafts: { version_id: string; document_id: string; number: string; title: string; version_no: number }[];
  templates_to_approve: { id: string; code: string; version_no: number; name: string }[];
  entries_to_verify: { id: string; seq_no: number; logbook_id: string; logbook_number: string; title: string; entered_by_name: string }[];
  copies_to_retrieve: { id: string; document_id: string; number: string; version_no: number; copy_no: number; holder: string }[];
  training: { id: string; number: string; title: string; version_no: number; due_date: string; overdue: boolean }[];
  pages_to_check?: { id: string; book_ref: string; page_no: number; logbook_number: string; title: string; transcribed_by_name: string }[];
  pages_to_transcribe?: { id: string; book_ref: string; page_no: number; logbook_number: string; title: string; returned_reason: string | null }[];
  deviations_to_triage?: { id: string; number: string; title: string; reported_by_name: string }[];
  investigations?: { id: string; number: string; title: string; due_date: string; overdue: boolean }[];
  deviations_to_approve?: { id: string; number: string; title: string; investigator_name: string }[];
  capas_to_do?: { id: string; number: string; action: string; due_date: string; overdue: boolean }[];
  capas_to_verify?: { id: string; number: string; action: string; effectiveness_due: string }[];
  changes_to_assess?: Q[]; changes_to_decide?: Q[]; complaints_to_handle?: Q[]; complaints_to_approve?: Q[];
  returns_to_decide?: Q[]; recalls_to_decide?: Q[]; suppliers_to_review?: Q[]; reviews_to_approve?: Q[];
  findings_to_answer?: { id: string; seq: number; description: string; due_date: string; audit_id: string; audit_number: string; overdue: boolean }[];
  qualifications_expiring: { id: string; code: string; type_name: string; valid_until: string; expired: boolean }[];
  effectiveness_checks: { id: string; full_name: string; number: string; version_no: number; due_date: string }[];
  visitors_on_site: { id: string; visitor_name: string; organisation: string; host_name: string }[];
  total: number;
};

const STEP: Record<string, string> = { in_review: "to review", in_approval: "to approve", approved: "to release" };

// Warehouse, production and laboratory tasks: [task key, where it opens, what it says].
const C_TASKS: [string, (r: Rec) => string, (r: Rec) => string][] = [
  ["lots_to_release", (r) => `/warehouse/lots/${r.id}`, (r) => `Decide on lot ${r.number} ${r.material_name}`],
  ["movements_to_witness", (r) => `/warehouse/lots/${r.lot_id}`, (r) => `Witness the ${String(r.kind).replace(/_/g, " ")} of ${r.material_name}, lot ${r.lot_number}, by ${r.by_name}`],
  ["counts_to_resolve", (r) => `/warehouse/lots/${r.lot_id}`, (r) => `Resolve the count difference of ${Number(r.difference)} on lot ${r.lot_number}`],
  ["mbrs_to_approve", (r) => `/production/mbrs/${r.id}`, (r) => `Approve master batch record ${r.number} ${r.product}`],
  ["specs_to_approve", (r) => `/production/specs/${r.id}`, (r) => `Approve specification ${r.number} ${r.subject}`],
  ["batches_to_release", (r) => `/production/batches/${r.id}`, (r) => `Release batch ${r.number} ${r.product}`],
  ["samples_to_review", (r) => `/production/samples/${r.id}`, (r) => `Review the results of sample ${r.number} (${r.source_ref})`],
  ["oos_to_investigate", (r) => `/production/oos/${r.id}`, (r) => `Investigate ${r.number}: ${r.test_key} on ${r.sample_number}`],
  ["oos_to_approve", (r) => `/production/oos/${r.id}`, (r) => `Approve the outcome of ${r.number}`],
  ["methods_to_approve", (r) => `/production/methods/${r.id}`, (r) => `Approve method ${r.number} ${r.title}`],
  ["methods_to_review", (r) => `/production/methods/${r.id}`, (r) => `Review method ${r.number}: review was due ${r.review_due}`],
  ["studies_to_approve", (r) => `/production/studies/${r.id}`, (r) => `Approve stability protocol ${r.number} ${r.product} ${r.batch_ref}`],
  ["pulls_due", (r) => `/production/studies/${r.study_id}`, (r) => `Pull month ${r.month} of ${r.study_number} ${r.product}, due ${r.due_date}${r.overdue ? " (overdue)" : ""}`],
  ["oot_to_assess", (r) => `/production/oot/${r.id}`, (r) => `Assess ${r.number}: ${r.subject}`],
  ["oot_to_close", (r) => `/production/oot/${r.id}`, (r) => `Close ${r.number}: ${r.subject}`],
  ["calibrations_due", (r) => `/engineering/assets/${r.id}`, (r) => `Calibrate ${r.number} ${r.name}${r.due ? `, due ${r.due}` : ": never calibrated"}`],
  ["calibrations_to_review", (r) => `/engineering/calibrations/${r.id}`, (r) => `Review calibration ${r.number} of ${r.asset_number} by ${r.performed_by_name}`],
  ["qualifications_to_approve", (r) => `/engineering/qualifications/${r.id}`, (r) => `Approve ${String(r.stage).toUpperCase()} ${r.number} of ${r.asset_number}`],
  ["requalification_due", (r) => `/engineering/assets/${r.id}`, (r) => `Qualify ${r.number} ${r.name}: ${String(r.state).replace(/_/g, " ")}`],
  ["pm_due", (r) => `/engineering/assets/${r.asset_id}`, (r) => `Raise maintenance for ${r.asset_number}: ${r.task}, due ${r.next_due}`],
  ["work_to_do", (r) => `/engineering/work_orders/${r.id}`, (r) => `${r.status === "open" ? "Start" : "Finish"} ${r.number} on ${r.asset_number}: ${r.description}`],
  ["work_to_verify", (r) => `/engineering/work_orders/${r.id}`, (r) => `Verify ${r.number} on ${r.asset_number}`],
  ["monitoring_due", (r) => `/engineering/points/${r.id}`, (r) => `Take the reading at ${r.number}, ${r.name}`],
  ["excursions_to_assess", (r) => `/engineering/points/${r.id}`, (r) => `Assess the ${r.level} excursion at ${r.number}: ${Number(r.value)} ${r.unit}`],
  ["excursions_to_close", (r) => `/engineering/points/${r.id}`, (r) => `Close the excursion at ${r.number}`],
  ["cleanings_to_check", (r) => `/engineering/cleanings/${r.id}`, (r) => `Check cleaning ${r.number} of ${r.asset_number} by ${r.done_by_name}`],
  ["governance_to_approve", (r) => `/governance/systems/${r.id}`, (r) => `Approve the ${r.what} of ${r.number} ${r.name} by ${r.by_name}`],
  ["models_to_approve", (r) => `/governance/models/${r.id}`, (r) => `Approve model ${r.number} ${r.name} for use`],
  ["drift_alerts", (r) => `/governance/models/${r.id}`, (r) => `Close the drift alert on ${r.number}: ${r.metric} ${Number(r.value)}`],
  ["at_reviews_due", (r) => `/governance/systems/${r.id}`, (r) => `Review the audit trail of ${r.number} ${r.name}, due ${r.due_date}${r.overdue ? " (overdue)" : ""}`],
  ["periodic_reviews_due", (r) => `/governance/systems/${r.id}`, (r) => `Periodic review of ${r.number} ${r.name}, due ${r.next_review}`],
  ["model_monitoring_due", (r) => `/governance/models/${r.id}`, (r) => `Record this month's monitoring of ${r.number} ${r.name}`],
  ["protocols_to_approve", (r) => `/validation/protocols/${r.id}`, (r) => `Approve protocol ${r.number} ${r.title} for execution`],
  ["test_deviations_to_close", (r) => `/validation/test_deviations/${r.id}`, (r) => `Close test deviation ${r.number}: ${r.description}`],
  ["runs_in_progress", (r) => `/validation/runs/${r.id}`, (r) => `Finish ${r.number}: ${r.title}`],
  ["waste_to_close", (r) => `/engineering/waste/${r.id}`, (r) => `Record the certificate for ${r.number} ${r.description}`],
];

function WaitingForYou() {
  const tasks = useApi<Tasks>("/api/v1/tasks");
  if (!tasks.data) return null;
  const t = tasks.data;
  if (t.total === 0) return <section className="card"><h2>Waiting for you</h2><p className="hint">Nothing is waiting for you.</p></section>;
  return (
    <section className="card">
      <h2>Waiting for you ({t.total})</h2>
      <ul className="plain task-list">
        {t.training.map((a) => <li key={a.id}><Link to={`/training/${a.id}`}>Training: {a.number} {a.title} v{a.version_no}</Link>
          <span className="hint"> due {a.due_date}</span>{a.overdue && <span className="chip chip-bad">overdue</span>}</li>)}
        {t.documents_to_sign.map((d) => <li key={d.version_id}><Link to={`/documents/${d.document_id}`}>{d.number} {d.title} v{d.version_no}</Link>
          <span className="hint"> {STEP[d.status]}</span></li>)}
        {t.entries_to_verify.map((e) => <li key={e.id}><Link to={`/logbooks/${e.logbook_id}`}>Verify entry {e.seq_no} in {e.logbook_number} {e.title}</Link>
          <span className="hint"> by {e.entered_by_name}</span></li>)}
        {Q_TASKS.flatMap(([key, kind, label]) => ((t[key] as Q[] | undefined) ?? []).map((r) => (
          <li key={`${kind}-${r.id}`}><Link to={`/quality/${kind}/${r.id}`}>{label} {r.number} {r.title ?? r.product ?? r.name ?? ""}</Link></li>)))}
        {C_TASKS.flatMap(([key, href, label]) => (((t as unknown as Record<string, Rec[] | undefined>)[key]) ?? []).map((r) => (
          <li key={`${key}-${r.id}`}><Link to={href(r)}>{label(r)}</Link></li>)))}
        {(t.findings_to_answer ?? []).map((f) => <li key={f.id}><Link to={`/quality/audits/${f.audit_id}`}>Answer finding {f.seq} of {f.audit_number}</Link>
          <span className="hint"> due {f.due_date}</span>{f.overdue && <span className="chip chip-bad">overdue</span>}</li>)}
        {(t.deviations_to_triage ?? []).map((d) => <li key={d.id}><Link to={`/deviations/${d.id}`}>Classify {d.number} {d.title}</Link>
          <span className="hint"> reported by {d.reported_by_name}</span></li>)}
        {(t.investigations ?? []).map((d) => <li key={d.id}><Link to={`/deviations/${d.id}`}>Investigate {d.number} {d.title}</Link>
          <span className="hint"> due {d.due_date}</span>{d.overdue && <span className="chip chip-bad">overdue</span>}</li>)}
        {(t.deviations_to_approve ?? []).map((d) => <li key={d.id}><Link to={`/deviations/${d.id}`}>Approve the investigation of {d.number} {d.title}</Link>
          <span className="hint"> by {d.investigator_name}</span></li>)}
        {(t.capas_to_do ?? []).map((c) => <li key={c.id}><Link to="/modules/quality/capas">Do {c.number}: {c.action}</Link>
          <span className="hint"> due {c.due_date}</span>{c.overdue && <span className="chip chip-bad">overdue</span>}</li>)}
        {(t.capas_to_verify ?? []).map((c) => <li key={c.id}><Link to="/modules/quality/capas">Check whether {c.number} worked</Link>
          <span className="hint"> check due {c.effectiveness_due}</span></li>)}
        {(t.pages_to_check ?? []).map((p) => <li key={p.id}><Link to={`/paper-pages/${p.id}`}>Check paper page {p.book_ref ? `${p.book_ref} ` : ""}p.{p.page_no} of {p.logbook_number} {p.title}</Link>
          <span className="hint"> typed by {p.transcribed_by_name}</span></li>)}
        {(t.pages_to_transcribe ?? []).map((p) => <li key={p.id}><Link to={`/paper-pages/${p.id}`}>Transcribe paper page {p.book_ref ? `${p.book_ref} ` : ""}p.{p.page_no} of {p.logbook_number}</Link>
          {p.returned_reason && <span className="hint"> returned: {p.returned_reason}</span>}</li>)}
        {t.templates_to_approve.map((x) => <li key={x.id}><Link to="/modules/documents/templates">Approve logbook template {x.code} v{x.version_no}</Link></li>)}
        {t.copies_to_retrieve.map((c) => <li key={c.id}><Link to={`/documents/${c.document_id}`}>Retrieve {c.number} v{c.version_no} copy {c.copy_no}</Link>
          <span className="hint"> from {c.holder}</span></li>)}
        {(t.qualifications_expiring ?? []).map((q) => <li key={q.id}><Link to="/modules/training/qualifications">Your {q.type_name} qualification {q.expired ? "has expired" : `expires ${q.valid_until}`}</Link>
          <span className="hint"> ask an assessor to requalify you</span></li>)}
        {(t.effectiveness_checks ?? []).map((c) => <li key={c.id}><Link to="/modules/training/effectiveness">Check training of {c.full_name} on {c.number} v{c.version_no}</Link>
          <span className="hint"> due {c.due_date}</span></li>)}
        {(t.visitors_on_site ?? []).map((x) => <li key={x.id}><Link to="/modules/training/visitors">Visitor on site: {x.visitor_name}</Link>
          <span className="hint"> {x.organisation} · host {x.host_name}</span></li>)}
        {t.drafts.map((d) => <li key={d.version_id}><Link to={`/documents/${d.document_id}`}>Your draft: {d.number} {d.title} v{d.version_no}</Link></li>)}
      </ul>
    </section>
  );
}

function Home() {
  const { me } = useSession();
  const can = useCan();
  const links = [
    { to: "/admin/people", label: "People", perm: "users.read" },
    { to: "/admin/modules", label: "Module switches", perm: "modules.manage" },
    { to: "/audit", label: "Audit trail", perm: "audit.read" },
    { to: "/admin/settings", label: "Security settings", perm: "settings.manage" },
  ].filter((l) => can(l.perm));
  return (
    <>
      <PageHeader title={`Welcome, ${me.user.full_name.split(" ")[0]}`} intro={me.tenant.name} />
      {me.modules.length > 0 && <WaitingForYou />}
      <section className="tiles">
        {me.modules.length === 0
          ? <div className="tile"><h2>No modules switched on yet</h2><p>A company administrator switches modules on once they are validated for your company.</p></div>
          : me.modules.map((m) => <Link key={m.code} to={`/modules/${m.code}`} className="tile"><h2>{m.name}</h2></Link>)}
      </section>
      {links.length > 0 && <section><h2>Quick links</h2><ul className="plain">{links.map((l) => <li key={l.to}><Link to={l.to}>{l.label}</Link></li>)}</ul></section>}
      <p><Link to="/profile/password">Change your password</Link> · <Link to="/profile/company-account">Company account</Link></p>
    </>
  );
}

function ModulePending({ code }: { code: string }) {
  const { me } = useSession();
  const m = me.modules.find((x) => x.code === code);
  if (!m) return <Empty title="Module not available">This module is switched off for your company.</Empty>;
  return <Empty title={m.name}>This module's screens are built in phase P2 on top of this foundation.</Empty>;
}
