// Courses, sessions, activities, practical training, authorisations, exceptions and training needs, for the shared
// list and record pages. The server checks every step again; these say what to show and ask for.
import { formatDate } from "../lib/dates";
import { Link } from "../lib/router";
import { CATEGORY, FORMAT, MayChip, OPERATION, StateChip, WORK, minutes, because } from "../lib/trainingWords";
import { formatDateTime } from "../lib/useApi";
import type { ChildSpec, Ctx, FieldSpec, KindSpec, Rec, StepSpec, Tone } from "./qualitySpecs";

export const T = { api: "/api/v1/training-records", page: "/training", list: "/modules/training" };
const w = (s: unknown) => (s === null || s === undefined ? "" : String(s).replace(/_/g, " "));
const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const num = (v: unknown) => (v === null || v === undefined ? "" : String(Number(v)));
const inDays = (days: number) => new Date(Date.now() + days * 86400000).toISOString().slice(0, 10);
const today = () => inDays(0);
const local = (v?: string, hours = 0) => { const d = v ? new Date(v) : new Date(Math.ceil(Date.now() / 3600000) * 3600000 + hours * 3600000); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };
const list = (o: Record<string, string>): [string, string][] => Object.entries(o);
const reason: FieldSpec = { key: "reason", label: "Reason", type: "textarea" };
const look = (key: string, label: string, name: string, more: Partial<FieldSpec> = {}): FieldSpec => ({ key, label, type: "lookup", lookup: `training/${name}`, ...more });
const at = (kind: string, rec: Rec, action: string) => `${T.api}/${kind}/${rec.id}/${action}`;
/** A course or an activity, as a link for those who may open it. */
const to = (r: Rec, path: string, text: string) => (r.opens_more ? <Link to={path}>{text}</Link> : text);
const person = (id: unknown, name: unknown) => <Link to={`/training/people/${id}`}>{str(name)}</Link>;

/** Who: named people, a department, a role, or all of them together. */
export const audience: FieldSpec[] = [
  { key: "people", label: "People", type: "rows", optional: true, addLabel: "Add a person", itemLabel: "Person", hint: "Name people here, or choose a whole department or role below.", columns: [look("id", "Person", "people", { byId: true })] },
  look("department_id", "Everybody in the department", "departments", { byId: true, optional: true }), look("role_id", "Everybody with the role", "roles", { byId: true, optional: true }),
];
export const toAudience = (b: Record<string, unknown>) => { const { people, ...rest } = b; return { ...rest, user_ids: ((people as { id: string }[]) ?? []).map((p) => p.id) }; };
/** What: one controlled document or one course. */
export const subject = (label = "Training", more: Partial<FieldSpec> = {}): FieldSpec[] => [
  { key: "about", label, type: "select", options: [["course", "A course"], ["document", "A controlled document"]], initial: () => "course", ...more },
  look("course_code", "Course", "courses", { showIf: (v) => v.about === "course" && (more.showIf?.(v) ?? true) }), look("document_id", "Document", "documents", { byId: true, showIf: (v) => v.about === "document" && (more.showIf?.(v) ?? true), hint: "The version now in force is assigned." }),
];
export const withoutAbout = (b: Record<string, unknown>) => { const { about: _about, ...rest } = b; return rest; };

// ---- what courses and activities share: written, submitted, approved by somebody else, new version, retired ---------------
const VERSION: Record<string, [string, Tone]> = { draft: ["draft", "neutral"], submitted: ["waiting for approval", "warn"], approved: ["approved", "good"], superseded: ["replaced", "neutral"], retired: ["retired", "neutral"] };
const draft = (c: Ctx) => c.rec.status === "draft" && c.can("training.manage");
const versionSteps = (again: FieldSpec, meaning: string, retire: string): StepSpec[] => [
  { action: "submit", label: "Submit for approval", primary: true, done: "Submitted. Somebody other than the author approves it.", when: draft },
  { action: "approve", label: "Approve", primary: true, sign: "Approved", done: "Approved and in force.", summary: () => meaning, when: (c) => c.rec.status === "submitted" && c.can("training.approve") && c.rec.author_id !== c.me },
  { action: "return", label: "Return to the author", done: "Returned to the author.", fields: [reason], when: (c) => c.rec.status === "submitted" && (c.can("training.approve") || c.rec.author_id === c.me) },
  { action: "new_version", label: "New version", done: "A draft of the next version was made; find it in the list.", when: (c) => c.rec.status === "approved" && c.can("training.manage"),
    fields: [{ key: "change_note", label: "What changes, and why", type: "textarea" }, again] },
  { action: "retire", label: "Retire", done: "Retired.", explain: () => retire, fields: [reason], when: (c) => (c.rec.status === "approved" ? c.can("training.approve") : c.rec.status === "draft" && c.can("training.manage")) },
];

