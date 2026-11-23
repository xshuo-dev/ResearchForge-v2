/**
 * The data boundary between a workbench host and the shared UI package.
 *
 * `apps/desktop` implements this with Tauri IPC, `apps/web` implements it with
 * HTTP against the future cloud API. The UI package never talks to a filesystem,
 * a network socket or a Tauri command directly - that is how the rendering layer
 * stays honest about where its data came from.
 */
import type {
  RuntimeInfo,
  SidecarInfo,
  IntegrityFlag,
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
  NumberingReport,
  PdfPageView,
  Preview,
  ProjectFile,
  ProjectInfo,
  RfEvent,
  RunInfo,
  StartAgentRunRequest,
  StartRunRequest,
  StartRunResult,
  StopResult,
  ThesisClaim,
  ThesisClaimSource,
  ThesisComment,
  ThesisDiffHunk,
  ThesisWritingResult,
  ThesisExportResult,
  ThesisTemplate,
  ThesisWork,
  ThesisWorkspace,
  ResearchRun,
  ResearchCommand,
  McpStatus,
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
  /** Optional: only a host that owns a local runtime can describe it. */
  runtimeInfo?(): Promise<RuntimeInfo>;
  retrySidecar?(): Promise<{ ok: boolean; already?: boolean; error?: string; sidecar?: SidecarInfo | null }>;
  /** Read-only MCP server status; only a host with a local sidecar implements it. */
  mcpStatus?(): Promise<McpStatus>;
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
  /** Diagnostics: resolved interpreter, sidecar state and last error (no secrets). */
  runtimeInfo?(): Promise<RuntimeInfo>;
  retrySidecar?(): Promise<{ ok: boolean; already?: boolean; error?: string; sidecar?: SidecarInfo | null }>;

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
  /* --- Thesis studio (P3) ------------------------------------------------------------- */
  createThesis(request: { projectId: string; title: string; degree: string; discipline?: string }): Promise<ThesisWorkspace>;
  loadThesis(projectId: string): Promise<ThesisWorkspace>;
  saveThesisChapter(projectId: string, chapterId: string, body: string): Promise<{ chapterId: string; version: number; numbering: NumberingReport; integrity: { flags: IntegrityFlag[]; stats: Record<string, number> } }>;
  thesisSetTemplate(projectId: string, path: string): Promise<ThesisTemplate>;
  thesisExport(projectId: string, request?: { stem?: string }): Promise<ThesisExportResult>;
  thesisSearch(projectId: string, query: string, provider: string): Promise<{ provider: string; works: ThesisWork[]; dedup: Record<string, number>; provenance: Record<string, unknown> }>;
  thesisVerify(projectId: string, works: ThesisWork[], provider: string): Promise<{ provider: string; works: ThesisWork[] }>;
  thesisImportRecords(projectId: string, text: string, format: string): Promise<{ imported: number; records: Record<string, unknown>[] }>;
  thesisExportRecords(projectId: string, format: string): Promise<{ format: string; text: string; records: number }>;
  thesisClaims(projectId: string): Promise<ThesisClaim[]>;
  thesisAddClaim(projectId: string, claim: { text: string; sources?: ThesisClaimSource[]; simulated?: boolean; experiment?: string; notes?: string }): Promise<ThesisClaim>;
  thesisComments(projectId: string): Promise<ThesisComment[]>;
  thesisAddComment(projectId: string, comment: { chapter: string; anchor: string; body: string; author?: string }): Promise<ThesisComment>;
  thesisResolveComment(projectId: string, commentId: string, state: "addressed" | "dismissed"): Promise<ThesisComment>;
  thesisDiff(projectId: string, chapterId: string, body: string): Promise<{ hunks: ThesisDiffHunk[] }>;
  thesisOutline(projectId: string, requirement: string): Promise<ThesisWritingResult>;
  thesisWriteChapter(projectId: string, chapterId: string, request: { requirement: string; mode: "draft" | "rewrite" | "expand" | "polish"; instruction?: string; useLiterature?: boolean; save?: boolean }): Promise<ThesisWritingResult>;
  projectPdf(projectId: string, rel: string): Promise<PdfPageView>;
  listResearchRuns(): Promise<ResearchRun[]>;
  startResearchRun(request: { projectId: string; title: string; degree: string; dataset: string }): Promise<ResearchRun>;
  loadResearchRun(runId: string): Promise<ResearchRun>;
  resumeResearchRun(runId: string, decision: "approve" | "reject"): Promise<ResearchRun>;
  cancelResearchRun(runId: string): Promise<ResearchRun>;
  listResearchCommands(): Promise<ResearchCommand[]>;
  runResearchCommand(request: { projectId: string; argv: string[]; timeoutSeconds?: number }): Promise<ResearchCommand>;
  cancelResearchCommand(runId: string): Promise<ResearchCommand>;
  errorMessage(error: unknown): string;
}

export interface FileMutation {
  status: "applied" | "pending";
  rel: string;
  approvalId?: string;
  message?: string;
}
