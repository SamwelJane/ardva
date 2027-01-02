import type React from "react";
import { useCallback, useEffect, useLayoutEffect, useState } from "react";
import { ApiError, api, onSignedOut } from "./api/client";
import type { Me, Stage } from "./api/types";
import { Shell } from "./components/Shell";
import { Banner, Empty, Loading, PageHeader } from "./components/ui";
import { Link, Router, pathOnly, useRouter } from "./lib/router";
import { TasksProvider } from "./lib/tasks";
import { SessionContext, useCan, useSession } from "./lib/session";
import { applyTheme } from "./lib/theme";
import { Find } from "./pages/Find";
import { Help } from "./pages/Help";
import { Home } from "./pages/Home";
import { MyTasks } from "./pages/Tasks";
import { People } from "./pages/People";
import { Departments, DocumentLayout, ModuleSwitches, NumberingPage, Roles, SecuritySettings, SupportAccess } from "./pages/admin";
import { AuditTrail } from "./pages/Audit";
import { CALLBACK_PATH, CompanyAccount, SsoSettingsPage, finishSso } from "./pages/sso";
import { BrandingPage } from "./pages/Branding";
import { CodePage, CodeRegister, CodeSettings, CodesOverview, LabelTemplates, MakeCodes, PrintHistory, RecordCodes, ScanHistory } from "./pages/Codes";
import { PublicCode, isCodeAddress } from "./pages/PublicCode";
import { ScanPage } from "./pages/Scan";
import { ChangePassword, MfaEnrol, MfaVerify, SignIn } from "./pages/auth";
import { DocumentPage } from "./pages/DocumentPage";
import { Documents } from "./pages/Documents";
import { LogbookPage, Logbooks } from "./pages/Logbooks";
import { FormatPage, LogbookTemplates } from "./pages/LogbookFormats";
import { AdaptationReview, LogbookRequests, RequestDetail, RequestForm } from "./pages/LogbookRequests";
import { FormatReviews, PagesSetAside } from "./pages/LogbookKeeping";
import { CompanyChange, CompanyChanges, ConfigClosed, CompanyProfile, ConfigEdit, QmsSettingsPage } from "./pages/Company";
import { AccessDenials, Arrangements, Deputies } from "./pages/Organisation";
import { CopyRegister, DocTemplates, IndexReviewPage, MasterIndex, PeriodicReviews, Specimens, StandardForms } from "./pages/SopRegisters";
import { Coverage } from "./pages/Coverage";
import { SopDepartments } from "./pages/SopDepartments";
import { SopImpactPage, SopReferencePage, SopReferences } from "./pages/SopReferences";
import { DocumentWriter } from "./pages/DocumentWriter";
import { KIND_NAME, type Kind } from "./lib/company";
import { RISK } from "./pages/riskSpecs";
import { TrainingAssignment } from "./pages/Training";
import { AssignTraining, DocumentTraining, PersonFile, ProgrammePage, Programmes, TrainingPeople } from "./pages/TrainingAdmin";
import { CompetencyMatrix, TrainingCalendar, TrainingMatrix, TrainingOverview, TrainingReports } from "./pages/TrainingInsight";
import { CertificateCheck, CoursePlayer, MarkAttempt, Marking, MyTeam, MyTraining } from "./pages/TrainingWork";
import { TRAINERS } from "./lib/modules";
import { TRAINING } from "./pages/trainingSpecs";
import { EffectivenessChecks, Qualifications, Visitors } from "./pages/Personnel";
import { PaperPage } from "./pages/PaperPages";
import { CapaPage, Capas, DeviationPage, Deviations } from "./pages/Quality";
import { QualityList, QualityRecord } from "./pages/QualityRecords";
import { SPECS } from "./pages/qualitySpecs";
import { PRODUCTION, STREAM_C } from "./pages/streamCSpecs";
import { Instruments, ProductionOverview, ProductionReports, ProductionSchedule, ProductionSettings, StabilitySchedule } from "./pages/ProductionPages";
import { CheckPack, ProcessTrends } from "./pages/StreamCPages";
import { ProceduresAndSettings, StockRegister, Traceability, WarehouseOverview, WarehouseReports } from "./pages/SupplyPages";
import { ENG } from "./pages/engSpecs";
import { Reliability } from "./pages/EngPages";
import { EngineeringCalendar, EngineeringOverview, EngineeringProcedures, EngineeringReports, Utilities, WorkBoard } from "./pages/EngInsight";
import { DASHBOARD_LIST, DashboardPage, KpiDetail } from "./pages/Analytics";
import { DataOperationsPage, DataQualityPage } from "./pages/DataTrust";
import { ForecastsPage } from "./pages/Forecasts";
import { AskPage, InsightsPage, IntelligenceHome } from "./pages/Intelligence";
import { KpiCatalogue } from "./pages/KpiScorecard";
import { StatisticsPage } from "./pages/Statistics";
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
  const { navigate, path } = useRouter();
  const [staff, setStaff] = useState(false);  // somebody who read a code and has an account

  // The company's own look, from its signed-in session and gone with it. Before the paint, so the page does not change colour.
  useLayoutEffect(() => { applyTheme(state === "ready" ? me?.branding : null); }, [me, state]);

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
  if ((state === "signed-out" || !me) && isCodeAddress(path) && !staff) return <PublicCode address={path} onSignIn={() => setStaff(true)} />;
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
  // one page with one key: it takes the code out of the address and keeps the answer
  if (path === "/scan" || isCodeAddress(full)) return <ScanPage key="scan" start={path === "/scan" ? undefined : window.location.origin + full} />;
  if (path === "/codes/scans") return <ScanHistory />;
  if (path === "/codes/make" && can("code.generate")) return <MakeCodes />;
  if (path === "/codes/templates" && (can("code.settings") || can("code.generate"))) return <LabelTemplates />;
  if (path === "/codes/settings" && (can("code.settings") || can("code.read"))) return <CodeSettings />;
  if (path.startsWith("/codes/of/") && path.split("/")[4]) return <RecordCodes key={path} kind={path.split("/")[3]} id={path.split("/")[4]} />;
  if (can("code.read") && path === "/codes") return <CodesOverview />;
  if (can("code.read") && path === "/codes/register") return <CodeRegister key={full.includes("status=") ? "s" : "a"} />;
  if (can("code.read") && path === "/codes/prints") return <PrintHistory />;
  if (/^\/codes\/[0-9a-f-]{36}$/.test(path)) return <CodePage key={path} id={path.split("/")[2]} />;
  if (me.modules.some((m) => m.code === "analytics") && can("analytics.read")) {
    if (path === "/modules/analytics") return <IntelligenceHome />;
    if (path === "/modules/analytics/insights") return <InsightsPage />;
    if (path === "/modules/analytics/ask") return <AskPage />;
    if (path === "/modules/analytics/kpis") return <KpiCatalogue />;
    if (path === "/modules/analytics/statistics") return <StatisticsPage />;
    if (path === "/modules/analytics/forecasts") return <ForecastsPage />;
    if (path === "/modules/analytics/data-quality") return <DataQualityPage />;
    if (path === "/modules/analytics/operations") return <DataOperationsPage />;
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
  const seg = path.split("/"), config = ["config.read", "config.propose", "config.review", "config.approve"].some(can);
  if (!config && can("settings.manage") && (path === "/admin/qms" || path.startsWith("/admin/company"))) return <ConfigClosed title={path === "/admin/qms" ? "QMS settings" : "Company identity"} />;
  if (config && path === "/admin/company") return <CompanyProfile />;
  if (config && path === "/admin/company/changes") return <CompanyChanges />;
  if (config && path.startsWith("/admin/company/changes/")) return <CompanyChange key={path} id={seg[4]} />;
  if (config && path.startsWith("/admin/company/edit/") && seg[4] in KIND_NAME && seg[5]) return <ConfigEdit key={full} kind={seg[4] as Kind} subject={decodeURIComponent(seg[5])} />;
  if (config && path === "/admin/qms") return <QmsSettingsPage />;
  if (path === "/admin/deputies") return <Deputies />;
  if (path === "/admin/denials" && can("audit.read")) return <AccessDenials />;
  if (path === "/admin/ardva" && can("settings.manage")) return <Arrangements />;
  if (path === "/admin/departments") return <Departments />;
  if (path === "/admin/settings" && can("settings.manage")) return <SecuritySettings />;
  if (path === "/admin/branding" && can("settings.manage")) return <BrandingPage />;
  if (path === "/admin/modules" && can("modules.manage")) return <ModuleSwitches />;
  if (path === "/admin/numbering" && can("numbering.manage")) return <NumberingPage />;
  if (path === "/admin/support" && can("support.grant")) return <SupportAccess />;
  if (path === "/admin/layout" && can("settings.manage") && me.modules.some((m) => m.code === "documents")) return <DocumentLayout />;
  if (path === "/audit" && can("audit.read")) return <AuditTrail />;
  if (path === "/admin/sso" && can("settings.manage")) return <SsoSettingsPage />;
  if (path === "/profile/company-account") return <CompanyAccount justLinked={full.includes("linked=1")} />;
  if (path === "/profile/password") return <ChangePassword forced={false} onStage={() => window.history.back()} />;
  const docsOn = me.modules.some((m) => m.code === "documents");
  // Without the right to read documents the server refuses every register: say so, and do not ask it.
  const readers = ["", "logbooks", "templates", "coverage", "reviews", "copies", "index", "forms"];
  if (docsOn && !can("docs.read") && seg[1] === "modules" && seg[2] === "documents" && readers.includes(seg[3] ?? "")) return <ModulePending code="documents" />;
  if (docsOn && path === "/modules/documents") return <Documents />;
  if (docsOn && path === "/modules/documents/logbooks") return <Logbooks />;
  if (docsOn && path === "/modules/documents/templates") return <LogbookTemplates />;
  if (docsOn) {
    const lists: Record<string, () => React.ReactNode> = { coverage: Coverage, departments: SopDepartments, references: SopReferences, reviews: PeriodicReviews, copies: CopyRegister, index: MasterIndex, specimens: Specimens, layouts: DocTemplates, forms: StandardForms, requests: LogbookRequests, scans: PagesSetAside, "format-reviews": FormatReviews };
    const List = seg[1] === "modules" && seg[2] === "documents" && !seg[4] ? lists[seg[3]] : undefined;
    if (List) return <List key={path} />;
    if (path.startsWith("/modules/documents/references/")) return <SopReferencePage key={path} code={decodeURIComponent(seg[4])} />;
    if (path.startsWith("/modules/documents/impacts/") && seg[4]) return <SopImpactPage key={path} id={seg[4]} />;
    if (seg[1] === "index-reviews" && seg[2]) return <IndexReviewPage key={path} id={seg[2]} />;
    if (seg[1] === "logbook-formats" && seg[2]) return <FormatPage key={full} id={seg[2]} />;
    if (seg[1] === "logbook-adaptations" && seg[2]) return <AdaptationReview key={path} id={seg[2]} />;
    if (seg[1] === "logbook-requests" && seg[2]) return seg[2] === "new" ? <RequestForm key={full} /> : seg[3] === "edit" ? <RequestForm key={path} id={seg[2]} /> : <RequestDetail key={path} id={seg[2]} />;
    if (seg[1] === "documents" && seg[3] === "write") return <DocumentWriter key={path} id={seg[2]} />;
  }
  if (docsOn && path.startsWith("/documents/")) return <DocumentPage key={path} id={path.split("/")[2]} />;
  if (docsOn && path.startsWith("/paper-pages/")) return <PaperPage key={path} id={path.split("/")[2]} />;
  if (docsOn && path.startsWith("/logbooks/")) return <LogbookPage key={path} id={path.split("/")[2]} />;
  const qualityOn = me.modules.some((m) => m.code === "quality");
  if (qualityOn && path === "/modules/quality" && (can("deviation.report") || can("quality.read"))) return <Deviations />;
  if (qualityOn && path === "/modules/quality/capas") return <Capas />;
  if (qualityOn && can("quality.read") && path === "/modules/quality/risks") return <QualityList key="risk" kind="assessments" specs={RISK} />;
  if (qualityOn && can("quality.read") && path.startsWith("/quality-risk/assessments/")) return <QualityRecord key={path} kind="assessments" id={seg[3]} specs={RISK} />;
  const qKind = path.split("/")[path.startsWith("/quality/") ? 2 : 3];
  if (qualityOn && path === `/modules/quality/${qKind}` && SPECS[qKind]) return <QualityList key={qKind} kind={qKind} />;
  if (qualityOn && path.startsWith("/quality/") && SPECS[qKind]) return <QualityRecord key={path} kind={qKind} id={path.split("/")[3]} />;
  if (path === "/modules/production/trends" && me.modules.some((m) => m.code === "production")) return <ProcessTrends />;
  if (path.startsWith("/modules/production") && me.modules.some((m) => m.code === "production") && can("production.read")) {
    if (path === "/modules/production") return <ProductionOverview />;
    if (path === "/modules/production/schedule") return <ProductionSchedule />;
    if (path === "/modules/production/stability") return <StabilitySchedule />;
    if (path === "/modules/production/instruments") return <Instruments />;
    if (path === "/modules/production/reports") return <ProductionReports />;
    if (path === "/modules/production/procedures") return <ProductionSettings />;
  }
  if (path.startsWith("/modules/warehouse") && me.modules.some((m) => m.code === "warehouse") && can("stock.read")) {
    if (path === "/modules/warehouse") return <WarehouseOverview />;
    if (path === "/modules/warehouse/verify") return <CheckPack />;
    if (path === "/modules/warehouse/stock") return <StockRegister />;
    if (path === "/modules/warehouse/trace") return <Traceability key={full} />;
    if (path === "/modules/warehouse/reports") return <WarehouseReports />;
    if (path === "/modules/warehouse/scan") return <ScanPage />;
    if (path === "/modules/warehouse/procedures") return <ProceduresAndSettings />;
  }
  if (path.startsWith("/modules/engineering") && me.modules.some((m) => m.code === "engineering")) {
    if (path === "/modules/engineering/reliability") return <Reliability />;
    if (can("eng.read")) {
      if (path === "/modules/engineering") return <EngineeringOverview />;
      if (path === "/modules/engineering/calendar") return <EngineeringCalendar />;
      if (path === "/modules/engineering/board") return <WorkBoard />;
      if (path === "/modules/engineering/utilities") return <Utilities />;
      if (path === "/modules/engineering/reports") return <EngineeringReports />;
      if (path === "/modules/engineering/scan") return <ScanPage />;
      if (path === "/modules/engineering/procedures") return <EngineeringProcedures />;
    }
  }
  for (const [mod, first, specs] of [["warehouse", "lots", STREAM_C], ["production", "batches", PRODUCTION], ["engineering", "assets", ENG]] as const) {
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
  if (trainingOn) {
    // The server narrows each of these to the people somebody may see: by permission, as their supervisor, or oneself.
    const pages: Record<string, () => React.ReactNode> = { overview: TrainingOverview, team: MyTeam, calendar: TrainingCalendar, matrix: TrainingMatrix, competence: CompetencyMatrix, reports: TrainingReports, people: TrainingPeople,
      documents: DocumentTraining, marking: Marking, certificates: CertificateCheck };
    const [, first, second, third] = path.split("/");
    // open to everybody: their own team, dates, exceptions and records; the rest needs a part in training
    const part = TRAINERS.some(can) || can("training.assess") || can("training.effect");
    const closed = !part && (third === "marking" || ["overview", "matrix", "competence", "reports", "people", "documents", "courses", "sessions", "activities"].includes(third));
    const Page = first === "modules" && second === "training" && !closed ? pages[third] : undefined;
    if (Page) return <Page />;
    if (path === "/modules/training/curricula" && can("training.read")) return <Programmes />;
    if (path === "/modules/training/assign" && can("training.manage")) return <AssignTraining key={full} />;
    if (first === "modules" && second === "training" && !closed && TRAINING[third]) return <QualityList key={third} kind={third} specs={TRAINING} />;
    if (first === "training" && third) {
      if (second === "people") return <PersonFile key={path} id={third} />;
      if (second === "programmes") return <ProgrammePage key={path} id={third} />;
      if (second === "enrolments") return <CoursePlayer key={path} id={third} />;
      if (second === "attempts") return <MarkAttempt key={path} id={third} />;
      if (TRAINING[second]) return <QualityRecord key={path} kind={second} id={third} specs={TRAINING} />;
    }
  }
  if (trainingOn && path === "/modules/training/qualifications" && can("training.read")) return <Qualifications />;
  if (trainingOn && path === "/modules/training/effectiveness" && can("training.read")) return <EffectivenessChecks />;
  if (trainingOn && path === "/modules/training/visitors" && can("visitors.manage")) return <Visitors />;
  if (trainingOn && path.startsWith("/training/")) return <TrainingAssignment key={path} id={path.split("/")[2]} />;
  if (path.startsWith("/modules/")) return <ModulePending code={path.split("/")[2]} />;
  return <><PageHeader title="Page not found" /><Empty title="There is nothing to show at this address">This page does not exist or you do not have permission to see it. <Link to="/">Go home</Link></Empty></>;
}

function ModulePending({ code }: { code: string }) {
  const { me } = useSession();
  const m = me.modules.find((x) => x.code === code);
  // The menu lists only what the person may open, so this is reached by an old link or a typed address.
  return m
    ? <><PageHeader title={m.name} /><Empty title="This screen is not open to you">Your roles do not include it, or the address is not right. Choose a screen from the menu, or ask your company administrator for access.</Empty></>
    : <><PageHeader title="Module not available" /><Empty title="This module is switched off for your company">A company administrator switches modules on.</Empty></>;
}