// ---- courses ------------------------------------------------------------------------------------------------------------------
const courseFields = (change: boolean): FieldSpec[] => {
  const keep = (key: string, first = "") => (r?: Rec) => (change ? num(r?.[key]) : first);
  return [
    { key: "title", label: "Title", type: "text", initial: (r) => (change ? str(r?.title) : "") },
    { key: "category", label: "Topic", type: "select", options: list(CATEGORY).slice(0, 10), initial: (r) => (change ? str(r?.category) : "") },
    { key: "format", label: "How it is given", type: "select", options: [["self_study", "Self-study: read or watch, then sign"], ["classroom", "Classroom session"], ["online", "Live online session"], ["practical", "Practical session"]], initial: (r) => (change ? str(r?.format) : ""),
      hint: "Everything but self-study needs a session with signed attendance." },
    { key: "objectives", label: "Learning objectives", type: "textarea", initial: (r) => (change ? str(r?.objectives) : "") },
    { key: "duration_minutes", label: "Takes about (minutes)", type: "number", optional: true, initial: keep("duration_minutes") },
    { key: "due_days", label: "Days to complete it", type: "number", initial: keep("due_days", "14"), step: change ? undefined : "Rules" },
    { key: "refresher_months", label: "Repeat after (months)", type: "number", optional: true, initial: keep("refresher_months"), hint: "Empty: it does not lapse." },
    { key: "pass_mark", label: "Pass mark (%)", type: "number", initial: keep("pass_mark", "80") },
    { key: "questions_drawn", label: "Questions in one assessment", type: "number", optional: true, initial: keep("questions_drawn"), hint: "Drawn at random from the bank. Empty: all of them." },
    { key: "max_attempts", label: "Attempts allowed", type: "number", optional: true, initial: keep("max_attempts"), hint: "Empty: no limit. After the last one a trainer decides what happens next." },
    { key: "prerequisites", label: "Courses needed first", type: "list", optional: true, initial: (r) => (change ? str(r?.prerequisites_text) : ""), hint: "Course codes, separated by commas" },
    { key: "effectiveness_days", label: "Check the effect after (days)", type: "number", optional: true, initial: keep("effectiveness_days"), hint: "7 to 365. A supervisor then judges whether it worked." },
    { key: "effectiveness_criteria", label: "What shows that it worked", type: "textarea", initial: (r) => (change ? str(r?.effectiveness_criteria) : ""), showIf: (v) => Boolean(v.effectiveness_days) },
  ];
};
const codeField = (hint: string): FieldSpec => ({ key: "code", label: "Code", type: "text", hint });
const MATERIAL: [string, string][] = [["text", "Text written here"], ["document", "Controlled document"], ["file", "File: PDF, slides or picture"], ["link", "Link to a video or page"]];
const QUESTION: Record<string, string> = { single: "one right answer", true_false: "true or false", short: "written answer" };
const courses: KindSpec = {
  base: T, plural: "Courses", intro: "Training that is more than reading one document: its material, its question bank and its rules, in versions that somebody other than the author approves.",
  createLabel: "New course", showAll: true, createPermission: "training.manage", searchHint: "Code or title", openLabel: "Drafts and submitted only",
  create: [{ ...codeField("e.g. GMP-BASIC"), step: "The course" }, ...courseFields(false)],
  columns: [["Title", (r) => r.title], ["Topic", (r) => CATEGORY[r.category]], ["Given as", (r) => FORMAT[r.format]], ["Repeat", (r) => (r.refresher_months ? `${r.refresher_months} months` : "—")], ["To do", (r) => String(r.open_people)], ["Completed", (r) => String(r.completed_people)]],
  status: VERSION, heading: (r) => r.title, subtitle: (r) => `${CATEGORY[r.category]} · ${FORMAT[r.format]}${r.duration_minutes ? ` · ${minutes(r.duration_minutes)}` : ""}`,
  sections: (r) => [["Course", [["Objectives", r.objectives], ["Days to complete", r.due_days], ["Repeat after", r.refresher_months ? `${r.refresher_months} months` : "it does not lapse"], ["Courses needed first", r.prerequisites_text], ["What changed", r.change_note],
      ["On approval", r.version_no > 1 && r.status !== "approved" ? (r.retrain ? "People who completed an earlier version train again" : "People who completed an earlier version stay trained") : null], ["Written by", r.author_name], ["Approved by", r.approved_by_name]]],
    ["Assessment and effect", [["Pass mark", `${num(r.pass_mark)}%`], ["Questions in one assessment", r.questions_drawn ?? "all"], ["Attempts allowed", r.max_attempts ?? "no limit"], ["Passed at the first attempt", Number(r.first_attempts) ? `${r.first_passed} of ${r.first_attempts}` : null],
      ["Effect checked after", r.effectiveness_days ? `${r.effectiveness_days} days` : null], ["What shows that it worked", r.effectiveness_criteria], ["Average feedback", r.feedback ? `${num(r.feedback)} of 5` : null]]]],
  links: (c) => [c.rec.status === "approved" && c.can("training.manage") && { label: "Assign it", to: `/modules/training/assign?course=${encodeURIComponent(c.rec.code)}` },
    c.rec.status === "approved" && c.rec.format !== "self_study" && (c.can("training.deliver") || c.can("training.manage")) && { label: "Plan a session", to: `/modules/training/sessions?new=1&p_course_code=${encodeURIComponent(c.rec.code)}` }],
  steps: [{ action: "update", label: "Change the draft", done: "Draft changed.", fields: courseFields(true), when: draft },
    ...versionSteps({ key: "again", label: "Must people who completed an earlier version train again?", type: "bool" }, "You approve this course, its material and its questions for use.", "Nobody is assigned a retired course. Completed training stays on file; open training is cancelled.")],
  children: [
    { key: "items", title: "Material", add: { action: "add_item", label: "Add material", done: "Material added.", noVersion: true, when: draft,
        fields: [{ key: "kind", label: "Kind", type: "select", options: MATERIAL, initial: () => "text" }, { key: "title", label: "Title", type: "text" },
          { key: "body", label: "Text", type: "textarea", showIf: (v) => v.kind === "text" }, look("document_id", "Document", "documents", { byId: true, showIf: (v) => v.kind === "document", hint: "Always opens in the version in force." }),
          { key: "file_id", label: "File", type: "upload", showIf: (v) => v.kind === "file" }, { key: "url", label: "Address", type: "text", hint: "Starts with https://", showIf: (v) => v.kind === "link" }] },
      rowSteps: [{ action: "remove_item", label: "Remove", done: "Removed from the draft.", noVersion: true, when: () => true, rowWhen: draft }],
      columns: [["Material", (x) => (x.kind === "document" ? <Link to={`/documents/${x.document_id}`}>{x.title}</Link> : x.kind === "file" ? <a href={`/api/v1/files/${x.file_id}`}>{x.title}</a> : x.kind === "link" ? <a href={x.url} target="_blank" rel="noopener noreferrer">{x.title}</a> : x.title)],
        ["Kind", (x) => MATERIAL.find(([k]) => k === x.kind)?.[1] ?? w(x.kind)], ["Version", (x) => (x.kind !== "document" ? "—" : x.version_no ? `${x.document_number} version ${x.version_no}` : <span className="chip chip-bad">no version in force</span>)]] },
    { key: "questions", title: "Question bank", add: { action: "add_question", label: "Add a question", done: "Question added.", noVersion: true, when: (c) => c.rec.status === "draft" && (c.can("training.manage") || c.can("training.assess")),
        fields: [{ key: "kind", label: "Kind", type: "select", options: [["single", "One right answer"], ["true_false", "True or false"], ["short", "Written answer, marked by a trainer"]], initial: () => "single" }, { key: "text", label: "Question", type: "textarea" },
          { key: "options", label: "Answers, one on each line", type: "textarea", lines: true, showIf: (v) => v.kind === "single", hint: "2 to 6 answers." }, { key: "line", label: "Which line is the right answer?", type: "number", showIf: (v) => v.kind === "single", hint: "1 for the first line" },
          { key: "right", label: "Right answer", type: "select", options: [["0", "True"], ["1", "False"]], showIf: (v) => v.kind === "true_false" },
          { key: "guidance", label: "What a good answer contains", type: "textarea", showIf: (v) => v.kind === "short", hint: "Only the person who marks it sees this." }, { key: "points", label: "Points", type: "number", initial: () => "1" }],
        post: (rec, _row, b) => { const { right, line, ...rest } = b; return [at("courses", rec, "add_question"), { ...rest, options: b.options ?? [], correct: b.kind === "single" ? Number(line) - 1 : b.kind === "true_false" ? Number(right) : null }]; } },
      rowSteps: [{ action: "remove_question", label: "Remove", done: "Removed from the draft.", noVersion: true, when: () => true, rowWhen: (c) => c.rec.status === "draft" && (c.can("training.manage") || c.can("training.assess")) }],
      columns: [["Question", (q) => q.text], ["Kind", (q) => QUESTION[q.kind]], ["Right answer", (q) => (q.kind === "short" ? q.guidance ?? "marked by a trainer" : q.correct === null ? "shown to trainers" : q.options[q.correct])], ["Points", (q) => String(q.points)]] },
    { key: "programmes", title: "Part of these programmes", columns: [["Programme", (x) => <Link to={`/training/programmes/${x.id}`}>{x.code}</Link>], ["Name", (x) => x.name]] },
    { key: "people", title: "People", columns: [["Person", (x) => person(x.user_id, x.full_name)], ["Due", (x) => x.due_date], ["Completed", (x) => (x.completed_at ? str(x.completed_at).slice(0, 10) : "—")], ["Score", (x) => (x.score === null ? "—" : `${num(x.score)}%`)], ["Certificate", (x) => x.certificate_no ?? "—"],
        ["Status", (x) => <span className={`chip chip-${x.status === "completed" ? "good" : x.overdue ? "bad" : "warn"}`}>{x.status === "completed" ? "completed" : x.overdue ? "overdue" : "to do"}</span>]] },
  ],
  signatureLabel: () => "Approved",
};

