import { useState } from "react";

import { Icon } from "../../lib/icons";
import { useT } from "../../lib/i18n";
import { StatusBadge, type BadgeTone } from "./Data";

/**
 * Harness-specific primitives: runtime state, model routing and execution logs.
 *
 * These are presentation-only. Every value must come from the host's real
 * bootstrap/runtime data — none of them invent a state.
 */

export type RuntimeMode = "live" | "degraded" | "offline" | "checking";

export interface RuntimeStatusProps {
  mode: RuntimeMode;
  label: string;
  detail?: string;
  compact?: boolean;
}

const RUNTIME_TONE: Record<RuntimeMode, BadgeTone> = {
  live: "ok",
  degraded: "warn",
  offline: "bad",
  checking: "mute",
};

/** Runtime indicator used by the workspace header and the conversation stage. */
export function RuntimeStatus({ mode, label, detail, compact = false }: RuntimeStatusProps) {
  return (
    <span className={`rf-runtime rf-runtime--${mode}`} title={detail ?? label}>
      <span className={`rf-dot rf-dot--${RUNTIME_TONE[mode]}`} />
      <span className="rf-runtime-label">{label}</span>
      {!compact && detail ? <span className="rf-runtime-detail">{detail}</span> : null}
    </span>
  );
}

export interface ModelBadgeProps {
  model: string;
  provider?: string;
  compact?: boolean;
}

/** Current model / routing mode, read from the user's real selection. */
export function ModelBadge({ model, provider, compact = false }: ModelBadgeProps) {
  return (
    <span className="rf-model-badge" title={provider ? `${provider} · ${model}` : model}>
      <Icon name="model" size={12} />
      <span className="rf-model-name mono">{model}</span>
      {!compact && provider ? <span className="rf-model-provider">{provider}</span> : null}
    </span>
  );
}

export type ExecutionStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "cancelled"
  | "waiting_approval";

export interface ExecutionLogEntry {
  id: string;
  ts: string;
  agent?: string;
  type: string;
  tool?: string;
  status: ExecutionStatus;
  message?: string;
  detail?: string;
}

const STATUS_TONE: Record<ExecutionStatus, BadgeTone> = {
  pending: "mute",
  running: "info",
  completed: "ok",
  failed: "bad",
  cancelled: "warn",
  waiting_approval: "warn",
};

const STATUS_LABEL: Record<ExecutionStatus, string> = {
  pending: "hx.statusWaiting",
  running: "hx.statusRunning",
  completed: "hx.statusDone",
  failed: "hx.statusFailed",
  cancelled: "hx.statusCancelled",
  waiting_approval: "hx.statusAwaitAuth",
};

export interface ExecutionLogProps {
  entries: ExecutionLogEntry[];
  empty?: React.ReactNode;
  maxHeight?: number;
}

/** Compact, scannable execution log with expandable detail. */
export function ExecutionLog({ entries, empty, maxHeight = 320 }: ExecutionLogProps) {
  const t = useT();
  if (entries.length === 0) {
    return <div className="rf-log-empty">{empty ?? t("hx.noEntries")}</div>;
  }
  return (
    <ol className="rf-log" style={maxHeight ? { maxHeight } : undefined}>
      {entries.map((entry) => (
        <li key={entry.id} className={`rf-log-row rf-log-row--${entry.status}`}>
          <span className="rf-log-time mono">{entry.ts}</span>
          <span className="rf-log-main">
            <span className="rf-log-head">
              {entry.agent ? <span className="rf-log-agent">{entry.agent}</span> : null}
              <span className="rf-log-type">{entry.type}</span>
              {entry.tool ? <code className="rf-log-tool">{entry.tool}</code> : null}
              <StatusBadge tone={STATUS_TONE[entry.status]} label={t(STATUS_LABEL[entry.status])} dot />
            </span>
            {entry.message ? <span className="rf-log-message">{entry.message}</span> : null}
            {entry.detail ? <pre className="rf-log-detail">{entry.detail}</pre> : null}
          </span>
        </li>
      ))}
    </ol>
  );
}

export interface ToolCallItemProps {
  name: string;
  status: ExecutionStatus;
  args?: string;
  result?: string;
  defaultOpen?: boolean;
}

/** One collapsible tool invocation; arguments and result stay monospace. */
export function ToolCallItem({ name, status, args, result, defaultOpen = false }: ToolCallItemProps) {
  const t = useT();
  const [open, setOpen] = useState(defaultOpen);
  const expandable = Boolean(args || result);
  return (
    <div className={`rf-tool-call rf-tool-call--${status}`}>
      <button
        type="button"
        className="rf-tool-call-head"
        onClick={() => expandable && setOpen((value) => !value)}
        aria-expanded={open}
        disabled={!expandable}
      >
        <Icon name={open ? "chevronDown" : "chevronRight"} size={13} />
        <code className="rf-tool-call-name">{name}</code>
        <StatusBadge tone={STATUS_TONE[status]} label={t(STATUS_LABEL[status])} />
      </button>
      {open && expandable ? (
        <div className="rf-tool-call-body">
          {args ? (
            <div className="rf-tool-call-section">
              <span className="rf-tool-call-label">{t("hx.args")}</span>
              <pre className="rf-tool-call-pre">{args}</pre>
            </div>
          ) : null}
          {result ? (
            <div className="rf-tool-call-section">
              <span className="rf-tool-call-label">{t("hx.result")}</span>
              <pre className="rf-tool-call-pre">{result}</pre>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
