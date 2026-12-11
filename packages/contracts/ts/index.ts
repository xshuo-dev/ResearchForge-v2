/**
 * ResearchForge event contracts (TypeScript side).
 *
 * The canonical wire format is `rf.task.event.v1`, produced by
 * `runtime/adapters/openhands/events.py` and written to `<workspace>/execution.log`.
 * The Python side of this package (`packages/contracts/python/rf_contracts`) must stay
 * byte-compatible with the types below; `tests/contracts` verifies both against the
 * real P0 execution logs.
 */
export * from "./types";
export * from "./client";
export * from "./mapping";

/** Only schema this desktop version understands. */
export const SCHEMA = "rf.task.event.v1";

/** Event kinds an adapter may emit (matches runtime/adapters/openhands/events.py). */
export const EVENT_TYPES = [
  "task.created",
  "task.started",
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
  "task.cancellation_failed",
  "runtime.log",
  "token.usage",
  "task.ready",
  "task.waiting_dependency",
  "task.retrying",
  "agent.dispatched",
  "agent.started",
  "agent.completed",
  "agent.failed",
  "agent.retrying",
  "dag.started",
  "dag.node.completed",
  "dag.node.failed",
  "dag.completed",
  "dag.failed",
  "dag.cancelled",
  "dag.interrupted",
  "artifact.missing",
  "artifact.rejected",
  "artifact.registered",
  "workspace.violation",
  "deliverable.registered",
] as const;

export type EventType = (typeof EVENT_TYPES)[number];

/** Kinds that move a run into a terminal state. */
export const TERMINAL_EVENT_TYPES = ["task.completed", "task.failed", "task.cancelled"] as const;

/** Top-level keys every record must carry. */
export const RECORD_KEYS = ["schema", "task_id", "seq", "ts", "type", "source", "payload"] as const;

export const SOURCE_KEYS = ["runtime", "raw_event_type", "raw_event_id"] as const;

/**
 * Minimal structural validation used by the desktop shell before it renders a run.
 * Returns a list of human readable problems; empty list means the record is usable.
 * This never throws and never mutates the record.
 */
export function validateRecord(record: unknown): string[] {
  const problems: string[] = [];
  if (record === null || typeof record !== "object") return ["record is not an object"];
  const value = record as Record<string, unknown>;
  for (const key of RECORD_KEYS) {
    if (!(key in value)) problems.push(`missing key: ${key}`);
  }
  if (typeof value.schema === "string" && value.schema !== SCHEMA) {
    problems.push(`unexpected schema: ${String(value.schema)}`);
  }
  if (typeof value.seq !== "number" || !Number.isInteger(value.seq) || (value.seq as number) < 1) {
    problems.push("seq must be a positive integer");
  }
  if (typeof value.type === "string" && !(EVENT_TYPES as readonly string[]).includes(value.type)) {
    problems.push(`unknown event type: ${value.type}`);
  }
  const source = value.source;
  if (source === null || typeof source !== "object") {
    problems.push("source must be an object");
  } else {
    for (const key of SOURCE_KEYS) {
      if (!(key in (source as Record<string, unknown>))) problems.push(`missing source key: ${key}`);
    }
  }
  const payload = value.payload;
  if (payload === null || typeof payload !== "object" || Array.isArray(payload)) {
    problems.push("payload must be an object");
  }
  return problems;
}

/** Derive a run state from its event list (last terminal win). */
export function deriveRunState(events: readonly { type: string }[]): string {
  let state = "unknown";
  for (const event of events) {
    if (event.type === "task.completed") state = "completed";
    else if (event.type === "task.failed") state = "failed";
    else if (event.type === "task.cancelled") state = "cancelled";
  else if (event.type === "task.cancellation_failed") state = "failed_cancellation";
    else if (event.type === "task.paused") state = "paused";
    else if (event.type === "task.started" && state === "unknown") state = "running";
  }
  return state;
}