// ---- sessions --------------------------------------------------------------------------------------------------------------------
const ATTENDANCE: Record<string, [string, Tone]> = { invited: ["on the list", "neutral"], attended: ["present", "good"], absent: ["absent", "bad"], excused: ["excused", "warn"], withdrawn: ["taken off", "neutral"] };
const runs = (c: Ctx) => c.can("training.deliver") || c.can("training.manage");
const marks = (c: Ctx) => c.rec.status === "planned" && c.rec.started && (c.rec.trainer_id === c.me || c.can("training.manage"));
const mark = (status: string, label: string, more: Partial<StepSpec> = {}): StepSpec => ({ action: "attendance", label, done: `Marked as ${ATTENDANCE[status][0]}.`, when: () => true, rowWhen: (c, r) => marks(c) && r.status !== status && r.status !== "withdrawn",
  post: (rec, row, b) => [at("sessions", rec, "attendance"), { people: [{ child_id: row!.id, status, note: b.note ?? null }] }], ...more });
const sessionFields = (change: boolean): FieldSpec[] => [
  { key: "starts_at", label: "Starts", type: "datetime", initial: (r) => local(change ? r?.starts_at : undefined, 24) }, { key: "ends_at", label: "Ends", type: "datetime", initial: (r) => local(change ? r?.ends_at : undefined, 25) },
  { key: "place", label: "Place", type: "text", initial: (r) => (change ? str(r?.place) : ""), hint: "The room, or the address of the online meeting" }, look("trainer_id", "Trainer", "trainers", { byId: true, initial: (r) => (change ? str(r?.trainer_id) : "") }),
  { key: "capacity", label: "Places", type: "number", initial: (r) => (change ? str(r?.capacity) : "12") },
];
const sessions: KindSpec = {
  base: T, plural: "Training sessions", intro: "Classroom, online and practical sessions. The trainer marks and signs who was present; being present does not yet complete the training.",
  createLabel: "Plan a session", createPermission: ["training.deliver", "training.manage"], searchHint: "Number or course", openLabel: "Planned only",
  create: [look("course_code", "Course", "courses"), ...sessionFields(false), { key: "notes", label: "To bring or prepare", type: "textarea", optional: true }],
  columns: [["Course", (r) => <>{r.course_title}<div className="hint">{r.course_code}</div></>], ["When", (r, tz) => formatDateTime(r.starts_at, tz)], ["Place", (r) => r.place], ["Trainer", (r) => r.trainer_name], ["People", (r) => `${r.people} of ${r.capacity}`]],
  status: { planned: ["planned", "info"], held: ["held", "good"], cancelled: ["cancelled", "neutral"] },
  views: [{ key: "to_sign", label: "attendance not signed", test: (r) => r.status === "planned" && Date.parse(r.starts_at) < Date.now() }],
  heading: (r) => r.course_title, subtitle: (r, tz) => `${formatDateTime(r.starts_at, tz)} · ${r.place}`,
  stepHint: (r) => (r.status === "planned" && r.started ? "Mark everybody on the list, then sign." : null),
  sections: (r, tz) => [["Session", [["Course", to(r, `/training/courses/${r.course_id}`, `${r.course_code} version ${r.course_version}`)], ["Starts", formatDateTime(r.starts_at, tz)], ["Ends", formatDateTime(r.ends_at, tz)], ["Place", r.place], ["Trainer", r.trainer_name], ["Places", `${r.people} of ${r.capacity} taken`],
    ["Present", r.status === "held" ? String(r.present) : null], ["To bring or prepare", r.notes], ["Reason for the last change", r.status_reason], ["Average feedback", r.feedback ? `${num(r.feedback)} of 5` : null], ["Planned by", r.created_by_name]]]],
  links: (c) => [c.rec.my_attendance?.enrolment_id && c.rec.trainer_id !== c.me && { label: "Open my training", to: `/training/enrolments/${c.rec.my_attendance.enrolment_id}` }],
  steps: [
    { action: "sign", label: "Sign the attendance", primary: true, sign: "Attendance witnessed", done: "The attendance is signed.", summary: () => "You confirm who was present, absent and excused at this session.", when: (c) => c.rec.status === "planned" && c.rec.started && c.rec.trainer_id === c.me && Number(c.rec.people) > 0 && !c.children.people?.some((p) => p.status === "invited") },
    { action: "attendance", label: "Mark the attendance", primary: true, done: "Marked. Check the list, then sign.", when: (c) => marks(c) && Boolean(c.children.people?.some((p) => p.status === "invited")), explain: () => "Say for each person whether they were present for the whole session.",
      fieldsFor: (_r, ch) => (ch?.people ?? []).filter((p) => p.status === "invited").map((p): FieldSpec => ({ key: String(p.id), label: String(p.full_name), type: "select", options: [["attended", "Present"], ["absent", "Absent"], ["excused", "Excused"]] })),
      post: (rec, _row, b) => [at("sessions", rec, "attendance"), { people: Object.entries(b).map(([child_id, status]) => ({ child_id, status })) }] },
    { action: "feedback", label: "Say how it was", done: "Thank you. Your feedback is recorded.", noVersion: true, fields: [{ key: "score", label: "How useful was the session?", type: "select", options: [["5", "5 Very useful"], ["4", "4 Useful"], ["3", "3 In between"], ["2", "2 Not very useful"], ["1", "1 Not useful"]] }, { key: "text", label: "What should change", type: "textarea", optional: true }],
      when: (c) => c.rec.status === "held" && c.rec.my_attendance?.status === "attended" && c.rec.my_attendance?.feedback_score === null },
    { action: "update", label: "Change", done: "Session changed. Tell the people on the list.", fields: [...sessionFields(true), reason], when: (c) => c.rec.status === "planned" && runs(c) },
    { action: "cancel", label: "Cancel the session", done: "Session cancelled.", explain: () => "The training of the people on the list stays open.", fields: [reason], when: (c) => c.rec.status === "planned" && runs(c) },
  ],
  children: [{ key: "people", title: "People", add: { action: "add_people", label: "Add people", done: "Added. The course is now on their list of training.", noVersion: true, fields: audience, when: (c) => c.rec.status === "planned" && runs(c), post: (rec, _row, b) => [at("sessions", rec, "add_people"), toAudience(b)] },
    rowSteps: [mark("attended", "Present"), mark("absent", "Absent"), mark("excused", "Excused"),
      { action: "withdraw", label: "Take off", done: "Taken off the list.", noVersion: true, fields: [reason], when: () => true, rowWhen: (c, r) => c.rec.status === "planned" && !c.rec.started && runs(c) && r.status === "invited" },
      { action: "attendance", label: "Correct", title: (_r, row) => `Correct the attendance of ${row?.full_name}`, done: "Corrected. The old entry and your reason are in the audit trail.", when: () => true, rowWhen: (c, r) => c.rec.status === "held" && r.user_id !== c.me && r.status !== "withdrawn" && (c.rec.trainer_id === c.me || c.can("training.manage")),
        fields: [{ key: "status", label: "Was", type: "select", options: [["attended", "Present"], ["absent", "Absent"], ["excused", "Excused"]] }, { key: "note", label: "Reason", type: "textarea" }],
        post: (rec, row, b) => [at("sessions", rec, "attendance"), { people: [{ child_id: row!.id, status: b.status, note: b.note }] }] }],
    columns: [["Person", (x) => person(x.user_id, x.full_name)], ["Department", (x) => x.department_name ?? "—"], ["Attendance", (x) => <><span className={`chip chip-${ATTENDANCE[x.status][1]}`}>{ATTENDANCE[x.status][0]}</span>{x.note && <div className="hint">{x.note}</div>}</>], ["Training", (x) => w(x.enrolment_status) || "—"],
      ["Feedback", (x) => (x.feedback_score ? <>{x.feedback_score} of 5{x.feedback_text && <div className="hint">{x.feedback_text}</div>}</> : "—")]] }],
  signatureLabel: () => "Attendance witnessed",
};

