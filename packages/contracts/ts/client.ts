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
  LiteratureDocument,
  LiteratureNote,
  LiteratureReading,
  LiteratureSearchRecord,
  LiteratureWork,
  LiveTaskInfo,
  NumberingReport,
  PdfPageView,
  PdfSourceFile,
  Preview,
  ProjectFile,
  ProjectInfo,
  CreateProjectOptions,
  ProjectMemory,
  ProjectRisk,
  ProjectBudget,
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
  ThesisChapterVersion,
  ThesisWritingRun,
  ThesisQualityGateRun,
  CollaborationRun,
  CollaborationReviewResult,
  EvidenceClaim,
  EvidenceClaimGraph,
  EvidenceClaimTrace,
  EvidenceSegment,
  EvidenceSource,
  EvidenceVerification,
  ResearchLoopRun,
  ResearchLoopResult,
  ThesisExportResult,
  ThesisTemplate,
  ThesisWork,
  ThesisWorkspace,
  ResearchRun,
  ResearchCommand,
  ResearchCapabilityList,
  ResearchCapabilityExecution,
  McpStatus,
  Conversation,
  ConversationMessage,
  AgentDefinition,
  TaskPlan,
  SendMessageResult,
  ConfirmPlanResult,
  StartAgentByRegistryRequest,
  ProviderStatus,
  ProviderConfigRequest,
  ProviderTestResult,
} from "./types";

