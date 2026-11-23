import type { ReactNode } from "react";

import { Icon, type IconName } from "../../lib/icons";
import { StatusBadge, type BadgeTone } from "./Data";

export type TimelineStepState = "done" | "active" | "pending" | "error";

export interface TimelineStep {
  id: string;
  label: ReactNode;
  state: TimelineStepState;
  note?: ReactNode;
  icon?: IconName;
}

export interface TaskTimelineProps {
  steps: TimelineStep[];
  className?: string;
}

/** Vertical stage timeline for multi-step runs (research, agent, pipelines). */
export function TaskTimeline({ steps, className }: TaskTimelineProps) {
  return (
    <ol className={["rf-timeline", className ?? ""].filter(Boolean).join(" ")}>
      {steps.map((step, index) => (
        <li key={step.id} className={`rf-timeline-item is-${step.state}`}>
          <span className="rf-timeline-node">
            {step.state === "done" ? (
              <Icon name="check" size={13} />
            ) : step.state === "error" ? (
              <Icon name="close" size={13} />
            ) : step.state === "active" ? (
              <span className="rf-timeline-pulse" />
            ) : null}
            {step.state === "pending" && index === 0 ? null : null}
            <span className="rf-timeline-connector" />
          </span>
          <div className="rf-timeline-body">
            <div className="rf-timeline-head">
              <strong>{step.label}</strong>
              {step.icon ? <Icon name={step.icon} size={14} /> : null}
            </div>
            {step.note ? <p className="rf-timeline-note">{step.note}</p> : null}
          </div>
        </li>
      ))}
    </ol>
  );
}

export interface AgentStatusProps {
  state: string;
  label?: ReactNode;
  sublabel?: ReactNode;
  tone?: BadgeTone;
  className?: string;
}

/** Summarises an agent / task lifecycle state with a coloured chip. */
export function AgentStatus({ state, label, sublabel, tone, className }: AgentStatusProps) {
  const resolved: BadgeTone =
    tone ??
    (state === "completed" || state === "succeeded" || state === "success"
      ? "ok"
      : state === "failed" || state === "error"
        ? "bad"
        : state === "running" || state === "active"
          ? "info"
          : state === "cancelled" || state === "paused" || state === "waiting"
            ? "warn"
            : "mute");
  return (
    <span className={["rf-agent-status", className ?? ""].filter(Boolean).join(" ")}>
      <StatusBadge tone={resolved} label={label ?? state} dot />
      {sublabel ? <span className="rf-agent-status-sub">{sublabel}</span> : null}
    </span>
  );
}

export default TaskTimeline;