// ---- activities: what a person can be authorised for ---------------------------------------------------------------------------------
const activityFields = (change: boolean): FieldSpec[] => {
  const keep = (key: string, first = "") => (r?: Rec) => (change ? str(r?.[key]) : first);
  return [
    { key: "title", label: "Title", type: "text", initial: keep("title") }, { key: "category", label: "Kind of work", type: "select", options: list(WORK), initial: keep("category") },
    look("department_id", "Department", "departments", { byId: true, optional: true, initial: keep("department_id") }),
    { key: "risk", label: "Risk", type: "select", options: [["standard", "Standard"], ["critical", "Critical: the assessor is never the trainer"]], initial: keep("risk", "standard") },
    { key: "description", label: "What the person will do on their own", type: "textarea", initial: keep("description") },
    { key: "checklist", label: "What the assessor observes", type: "rows", addLabel: "Add a point", itemLabel: "Point", initial: (r) => (change ? JSON.stringify((r?.checklist ?? []).map((c: Rec) => ({ text: c.text, critical: c.critical ? "yes" : "" }))) : "[]"), step: change ? undefined : "Assessment",
      columns: [{ key: "text", label: "The person…", type: "text" }, { key: "critical", label: "Critical: can never be “not applicable”", type: "check" }] },
    { key: "criteria", label: "When the person is competent", type: "textarea", initial: keep("criteria") }, { key: "min_runs", label: "Supervised runs needed", type: "number", initial: keep("min_runs", "3") },
    { key: "valid_months", label: "Authorisation lasts (months)", type: "number", initial: keep("valid_months", "12") },
    { key: "operation", label: "Check it when somebody wants to", type: "select", options: list(OPERATION), optional: true, initial: keep("operation"), step: change ? undefined : "Check at work",
      hint: "From the approval on, the system refuses this step to everybody without the authorisation. Leave empty while people are still being authorised." },
    { key: "scope_ref", label: "Only for", type: "text", optional: true, initial: keep("scope_ref"), showIf: (v) => Boolean(v.operation), hint: "One master batch record, specification, asset or material, by its code. Empty: every one." },
  ];
};
const activities: KindSpec = {
  base: T, plural: "Activities", intro: "The GMP work that needs an authorisation: what is observed, how often under supervision, for how long it holds, and which training must be in place.",
  createLabel: "New activity", showAll: true, createPermission: "training.manage", searchHint: "Code or title", openLabel: "Drafts and submitted only",
  create: [{ ...codeField("e.g. GOWN-C or TP-01"), step: "The activity" }, ...activityFields(false)],
  columns: [["Title", (r) => r.title], ["Kind of work", (r) => WORK[r.category]], ["Department", (r) => r.department_name ?? "all"], ["Checked at work", (r) => (r.operation ? <>{OPERATION[r.operation]}{r.scope_ref && <div className="hint">{r.scope_ref}</div>}</> : "no")], ["Authorised people", (r) => String(r.authorised)]],
  flags: (r) => (r.risk === "critical" ? ["critical activity"] : []), status: VERSION, heading: (r) => r.title, subtitle: (r) => `${WORK[r.category]}${r.department_name ? ` · ${r.department_name}` : ""}`,
  banner: (r) => (r.operation && ["draft", "submitted"].includes(r.status) ? `Once approved, only authorised people can “${OPERATION[r.operation].toLowerCase()}”${r.scope_ref ? ` for ${r.scope_ref}` : ""}. Authorise the people first with a version that is not yet checked at work, or work stops.` : null),
  sections: (r) => [["Activity", [["What the person does", r.description], ["Risk", w(r.risk)], ["When the person is competent", r.criteria], ["Supervised runs needed", String(r.min_runs)], ["Authorisation lasts", `${r.valid_months} months`], ["Checked at work", r.operation ? `${OPERATION[r.operation]}${r.scope_ref ? `, only for ${r.scope_ref}` : ""}` : "no, the authorisation is only shown"],
    ["Authorised people", String(r.authorised)], ["What changed", r.change_note], ["On approval", r.version_no > 1 && r.status !== "approved" ? (r.reassess ? "Authorised people are assessed again" : "Authorised people stay authorised") : null], ["Written by", r.author_name], ["Approved by", r.approved_by_name]]]],
  links: (c) => [c.rec.status === "approved" && (c.can("training.deliver") || c.can("training.manage")) && { label: "Start practical training", to: `/modules/training/practicals?new=1&p_activity_code=${encodeURIComponent(c.rec.code)}` }],
  steps: [{ action: "update", label: "Change the draft", done: "Draft changed.", fields: activityFields(true), when: draft },
    ...versionSteps({ key: "again", label: "Must authorised people be assessed again?", type: "bool" }, "You approve this activity, its checklist and what it needs.", "Nobody can be authorised for a retired activity any more, and it is no longer checked at work.")],
  children: [
    { key: "needs", title: "Training that must be in place", add: { action: "add_need", label: "Add", done: "Added.", noVersion: true, when: draft,
        fields: [{ key: "about", label: "What", type: "select", options: [["course", "A course"], ["document", "A controlled document"], ["type", "A qualification"]], initial: () => "document" }, look("course_code", "Course", "courses", { showIf: (v) => v.about === "course" }),
          look("document_id", "Document", "documents", { byId: true, showIf: (v) => v.about === "document" }), look("type_id", "Qualification", "qualification_types", { byId: true, showIf: (v) => v.about === "type" })],
        post: (rec, _row, b) => [at("activities", rec, "add_need"), withoutAbout(b)] },
      rowSteps: [{ action: "remove_need", label: "Remove", done: "Removed from the draft.", noVersion: true, when: () => true, rowWhen: draft }], columns: [["What", (x) => str(x.ref)], ["Title", (x) => str(x.title)], ["Kind", (x) => w(x.kind)]] },
    { key: "checklist", title: "What the assessor observes", columns: [["The person…", (x) => x.text], ["Critical", (x) => (x.critical ? <span className="chip chip-warn">critical</span> : "—")]] },
    { key: "people", title: "People", columns: [["Person", (x) => person(x.user_id ?? x.id, x.full_name)], ["State", (x) => <MayChip code={x.state} />], ["Until", (x) => x.valid_until ?? "—"], ["Why", (x) => because(x.why) || "—"]] },
  ],
  signatureLabel: () => "Approved",
};

