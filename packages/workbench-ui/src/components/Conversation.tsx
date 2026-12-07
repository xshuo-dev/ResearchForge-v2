import { useState } from "react";

import type { RfEvent } from "../lib/types";
import { formatClock, payloadText } from "../lib/format";
import { useT, tStatic } from "../lib/i18n";

interface Props {
  events: RfEvent[];
  onOpenFile: (path: string) => void;
}

const NARRATIVE = new Set([
  "task.input",
  "agent.message",
  "tool.started",
  "tool.finished",
  "tool.error",
  "artifact.created",
  "approval.requested",
  "approval.granted",
  "approval.denied",
  "task.paused",
  "task.interrupted",
  "task.completed",
  "task.failed",
  "task.cancelled",
  "runtime.log",
]);

export default function Conversation({ events, onOpenFile }: Props) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const t = useT();

  const narrative = events.filter((event) => NARRATIVE.has(event.type));

  const toggle = (key: string) =>
    setExpanded((previous) => ({ ...previous, [key]: !previous[key] }));

  return (
    <div className="conversation">
      <div className="replay-banner">
        <span className="badge warn">{t("cv.replayBadge")}</span>
        <span>
          {t("cv.replayNote")}
        </span>
      </div>

      {narrative.map((event) => {
        const payload = event.payload ?? {};
        const expandKey = `${event.task_id}:${event.seq}`;
        const isOpen = expanded[expandKey] ?? false;

        if (event.type === "task.input") {
          return (
            <div key={event.seq} className="msg msg-user">
              <div className="msg-head">
                <span className="msg-who">{t("cv.operator")}</span>
                <span className="msg-time">{formatClock(event.ts)}</span>
              </div>
              <div className="msg-body">{payloadText(payload, "text")}</div>
            </div>
          );
        }

        if (event.type === "agent.message") {
          const text = payloadText(payload, "text");
          return (
            <div key={event.seq} className="msg msg-agent">
              <div className="msg-head">
                <span className="msg-who">
                  Research Agent
                  <span className="msg-tag">{t("cv.historyRecord")}</span>
                </span>
                <span className="msg-time">{formatClock(event.ts)}</span>
              </div>
              <div className="msg-body">{text}</div>
            </div>
          );
        }

        if (event.type === "tool.started" || event.type === "tool.finished" || event.type === "tool.error") {
          return (
            <div key={event.seq} className={`tool-row tone-${event.type === "tool.error" ? "bad" : "info"}`}>
              <span className="tool-icon" aria-hidden>
                {event.type === "tool.started" ? "▶" : event.type === "tool.error" ? "!" : "✓"}
              </span>
              <div className="tool-main">
                <div className="tool-title">
                  <span className="tool-name">{payloadText(payload, "tool_name") || "tool"}</span>
                  <span className="tool-kind">{event.type}</span>
                  <code className="tool-call-id">{payloadText(payload, "tool_call_id").slice(0, 14)}</code>
                  {typeof payload.exit_code === "number" && (
                    <span className={`pill ${payload.exit_code === 0 ? "ok" : "bad"}`}>
                      exit {String(payload.exit_code)}
                    </span>
                  )}
                </div>
                <ToolDetail event={event} open={isOpen} onToggle={() => toggle(expandKey)} />
              </div>
              <span className="tool-time">{formatClock(event.ts)}</span>
            </div>
          );
        }

        if (event.type === "artifact.created") {
          const path = payloadText(payload, "path");
          return (
            <button key={event.seq} className="artifact-chip" onClick={() => onOpenFile(path)} title={t("cv.openPreview")}>
              <span className="artifact-icon">{iconFor(path)}</span>
              <span className="artifact-name">{path}</span>
              <span className="artifact-bytes">{String(payload.bytes ?? "")} B</span>
            </button>
          );
        }

        if (event.type.startsWith("approval.")) {
          const tone = event.type === "approval.denied" ? "bad" : event.type === "approval.granted" ? "ok" : "warn";
          return (
            <div key={event.seq} className="system-row">
              <span className={`badge ${tone}`}>{event.type}</span>
              <span className="system-text">{payloadText(payload, "message") || payloadText(payload, "reason")}</span>
            </div>
          );
        }

        if (event.type === "task.completed" || event.type === "task.failed" || event.type === "task.cancelled") {
          const artifacts = Array.isArray(payload.artifacts) ? (payload.artifacts as string[]) : [];
          const tone = event.type === "task.completed" ? "ok" : event.type === "task.cancelled" ? "warn" : "bad";
          return (
            <div key={event.seq} className={`terminal-card tone-${tone}`}>
              <div className="terminal-head">
                <span className={`badge ${tone}`}>{event.type}</span>
                <span className="terminal-time">{formatClock(event.ts)}</span>
              </div>
              <p className="terminal-text">
                {event.type === "task.completed"
                  ? t("cv.taskDone", { n: artifacts.length })
                  : payloadText(payload, "error") || payloadText(payload, "reason") || t("cv.taskAborted")}
              </p>
              {artifacts.length > 0 && (
                <div className="terminal-artifacts">
                  {artifacts.map((path) => (
                    <button key={path} className="artifact-chip" onClick={() => onOpenFile(path)}>
                      <span className="artifact-icon">{iconFor(path)}</span>
                      <span className="artifact-name">{path}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          );
        }

        // runtime.log and any residual narrative type
        const level = payloadText(payload, "level") || "info";
        if (level === "info" && event.type === "runtime.log" && !payloadText(payload, "message")) {
          return null;
        }
        return (
          <div key={event.seq} className={`system-row level-${level}`}>
            <span className="system-type">{event.type}</span>
            <span className="system-text">
              {payloadText(payload, "message") || payloadText(payload, "reason") || JSON.stringify(payload).slice(0, 200)}
            </span>
            <span className="system-time">{formatClock(event.ts)}</span>
          </div>
        );
      })}
    </div>
  );
}

function ToolDetail({ event, open, onToggle }: { event: RfEvent; open: boolean; onToggle: () => void }) {
  const payload = event.payload ?? {};
  const action = payload.action as Record<string, unknown> | undefined;
  const command = action && typeof action === "object" ? actionText(action) : "";
  const observation = payload.observation as Record<string, unknown> | undefined;
  const observationText =
    observation && typeof observation === "object" ? String(observation.text ?? "") : "";
  const error = payloadText(payload, "error");
  const body = command || observationText || error || payloadText(payload, "summary");
  if (!body) return null;
  const shown = open || body.length <= 220 ? body : `${body.slice(0, 220)}…`;
  return (
    <div className="tool-detail">
      <pre className="tool-pre">{shown}</pre>
      {body.length > 220 && (
        <button className="link" onClick={onToggle}>
          {open ? tStatic("cv.collapse") : tStatic("cv.expand")}
        </button>
      )}
    </div>
  );
}

function actionText(action: Record<string, unknown>): string {
  const command = action.command ?? action.kind ?? "";
  const path = action.path ?? "";
  if (command && path) return `${String(command)} ${String(path)}`;
  return String(command || path || JSON.stringify(action).slice(0, 180));
}

export function iconFor(path: string): string {
  const ext = path.split(".").pop()?.toLowerCase() ?? "";
  switch (ext) {
    case "csv":
      return "▦";
    case "png":
    case "jpg":
    case "jpeg":
      return "◫";
    case "md":
      return "¶";
    case "py":
      return "⌘";
    case "json":
      return "{}";
    case "log":
      return "≡";
    default:
      return "•";
  }
}
