import { invoke } from "@tauri-apps/api/core";

import type {
  Bootstrap,
  EventLog,
  FileNode,
  History,
  Preview,
  RunInfo,
  StopResult,
} from "@rf/contracts";

/**
 * The single place the UI talks to the Rust backend. Every call maps to one
 * registered Tauri command; there is no command here that takes a shell string,
 * and no network transport at all (the IPC channel is the process boundary).
 */

export const bootstrap = () => invoke<Bootstrap>("bootstrap");

export const listRuns = () => invoke<RunInfo[]>("list_runs");

export const readEvents = (runId: string) => invoke<EventLog>("read_events", { runId });

export const listFiles = (runId: string) =>
  invoke<{ runId: string; files: FileNode[] }>("list_files", { runId });

export const previewFile = (runId: string, path: string) =>
  invoke<Preview>("preview_file", { runId, path });

export const recordOpen = (runId: string, title: string, records: number, taskState: string) =>
  invoke<History>("record_open", { runId, title, records, taskState });

export const loadHistory = () => invoke<History>("load_history");

export const clearHistory = () => invoke<History>("clear_history");

export const auditTail = (limit = 40) =>
  invoke<{ entries: unknown[] }>("audit_tail", { limit });

export const setWorkspaceRoot = (root: string) =>
  invoke<{ root: string }>("set_workspace_root", { root });

export const requestStop = (runId: string) => invoke<StopResult>("request_stop", { runId });

export function errorMessage(error: unknown): string {
  if (typeof error === "string") return error;
  if (error instanceof Error) return error.message;
  return JSON.stringify(error);
}