// ---- practical training ------------------------------------------------------------------------------------------------------------------
const RESULT: Record<string, [string, Tone]> = { met: ["met", "good"], not_met: ["not met", "bad"], not_applicable: ["not applicable", "neutral"] };
const needs: ChildSpec = { key: "needs", title: "Training that must be in place", columns: [["What", (x) => str(x.ref)], ["Title", (x) => str(x.title)], ["State", (x) => <StateChip code={x.state} />], ["Stops the authorisation", (x) => (x.blocks ? "yes" : "no")]] };
const practicals: KindSpec = {
  base: T, plural: "Practical training", intro: "Training on the job: supervised runs, the trainee's signature, an assessor's decision against the checklist, and then an authorisation by somebody else again.",
  createLabel: "Start practical training", createPermission: ["training.deliver", "training.manage"], searchHint: "Number, activity or person", openLabel: "Open only",
  create: [look("activity_code", "Activity", "activities"), look("user_id", "Trainee", "people", { byId: true }), look("trainer_id", "Trainer who supervises", "trainers", { byId: true }), { key: "due_date", label: "Finish by", type: "date", initial: () => inDays(30) }],
  columns: [["Trainee", (r) => r.person_name], ["Activity", (r) => <>{r.activity_title}<div className="hint">{r.activity_code}</div></>], ["Trainer", (r) => r.trainer_name], ["Runs", (r) => `${r.runs} of ${r.min_runs}`], ["Finish by", (r) => r.due_date]],
  flags: (r) => (r.overdue ? ["overdue"] : []), status: { open: ["being trained", "info"], ready: ["waiting for the assessor", "warn"], competent: ["competent", "good"], not_competent: ["not yet competent", "bad"], cancelled: ["cancelled", "neutral"] },
  heading: (r) => `${r.person_name}: ${r.activity_title}`,
  banner: (r) => (r.status === "competent" && !r.authorisation_id ? "Competent is not yet authorised: the person may do the work alone only after the authorisation." : null),
  sections: (r, tz) => [["Practical training", [["Activity", to(r, `/training/activities/${r.activity_id}`, r.activity_number)], ["Trainee", person(r.user_id, r.person_name)], ["Trainer", r.trainer_name], ["Finish by", r.due_date], ["Supervised runs", `${r.runs} of ${r.min_runs} needed`], ["When the person is competent", r.criteria], ["Trainee signed", r.ready_at && formatDateTime(r.ready_at, tz)],
      ["Reason for the last change", r.status_reason]]], ["Assessment", r.assessed_at ? [["Assessed by", r.assessor_name], ["On", formatDateTime(r.assessed_at, tz)], ["What was observed", r.outcome_note], ["Authorisation", r.authorisation_id ? <Link key="z" to={`/training/authorisations/${r.authorisation_id}`}>{r.authorisation_number}</Link> : "none yet"]] : []]],
  steps: [
    { action: "ready", label: "Confirm that I was trained", primary: true, sign: "Trained", done: "Signed. An assessor decides next.", summary: (r) => `You confirm that you did ${r.runs} supervised runs of ${r.activity_title} and were shown how to do it.`, when: (c) => c.rec.status === "open" && c.rec.user_id === c.me && Number(c.rec.runs) >= Number(c.rec.min_runs) },
    { action: "assess", label: "Assess", primary: true, sign: "Assessed", done: "The assessment is recorded.", title: (r) => `Assess ${r.person_name}: ${r.activity_title}`, explain: (r) => `Watch the person do the work. ${r.criteria}`,
      when: (c) => c.rec.status === "ready" && c.can("training.qualify") && c.rec.user_id !== c.me && !(c.rec.risk === "critical" && (c.rec.trainer_id === c.me || c.children.runs?.some((x) => x.recorded_by === c.me))),
      fieldsFor: (_r, ch) => [...(ch?.checklist ?? []).flatMap((x, i): FieldSpec[] => [{ key: `p${i}`, label: `${i + 1}. ${x.text}${x.critical ? " (critical)" : ""}`, type: "select", options: x.critical ? [["met", "Met"], ["not_met", "Not met"]] : [["met", "Met"], ["not_met", "Not met"], ["not_applicable", "Not applicable"]] },
          { key: `n${i}`, label: `Note on point ${i + 1}`, type: "text", optional: true }]), { key: "outcome_note", label: "What you observed", type: "textarea" }, { key: "competent", label: "Is the person competent to do this alone?", type: "bool" }],
      summary: (r, v) => `You assessed ${r.person_name} on ${r.activity_title}: ${v.competent === "yes" ? "competent" : "not yet competent"}.`,
      post: (rec, _row, b) => [at("practicals", rec, "assess"), { row_version: rec.row_version, signature: b.signature, competent: b.competent, outcome_note: b.outcome_note, results: (rec.checklist as Rec[]).map((_, i) => ({ result: b[`p${i}`], note: b[`n${i}`] ?? null })) }] },
    { action: "authorise", label: "Authorise", primary: true, sign: "Approved", done: "Authorised.", title: (r) => `Authorise ${r.person_name} for ${r.activity_title}`, explain: (r) => `The assessment by ${r.assessor_name} is valid until ${formatDate(r.latest_end)}.`,
      fields: [{ key: "valid_until", label: "Until", type: "date", initial: (r) => str(r?.latest_end) }, { key: "conditions", label: "Conditions", type: "textarea", optional: true, hint: "e.g. only on line 2" }],
      summary: (r, v) => `${r.person_name} may do ${r.activity_title} without supervision until ${formatDate(v.valid_until)}.`, when: (c) => c.rec.status === "competent" && !c.rec.authorisation_id && c.can("training.authorise") && ![c.rec.user_id, c.rec.assessor_id].includes(c.me) },
    { action: "return", label: "More practice first", done: "Back with the trainer.", fields: [reason], when: (c) => c.rec.status === "ready" && (c.rec.trainer_id === c.me || (c.can("training.qualify") && c.rec.user_id !== c.me)) },
    { action: "reassign", label: "Change trainer or date", done: "Changed.", fields: [look("trainer_id", "Trainer", "trainers", { byId: true, initial: (r) => str(r?.trainer_id) }), { key: "due_date", label: "Finish by", type: "date", initial: (r) => str(r?.due_date) }, reason], when: (c) => ["open", "ready"].includes(c.rec.status) && c.rec.user_id !== c.me && runs(c) },
    { action: "cancel", label: "Cancel", done: "Cancelled.", fields: [reason], when: (c) => ["open", "ready"].includes(c.rec.status) && c.rec.user_id !== c.me && runs(c) },
  ],
  children: [
    { key: "runs", title: "Supervised runs", add: { action: "add_run", label: "Record a run", done: "Run recorded.", noVersion: true, when: (c) => c.rec.status === "open" && c.rec.user_id !== c.me && (c.rec.trainer_id === c.me || c.can("training.deliver")),
        fields: [{ key: "done_on", label: "Day", type: "date", initial: today }, { key: "reference", label: "Batch, sample or asset", type: "text", optional: true }, { key: "note", label: "What the trainee did, and how it went", type: "textarea" }] },
      columns: [["Day", (x) => x.done_on], ["On", (x) => x.reference ?? "—"], ["What was done", (x) => x.note], ["Supervised by", (x) => <>{x.recorded_by_name}{!x.trainer_authorised && <div className="hint">not authorised for the activity that day</div>}</>]] },
    { key: "checklist", title: "Checklist", columns: [["The person…", (x) => <>{x.seq}. {x.text}{x.critical && <span className="chip chip-warn">critical</span>}</>], ["Result", (x) => (x.result ? <span className={`chip chip-${RESULT[x.result][1]}`}>{RESULT[x.result][0]}</span> : "not assessed yet")], ["Note", (x) => x.note ?? "—"]] },
    needs,
  ],
  signatureLabel: (m) => ({ trained: "Training confirmed", qualified: "Assessed" } as Record<string, string>)[m] ?? w(m),
};

