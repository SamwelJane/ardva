// The record's lifecycle in one panel with what comes next: the steps with who did each and when, where it waits now
// and for whom, and the buttons of the steps this person may take.
import type React from "react";
import { formatDate } from "../lib/dates";
import { LIFECYCLES, stagesOf } from "../lib/lifecycles";
import type { Rec } from "../pages/qualitySpecs";
import { Stepper, type Step } from "./Stepper";

export function lifecycleSteps(kind: string, rec: Rec, children: Record<string, Rec[]>, zone: string): Step[] | null {
  const life = LIFECYCLES[kind];
  if (!life) return null;
  const { passed, ended } = stagesOf(life, rec);
  const steps: Step[] = passed.map(({ stage, state }) => {
    const who = stage.by && rec[stage.by], when = stage.on && rec[stage.on];
    const wait = typeof stage.wait === "function" ? stage.wait(rec, children) : stage.wait;
    return { label: stage.label, state, detail: state === "done" ? (who || when) && <>{who}{who && when && <br />}{when && formatDate(when, zone)}</> : state === "current" ? wait : undefined };
  });
  return ended ? [...steps, { label: ended, state: "stopped" }] : steps;
}

export function LifecyclePanel({ kind, rec, records = {}, zone, children, idle }:
  { kind: string; rec: Rec; records?: Record<string, Rec[]>; zone: string; children?: React.ReactNode; idle?: string }) {
  const steps = lifecycleSteps(kind, rec, records, zone);
  if (!steps && !children) return null;
  const going = steps?.some((s) => s.state === "current");
  return (
    <section className="panel flow" aria-label="Where this record stands">
      {steps && <Stepper label="Steps of this record" steps={steps} />}
      {children ? <div className="next-step"><h2>Next step</h2>{children}</div>
        : going && idle && <p className="next-step hint">{idle}</p>}
    </section>
  );
}
