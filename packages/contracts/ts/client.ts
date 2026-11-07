/**
 * The data boundary between a workbench host and the shared UI package.
 *
 * `apps/desktop` implements this with Tauri IPC, `apps/web` implements it with
 * HTTP against the future cloud API. The UI package never talks to a filesystem,
 * a network socket or a Tauri command directly - that is how the rendering layer
 * stays honest about where its data came from.
 */
import type {
  MarketCatalog,
  MarketEntry,
  SkillSummary,
  AgentProfile,
  Approval,
  ApprovalResult,
  Bootstrap,
  EventLog,
  FileNode,
  History,
  HostInfo,
  LiveTaskInfo,
  Preview,
  ProjectFile,
  ProjectInfo,
  RfEvent,
  RunInfo,
  StartAgentRunRequest,
  StartRunRequest,
  StartRunResult,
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


/**
 * The live-execution boundary. Only a host that actually owns a local runtime
 * implements it; a host without one must say so instead of faking a run.
 */
export interface LiveClient {
  listMarket(): Promise<MarketCatalog>;
  installMarket(id: string, force?: boolean): Promise<{ entry: MarketEntry; receipt: Record<string, unknown> }>;
  removeMarket(id: string): Promise<{ removed: boolean }>;
  setExtensionState(id: string, state: "enabled" | "disabled"): Promise<{ extension: Record<string, unknown> }>;
  listSkills(): Promise<{ skills: SkillSummary[] }>;

  hostInfo(): Promise<HostInfo>;
  listProjects(): Promise<ProjectInfo[]>;
  createProject(name: string): Promise<ProjectInfo>;
  listTasks(projectId?: string): Promise<LiveTaskInfo[]>;
  getTask(taskId: string): Promise<LiveTaskInfo>;
  startRun(request: StartRunRequest): Promise<StartRunResult>;
  /** Start a real OpenHands agent turn; the host must have a live runtime. */
  startAgentRun(request: StartAgentRunRequest): Promise<StartRunResult>;
  agentRunAction(runId: string, action: "approve" | "deny" | "cancel", note?: string): Promise<{ ok: boolean; state: string }>;
  approveRun(runId: string): Promise<{ ok: boolean; state: string }>;
  denyRun(runId: string, note?: string): Promise<{ ok: boolean; state: string }>;
  cancelRun(runId: string, reason?: string): Promise<{ ok: boolean; state: string; survivors?: number[] }>;
  /** Subscribe to the task's event stream; resolves with an unsubscribe hook. */
  subscribeEvents(taskId: string, onEvent: (event: RfEvent) => void): Promise<() => void>;
  /** Pending (or all) approvals: file mutations and tool calls waiting on a human. */
  listApprovals(status?: "pending" | "all"): Promise<Approval[]>;
  decideApproval(approvalId: string, decision: "approve" | "deny", note?: string): Promise<ApprovalResult>;
  loadAgentProfile(): Promise<AgentProfile>;
  saveAgentProfile(profile: AgentProfile): Promise<AgentProfile>;
  /** Read-only listing of one project's files (workspace-confined). */
  listProjectFiles(projectId: string): Promise<ProjectFile[]>;
  readProjectFile(projectId: string, rel: string): Promise<Preview>;
  /** Mutations may come back as a pending approval instead of an applied write. */
  writeProjectFile(projectId: string, rel: string, text: string): Promise<FileMutation>;
  renameProjectFile(projectId: string, rel: string, to: string): Promise<FileMutation>;
  deleteProjectFile(projectId: string, rel: string): Promise<FileMutation>;
  errorMessage(error: unknown): string;
}

export interface FileMutation {
  status: "applied" | "pending";
  rel: string;
  approvalId?: string;
  message?: string;
}