// ---- authorisations --------------------------------------------------------------------------------------------------------------------------
const authorisations: KindSpec = {
  base: T, plural: "Authorisations", intro: "Who may do which GMP work without supervision, since when and until when. Each comes from a passed assessment; suspending one stops the work at once.",
  createLabel: "", createPermission: [], create: [], searchHint: "Number, activity or person", openLabel: "In force or suspended only", lateLabel: "expired",
  columns: [["Person", (r) => r.person_name], ["Activity", (r) => <>{r.activity_title}<div className="hint">{r.activity_code}</div></>], ["Department", (r) => r.department_name ?? "—"], ["Until", (r) => r.valid_until]],
  flags: (r) => (r.expired ? ["expired"] : r.expiring ? ["ends within 30 days"] : []), views: [{ key: "expiring", label: "ends within 30 days", test: (r) => r.expiring === true }, { key: "expired", label: "expired", test: (r) => r.expired === true }],
  status: { active: ["in force", "good"], suspended: ["suspended", "bad"], withdrawn: ["withdrawn", "neutral"], superseded: ["replaced", "neutral"] }, heading: (r) => `${r.person_name}: ${r.activity_title}`,
  top: (r) => <p className="chips"><MayChip code={r.state_now} />{r.why && <span>{because(r.why)}</span>}</p>,
  sections: (r, tz) => [["Authorisation", [["Person", person(r.user_id, r.person_name)], ["Activity", to(r, `/training/activities/${r.activity_id}`, r.activity_number)], ["Until", r.valid_until], ["Conditions", r.conditions], ["Checked at work", r.operation ? `${OPERATION[r.operation]}${r.scope_ref ? `, only for ${r.scope_ref}` : ""}` : "no, the authorisation is only shown"],
    ["Assessed in", <Link key="p" to={`/training/practicals/${r.practical_id}`}>{r.practical_number}</Link>], ["Assessed by", r.assessor_name], ["Authorised by", r.granted_by_name], ["On", formatDateTime(r.granted_at, tz)], ["Reason for the last change", r.status_reason], ["Changed by", r.status_by_name]]]],
  steps: [
    { action: "suspend", label: "Suspend", done: "Suspended. The person may not do this work until it is restored.", fields: [reason], explain: () => "Use this at once when there is doubt about somebody's competence, after a deviation or a long absence. It says nothing about blame.", when: (c) => c.rec.status === "active" && (c.can("training.authorise") || c.rec.supervisor_id === c.me) },
    { action: "restore", label: "Restore", primary: true, sign: "Approved", done: "In force again.", fields: [{ key: "reason", label: "Why the doubt is answered", type: "textarea" }], when: (c) => c.rec.status === "suspended" && c.can("training.authorise") && c.rec.user_id !== c.me },
    { action: "withdraw", label: "Withdraw", done: "Withdrawn. The person needs a new assessment to be authorised again.", fields: [reason], when: (c) => ["active", "suspended"].includes(c.rec.status) && c.can("training.authorise") },
  ],
  children: [needs], signatureLabel: () => "Authorised",
};

