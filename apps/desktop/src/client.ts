import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

import type {
  MarketEntry,
  SkillSummary,
  AgentProfile,
  Approval,
  ApprovalResult,
  FileMutation,
  ProjectFile,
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
const bool = (value: unknown, fallback = false): boolean => (typeof value === "boolean" ? value : fallback);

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

export async function listApprovals(status: "pending" | "all" = "pending"): Promise<Approval[]> {
  const raw = (await invoke<Raw>("list_approvals", { status })) as Raw;
  return asArray<Raw>(raw.approvals ?? raw, "approvals").map((item) => normalizeApproval(item));
}

export async function decideApproval(
  approvalId: string,
  decision: "approve" | "deny",
  note?: string,
): Promise<ApprovalResult> {
  const raw = (await invoke<Raw>("decide_approval", { approvalId, decision, note: note ?? null })) as Raw;
  return {
    approval: normalizeApproval((raw.approval ?? {}) as Raw),
    applied: Boolean(raw.applied),
    reason: raw.reason === undefined ? undefined : String(raw.reason),
  };
}

export async function loadAgentProfile(): Promise<AgentProfile> {
  const raw = (await invoke<Raw>("load_agent_profile")) as Raw;
  return normalizeProfile((raw.profile ?? {}) as Raw);
}

export async function saveAgentProfile(profile: AgentProfile): Promise<AgentProfile> {
  const raw = (await invoke<Raw>("save_agent_profile", { profile })) as Raw;
  return normalizeProfile((raw.profile ?? {}) as Raw);
}

export async function listProjectFiles(projectId: string): Promise<ProjectFile[]> {
  const raw = (await invoke<Raw>("list_project_files", { projectId })) as Raw;
  return asArray<Raw>(raw.files ?? raw, "files").map((item) => {
    const file = item as Raw;
    return {
      path: str(file.path ?? file.rel ?? file.name),
      bytes: num(file.bytes ?? file.size),
      modifiedMs: num(file.modifiedMs ?? file.modified_ms ?? file.modified),
    };
  });
}

export async function readProjectFile(projectId: string, rel: string): Promise<Preview> {
  const raw = (await invoke<Raw>("read_project_file", { projectId, rel })) as Raw;
  return { ...(raw as unknown as Preview), path: str(raw.path ?? raw.rel, rel) } as Preview;
}

export async function writeProjectFile(projectId: string, rel: string, text: string): Promise<FileMutation> {
  const raw = (await invoke<Raw>("write_project_file", { projectId, rel, text })) as Raw;
  return normalizeMutation(raw, rel);
}

export async function renameProjectFile(projectId: string, rel: string, to: string): Promise<FileMutation> {
  const raw = (await invoke<Raw>("rename_project_file", { projectId, rel, to })) as Raw;
  return normalizeMutation(raw, rel);
}

export async function deleteProjectFile(projectId: string, rel: string): Promise<FileMutation> {
  const raw = (await invoke<Raw>("delete_project_file", { projectId, rel })) as Raw;
  return normalizeMutation(raw, rel);
}

function normalizeMutation(raw: Raw, rel: string): FileMutation {
  const pending = raw.status === "pending" || Boolean(raw.approvalId ?? raw.approval_id);
  return {
    status: pending ? "pending" : "applied",
    rel: str(raw.rel ?? raw.written ?? raw.deleted ?? raw.renamed, rel),
    approvalId: raw.approvalId === undefined && raw.approval_id === undefined ? undefined : str(raw.approvalId ?? raw.approval_id),
    message: raw.message === undefined ? undefined : String(raw.message),
  };
}

function normalizeApproval(raw: Raw): Approval {
  return {
    approvalId: str(raw.approvalId ?? raw.approval_id),
    kind: str(raw.kind),
    decision: (str(raw.decision, "pending") as Approval["decision"]) ?? "pending",
    detail: (raw.detail && typeof raw.detail === "object" ? (raw.detail as Record<string, unknown>) : {}),
    requestedAt: str(raw.requestedAt ?? raw.requested_at),
    note: raw.note === undefined || raw.note === null ? null : String(raw.note),
  };
}

function normalizeProfile(raw: Raw): AgentProfile {
  return {
    prompt: str(raw.prompt),
    model: str(raw.model),
    approvalMode: str(raw.approvalMode ?? raw.approval_mode, "auto") === "always" ? "always" : "auto",
    maxIterations: num(raw.maxIterations ?? raw.max_iterations) ?? 8,
    writeApprovalMode:
      str(raw.writeApprovalMode ?? raw.write_approval_mode, "auto") === "always" ? "always" : "auto",
  };
}

export const liveClient: LiveClient = {
  hostInfo,
  listMarket: async () => {
    const raw = await invoke<Raw>("list_market");
    return {
      verified: bool(raw.verified),
      signed: bool(raw.signed),
      error: str(raw.error, ""),
      entries: asArray<Raw>(raw.entries, "entries").map(normalizeMarket),
    };
  },
  installMarket: async (id: string, force?: boolean) => {
    const raw = await invoke<Raw>("install_market", { id, force: force ?? false });
    return { entry: normalizeMarket(raw.entry as Raw), receipt: (raw.receipt as Record<string, unknown>) ?? {} };
  },
  removeMarket: async (id: string) => ({ removed: bool((await invoke<Raw>("remove_market", { id })).removed) }),
  setExtensionState: async (id: string, state: "enabled" | "disabled") => {
    const raw = await invoke<Raw>("set_extension_state", { id, stateName: state });
    return { extension: (raw.extension as Record<string, unknown>) ?? {} };
  },
  listSkills: async () => {
    const raw = await invoke<Raw>("list_skills");
    return { skills: asArray<Raw>(raw.skills, "skills").map(normalizeSkill) };
  },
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
  listApprovals,
  decideApproval,
  loadAgentProfile,
  saveAgentProfile,
  listProjectFiles,
  readProjectFile,
  writeProjectFile,
  renameProjectFile,
  deleteProjectFile,
  errorMessage,
};

function normalizeMarket(raw: Record<string, unknown>): MarketEntry {
  return {
    id: str(raw.id),
    name: str(raw.name),
    version: str(raw.version),
    publisher: str(raw.publisher),
    licence: str(raw.licence),
    digest: str(raw.digest),
    archive: str(raw.archive),
    description: str(raw.description, ""),
    category: str(raw.category, "research"),
    permissions: asArray<unknown>(raw.permissions, "permissions").map((item) => str(item)),
    available: bool(raw.available),
    unavailableReason: str(raw.unavailableReason, ""),
    bytes: num(raw.bytes),
    installed: bool(raw.installed),
    installedState: raw.installedState == null ? null : str(raw.installedState),
    installedVersion: raw.installedVersion == null ? null : str(raw.installedVersion),
  };
}

function normalizeSkill(raw: unknown): SkillSummary {
  const item = (raw ?? {}) as Record<string, unknown>;
  return {
    id: str(item.id ?? item.extension_id),
    name: str(item.name),
    version: str(item.version),
    state: str(item.state),
    licence: str(item.licence, "unknown"),
    publisher: str(item.publisher, "unknown"),
    enabled: bool(item.enabled ?? item.state === "enabled"),
  };
}
