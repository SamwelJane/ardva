import { useCallback, useEffect, useState } from "react";
import { ApiError, api, onSignedOut } from "./api/client";
import type { Me, Stage } from "./api/types";
import { Shell } from "./components/Shell";
import { Banner, Empty, Loading, PageHeader } from "./components/ui";
import { Link, Router, pathOnly, useRouter } from "./lib/router";
import { TasksProvider } from "./lib/tasks";
import { SessionContext, useCan, useSession } from "./lib/session";
import { Find } from "./pages/Find";
import { Help } from "./pages/Help";
import { Home } from "./pages/Home";
import { MyTasks } from "./pages/Tasks";
import { People } from "./pages/People";
import { Departments, DocumentLayout, ModuleSwitches, NumberingPage, Roles, SecuritySettings, SupportAccess } from "./pages/admin";
import { AuditTrail } from "./pages/Audit";
import { CALLBACK_PATH, CompanyAccount, SsoSettingsPage, finishSso } from "./pages/sso";
import { ChangePassword, MfaEnrol, MfaVerify, SignIn } from "./pages/auth";
import { DocumentPage } from "./pages/DocumentPage";
import { Documents } from "./pages/Documents";
import { LogbookPage, LogbookTemplates, Logbooks } from "./pages/Logbooks";
import { Curricula, MyTraining, TrainingAssignment, TrainingMatrix } from "./pages/Training";
import { EffectivenessChecks, Qualifications, Visitors } from "./pages/Personnel";
import { PaperPage } from "./pages/PaperPages";
import { CapaPage, Capas, DeviationPage, Deviations } from "./pages/Quality";
import { QualityList, QualityRecord } from "./pages/QualityRecords";
import { SPECS } from "./pages/qualitySpecs";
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
      <TasksProvider><Shell>{linkProblem && <Banner tone="warning">{linkProblem}</Banner>}<Pages /></Shell></TasksProvider>
    </SessionContext.Provider>
  );
}

function Pages() {
  const { path: full } = useRouter();
  const path = pathOnly(full);
  const can = useCan();
  const { me } = useSession();
  if (path === "/") return <Home />;
  if (path === "/tasks") return <MyTasks />;
  if (path === "/help") return <Help />;
  if (path === "/find") return <Find />;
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
  if (docsOn && path === "/modules/documents") return <Documents />;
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
  if (qualityOn && path.startsWith("/capas/")) return <CapaPage key={path} id={path.split("/")[2]} />;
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

function ModulePending({ code }: { code: string }) {
  const { me } = useSession();
  const m = me.modules.find((x) => x.code === code);
  // The menu lists only what the person may open, so this is reached by an old link or a typed address.
  return m
    ? <><PageHeader title={m.name} /><Empty title="This screen is not open to you">Your roles do not include it, or the address is not right. Choose a screen from the menu, or ask your company administrator for access.</Empty></>
    : <><PageHeader title="Module not available" /><Empty title="This module is switched off for your company">A company administrator switches modules on.</Empty></>;
}