// ---- exceptions ----------------------------------------------------------------------------------------------------------------------------------
const WAIVER: Record<string, string> = { waiver: "Not needed for this person", equivalence: "Equivalent training elsewhere", extension: "More time" };
const waivers: KindSpec = {
  base: T, plural: "Exceptions", intro: "Where somebody need not do a piece of training, did it elsewhere, or gets more time. Each has a reason and an end, and is decided by somebody other than who asked.",
  createLabel: "Ask for an exception", leadersCreate: `${T.api}/workspace`, createPermission: "training.manage", searchHint: "Number or person", openLabel: "Waiting for a decision only",
  create: [{ key: "kind", label: "Kind", type: "select", options: list(WAIVER) }, look("user_id", "Person", "people", { byId: true }), ...subject("For"), { key: "reason", label: "Reason", type: "textarea", hint: "Why this is acceptable for the product and the patient, not only for the plan." },
    { key: "evidence", label: "Certificate or record of the other training", type: "text", showIf: (v) => v.kind === "equivalence" }, { key: "file_id", label: "Its copy", type: "upload", optional: true, showIf: (v) => v.kind === "equivalence" }, { key: "valid_until", label: "Until", type: "date", hint: "For more time: the new due date." }],
  createBody: withoutAbout,
  columns: [["Person", (r) => r.person_name], ["Kind", (r) => WAIVER[r.kind]], ["For", (r) => <>{r.ref}<div className="hint">{r.title}</div></>], ["Until", (r) => r.valid_until], ["Asked by", (r) => r.requested_by_name]],
  status: { proposed: ["waiting for a decision", "warn"], approved: ["approved", "good"], refused: ["refused", "neutral"], ended: ["ended", "neutral"] }, heading: (r) => `${WAIVER[r.kind]}: ${r.person_name}`,
  sections: (r, tz) => [["Exception", [["Person", person(r.user_id, r.person_name)], ["For", `${r.ref} ${r.title ?? ""}`], ["Due date now", r.due_date], ["Until", r.valid_until], ["Reason", r.reason], ["Other training", r.evidence], ["Copy", r.file_id ? <a key="f" href={`/api/v1/files/${r.file_id}`}>{r.file_name}</a> : null], ["Asked by", r.requested_by_name], ["On", formatDateTime(r.requested_at, tz)]]],
    ["Decision", r.decided_by_name ? [["Decided by", r.decided_by_name], ["On", formatDateTime(r.decided_at, tz)], ["Comment", r.decide_note], ["Ended because", r.end_reason]] : []]],
  steps: [
    { action: "decide", label: "Decide", primary: true, sign: "Decided", done: "The decision is recorded.", fields: [{ key: "approve", label: "Approve the exception?", type: "bool" }, { key: "note", label: "Comment", type: "textarea", optional: true, hint: "Needed when you refuse." }],
      summary: (r, v) => `${v.approve === "yes" ? "Approve" : "Refuse"} ${r.number} for ${r.person_name}, ${r.ref}, until ${formatDate(r.valid_until)}.`, when: (c) => c.rec.status === "proposed" && c.can("training.approve") && ![c.rec.user_id, c.rec.requested_by].includes(c.me) },
    { action: "end", label: "End it now", done: "Ended. The training is needed again.", fields: [reason], when: (c) => c.rec.status === "approved" && c.can("training.approve") },
  ],
  signatureLabel: (m) => (m === "rejected" ? "Refused" : "Approved"),
};

