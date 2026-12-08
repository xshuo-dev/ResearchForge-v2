import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

import type {
  RuntimeInfo,
  ResearchCommand,
  ResearchCapabilityList,
  ResearchRun,
  MarketEntry,
  SkillSummary,
  AgentProfile,
  Approval,
  ApprovalResult,
  FileMutation,
  ProjectFile,
  Bootstrap,
  EventLog,
  IntegrityFlag,
  NumberingReport,
  PdfPageView,
  PdfSourceFile,
  FileNode,
  History,
  HostInfo,
  LiveClient,
  LiveRunInfo,
  LiveTaskInfo,
  EvidenceClaim,
  EvidenceClaimGraph,
  EvidenceClaimTrace,
  EvidenceLocator,
  EvidenceSegment,
  EvidenceSource,
  EvidenceVerification,
  LiteratureDocument,
  LiteratureNote,
  LiteratureReading,
  LiteratureSearchRecord,
  LiteratureWork,
  Preview,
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
  ThesisChapter,
  ThesisClaim,
  ThesisClaimSource,
  ThesisComment,
  ThesisExportResult,
  ThesisChapterVersion,
  ThesisWritingRun,
  ThesisQualityGateRun,
  ThesisTemplate,
  ThesisWritingResult,
  ThesisWork,
  ThesisWorkspace,
  CollaborationRun,
  CollaborationReviewResult,
  ResearchLoopResult,
  ResearchLoopRun,
  WorkbenchClient,
  McpStatus,
  Conversation,
  ConversationMessage,
  AgentDefinition,
  TaskPlan,
  SendMessageResult,
  ConfirmPlanResult,
  StartAgentByRegistryRequest,
  ProviderConfigRequest,
  ProviderStatus,
  ProviderTestResult,
  ShellPolicy,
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

export async function mcpStatus(): Promise<McpStatus> {
  const raw = (await invoke<Raw>("mcp_status")) as Raw;
  return normalizeMcpStatus(raw);
}

export async function shellPolicy(): Promise<ShellPolicy> {
  const raw = await sidecarRequest("GET", "/v1/host/shell");
  return {
    enabled: bool(raw.enabled),
    label: str(raw.label, ""),
    bashForbidden: bool(raw.bashForbidden),
    powershellForbidden: bool(raw.powershellForbidden),
    note: str(raw.note, ""),
  };
}

export async function setShellPolicy(enabled: boolean): Promise<ShellPolicy> {
  const raw = await sidecarRequest("POST", "/v1/host/shell", { enabled });
  return {
    enabled: bool(raw.enabled),
    label: str(raw.label, ""),
    bashForbidden: bool(raw.bashForbidden),
    powershellForbidden: bool(raw.powershellForbidden),
    note: str(raw.note, ""),
  };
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
  mcpStatus,
  getProviderStatus,
  setProviderConfig,
  testProviderConnection,
  shellPolicy,
  setShellPolicy,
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
    topic: str(r.topic),
    description: str(r.description),
    discipline: str(r.discipline),
    status: str(r.status),
    researchQuestions: asArray<unknown>(r.research_questions, "research_questions").map((item) => str(item)),
    scope: str(r.scope),
    method: str(r.method),
    tags: asArray<unknown>(r.tags, "tags").map((item) => str(item)),
    members: asArray<unknown>(r.members, "members").map((item) => str(item)),
    goals: asArray<unknown>(r.goals, "goals").map((item) => str(item)),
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

export function normalizeConversation(row: unknown): Conversation {
  const r = (row ?? {}) as Raw;
  return {
    conversationId: str(r.conversation_id ?? r.conversationId),
    projectId: str(r.project_id ?? r.projectId),
    title: str(r.title, "新对话"),
    kind: str(r.kind, "general"),
    createdAt: str(r.created_at ?? r.createdAt),
    updatedAt: str(r.updated_at ?? r.updatedAt),
  };
}

export function normalizePlan(raw: Raw): TaskPlan {
  return {
    projectTitle: str(raw.projectTitle ?? raw.project_title),
    researchDirection: str(raw.researchDirection ?? raw.research_direction),
    discipline: str(raw.discipline),
    degree: str(raw.degree),
    goals: asArray<string>(raw.goals, "goals").map((g) => str(g, "")),
    researchQuestions: asArray<string>(raw.researchQuestions ?? raw.research_questions, "researchQuestions").map((q) => str(q, "")),
    scope: str(raw.scope),
    method: str(raw.method),
    tasks: asArray<Raw>(raw.tasks, "tasks").map((item) => ({
      id: str(item.id ?? item.taskId),
      title: str(item.title),
      description: str(item.description),
      agent: str(item.agent),
      dependsOn: asArray<string>(item.dependsOn ?? item.depends_on, "dependsOn").map((d) => str(d, "")),
    })),
  };
}

export function normalizeConversationMessage(row: unknown): ConversationMessage {
  const r = (row ?? {}) as Raw;
  return {
    messageId: str(r.message_id ?? r.messageId),
    conversationId: str(r.conversation_id ?? r.conversationId),
    role: r.role === "assistant" ? "assistant" : "user",
    content: str(r.content),
    meta: (r.meta ?? {}) as Record<string, unknown>,
    createdAt: str(r.created_at ?? r.createdAt),
  };
}

export function normalizeAgentDefinition(row: unknown): AgentDefinition {
  const r = (row ?? {}) as Raw;
  return {
    id: str(r.id ?? r.agentId),
    name: str(r.name, "Agent"),
    role: str(r.role),
    systemInstructions: str(r.system_instructions ?? r.systemInstructions),
    supportedTasks: asArray<string>(r.supported_tasks ?? r.supportedTasks, "supported_tasks").map((t) => str(t, "")),
    allowedTools: asArray<string>(r.allowed_tools ?? r.allowedTools, "allowed_tools").map((t) => str(t, "")),
    modelPreference: str(r.model_preference ?? r.modelPreference),
    inputSchema: (r.input_schema ?? r.inputSchema ?? {}) as Record<string, unknown>,
    outputSchema: (r.output_schema ?? r.outputSchema ?? {}) as Record<string, unknown>,
    executionPolicy: str(r.execution_policy ?? r.executionPolicy),
    timeoutSeconds: num(r.timeout_seconds ?? r.timeoutSeconds, 0),
    retryPolicy: (r.retry_policy ?? r.retryPolicy ?? {}) as Record<string, unknown>,
  };
}

export function normalizeProviderStatus(row: unknown): ProviderStatus {
  const r = (row ?? {}) as Raw;
  return {
    provider: str(r.provider, "deepseek"),
    baseUrl: str(r.baseUrl ?? r.base_url),
    model: str(r.model),
    keyEnv: str(r.keyEnv ?? r.key_env),
    keySource: str(r.keySource ?? r.key_source, "unset"),
    keyPresent: Boolean(r.keyPresent ?? r.key_present),
    keyLength: num(r.keyLength ?? r.key_length, 0),
    keyPrefix: str(r.keyPrefix ?? r.key_prefix),
    keyRotatedAt: str(r.keyRotatedAt ?? r.key_rotated_at) || undefined,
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

export async function createProject(
  name: string,
  options?: CreateProjectOptions,
): Promise<ProjectInfo> {
  const created = await invoke<Raw>("create_project", {
    name,
    root: options?.attachExisting ? options.root ?? "" : null,
    attachExisting: options?.attachExisting === true,
  });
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

export async function listConversations(): Promise<Conversation[]> {
  const raw = await invoke<Raw>("list_conversations");
  return asArray<Raw>(raw.conversations ?? raw, "conversations").map(normalizeConversation);
}

export async function createConversation(title?: string): Promise<Conversation> {
  const raw = await invoke<Raw>("create_conversation", { title: title ?? "新对话" });
  return normalizeConversation((raw.conversation ?? raw) as Raw);
}

export async function getConversation(id: string): Promise<{ conversation: Conversation; messages: ConversationMessage[] }> {
  const raw = await invoke<Raw>("get_conversation", { conversationId: id });
  return {
    conversation: normalizeConversation((raw.conversation ?? raw) as Raw),
    messages: asArray<Raw>(raw.messages ?? (raw.conversation as Raw | undefined)?.messages, "messages").map(normalizeConversationMessage),
  };
}

export async function sendConversationMessage(id: string, content: string): Promise<SendMessageResult> {
  const raw = await invoke<Raw>("send_conversation_message", { conversationId: id, content });
  return {
    conversation: normalizeConversation((raw.conversation ?? raw) as Raw),
    userMessage: normalizeConversationMessage((raw.userMessage ?? raw.user_message ?? {}) as Raw),
    assistantMessage: normalizeConversationMessage((raw.assistantMessage ?? raw.assistant_message ?? {}) as Raw),
    plan: normalizePlan((raw.plan ?? {}) as Raw),
    status: str(raw.status, "plan_ready"),
  };
}

export async function confirmConversationPlan(id: string, plan?: TaskPlan): Promise<ConfirmPlanResult> {
  const raw = await invoke<Raw>("confirm_conversation_plan", { conversationId: id, plan: plan ?? null });
  return {
    conversation: normalizeConversation((raw.conversation ?? raw) as Raw),
    project: normalizeProject((raw.project ?? {}) as Raw),
    tasks: asArray<Raw>(raw.tasks ?? [], "tasks").map((item) => ({
      taskId: str(item.taskId ?? item.task_id),
      title: str(item.title),
      agent: str(item.agent, "research-planner"),
      dependsOn: asArray<string>(item.dependsOn ?? item.depends_on, "dependsOn").map((d) => str(d, "")),
    })),
    message: normalizeConversationMessage((raw.message ?? {}) as Raw),
    status: str(raw.status, "created"),
  };
}

export async function listAgents(): Promise<AgentDefinition[]> {
  const raw = await invoke<Raw>("list_agents");
  return asArray<Raw>(raw.agents ?? raw, "agents").map(normalizeAgentDefinition);
}

export async function getAgent(id: string): Promise<AgentDefinition> {
  const raw = await invoke<Raw>("get_agent", { agentId: id });
  return normalizeAgentDefinition((raw.agent ?? raw) as Raw);
}

export async function runAgent(agentId: string, request: StartAgentByRegistryRequest): Promise<StartRunResult> {
  const raw = (await invoke<Raw>("run_agent", {
    agentId,
    projectId: request.projectId,
    prompt: request.prompt,
    title: request.title ?? `${agentId} task`,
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

export async function getProviderStatus(): Promise<ProviderStatus> {
  const raw = (await invoke<Raw>("get_provider_status")) as Raw;
  return normalizeProviderStatus((raw.provider ?? raw) as Raw);
}

export async function importProviderEnv(): Promise<{ provider: ProviderStatus; imported: Record<string, unknown> }> {
  const raw = (await invoke<Raw>("sidecar_request", {
    method: "POST",
    path: "/v1/provider/import-env",
    body: {},
  })) as Raw;
  return {
    provider: normalizeProviderStatus((raw.provider ?? raw) as Raw),
    imported: (raw.imported as Record<string, unknown>) ?? {},
  };
}

export async function setProviderConfig(request: ProviderConfigRequest): Promise<ProviderStatus> {
  const raw = (await invoke<Raw>("set_provider_config", {
    provider: request.provider,
    baseUrl: request.baseUrl,
    model: request.model,
    keyEnv: request.keyEnv,
    apiKey: request.apiKey,
  })) as Raw;
  return normalizeProviderStatus((raw.provider ?? raw) as Raw);
}

export async function testProviderConnection(): Promise<ProviderTestResult> {
  const raw = (await invoke<Raw>("test_provider_connection")) as Raw;
  return {
    ok: Boolean(raw.ok),
    error: raw.error === undefined ? undefined : String(raw.error),
    elapsedSeconds: num(raw.elapsedSeconds, 0),
    reply: raw.reply === undefined ? undefined : String(raw.reply),
    provider: normalizeProviderStatus((raw.provider ?? raw) as Raw),
  };
}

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

function normalizeMemory(raw: Raw): ProjectMemory {
  return {
    memoryId: str(raw.memory_id ?? raw.memoryId),
    kind: str(raw.kind),
    title: str(raw.title),
    body: str(raw.body),
    createdAt: str(raw.created_at ?? raw.createdAt),
    updatedAt: str(raw.updated_at ?? raw.updatedAt),
  };
}

function normalizeRisk(raw: Raw): ProjectRisk {
  return {
    riskId: str(raw.risk_id ?? raw.riskId),
    title: str(raw.title),
    detail: str(raw.detail),
    severity: str(raw.severity),
    status: str(raw.status),
    createdAt: str(raw.created_at ?? raw.createdAt),
    updatedAt: str(raw.updated_at ?? raw.updatedAt),
  };
}

function normalizeBudget(raw: Raw): ProjectBudget {
  return {
    day: str(raw.day),
    tasks: num(raw.tasks),
    calls: num(raw.calls),
    tokens: num(raw.tokens),
    costCny: num(raw.costCny),
    ledgerEntries: num(raw.ledgerEntries),
  };
}

function normalizeLiteratureNote(raw: Raw): LiteratureNote {
  return {
    noteId: str(raw.note_id ?? raw.noteId),
    itemId: str(raw.item_id ?? raw.itemId),
    body: str(raw.body),
    kind: str(raw.kind),
    createdAt: str(raw.created_at ?? raw.createdAt),
    updatedAt: str(raw.updated_at ?? raw.updatedAt),
  };
}

function normalizeLiteratureWork(raw: Raw): LiteratureWork {
  return {
    itemId: str(raw.item_id ?? raw.itemId),
    title: str(raw.title),
    authors: asArray<string>(raw.authors, "authors"),
    doi: str(raw.doi),
    year: raw.year === undefined || raw.year === null ? null : num(raw.year),
    url: str(raw.url),
    venue: str(raw.venue),
    abstract: str(raw.abstract),
    keywords: asArray<string>(raw.keywords, "keywords"),
    citationCount: num(raw.citation_count ?? raw.citationCount),
    literatureType: str(raw.literature_type ?? raw.literatureType),
    dataSource: str(raw.data_source ?? raw.dataSource),
    sourceTrust: str(raw.source_trust ?? raw.sourceTrust),
    qualityScore: num(raw.quality_score ?? raw.qualityScore),
    verificationState: str(raw.verification_state ?? raw.verificationState),
    createdAt: str(raw.created_at ?? raw.createdAt),
  };
}

function normalizeSearchRecord(raw: Raw): LiteratureSearchRecord {
  return {
    searchId: str(raw.search_id ?? raw.searchId),
    query: str(raw.query),
    strategy: str(raw.strategy),
    providers: asArray<string>(raw.providers, "providers"),
    resultCount: num(raw.result_count ?? raw.resultCount),
    elapsedMs: num(raw.elapsed_ms ?? raw.elapsedMs),
    status: str(raw.status),
    createdAt: str(raw.created_at ?? raw.createdAt),
  };
}

function normalizeReading(raw: Raw): LiteratureReading {
  return {
    itemId: str(raw.itemId),
    sourceTextLength: num(raw.sourceTextLength),
    source: str(raw.source),
    fields: asArray<Raw>(raw.fields, "fields").map((f) => ({
      field: str(f.field),
      value: str(f.value),
      evidence: str(f.evidence),
      confidence: num(f.confidence),
      source: str(f.source),
    })),
  };
}

function normalizeLiteratureDocument(raw: Raw): LiteratureDocument {
  return {
    documentId: str(raw.documentId ?? raw.document_id),
    relPath: str(raw.relPath ?? raw.rel_path),
    kind: str(raw.kind),
    bytes: num(raw.bytes),
    sha256: str(raw.sha256),
    title: str(raw.title),
    authors: asArray<string>(raw.authors, "authors"),
    year: raw.year === undefined || raw.year === null ? null : num(raw.year),
    pageCount: num(raw.pageCount ?? raw.page_count),
    sectionCount: num(raw.sectionCount ?? raw.section_count),
    tableCount: num(raw.tableCount ?? raw.table_count),
    textAvailable: bool(raw.textAvailable ?? raw.text_available),
    scanned: bool(raw.scanned),
    printedPageAvailable: bool(raw.printedPageAvailable ?? raw.printed_page_available),
    abstract: str(raw.abstract),
    references: asArray<string>(raw.references, "references"),
    notes: asArray<string>(raw.notes, "notes"),
    collectionItemId: str(raw.collectionItemId ?? raw.collection_item_id),
    sourceId: str(raw.sourceId ?? raw.source_id),
  };
}

export async function searchProjects(query: string, includeArchived = false): Promise<ProjectInfo[]> {
  const raw = (await invoke<Raw>("search_projects", { query, includeArchived })) as Raw;
  return asArray<unknown>(raw.projects ?? raw, "projects").map(normalizeProject);
}

export async function updateProject(projectId: string, request: Partial<ProjectInfo>): Promise<ProjectInfo> {
  const raw = (await invoke<Raw>("update_project", { projectId, request })) as Raw;
  return normalizeProject((raw.project ?? raw) as Raw);
}

export async function cloneProject(projectId: string, name?: string): Promise<ProjectInfo> {
  const raw = (await invoke<Raw>("clone_project", { projectId, name: name ?? "" })) as Raw;
  return normalizeProject((raw.project ?? raw) as Raw);
}

export async function projectContext(projectId: string): Promise<Record<string, unknown>> {
  const raw = (await invoke<Raw>("project_context", { projectId })) as Raw;
  return (raw.context ?? raw) as Raw;
}

export async function listProjectMemory(projectId: string, kind?: string): Promise<ProjectMemory[]> {
  const raw = (await invoke<Raw>("list_project_memory", { projectId, kind: kind ?? null })) as Raw;
  return asArray<unknown>(raw.memories ?? raw, "memories").map((item) => normalizeMemory(item as Raw));
}

export async function addProjectMemory(projectId: string, request: { kind: string; body: string; title?: string }): Promise<ProjectMemory> {
  const raw = (await invoke<Raw>("add_project_memory", { projectId, request })) as Raw;
  return normalizeMemory((raw.memory ?? raw) as Raw);
}

export async function listProjectRisks(projectId: string, status?: string): Promise<ProjectRisk[]> {
  const raw = (await invoke<Raw>("list_project_risks", { projectId, status: status ?? null })) as Raw;
  return asArray<unknown>(raw.risks ?? raw, "risks").map((item) => normalizeRisk(item as Raw));
}

export async function addProjectRisk(projectId: string, request: { title: string; detail?: string; severity?: string }): Promise<ProjectRisk> {
  const raw = (await invoke<Raw>("add_project_risk", { projectId, request })) as Raw;
  return normalizeRisk((raw.risk ?? raw) as Raw);
}

export async function setProjectRiskStatus(projectId: string, riskId: string, status: string): Promise<ProjectRisk> {
  const raw = (await invoke<Raw>("set_project_risk_status", { projectId, riskId, status })) as Raw;
  return normalizeRisk((raw.risk ?? raw) as Raw);
}

export async function projectBudget(projectId: string): Promise<ProjectBudget> {
  const raw = (await invoke<Raw>("project_budget", { projectId })) as Raw;
  return normalizeBudget((raw.budget ?? raw) as Raw);
}

export async function searchLiterature(projectId: string, request: Record<string, unknown>) {
  const raw = (await invoke<Raw>("search_literature", { projectId, request })) as Raw;
  return { search: (raw.search ?? raw) as Raw };
}

export async function listLiteratureWorks(projectId: string): Promise<LiteratureWork[]> {
  const raw = (await invoke<Raw>("list_literature_works", { projectId })) as Raw;
  const kb = (raw.knowledgeBase ?? raw) as Raw;
  return asArray<Raw>(kb.items, "items").map(normalizeLiteratureWork);
}

export async function fetchLiteratureByDoi(projectId: string, request: Record<string, unknown>) {
  const raw = (await invoke<Raw>("fetch_literature_by_doi", { projectId, request })) as Raw;
  return { fetch: (raw.fetch ?? raw) as Raw };
}

export async function listLiteratureSearchHistory(projectId: string, limit?: number): Promise<LiteratureSearchRecord[]> {
  const raw = (await invoke<Raw>("list_literature_search_history", { projectId, limit: limit ?? null })) as Raw;
  return asArray<Raw>(raw.history, "history").map(normalizeSearchRecord);
}

export async function listLiteratureNotes(projectId: string, itemId: string): Promise<LiteratureNote[]> {
  const raw = (await invoke<Raw>("list_literature_notes", { projectId, itemId })) as Raw;
  return asArray<Raw>(raw.notes, "notes").map(normalizeLiteratureNote);
}

export async function addLiteratureNote(projectId: string, itemId: string, request: Record<string, unknown>): Promise<LiteratureNote> {
  const raw = (await invoke<Raw>("add_literature_note", { projectId, itemId, request })) as Raw;
  return normalizeLiteratureNote((raw.note ?? raw) as Raw);
}

export async function updateLiteratureNote(projectId: string, itemId: string, noteId: string, request: Record<string, unknown>): Promise<LiteratureNote> {
  const raw = (await invoke<Raw>("update_literature_note", { projectId, itemId, noteId, request })) as Raw;
  return normalizeLiteratureNote((raw.note ?? raw) as Raw);
}

export async function removeLiteratureNote(projectId: string, itemId: string, noteId: string) {
  const raw = (await invoke<Raw>("remove_literature_note", { projectId, itemId, noteId })) as Raw;
  return { removed: str(raw.removed, noteId) };
}

export async function readLiterature(projectId: string, itemId: string, request: Record<string, unknown>): Promise<LiteratureReading> {
  const raw = (await invoke<Raw>("read_literature", { projectId, itemId, request })) as Raw;
  return normalizeReading((raw.reading ?? raw) as Raw);
}

export async function uploadLiteratureDocument(projectId: string, request: Record<string, unknown>): Promise<LiteratureDocument> {
  const raw = (await invoke<Raw>("upload_literature_document", { projectId, request })) as Raw;
  return normalizeLiteratureDocument((raw.document ?? raw) as Raw);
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

/* --- Thesis studio (P3) ------------------------------------------------------------------ */

function normalizeTemplate(raw: Raw | null | undefined): ThesisTemplate | null {
  if (!raw) return null;
  return {
    path: str(raw.path),
    sha256: str(raw.sha256),
    bodyStyle: str(raw.bodyStyle ?? raw.body_style, ""),
    styleKeys: asArray<string>(raw.styleKeys ?? raw.style_keys, "styleKeys").map((item) => String(item)),
    parsedAt: str(raw.parsedAt ?? raw.parsed_at, ""),
  };
}

function normalizeChapter(raw: Raw): ThesisChapter {
  return {
    chapterId: str(raw.chapterId ?? raw.chapter_id),
    title: str(raw.title),
    body: str(raw.body),
    orderIndex: num(raw.orderIndex ?? raw.order_index),
    version: num(raw.version),
  };
}

function normalizeNumbering(raw: Raw | null | undefined): NumberingReport {
  const value = raw ?? {};
  return {
    ok: bool(value.ok),
    items: asArray<Raw>(value.items, "items").map((item) => ({
      kind: str(item.kind),
      number: str(item.number),
      chapter: str(item.chapter),
      caption: str(item.caption),
    })),
    problems: asArray<Raw>(value.problems, "problems").map((item) => ({
      kind: str(item.kind),
      target: str(item.target),
      chapter: str(item.chapter),
      reason: str(item.reason),
    })),
    toc: asArray<Raw>(value.toc, "toc").map((item) => ({
      level: num(item.level),
      title: str(item.title),
      chapter: str(item.chapter),
    })),
  };
}

function normalizeIntegrity(raw: Raw | null | undefined): { flags: IntegrityFlag[]; stats: Record<string, number> } {
  const value = raw ?? {};
  const stats: Record<string, number> = {};
  const source = (value.stats as Record<string, unknown>) ?? {};
  Object.keys(source).forEach((key) => {
    stats[key] = num(source[key]);
  });
  return {
    flags: asArray<Raw>(value.flags, "flags").map((item) => ({
      kind: str(item.kind),
      severity: str(item.severity, "warning") === "high" ? "high" : "warning",
      detail: str(item.detail),
      claim: item.claim === undefined ? undefined : String(item.claim),
    })),
    stats,
  };
}

function normalizeWorkspace(raw: Raw): ThesisWorkspace {
  const project = (raw.project as Raw) ?? {};
  return {
    project: {
      projectId: str(project.projectId ?? project.project_id),
      title: str(project.title),
      degree: str(project.degree),
      degreeLabel: str(project.degreeLabel ?? project.degree_label, ""),
      discipline: str(project.discipline, ""),
      school: str(project.school, ""),
      language: str(project.language, "zh"),
      template: normalizeTemplate(project.template as Raw),
    },
    chapters: asArray<Raw>(raw.chapters, "chapters").map(normalizeChapter),
    numbering: normalizeNumbering(raw.numbering as Raw),
    integrity: normalizeIntegrity(raw.integrity as Raw),
    words: {
      total: num((raw.words as Raw)?.total),
      chapters: num((raw.words as Raw)?.chapters),
    },
  };
}

function normalizeWork(raw: Raw): ThesisWork {
  return {
    title: str(raw.title),
    authors: asArray<string>(raw.authors, "authors").map((item) => String(item)),
    year: raw.year === null || raw.year === undefined ? null : num(raw.year),
    doi: str(raw.doi, ""),
    venue: str(raw.venue, ""),
    abstract: str(raw.abstract, ""),
    url: str(raw.url, ""),
    source: str(raw.source, ""),
    verification: str(raw.verification, "unverified"),
    verificationNote: str(raw.verificationNote ?? raw.verification_note, ""),
    provenance: (raw.provenance as Record<string, unknown>) ?? null,
  };
}

function normalizeClaim(raw: Raw): ThesisClaim {
  return {
    claimId: str(raw.claimId ?? raw.claim_id),
    text: str(raw.text),
    kind: str(raw.kind, "claim"),
    status: str(raw.status, "unsupported"),
    simulated: bool(raw.simulated),
    experiment: str(raw.experiment, ""),
    sources: asArray<Raw>(raw.sources, "sources").map((item) => ({
      sourceId: str(item.sourceId ?? item.source_id),
      kind: str(item.kind),
      locator: str(item.locator),
      page: item.page === null || item.page === undefined ? null : num(item.page),
      quote: str(item.quote, ""),
    })),
  };
}

function normalizeComment(raw: Raw): ThesisComment {
  return {
    commentId: str(raw.commentId ?? raw.comment_id),
    chapter: str(raw.chapter, ""),
    anchor: str(raw.anchor, ""),
    author: str(raw.author, ""),
    body: str(raw.body, ""),
    state: str(raw.state, "open"),
    createdAt: str(raw.createdAt ?? raw.created_at, ""),
  };
}

function normalizeWriting(raw: Raw, projectId: string, mode: string, chapterId?: string): ThesisWritingResult {
  return {
    projectId,
    chapterId,
    mode,
    text: str(raw.text),
    model: str(raw.model),
    provider: str(raw.provider),
    promptTokens: num(raw.promptTokens ?? raw.prompt_tokens),
    completionTokens: num(raw.completionTokens ?? raw.completion_tokens),
    totalTokens: num(raw.totalTokens ?? raw.total_tokens),
    elapsedMs: num(raw.elapsedMs ?? raw.elapsed_ms),
    source: str(raw.source, "deepseek"),
    saved: Boolean(raw.saved),
    version: raw.version === undefined || raw.version === null ? undefined : num(raw.version),
  };
}

/** Every thesis call goes through the sidecar; the host adds auth, audit and path confinement. */
export async function createThesis(request: { projectId: string; title: string; degree: string; discipline?: string }): Promise<ThesisWorkspace> {
  return normalizeWorkspace((await invoke<Raw>("thesis_create", {
    projectId: request.projectId,
    title: request.title,
    degree: request.degree,
    discipline: request.discipline ?? "",
  })) as Raw);
}

export async function loadThesis(projectId: string): Promise<ThesisWorkspace> {
  return normalizeWorkspace((await invoke<Raw>("thesis_load", { projectId })) as Raw);
}

export async function saveThesisChapter(projectId: string, chapterId: string, body: string) {
  const raw = (await invoke<Raw>("thesis_save_chapter", { projectId, chapterId, body })) as Raw;
  return {
    chapterId: str(raw.chapterId ?? raw.chapter_id, chapterId),
    version: num(raw.version),
    numbering: normalizeNumbering(raw.numbering as Raw),
    integrity: normalizeIntegrity(raw.integrity as Raw),
  };
}

export async function thesisSetTemplate(projectId: string, path: string): Promise<ThesisTemplate> {
  const raw = (await invoke<Raw>("thesis_set_template", { projectId, path })) as Raw;
  return normalizeTemplate((raw.template ?? raw) as Raw) as ThesisTemplate;
}

export async function thesisExport(projectId: string, request?: { stem?: string }): Promise<ThesisExportResult> {
  const raw = (await invoke<Raw>("thesis_export", { projectId, stem: request?.stem ?? "thesis" })) as Raw;
  return {
    path: str(raw.path),
    format: str(raw.format, "docx"),
    bytes: num(raw.bytes),
    sha256: str(raw.sha256, ""),
    sha256OnDisk: str(raw.sha256OnDisk ?? raw.sha256_on_disk, ""),
    fallback: bool(raw.fallback),
    error: str(raw.error, ""),
    report: (raw.report as Record<string, unknown>) ?? {},
  };
}

async function sidecarRequest(
  method: "GET" | "POST" | "PUT" | "DELETE",
  path: string,
  body?: Record<string, unknown>,
): Promise<Raw> {
  return (await invoke<Raw>("sidecar_request", { method, path, body: body ?? null })) as Raw;
}

function mapEvidenceClaim(row: Raw): EvidenceClaim {
  return {
    claimId: str(row.claim_id ?? row.claimId),
    projectId: str(row.project_id ?? row.projectId),
    text: str(row.text),
    kind: str(row.kind),
    confidence: num(row.confidence),
    createdAt: str(row.created_at ?? row.createdAt),
    createdBy: str(row.created_by ?? row.createdBy),
  };
}

function mapEvidenceLocator(row: Raw): EvidenceLocator {
  return {
    locatorId: str(row.locator_id ?? row.locatorId),
    projectId: str(row.project_id ?? row.projectId),
    sourceId: str(row.source_id ?? row.sourceId),
    kind: str(row.kind),
    page: typeof row.page === "number" ? row.page : null,
    section: str(row.section),
    ref: str(row.ref),
    createdAt: str(row.created_at ?? row.createdAt),
  };
}

function mapEvidenceSource(row: Raw): EvidenceSource {
  const authors = row.authors;
  let names: string[] = [];
  if (Array.isArray(authors)) names = authors.map((name) => str(name)).filter(Boolean);
  else if (typeof authors === "string" && authors.trim()) {
    try {
      const parsed = JSON.parse(authors) as unknown;
      if (Array.isArray(parsed)) names = parsed.map((name) => str(name)).filter(Boolean);
    } catch {
      names = [];
    }
  }
  return {
    sourceId: str(row.source_id ?? row.sourceId),
    projectId: str(row.project_id ?? row.projectId),
    kind: str(row.kind),
    title: str(row.title),
    authors: names,
    doi: str(row.doi),
    url: str(row.url),
    year: typeof row.year === "number" ? row.year : null,
    doiVerification: str(row.doi_verification ?? row.doiVerification, "unverified"),
    doiVerifiedAt: str(row.doi_verified_at ?? row.doiVerifiedAt),
    doiSource: str(row.doi_source ?? row.doiSource),
    confidence: num(row.confidence),
    createdAt: str(row.created_at ?? row.createdAt),
    createdBy: str(row.created_by ?? row.createdBy),
  };
}

function mapEvidenceSegment(row: Raw): EvidenceSegment {
  return {
    evidenceId: str(row.evidence_id ?? row.evidenceId),
    projectId: str(row.project_id ?? row.projectId),
    quote: str(row.quote),
    quoteSha256: str(row.quote_sha256 ?? row.quoteSha256),
    confidence: num(row.confidence),
    createdAt: str(row.created_at ?? row.createdAt),
    createdBy: str(row.created_by ?? row.createdBy),
    extensions: (row.extensions as Record<string, unknown>) ?? {},
  };
}

function mapEvidenceVerification(row: Raw): EvidenceVerification {
  return {
    verificationId: str(row.verification_id ?? row.verificationId),
    projectId: str(row.project_id ?? row.projectId),
    claimId: str(row.claim_id ?? row.claimId),
    evidenceId: str(row.evidence_id ?? row.evidenceId),
    status: str(row.status),
    method: str(row.method),
    detail: (row.detail as Record<string, unknown>) ?? {},
    verifier: str(row.verifier),
    createdAt: str(row.created_at ?? row.createdAt),
  };
}

export async function evidenceClaims(projectId: string): Promise<EvidenceClaim[]> {
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/graph/claims`,
  );
  return asArray<Raw>(raw.claims, "claims").map(mapEvidenceClaim);
}

export async function evidenceClaim(projectId: string, claimId: string): Promise<EvidenceClaim> {
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/graph/claims/${encodeURIComponent(claimId)}`,
  );
  return mapEvidenceClaim((raw.claim as Raw) ?? raw);
}

export async function evidenceClaimGraph(
  projectId: string,
  claimId: string,
): Promise<EvidenceClaimGraph> {
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/graph/claims/${encodeURIComponent(claimId)}/graph`,
  );
  return {
    claim: mapEvidenceClaim((raw.claim as Raw) ?? {}),
    status: str(raw.status, "unverified"),
    evidence: asArray<Raw>(raw.evidence, "evidence").map((node) => ({
      ...mapEvidenceSegment(node),
      support: str(node.support),
      sources: asArray<Raw>(node.sources, "sources").map(mapEvidenceSource),
      locators: asArray<Raw>(node.locators, "locators").map(mapEvidenceLocator),
    })),
    citations: asArray<Raw>(raw.citations, "citations").map((row) => ({
      citationId: str(row.citation_id ?? row.citationId),
      claimId: str(row.claim_id ?? row.claimId),
      sourceId: str(row.source_id ?? row.sourceId),
      title: str(row.title) || undefined,
      doi: str(row.doi) || undefined,
      url: str(row.url) || undefined,
      doiVerification: str(row.doi_verification) || undefined,
      createdAt: str(row.created_at ?? row.createdAt),
    })),
    verifications: asArray<Raw>(raw.verifications, "verifications").map(mapEvidenceVerification),
  };
}

export async function evidenceClaimTrace(
  projectId: string,
  claimId: string,
): Promise<EvidenceClaimTrace> {
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/graph/claims/${encodeURIComponent(claimId)}/trace`,
  );
  return {
    claimId: str(raw.claimId ?? raw.claim_id),
    claim: mapEvidenceClaim((raw.claim as Raw) ?? {}),
    status: str(raw.status, "unverified"),
    chains: asArray<Raw>(raw.chains, "chains").map((row) => ({
      evidenceId: str(row.evidenceId ?? row.evidence_id),
      support: str(row.support),
      quote: str(row.quote),
      quoteSha256: str(row.quoteSha256 ?? row.quote_sha256),
      sourceId: str(row.sourceId ?? row.source_id),
      title: str(row.title),
      doi: str(row.doi),
      url: str(row.url),
      doiVerification: str(row.doiVerification ?? row.doi_verification),
      locators: asArray<Raw>(row.locators, "locators").map(mapEvidenceLocator),
      locatorPresent: bool(row.locatorPresent ?? row.locator_present),
      sourceVerified: bool(row.sourceVerified ?? row.source_verified),
    })),
    fullyTraced: bool(raw.fullyTraced ?? raw.fully_traced),
    hasEvidence: bool(raw.hasEvidence ?? raw.has_evidence),
    hasSource: bool(raw.hasSource ?? raw.has_source),
    hasLocator: bool(raw.hasLocator ?? raw.has_locator),
  };
}

export async function evidenceSources(projectId: string): Promise<EvidenceSource[]> {
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/graph/sources`,
  );
  return asArray<Raw>(raw.sources, "sources").map(mapEvidenceSource);
}

export async function evidenceSegments(projectId: string): Promise<EvidenceSegment[]> {
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/graph/evidence`,
  );
  return asArray<Raw>(raw.evidence, "evidence").map(mapEvidenceSegment);
}

export async function evidenceVerifications(
  projectId: string,
  claimId?: string,
): Promise<EvidenceVerification[]> {
  const suffix = claimId ? "?claimId=" + encodeURIComponent(claimId) : "";
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/graph/verifications${suffix}`,
  );
  return asArray<Raw>(raw.verifications, "verifications").map(mapEvidenceVerification);
}

export async function thesisChapterVersions(
  projectId: string,
  chapterId: string,
): Promise<ThesisChapterVersion[]> {
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/chapters/${encodeURIComponent(chapterId)}/versions`,
  );
  return asArray<Raw>(raw.versions, "versions") as unknown as ThesisChapterVersion[];
}

export async function thesisChapterVersion(
  projectId: string,
  chapterId: string,
  versionId: string,
): Promise<ThesisChapterVersion> {
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/chapters/${encodeURIComponent(chapterId)}/versions/${encodeURIComponent(versionId)}`,
  );
  return (raw.version ?? raw) as unknown as ThesisChapterVersion;
}

export async function thesisRestoreChapterVersion(
  projectId: string,
  chapterId: string,
  versionId: string,
) {
  const raw = await sidecarRequest(
    "POST",
    `/v1/thesis/${encodeURIComponent(projectId)}/chapters/${encodeURIComponent(chapterId)}/versions/${encodeURIComponent(versionId)}/restore`,
    {},
  );
  return {
    chapterId: str(raw.chapterId ?? raw.chapter_id, chapterId),
    version: num(raw.version),
    restoredFrom: str(raw.restoredFrom ?? raw.restored_from, versionId),
    body: str(raw.body),
  };
}

export async function thesisWritingRuns(
  projectId: string,
  chapterId?: string,
  limit?: number,
): Promise<ThesisWritingRun[]> {
  const query = new URLSearchParams();
  if (chapterId) query.set("chapter", chapterId);
  if (limit) query.set("limit", String(limit));
  const suffix = query.toString() ? "?" + query.toString() : "";
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/writing-runs${suffix}`,
  );
  return asArray<Raw>(raw.runs, "runs") as unknown as ThesisWritingRun[];
}

export async function thesisQualityGate(
  projectId: string,
  request?: {
    paperRef?: string;
    requireVerifiedCitations?: boolean;
    minQualityScore?: number;
    createdBy?: string;
  },
): Promise<{ gate: ThesisQualityGateRun }> {
  const raw = await sidecarRequest(
    "POST",
    `/v1/thesis/${encodeURIComponent(projectId)}/quality-gate`,
    {
      paperRef: request?.paperRef ?? "",
      requireVerifiedCitations: request?.requireVerifiedCitations ?? false,
      minQualityScore: request?.minQualityScore,
      createdBy: request?.createdBy ?? "",
    },
  );
  return { gate: (raw.gate ?? raw) as unknown as ThesisQualityGateRun };
}

export async function thesisQualityGateRuns(
  projectId: string,
  limit?: number,
): Promise<ThesisQualityGateRun[]> {
  const suffix = limit ? "?limit=" + String(limit) : "";
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/quality-gate/runs${suffix}`,
  );
  return asArray<Raw>(raw.runs, "runs") as unknown as ThesisQualityGateRun[];
}

export async function thesisQualityGateRun(
  projectId: string,
  runId: string,
): Promise<ThesisQualityGateRun> {
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/quality-gate/runs/${encodeURIComponent(runId)}`,
  );
  return (raw.run ?? raw) as unknown as ThesisQualityGateRun;
}

export async function runCollaborationReview(
  projectId: string,
  request?: {
    paperRef?: string;
    roles?: string[];
    maxWorkers?: number;
    maxRetries?: number;
    createdBy?: string;
  },
): Promise<CollaborationReviewResult> {
  const raw = await sidecarRequest(
    "POST",
    `/v1/thesis/${encodeURIComponent(projectId)}/collaboration/review`,
    {
      paperRef: request?.paperRef ?? "",
      roles: request?.roles,
      maxWorkers: request?.maxWorkers,
      maxRetries: request?.maxRetries,
      createdBy: request?.createdBy ?? "",
    },
  );
  return raw as unknown as CollaborationReviewResult;
}

export async function collaborationRuns(
  projectId: string,
  limit?: number,
): Promise<CollaborationRun[]> {
  const suffix = limit ? "?limit=" + String(limit) : "";
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/collaboration/runs${suffix}`,
  );
  return asArray<Raw>(raw.runs, "runs") as unknown as CollaborationRun[];
}

export async function collaborationRun(
  projectId: string,
  runId: string,
): Promise<CollaborationReviewResult> {
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/collaboration/runs/${encodeURIComponent(runId)}`,
  );
  return raw as unknown as CollaborationReviewResult;
}

export async function startResearchLoop(
  projectId: string,
  request?: {
    topic?: string;
    paperRef?: string;
    format?: "docx" | "pdf";
    createdBy?: string;
  },
): Promise<ResearchLoopResult> {
  const raw = await sidecarRequest(
    "POST",
    `/v1/thesis/${encodeURIComponent(projectId)}/research-loop`,
    {
      topic: request?.topic ?? "",
      paperRef: request?.paperRef ?? "",
      format: request?.format ?? "docx",
      createdBy: request?.createdBy ?? "",
    },
  );
  return raw as unknown as ResearchLoopResult;
}

export async function resumeResearchLoop(
  projectId: string,
  runId: string,
): Promise<ResearchLoopResult> {
  const raw = await sidecarRequest(
    "POST",
    `/v1/thesis/${encodeURIComponent(projectId)}/research-loop/runs/${encodeURIComponent(runId)}/resume`,
    {},
  );
  return raw as unknown as ResearchLoopResult;
}

export async function researchLoopRuns(
  projectId: string,
  limit?: number,
): Promise<ResearchLoopRun[]> {
  const suffix = limit ? "?limit=" + String(limit) : "";
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/research-loop/runs${suffix}`,
  );
  return asArray<Raw>(raw.runs, "runs") as unknown as ResearchLoopRun[];
}

export async function researchLoopRun(
  projectId: string,
  runId: string,
): Promise<ResearchLoopResult> {
  const raw = await sidecarRequest(
    "GET",
    `/v1/thesis/${encodeURIComponent(projectId)}/research-loop/runs/${encodeURIComponent(runId)}`,
  );
  return raw as unknown as ResearchLoopResult;
}

export async function listDagRuns(projectId?: string): Promise<{ runs: Record<string, unknown>[] }> {
  const path = "/v1/dag/runs" + (projectId ? "?project=" + encodeURIComponent(projectId) : "");
  return (await invoke<Raw>("sidecar_request", { method: "GET", path, body: null })) as { runs: Record<string, unknown>[] };
}

export async function getDagRun(runId: string): Promise<{ dag: Record<string, unknown>; nodes: Record<string, unknown>[] }> {
  const raw = (await invoke<Raw>("sidecar_request", {
    method: "GET", path: "/v1/dag/runs/" + encodeURIComponent(runId), body: null,
  })) as Raw;
  return { dag: (raw.dag ?? raw) as Record<string, unknown>, nodes: asArray<Record<string, unknown>>(raw.nodes, "nodes") };
}

export async function importZotero(projectId: string, request: { cslJson?: string; userId?: string; apiKey?: string; tag?: string; limit?: number }) {
  const raw = (await invoke<Raw>("rc22_call", { operation: "zotero", projectId, action: "import", payload: request })) as Raw;
  return {
    imported: num(raw.imported),
    skipped: (raw.skipped ?? []) as string[],
    items: (raw.items ?? []) as Record<string, unknown>[],
  };
}

export async function exportZotero(projectId: string) {
  const raw = (await invoke<Raw>("rc22_call", { operation: "zotero", projectId, action: "export", payload: null })) as Raw;
  return { format: str(raw.format, "csl-json"), text: str(raw.text), records: num(raw.records) };
}

export async function grobidStatus(projectId: string) {
  const raw = (await invoke<Raw>("rc22_call", { operation: "grobid", projectId, action: "status", payload: null })) as Raw;
  return { available: bool(raw.available), configured: bool(raw.configured) };
}

export async function indexRetrieval(projectId: string, request: { kind?: string; chunks: { chunkKey: string; text: string }[] }) {
  return (await invoke<{ indexed: number; model: string }>("rc22_call", {
    operation: "retrieval", projectId, action: "index", payload: request,
  }));
}

export async function searchRetrieval(projectId: string, request: { kind?: string; query: string; texts?: Record<string, string>; limit?: number }) {
  return (await invoke<{ backend: string; query: string; results: { chunkKey: string; score: number; text: string }[]; indexedChunks: number }>("rc22_call", {
    operation: "retrieval", projectId, action: "search", payload: request,
  }));
}

export async function thesisSearch(projectId: string, query: string, provider: string) {
  const raw = (await invoke<Raw>("thesis_search", { projectId, query, provider })) as Raw;
  return {
    provider: str(raw.provider, provider),
    works: asArray<Raw>(raw.works, "works").map(normalizeWork),
    dedup: (raw.dedup as Record<string, number>) ?? {},
    provenance: (raw.provenance as Record<string, unknown>) ?? {},
  };
}

export async function thesisVerify(projectId: string, works: ThesisWork[], provider: string) {
  const raw = (await invoke<Raw>("thesis_verify", { projectId, works, provider })) as Raw;
  return { provider: str(raw.provider, provider), works: asArray<Raw>(raw.works, "works").map(normalizeWork) };
}

export async function thesisImportRecords(projectId: string, text: string, format: string) {
  const raw = (await invoke<Raw>("thesis_import_records", { projectId, text, format })) as Raw;
  return { imported: num(raw.imported), records: asArray<Record<string, unknown>>(raw.records, "records") };
}

export async function thesisExportRecords(projectId: string, format: string) {
  const raw = (await invoke<Raw>("thesis_export_records", { projectId, format })) as Raw;
  return { format: str(raw.format, format), text: str(raw.text), records: num(raw.records) };
}

export async function thesisClaims(projectId: string): Promise<ThesisClaim[]> {
  const raw = (await invoke<Raw>("thesis_claims", { projectId })) as Raw;
  return asArray<Raw>(raw.claims ?? raw, "claims").map(normalizeClaim);
}

export async function thesisAddClaim(
  projectId: string,
  claim: { text: string; sources?: ThesisClaimSource[]; simulated?: boolean; experiment?: string; notes?: string },
): Promise<ThesisClaim> {
  const raw = (await invoke<Raw>("thesis_add_claim", {
    projectId,
    text: claim.text,
    sources: claim.sources ?? [],
    simulated: claim.simulated ?? false,
    experiment: claim.experiment ?? "",
    notes: claim.notes ?? "",
  })) as Raw;
  return normalizeClaim((raw.claim ?? raw) as Raw);
}

export async function thesisComments(projectId: string): Promise<ThesisComment[]> {
  const raw = (await invoke<Raw>("thesis_comments", { projectId })) as Raw;
  return asArray<Raw>(raw.comments ?? raw, "comments").map(normalizeComment);
}

export async function thesisAddComment(projectId: string, comment: { chapter: string; anchor: string; body: string; author?: string }) {
  const raw = (await invoke<Raw>("thesis_add_comment", {
    projectId,
    chapter: comment.chapter,
    anchor: comment.anchor,
    body: comment.body,
    author: comment.author ?? "author",
  })) as Raw;
  return normalizeComment((raw.comment ?? raw) as Raw);
}

export async function thesisResolveComment(projectId: string, commentId: string, state: "addressed" | "dismissed") {
  const raw = (await invoke<Raw>("thesis_resolve_comment", { projectId, commentId, stateName: state })) as Raw;
  return normalizeComment((raw.comment ?? raw) as Raw);
}

export async function thesisDiff(projectId: string, chapterId: string, body: string) {
  const raw = (await invoke<Raw>("thesis_diff", { projectId, chapterId, body })) as Raw;
  return {
    hunks: asArray<Raw>(raw.hunks, "hunks").map((item) => ({
      kind: str(item.kind),
      fromLine: num(item.fromLine ?? item.from_line),
      toLine: num(item.toLine ?? item.to_line),
      text: str(item.text),
    })),
  };
}

export async function thesisOutline(projectId: string, requirement: string): Promise<ThesisWritingResult> {
  const raw = (await invoke<Raw>("thesis_outline", { projectId, requirement })) as Raw;
  return normalizeWriting(raw, projectId, "outline");
}

export async function thesisWriteChapter(
  projectId: string,
  chapterId: string,
  request: { requirement: string; mode: "draft" | "rewrite" | "expand" | "polish"; instruction?: string; useLiterature?: boolean; save?: boolean },
): Promise<ThesisWritingResult> {
  const raw = (await invoke<Raw>("thesis_write_chapter", {
    projectId,
    chapterId,
    requirement: request.requirement,
    mode: request.mode,
    instruction: request.instruction ?? "",
    useLiterature: request.useLiterature ?? false,
    save: request.save ?? false,
  })) as Raw;
  return normalizeWriting(raw, projectId, request.mode, chapterId);
}

export async function projectPdf(projectId: string, rel: string): Promise<PdfPageView> {
  const raw = (await invoke<Raw>("project_pdf", { projectId, rel })) as Raw;
  return {
    pages: num(raw.pages),
    anchors: asArray<Raw>(raw.anchors, "anchors").map((item) => ({
      page: num(item.page),
      offset: num(item.offset),
      rect: asArray<number>(item.rect, "rect").map((value) => Number(value)),
      text: str(item.text),
    })),
    paragraphs: asArray<Raw>(raw.paragraphs, "paragraphs").map((item) => ({
      page: num(item.page),
      offset: num(item.offset),
      text: str(item.text),
    })),
    notes: asArray<string>(raw.notes, "notes").map((item) => String(item)),
  };
}

export async function projectPdfBytes(projectId: string, rel: string): Promise<PdfSourceFile> {
  const raw = (await invoke<Raw>("project_pdf_bytes", { projectId, rel })) as Raw;
  return {
    rel: str(raw.rel),
    bytes: num(raw.bytes),
    mime: str(raw.mime, "application/pdf"),
    dataBase64: str(raw.dataBase64 ?? raw.data_base64),
  };
}

function normalizeResearchRun(raw: unknown): ResearchRun {
  const value = (raw ?? {}) as Record<string, unknown>;
  return {
    runId: str(value.runId ?? value.run_id, ""),
    projectId: str(value.projectId ?? value.project_id, ""),
    degree: str(value.degree, "undergraduate"),
    createdAt: str(value.createdAt ?? value.created_at, ""),
    seconds: num(value.seconds, 0),
    waiting: Boolean(value.waiting),
    next: asArray<string>(value.next, "next").map((item) => str(item, "")),
    request: (value.request ?? null) as ResearchRun["request"],
    decision: (value.decision ?? null) as string | null,
    steps: asArray<Record<string, unknown>>(value.steps, "steps").map((item) => ({
      stage: str(item.stage, ""),
      status: str(item.status, "done"),
      at: str(item.at, ""),
      seconds: num(item.seconds, 0),
      note: str(item.note, ""),
      detail: (item.detail ?? {}) as Record<string, unknown>,
    })),
    metrics: (value.metrics ?? {}) as Record<string, number>,
    verification: (value.verification ?? {}) as ResearchRun["verification"],
    artifacts: asArray<string>(value.artifacts, "artifacts").map((item) => str(item, "")),
    reportPath: str(value.reportPath ?? value.report_path, ""),
    sources: num(value.sources, 0),
  };
}

function normalizeResearchCommand(raw: unknown): ResearchCommand {
  const value = (raw ?? {}) as Record<string, unknown>;
  return {
    runId: str(value.runId ?? value.run_id, ""),
    projectId: str(value.projectId ?? value.project_id, ""),
    argv: asArray<string>(value.argv, "argv").map((item) => str(item, "")),
    running: Boolean(value.running),
    exitCode: value.exitCode === undefined || value.exitCode === null ? null : num(value.exitCode, 0),
    timedOut: Boolean(value.timedOut ?? value.timed_out),
    cancelled: Boolean(value.cancelled),
    seconds: num(value.seconds, 0),
    survivors: asArray<number>(value.survivors, "survivors").map((item) => num(item, 0)),
    stdoutTail: str(value.stdoutTail ?? value.stdout_tail, ""),
  };
}

function normalizeCapability(raw: unknown): ResearchCapabilityList["capabilities"][number] {
  const value = (raw ?? {}) as Record<string, unknown>;
  return {
    capabilityId: str(value.capabilityId ?? value.capability_id, ""),
    capabilityName: str(value.capabilityName ?? value.capability_name, ""),
    description: str(value.description, ""),
    inputSchema: (value.inputSchema ?? value.input_schema ?? {}) as Record<string, unknown>,
    outputSchema: (value.outputSchema ?? value.output_schema ?? {}) as Record<string, unknown>,
    provider: str(value.provider, ""),
    executionMode: str(value.executionMode ?? value.execution_mode, ""),
    timeout: num(value.timeout, 0),
    retryPolicy: (value.retryPolicy ?? value.retry_policy ?? {}) as Record<string, unknown>,
    permission: str(value.permission, ""),
    costPolicy: (value.costPolicy ?? value.cost_policy ?? {}) as Record<string, unknown>,
    validationRules: asArray<string>(value.validationRules ?? value.validation_rules, "validationRules"),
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
  runtimeInfo: async () => (await invoke<RuntimeInfo>("runtime_info")),
  retrySidecar: async () => {
    const raw = await invoke<Raw>("retry_sidecar");
    return {
      ok: bool(raw.ok),
      already: bool(raw.already),
      error: raw.error === undefined || raw.error === null ? undefined : str(raw.error, ""),
      sidecar: (raw.sidecar as Raw | null) ?? null ? (raw.sidecar as never) : null,
    };
  },
  setExtensionState: async (id: string, state: "enabled" | "disabled") => {
    const raw = await invoke<Raw>("set_extension_state", { id, stateName: state });
    return { extension: (raw.extension as Record<string, unknown>) ?? {} };
  },
  listSkills: async () => {
    const raw = await invoke<Raw>("list_skills");
    return { skills: asArray<Raw>(raw.skills, "skills").map(normalizeSkill) };
  },
  createThesis,
  loadThesis,
  saveThesisChapter,
  thesisSetTemplate,
  thesisExport,
  thesisSearch,
  thesisVerify,
  thesisImportRecords,
  thesisExportRecords,
  thesisChapterVersions,
  thesisChapterVersion,
  thesisRestoreChapterVersion,
  thesisWritingRuns,
  thesisQualityGate,
  thesisQualityGateRuns,
  thesisQualityGateRun,
  evidenceClaims,
  evidenceClaim,
  evidenceClaimGraph,
  evidenceClaimTrace,
  evidenceSources,
  evidenceSegments,
  evidenceVerifications,
  runCollaborationReview,
  collaborationRuns,
  collaborationRun,
  startResearchLoop,
  resumeResearchLoop,
  researchLoopRuns,
  researchLoopRun,
  thesisClaims,
  thesisAddClaim,
  thesisComments,
  thesisAddComment,
  thesisResolveComment,
  thesisDiff,
  thesisOutline,
  thesisWriteChapter,
  listResearchRuns: async () => {
    const raw = await invoke<unknown>("list_research_runs");
    return asArray<unknown>(raw, "runs").map(normalizeResearchRun);
  },
  listDagRuns,
  getDagRun: async (runId: string) => {
    const raw = await getDagRun(runId);
    return { dag: (raw.dag ?? raw) as Record<string, unknown>, nodes: asArray<Record<string, unknown>>(raw.nodes, "nodes") };
  },
  startResearchRun: async (request) => normalizeResearchRun(await invoke<unknown>("start_research_run", { request })),
  loadResearchRun: async (runId) => normalizeResearchRun(await invoke<unknown>("load_research_run", { runId })),
  resumeResearchRun: async (runId, decision) => normalizeResearchRun(await invoke<unknown>("resume_research_run", { runId, decision })),
  cancelResearchRun: async (runId) => normalizeResearchRun(await invoke<unknown>("cancel_research_run", { runId })),
  listResearchCommands: async () => {
    const raw = await invoke<unknown>("list_research_commands");
    return asArray<unknown>(raw, "commands").map(normalizeResearchCommand);
  },
  runResearchCommand: async (request) => normalizeResearchCommand(await invoke<unknown>("run_research_command", { request })),
  cancelResearchCommand: async (runId) => normalizeResearchCommand(await invoke<unknown>("cancel_research_command", { runId })),
  listCapabilities: async () => {
    const raw = await invoke<unknown>("list_capabilities");
    const caps = asArray<unknown>(raw, "capabilities").map(normalizeCapability);
    return { capabilities: caps, count: num((raw as Record<string, unknown>).count, caps.length) };
  },
  executeCapability: async (capabilityId, request) => {
    const raw = await invoke<unknown>("execute_capability", { capabilityId, request });
    const value = (raw ?? {}) as Record<string, unknown>;
    return {
      capabilityId,
      result: (value.result ?? value) as Record<string, unknown>,
    };
  },
  projectPdf,
  projectPdfBytes,
  listProjects,
  createProject,
  searchProjects,
  updateProject,
  cloneProject,
  projectContext,
  listProjectMemory,
  addProjectMemory,
  listProjectRisks,
  addProjectRisk,
  setProjectRiskStatus,
  projectBudget,
  searchLiterature,
  listLiteratureWorks,
  fetchLiteratureByDoi,
  listLiteratureSearchHistory,
  listLiteratureNotes,
  addLiteratureNote,
  updateLiteratureNote,
  removeLiteratureNote,
  readLiterature,
  uploadLiteratureDocument,
  importZotero,
  exportZotero,
  grobidStatus,
  indexRetrieval,
  searchRetrieval,
  listTasks: listLiveTasks,
  getTask: getLiveTask,
  importProviderEnv,
  startRun,
  startAgentRun,
  agentRunAction,
  listConversations,
  createConversation,
  getConversation,
  sendConversationMessage,
  confirmConversationPlan,
  listAgents,
  getAgent,
  runAgent,
  getProviderStatus,
  setProviderConfig,
  testProviderConnection,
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

function normalizeMcpStatus(raw: unknown): McpStatus {
  const r = (raw ?? {}) as Raw;
  return {
    servers: asArray<Raw>(r.servers, "servers").map((item) => {
      const s = (item ?? {}) as Raw;
      return {
        id: str(s.id),
        name: str(s.name ?? s.id),
        transport: str(s.transport),
        running: bool(s.running),
        tools: asArray<Raw>(s.tools, "tools").map((tool) => {
          const t = (tool ?? {}) as Raw;
          return {
            name: str(t.name),
            description: str(t.description),
            schema: (t.schema as Record<string, unknown>) ?? {},
            schemaHash: str(t.schemaHash ?? t.schema_hash),
          };
        }),
        approved: (s.approved as Record<string, string>) ?? {},
        handshake: (s.handshake as Record<string, unknown> | null) ?? null,
      };
    }),
    live: asArray<string>(r.live, "live"),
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
