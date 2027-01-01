// My tasks: everything waiting for the person, overdue first, by what is asked of them. The list is worked out from the
// records each time: a task goes away only when the step behind it has really been done.
import { useState } from "react";
import type { MyAssignment } from "../api/types";
import { Icon } from "../components/icons";
import { Empty, ErrorBanner, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { formatDate } from "../lib/dates";
import { Link } from "../lib/router";
import { useSession } from "../lib/session";
import { TASK_GROUPS, areaOf, useTasks, type TaskGroup } from "../lib/tasks";
import { useApi } from "../lib/useApi";
import { TaskItem } from "./Home";

type Choice = "all" | "overdue" | TaskGroup | "done";

export function MyTasks() {
  const { me } = useSession();
  const { tasks, loaded, failed } = useTasks();
  const [choice, setChoice] = useState<Choice>("all");
  const [words, setWords] = useState("");
  const [area, setArea] = useState("");
  const training = me.modules.some((m) => m.code === "training");
  const zone = me.tenant.time_zone;
  const late = tasks.filter((t) => t.overdue);
  const tabs: { code: Choice; label: string; n?: number }[] = [{ code: "all", label: "All", n: tasks.length }, { code: "overdue", label: "Overdue", n: late.length },
    ...TASK_GROUPS.map((g) => ({ ...g, n: tasks.filter((t) => t.group === g.code).length })).filter((g) => g.n > 0 || g.code === choice),
    ...(training ? [{ code: "done" as const, label: "Completed training" }] : [])];
  const shown = tasks.filter((t) => (choice === "all" || (choice === "overdue" ? t.overdue : t.group === choice)) && `${t.text} ${t.hint ?? ""}`.toLowerCase().includes(words.trim().toLowerCase())
    && (!area || areaOf(t)?.code === area));
  const areas = [...new Map(tasks.flatMap((t) => { const a = areaOf(t); return a ? [[a.code, a.module] as [string, string]] : []; }))].map(([value, label]) => ({ value, label }));
  const parts = choice === "all"
    ? [{ code: "overdue", label: "Overdue", items: shown.filter((t) => t.overdue) }, ...TASK_GROUPS.map((g) => ({ ...g, items: shown.filter((t) => !t.overdue && t.group === g.code) }))].filter((p) => p.items.length)
    : [{ code: choice, label: tabs.find((t) => t.code === choice)?.label ?? "", items: shown }];
  return (
    <>
      <PageHeader title="My tasks" intro="Everything that waits for you, in all modules. A task leaves this list when its step is done and recorded." />
      <div className="tabs" role="tablist" aria-label="Kind of task">{tabs.map((t) => (
        <button key={t.code} role="tab" aria-selected={choice === t.code} onClick={() => setChoice(t.code)}>{t.label}{t.n !== undefined && <span className="tab-count">{t.n}</span>}</button>))}</div>
      {choice === "done" ? <DoneTraining zone={zone} /> : failed ? <Empty title="Your tasks could not be loaded">Reload the page to try again.</Empty> : !loaded ? <Loading /> : (
        <>
          {(tasks.length > 8 || areas.length > 1) && <div className="filters"><TextField label="Search these tasks" value={words} onChange={setWords} placeholder="Number, title or person" />
            {areas.length > 1 && <SelectField label="Module" value={area} onChange={setArea} options={[{ value: "", label: "All modules" }, ...areas]} />}</div>}
          {shown.length === 0 ? <Empty title={words || area ? "No task matches" : choice === "overdue" ? "Nothing is overdue" : "Nothing is waiting for you"} />
            : parts.map((p) => <section key={p.code} className={`card${p.code === "overdue" ? " card-late" : ""}`}>
                <h2>{p.code === "overdue" && <Icon name="alert" />}{p.label} ({p.items.length})</h2>
                <ul className="plain task-list">{p.items.map((t) => <TaskItem key={`${t.group}-${t.id}`} task={t} zone={zone} />)}</ul></section>)}
        </>)}
    </>
  );
}

function DoneTraining({ zone }: { zone: string }) {
  const list = useApi<MyAssignment[]>("/api/v1/training/mine?include_done=true");
  if (list.error) return <ErrorBanner error={list.error} />;
  if (!list.data) return <Loading />;
  const done = list.data.filter((a) => a.status === "completed").sort((a, b) => (b.completed_at ?? "").localeCompare(a.completed_at ?? ""));
  if (!done.length) return <Empty title="No completed training yet" />;
  return <section className="card"><h2>Completed training ({done.length})</h2><ul className="plain task-list">{done.map((a) => (
    <li key={a.id}><div><Link to={`/training/${a.id}`}>{a.number} {a.title} v{a.version_no}</Link></div><span className="when"><Icon name="check" size={14} />{formatDate(a.completed_at, zone)}</span></li>))}</ul></section>;
}