// ---- training needs --------------------------------------------------------------------------------------------------------------------------------
const SOURCES: Record<string, string> = { deviation: "Deviation", capa: "CAPA", audit: "Audit or inspection", change: "Change", complaint: "Complaint", performance: "Observation at work", role_change: "New role or duties", absence: "Return after a long absence", regulation: "New regulation or guideline", request: "Request by the person" };
const REFERS = ["deviation", "capa", "audit", "change", "complaint"];
const trainingNeeds: KindSpec = {
  base: T, plural: "Training needs", intro: "Questions from deviations, changes, audits and daily work: would training help? A responsible person answers each one, and “no training” is an answer too.",
  createLabel: "Raise a training need", leadersCreate: `${T.api}/workspace`, createPermission: ["training.read", "training.manage", "training.deliver", "training.effect", "training.qualify", "training.approve", "deviation.triage", "deviation.investigate", "capa.manage", "change.assess", "audit.manage"], searchHint: "Number, title or source", openLabel: "Open only",
  create: [{ key: "source", label: "Because of", type: "select", options: list(SOURCES) }, { key: "source_ref", label: "Its number", type: "text", optional: true, showIf: (v) => REFERS.includes(v.source), hint: "e.g. DEV-2026-0004" }, { key: "title", label: "What people cannot do or do not know", type: "text" },
    { key: "detail", label: "What happened, and who is affected", type: "textarea" }],
  columns: [["Title", (r) => r.title], ["Because of", (r) => <>{SOURCES[r.source]}{r.source_ref && <div className="hint">{r.source_ref}</div>}</>], ["Raised", (r, tz) => formatDateTime(r.raised_at, tz)], ["By", (r) => r.raised_by_name], ["Due", (r) => r.due_date ?? "—"]],
  status: { open: ["to decide", "warn"], training: ["training is running", "info"], no_training: ["no training needed", "neutral"], closed: ["closed", "good"] }, heading: (r) => r.title,
  sections: (r, tz) => [["Need", [["Because of", `${SOURCES[r.source]}${r.source_ref ? ` ${r.source_ref}` : ""}`], ["What happened", r.detail], ["Raised by", r.raised_by_name], ["On", formatDateTime(r.raised_at, tz)]]],
    ["Decision", r.decided_by_name ? [["Training", r.ref ? `${r.ref} ${r.training_title ?? ""}` : "none"], ["Reason", r.decide_note], ["Due", r.due_date], ["Decided by", r.decided_by_name], ["On", formatDateTime(r.decided_at, tz)]] : []], ["Closing", r.closed_by_name ? [["What it achieved", r.close_note], ["Closed by", r.closed_by_name]] : []]],
  steps: [
    { action: "decide", label: "Decide", primary: true, done: "Decided.", explain: () => "Training helps when people did not know or could not do something. For an unclear procedure, a missing tool or too little time, something else has to change.", when: (c) => c.rec.status === "open" && c.can("training.manage"),
      fields: [{ key: "training", label: "Is training the answer?", type: "bool" }, { key: "note", label: "Why", type: "textarea" }, ...subject("With", { showIf: (v) => v.training === "yes" }), { key: "due_date", label: "Due", type: "date", initial: () => inDays(14), showIf: (v) => v.training === "yes" }, ...audience.map((f) => ({ ...f, showIf: (v: Record<string, string>) => v.training === "yes" }))],
      post: (rec, _row, b) => [at("needs", rec, "decide"), { ...toAudience(withoutAbout(b)), row_version: rec.row_version }] },
    { action: "close", label: "Close", primary: true, done: "Closed.", fields: [{ key: "note", label: "What the training achieved", type: "textarea" }], when: (c) => c.rec.status === "training" && (c.can("training.manage") || c.can("training.effect")) && !c.children.people?.some((p) => p.status === "assigned") },
  ],
  children: [{ key: "people", title: "Who is trained", columns: [["Person", (x) => person(x.user_id, x.full_name)], ["Due", (x) => x.due_date], ["Status", (x) => <span className={`chip chip-${x.status === "completed" ? "good" : x.status === "cancelled" ? "neutral" : "warn"}`}>{x.status === "assigned" ? "to do" : w(x.status)}</span>], ["Completed", (x) => (x.completed_at ? str(x.completed_at).slice(0, 10) : "—")]] }],
};

export const TRAINING: Record<string, KindSpec> = { courses, sessions, activities, practicals, authorisations, waivers, needs: trainingNeeds };
