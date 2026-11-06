import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

import type {
  Bootstrap,
  EventLog,
  FileNode,
  History,
  HostInfo,
  LiveClient,
  LiveRunInfo,
  LiveTaskInfo,
  Preview,
  ProjectInfo,
  RfEvent,
  RunInfo,
  StartAgentRunRequest,
  StartRunRequest,
  StartRunResult,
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

// ------------------------------------------------------------ live harness (P1)
//
// The sidecar speaks snake_case rows (SQLite column names) and wraps lists in
// objects. The UI contract is camelCase arrays, so every call is normalised
// here -- host adapters translate, the workbench never guesses.

type Raw = Record<string, unknown>;

const asArray = <T,>(value: unknown, key: string): T[] => {
  if (Array.isArray(value)) return value as T[];
  if (value && typeof value === "object" && Array.isArray((value as Raw)[key])) {
    return (value as Raw)[key] as T[];
  }
  return [];
};

const str = (value: unknown, fallback = ""): string => (typeof value === "string" ? value : fallback);
const num = (value: unknown, fallback = 0): number => (typeof value === "number" ? value : fallback);

export function normalizeProject(row: unknown): ProjectInfo {
  const r = (row ?? {}) as Raw;
  return {
    id: str(r.project_id ?? r.id),
    name: str(r.name, "(未命名项目)"),
    root: str(r.root),
    createdAt: str(r.created_at ?? r.createdAt),
    archived: Boolean(r.archived),
  };
}

export function normalizeRun(row: unknown): LiveRunInfo {
  const r = (row ?? {}) as Raw;
  return {
    id: str(r.run_id ?? r.id),
    taskId: str(r.task_id ?? r.taskId),
    attempt: num(r.attempt, 1),
    state: str(r.state, "unknown"),
    cwd: str(r.cwd),
    startedAt: (r.started_at ?? r.startedAt ?? null) as string | null,
    finishedAt: (r.finished_at ?? r.finishedAt ?? null) as string | null,
  };
}

export function normalizeTask(row: unknown): LiveTaskInfo {
  const r = (row ?? {}) as Raw;
  return {
    id: str(r.task_id ?? r.id),
    projectId: str(r.project_id ?? r.projectId),
    title: str(r.title, "(未命名任务)"),
    state: str(r.state, "unknown"),
    createdAt: str(r.created_at ?? r.createdAt),
    updatedAt: str(r.updated_at ?? r.updatedAt),
    runs: asArray<unknown>(r.runs, "runs").map(normalizeRun),
  };
}

export async function hostInfo(): Promise<HostInfo> {
  const raw = (await invoke<Raw>("host_info")) ?? {};
  const gpuRaw = asArray<Raw>(raw.gpu, "gpu");
  return {
    ...(raw as unknown as HostInfo),
    gpu: gpuRaw.map((item) => ({
      name: typeof item.name === "string" ? item.name : undefined,
      driverVersion:
        typeof item.driverVersion === "string"
          ? item.driverVersion
          : typeof item.driver === "string"
            ? item.driver
            : undefined,
      memoryBytes:
        typeof item.memoryBytes === "number"
          ? item.memoryBytes
          : typeof item.vramBytes === "number"
            ? item.vramBytes
            : undefined,
    })),
  } as HostInfo;
}

export async function listProjects(): Promise<ProjectInfo[]> {
  return asArray<unknown>(await invoke<Raw>("list_projects"), "projects").map(normalizeProject);
}

export async function createProject(name: string): Promise<ProjectInfo> {
  const created = await invoke<Raw>("create_project", { name });
  return normalizeProject((created as Raw)?.project ?? created);
}

export async function listLiveTasks(projectId?: string): Promise<LiveTaskInfo[]> {
  return asArray<unknown>(await invoke<Raw>("list_tasks", { projectId: projectId ?? null }), "tasks").map(normalizeTask);
}

export async function getLiveTask(taskId: string): Promise<LiveTaskInfo> {
  const raw = await invoke<Raw>("get_task", { taskId });
  return normalizeTask((raw as Raw)?.task ?? raw);
}

export async function startRun(request: StartRunRequest): Promise<StartRunResult> {
  const raw = (await invoke<Raw>("start_run", {
    projectId: request.projectId,
    title: request.title,
    argv: request.argv,
    approvalMode: request.approvalMode,
    timeoutSeconds: request.timeoutSeconds,
  })) as Raw;
  return {
    taskId: str(raw.taskId ?? raw.task_id),
    runId: str(raw.runId ?? raw.run_id),
    state: str(raw.state, "unknown"),
    approvalRequired: Boolean(raw.approvalRequired ?? raw.approval_required),
  };
}

export async function startAgentRun(request: StartAgentRunRequest): Promise<StartRunResult> {
  const raw = (await invoke<Raw>("start_agent_run", {
    projectId: request.projectId,
    title: request.title,
    prompt: request.prompt,
    approvalMode: request.approvalMode,
    maxIterations: request.maxIterations ?? 8,
    timeoutSeconds: request.timeoutSeconds ?? 900,
  })) as Raw;
  return {
    taskId: str(raw.taskId ?? raw.task_id),
    runId: str(raw.runId ?? raw.run_id),
    state: str(raw.state, "unknown"),
    approvalRequired: Boolean(raw.approvalRequired ?? raw.approval_required),
  };
}

export const agentRunAction = (runId: string, action: "approve" | "deny" | "cancel", note?: string) =>
  invoke<{ ok: boolean; state: string }>("agent_run_action", { runId, action, note: note ?? null });

export const approveRun = (runId: string) => invoke<{ ok: boolean; state: string }>("approve_run", { runId });

export const denyRun = (runId: string, note?: string) =>
  invoke<{ ok: boolean; state: string }>("deny_run", { runId, note: note ?? null });

export const cancelRun = (runId: string, reason?: string) =>
  invoke<{ ok: boolean; state: string; survivors?: number[] }>("cancel_run", { runId, reason: reason ?? null });

export async function subscribeEvents(taskId: string, onEvent: (event: RfEvent) => void): Promise<() => void> {
  const unlisten = await listen<RfEvent>("rf-task-event", (event) => {
    const id = (event.payload as { task_id?: string }).task_id;
    if (id && id !== taskId) return;
    onEvent(event.payload);
  });
  await invoke("stream_task_events", { taskId });
  return unlisten;
}

export const liveClient: LiveClient = {
  hostInfo,
  listProjects,
  createProject,
  listTasks: listLiveTasks,
  getTask: getLiveTask,
  startRun,
  startAgentRun,
  agentRunAction,
  approveRun,
  denyRun,
  cancelRun,
  subscribeEvents,
  errorMessage,
};