export interface ShellPolicy {
  enabled: boolean;
  label: string;
  bashForbidden: boolean;
  powershellForbidden: boolean;
  note: string;
}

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
  /** Multi-model Provider Gateway: masked provider status (never exposes the key). */
  getProviderStatus?(): Promise<ProviderStatus>;
  /** Multi-model Provider Gateway: store a DPAPI-protected provider configuration. */
  setProviderConfig?(request: ProviderConfigRequest): Promise<ProviderStatus>;
  /** Multi-model Provider Gateway: run a real connectivity test through litellm. */
  testProviderConnection?(): Promise<ProviderTestResult>;
  /** Multi-model: raw provider request for model list management. */
  providerRequest?(method: string, path: string, body?: unknown): Promise<unknown>;
  /** Shell execution capability: read/toggle the operator-approved generic-shell gate. */
  shellPolicy?(): Promise<ShellPolicy>;
  setShellPolicy?(enabled: boolean): Promise<ShellPolicy>;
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
  createProject(name: string, options?: CreateProjectOptions): Promise<ProjectInfo>;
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
  /* --- RC12 Research Project Management -------------------------------------------- */
  searchProjects(query: string, includeArchived?: boolean): Promise<ProjectInfo[]>;
  updateProject(projectId: string, request: Partial<ProjectInfo>): Promise<ProjectInfo>;
  cloneProject(projectId: string, name?: string): Promise<ProjectInfo>;
  projectContext(projectId: string): Promise<Record<string, unknown>>;
  listProjectMemory(projectId: string, kind?: string): Promise<ProjectMemory[]>;
  addProjectMemory(projectId: string, request: { kind: string; body: string; title?: string }): Promise<ProjectMemory>;
  listProjectRisks(projectId: string, status?: string): Promise<ProjectRisk[]>;
  addProjectRisk(projectId: string, request: { title: string; detail?: string; severity?: string }): Promise<ProjectRisk>;
  setProjectRiskStatus(projectId: string, riskId: string, status: string): Promise<ProjectRisk>;
  projectBudget(projectId: string): Promise<ProjectBudget>;
  /* --- RC13 Literature Knowledge Engine -------------------------------------------- */
  searchLiterature(projectId: string, request: { query: string; providers?: string[]; limit?: number; collect?: boolean; strategy?: string; keywords?: string[] }): Promise<{ search: Record<string, unknown> }>;
  listLiteratureWorks(projectId: string): Promise<LiteratureWork[]>;
  fetchLiteratureByDoi(projectId: string, request: { doi: string; providers?: string[]; collect?: boolean }): Promise<{ fetch: Record<string, unknown> }>;
  listLiteratureSearchHistory(projectId: string, limit?: number): Promise<LiteratureSearchRecord[]>;
  listLiteratureNotes(projectId: string, itemId: string): Promise<LiteratureNote[]>;
  addLiteratureNote(projectId: string, itemId: string, request: { body: string; kind?: string }): Promise<LiteratureNote>;
  updateLiteratureNote(projectId: string, itemId: string, noteId: string, request: { body: string; kind?: string }): Promise<LiteratureNote>;
  removeLiteratureNote(projectId: string, itemId: string, noteId: string): Promise<{ removed: string }>;
  readLiterature(projectId: string, itemId: string, request: { text?: string }): Promise<LiteratureReading>;
  uploadLiteratureDocument(projectId: string, request: { kind: string; filename: string; data: string; doi?: string; url?: string }): Promise<LiteratureDocument>;
  /* --- RC22 real interchange / hybrid retrieval -------------------------------------- */
  importZotero(projectId: string, request: { cslJson?: string; userId?: string; apiKey?: string; tag?: string; limit?: number }): Promise<{ imported: number; skipped: string[]; items: Record<string, unknown>[] }>;
  exportZotero(projectId: string): Promise<{ format: string; text: string; records: number }>;
  grobidStatus(projectId: string): Promise<{ available: boolean; configured: boolean }>;
  indexRetrieval(projectId: string, request: { kind?: string; chunks: { chunkKey: string; text: string }[] }): Promise<{ indexed: number; model: string }>;
  searchRetrieval(projectId: string, request: { kind?: string; query: string; texts?: Record<string, string>; limit?: number }): Promise<{ backend: string; query: string; results: { chunkKey: string; score: number; text: string }[]; indexedChunks: number }>;
  /* --- Thesis studio (P3) ------------------------------------------------------------- */
  createThesis(request: { projectId: string; title: string; degree: string; discipline?: string }): Promise<ThesisWorkspace>;
  loadThesis(projectId: string): Promise<ThesisWorkspace>;
  saveThesisChapter(projectId: string, chapterId: string, body: string): Promise<{ chapterId: string; version: number; numbering: NumberingReport; integrity: { flags: IntegrityFlag[]; stats: Record<string, number> } }>;
  thesisSetTemplate(projectId: string, path: string): Promise<ThesisTemplate>;
  thesisExport(projectId: string, request?: { stem?: string; format?: "docx" | "pdf"; forceFallback?: boolean }): Promise<ThesisExportResult>;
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
  thesisChapterVersions(projectId: string, chapterId: string): Promise<ThesisChapterVersion[]>;
  thesisChapterVersion(projectId: string, chapterId: string, versionId: string): Promise<ThesisChapterVersion>;
  thesisRestoreChapterVersion(projectId: string, chapterId: string, versionId: string): Promise<{ chapterId: string; version: number; restoredFrom: string; body: string }>;
  thesisWritingRuns(projectId: string, chapterId?: string, limit?: number): Promise<ThesisWritingRun[]>;
  thesisQualityGate(
    projectId: string,
    request?: {
      paperRef?: string;
      requireVerifiedCitations?: boolean;
      minQualityScore?: number;
      createdBy?: string;
    },
  ): Promise<{ gate: ThesisQualityGateRun }>;
  thesisQualityGateRuns(projectId: string, limit?: number): Promise<ThesisQualityGateRun[]>;
  thesisQualityGateRun(projectId: string, runId: string): Promise<ThesisQualityGateRun>;
  runCollaborationReview(
    projectId: string,
    request?: {
      paperRef?: string;
      roles?: string[];
      maxWorkers?: number;
      maxRetries?: number;
      createdBy?: string;
    },
  ): Promise<CollaborationReviewResult>;
  collaborationRuns(projectId: string, limit?: number): Promise<CollaborationRun[]>;
  collaborationRun(projectId: string, runId: string): Promise<CollaborationReviewResult>;
  evidenceClaims(projectId: string): Promise<EvidenceClaim[]>;
  evidenceClaim(projectId: string, claimId: string): Promise<EvidenceClaim>;
  evidenceClaimGraph(projectId: string, claimId: string): Promise<EvidenceClaimGraph>;
  evidenceClaimTrace(projectId: string, claimId: string): Promise<EvidenceClaimTrace>;
  evidenceSources(projectId: string): Promise<EvidenceSource[]>;
  evidenceSegments(projectId: string): Promise<EvidenceSegment[]>;
  evidenceVerifications(projectId: string, claimId?: string): Promise<EvidenceVerification[]>;
  startResearchLoop(
    projectId: string,
    request?: {
      topic?: string;
      paperRef?: string;
      format?: "docx" | "pdf";
      createdBy?: string;
    },
  ): Promise<ResearchLoopResult>;
  resumeResearchLoop(projectId: string, runId: string): Promise<ResearchLoopResult>;
  researchLoopRuns(projectId: string, limit?: number): Promise<ResearchLoopRun[]>;
  researchLoopRun(projectId: string, runId: string): Promise<ResearchLoopResult>;
  projectPdf(projectId: string, rel: string): Promise<PdfPageView>;
  projectPdfBytes(projectId: string, rel: string): Promise<PdfSourceFile>;
  listResearchRuns(): Promise<ResearchRun[]>;
  listDagRuns(projectId?: string): Promise<{ runs: Record<string, unknown>[] }>;
  getDagRun(runId: string): Promise<{ dag: Record<string, unknown>; nodes: Record<string, unknown>[] }>;
  startResearchRun(request: { projectId: string; title: string; degree: string; dataset: string }): Promise<ResearchRun>;
  loadResearchRun(runId: string): Promise<ResearchRun>;
  resumeResearchRun(runId: string, decision: "approve" | "reject"): Promise<ResearchRun>;
  cancelResearchRun(runId: string): Promise<ResearchRun>;
  listResearchCommands(): Promise<ResearchCommand[]>;
  runResearchCommand(request: { projectId: string; argv: string[]; timeoutSeconds?: number }): Promise<ResearchCommand>;
  cancelResearchCommand(runId: string): Promise<ResearchCommand>;
  /* --- P4 Research Capability Registry -------------------------------------------- */
  listCapabilities(): Promise<ResearchCapabilityList>;
  executeCapability(capabilityId: string, request: Record<string, unknown>): Promise<ResearchCapabilityExecution>;
  /* --- Conversation-first workspace (P0 harness) ----------------------------------- */
  listConversations(): Promise<Conversation[]>;
  createConversation(title?: string): Promise<Conversation>;
  getConversation(id: string): Promise<{ conversation: Conversation; messages: ConversationMessage[] }>;
  sendConversationMessage(id: string, content: string): Promise<SendMessageResult>;
  confirmConversationPlan(id: string, plan?: TaskPlan): Promise<ConfirmPlanResult>;
  /* --- Specialized Agent Registry (P0 harness) ------------------------------------ */
  listAgents(): Promise<AgentDefinition[]>;
  getAgent(id: string): Promise<AgentDefinition>;
  runAgent(agentId: string, request: StartAgentByRegistryRequest): Promise<StartRunResult>;
  /* --- Multi-model Provider Gateway (P1) -------------------------------------------- */
  getProviderStatus(): Promise<ProviderStatus>;
  setProviderConfig(request: ProviderConfigRequest): Promise<ProviderStatus>;
  /** Copy RF_LLM_* environment variables into the stored provider config. */
  importProviderEnv(): Promise<{ provider: ProviderStatus; imported: Record<string, unknown> }>;
  testProviderConnection(): Promise<ProviderTestResult>;
  /** Multi-model: raw provider request for model list management. */
  providerRequest(method: string, path: string, body?: unknown): Promise<unknown>;
  errorMessage(error: unknown): string;
}

export interface FileMutation {
  status: "applied" | "pending";
  rel: string;
  approvalId?: string;
  message?: string;
}
