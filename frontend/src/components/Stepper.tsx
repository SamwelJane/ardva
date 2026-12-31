// The steps of a process in order: what is done and by whom, where it stands, and what is still to come. A step without
// a recorded signature never gets the tick of a signed one.
import type React from "react";
import { Icon } from "./icons";

export type Step = { label: string; state: "done" | "unsigned" | "current" | "next" | "stopped"; detail?: React.ReactNode };

export function Stepper({ steps, label }: { steps: Step[]; label: string }) {
  return (
    <ol className="stepper" aria-label={label}>{steps.map((s, i) => (
      <li key={s.label} className={`step ${s.state}`} aria-current={s.state === "current" ? "step" : undefined}>
        <span className="step-dot" aria-hidden="true">{s.state === "done" ? <Icon name="check" size={16} /> : s.state === "stopped" ? <Icon name="ban" size={16} /> : s.state === "unsigned" ? <Icon name="dash" size={16} /> : i + 1}</span>
        <span className="step-text"><span className="step-name">{s.label}<span className="sr-only">{s.state === "done" ? ", done" : s.state === "stopped" ? ", ended here" : s.state === "unsigned" ? ", no signature recorded" : s.state === "current" ? ", now" : ", to come"}</span></span>
          {s.detail && <span className="step-detail">{s.detail}</span>}</span>
      </li>))}</ol>
  );
}
