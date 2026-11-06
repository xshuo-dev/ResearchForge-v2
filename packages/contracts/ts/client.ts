/**
 * The data boundary between a workbench host and the shared UI package.
 *
 * `apps/desktop` implements this with Tauri IPC, `apps/web` implements it with
 * HTTP against the future cloud API. The UI package never talks to a filesystem,
 * a network socket or a Tauri command directly - that is how the rendering layer
 * stays honest about where its data came from.
 */
import type {
  Bootstrap,
  EventLog,
  FileNode,
  History,
  Preview,
  RunInfo,
  StopResult,
} from "./types";

export interface WorkbenchClient {
  /** Environment, workspace root, contract version and the run list. */
  bootstrap(): Promise<Bootstrap>;
  listRuns(): Promise<RunInfo[]>;
  readEvents(runId: string): Promise<EventLog>;
  listFiles(runId: string): Promise<{ runId: string; files: FileNode[] }>;
  previewFile(runId: string, path: string): Promise<Preview>;
  recordOpen(runId: string, title: string, records: number, taskState: string): Promise<History>;
  clearHistory(): Promise<History>;
  requestStop(runId: string): Promise<StopResult>;
  errorMessage(error: unknown): string;
}
