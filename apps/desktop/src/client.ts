import { invoke } from "@tauri-apps/api/core";

import type {
  Bootstrap,
  EventLog,
  FileNode,
  History,
  Preview,
  RunInfo,
  StopResult,
  WorkbenchClient,
} from "@rf/contracts";

/**
 * The Tauri implementation of `WorkbenchClient`.
 *
 * Every call maps to one registered Rust command. There is no command here that
 * accepts a shell string, and there is no HTTP transport in this file: the IPC
 * channel is the only process boundary the UI can cross.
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

export const clearHistory = () => invoke<History>("clear_history");

export const requestStop = (runId: string) => invoke<StopResult>("request_stop", { runId });

export function errorMessage(error: unknown): string {
  if (typeof error === "string") return error;
  if (error instanceof Error) return error.message;
  return JSON.stringify(error);
}

export const tauriClient: WorkbenchClient = {
  bootstrap,
  listRuns,
  readEvents,
  listFiles,
  previewFile,
  recordOpen,
  clearHistory,
  requestStop,
  errorMessage,
};
