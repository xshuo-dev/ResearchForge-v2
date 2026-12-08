import type {
  AgentDefinition,
  AgentProfile,
  Approval,
  ApprovalResult,
  Bootstrap,
  ConfirmPlanResult,
  Conversation,
  ConversationMessage,
  CollaborationReviewResult,
  CollaborationRun,
  EvidenceCitation,
  EvidenceClaim,
  EvidenceClaimGraph,
  EvidenceClaimTrace,
  EvidenceGraphNode,
  EvidenceLocator,
  EvidenceSegment,
  EvidenceSource,
  EvidenceTraceChain,
  EvidenceVerification,
  ResearchLoopResult,
  ResearchLoopRun,
  EventLog,
  FileMutation,
  FileNode,
  History,
  HostInfo,
  IntegrityFlag,
  LiveClient,
  LiveRunInfo,
  LiveTaskInfo,
  LiteratureDocument,
  LiteratureNote,
  LiteratureReadingField,
  LiteratureReading,
  LiteratureSearchRecord,
  LiteratureWork,
  McpStatus,
  MarketCatalog,
  MarketEntry,
  Preview,
  PdfPageView,
  PdfSourceFile,
  ProjectFile,
  ProjectInfo,
  CreateProjectOptions,
  ProjectMemory,
  ProjectRisk,
  ProjectBudget,
  ProviderConfigRequest,
  ProviderStatus,
  ProviderTestResult,
  ResearchCommand,
  ResearchRun,
  ResearchCapabilityList,
  ResearchCapabilityExecution,
  RfEvent,
  RunInfo,
  SendMessageResult,
  SkillSummary,
  StartAgentByRegistryRequest,
  StartAgentRunRequest,
  StartRunRequest,
  StartRunResult,
  StopResult,
  TaskPlan,
  ThesisClaim,
  ThesisClaimSource,
  ThesisChapterVersion,
  ThesisComment,
  ThesisDiffHunk,
  ThesisExportResult,
  ThesisQualityGateRun,
  ThesisTemplate,
  ThesisWritingRun,
  ThesisWritingResult,
  ThesisWork,
  ThesisWorkspace,
  WorkbenchClient,
} from "@rf/contracts";

/**
 * Live web client for the conversation-first workbench.
 *
 * The web build has two surfaces. `apps/web/src/client.ts` replays a static
 * sample with no backend; this module is the other one. It talks to the local
 * sidecar through `tools/live-gateway.mjs`, a reverse proxy that injects the
 * launch token and strips the browser origin headers the sidecar rejects.
 *
 * The web bundle therefore never touches a filesystem, a raw provider API or a
 * model key: every call here is one JSON request against the `/v1` contract,
 * exactly like the desktop host but over HTTP. Nothing is mocked -- when the
 * sidecar returns an error, the error is surfaced verbatim.
 */

type Raw = Record<string, unknown>;

function asArray<T>(value: unknown, key: string): T[] {
  if (Array.isArray(value)) return value as T[];
  if (value && typeof value === "object" && Array.isArray((value as Raw)[key])) {
    return (value as Raw)[key] as T[];
  }
  return [];
}

const str = (value: unknown, fallback = ""): string => (typeof value === "string" ? value : fallback);
const num = (value: unknown, fallback = 0): number => (typeof value === "number" ? value : fallback);
const bool = (value: unknown, fallback = false): boolean => (typeof value === "boolean" ? value : fallback);

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const detail = (payload as Raw | null)?.error;
    throw new Error(detail ? String(detail) : "sidecar request failed (" + response.status + "): " + path);
  }
  return payload as T;
}

export function errorMessage(error: unknown): string {
  if (typeof error === "string") return error;
  if (error instanceof Error) return error.message;
  return JSON.stringify(error);
}

// ------------------------------------------------------------ normalisation

function normalizeRunInfo(row: unknown): RunInfo {
  const r = (row ?? {}) as Raw;
  return {
    id: str(r.id),
    workspace: str(r.workspace),
    records: num(r.records),
    gapless: bool(r.gapless),
    task_id: (r.task_id ?? null) as string | null,
    state: str(r.state, "unknown"),
    bytes: num(r.bytes),
    modified_ms: num(r.modified_ms),
    artifacts: asArray<string>(r.artifacts, "artifacts").map((item) => str(item)),
    event_types: asArray<string>(r.event_types, "event_types").map((item) => str(item)),
    schema: (r.schema ?? null) as string | null,
  };
}

function normalizeRun(row: unknown): LiveRunInfo {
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

function normalizeTask(row: unknown): LiveTaskInfo {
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

function normalizeProject(row: unknown): ProjectInfo {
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

function normalizeConversation(row: unknown): Conversation {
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

function normalizeConversationMessage(row: unknown): ConversationMessage {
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

function normalizePlan(raw: Raw): TaskPlan {
  return {
    projectTitle: str(raw.projectTitle ?? raw.project_title),
    researchDirection: str(raw.researchDirection ?? raw.research_direction),
    discipline: str(raw.discipline),
    degree: str(raw.degree),
    goals: asArray<unknown>(raw.goals, "goals").map((item) => str(item)),
    researchQuestions: asArray<unknown>(raw.researchQuestions ?? raw.research_questions, "researchQuestions").map((item) => str(item)),
    scope: str(raw.scope),
    method: str(raw.method),
    tasks: asArray<unknown>(raw.tasks, "tasks").map((item) => {
      const task = item as Raw;
      return {
        id: str(task.id ?? task.taskId),
        title: str(task.title),
        description: str(task.description),
        agent: str(task.agent),
        dependsOn: asArray<unknown>(task.dependsOn ?? task.depends_on, "dependsOn").map((dep) => str(dep)),
      };
    }),
  };
}

function normalizeAgentDefinition(row: unknown): AgentDefinition {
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

function normalizeProviderStatus(row: unknown): ProviderStatus {
  const r = (row ?? {}) as Raw;
  return {
    provider: str(r.provider, "deepseek"),
    baseUrl: str(r.baseUrl ?? r.base_url),
    model: str(r.model),
    keyEnv: str(r.keyEnv ?? r.key_env),
    keySource: str(r.keySource ?? r.key_source, "unset"),
    keyPresent: bool(r.keyPresent ?? r.key_present),
    keyLength: num(r.keyLength ?? r.key_length),
    keyPrefix: str(r.keyPrefix ?? r.key_prefix),
    keyRotatedAt: str(r.keyRotatedAt ?? r.key_rotated_at) || undefined,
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

function normalizeMutation(raw: Raw, rel: string): FileMutation {
  const pending = raw.status === "pending" || Boolean(raw.approvalId ?? raw.approval_id);
  return {
    status: pending ? "pending" : "applied",
    rel: str(raw.rel ?? raw.written ?? raw.deleted ?? raw.renamed, rel),
    approvalId: raw.approvalId === undefined && raw.approval_id === undefined ? undefined : str(raw.approvalId ?? raw.approval_id),
    message: raw.message === undefined ? undefined : String(raw.message),
  };
}

function mapStarted(raw: unknown): StartRunResult {
  const r = (raw ?? {}) as Raw;
  const state = str(r.state, "unknown");
  return {
    taskId: str(r.taskId ?? r.task_id),
    runId: str(r.runId ?? r.run_id),
    state,
    approvalRequired: state === "waiting_approval",
  };
}

function normalizeMemory(row: unknown): ProjectMemory {
  const r = (row ?? {}) as Raw;
  return {
    memoryId: str(r.memory_id ?? r.memoryId),
    kind: str(r.kind),
    title: str(r.title),
    body: str(r.body),
    createdAt: str(r.created_at ?? r.createdAt),
    updatedAt: str(r.updated_at ?? r.updatedAt),
  };
}

function normalizeRisk(row: unknown): ProjectRisk {
  const r = (row ?? {}) as Raw;
  return {
    riskId: str(r.risk_id ?? r.riskId),
    title: str(r.title),
    detail: str(r.detail),
    severity: str(r.severity),
    status: str(r.status),
    createdAt: str(r.created_at ?? r.createdAt),
    updatedAt: str(r.updated_at ?? r.updatedAt),
  };
}

function normalizeBudget(raw: unknown): ProjectBudget {
  const r = (raw ?? {}) as Raw;
  return {
    day: str(r.day),
    tasks: num(r.tasks),
    calls: num(r.calls),
    tokens: num(r.tokens),
    costCny: num(r.costCny),
    ledgerEntries: num(r.ledgerEntries),
  };
}

function normalizeLiteratureWork(row: unknown): LiteratureWork {
  const r = (row ?? {}) as Raw;
  return {
    itemId: str(r.item_id ?? r.itemId),
    title: str(r.title),
    authors: asArray<string>(r.authors, "authors"),
    doi: str(r.doi),
    year: r.year === undefined || r.year === null ? null : num(r.year),
    url: str(r.url),
    venue: str(r.venue),
    abstract: str(r.abstract),
    keywords: asArray<string>(r.keywords, "keywords"),
    citationCount: num(r.citation_count ?? r.citationCount),
    literatureType: str(r.literature_type ?? r.literatureType),
    dataSource: str(r.data_source ?? r.dataSource),
    sourceTrust: str(r.source_trust ?? r.sourceTrust),
    qualityScore: num(r.quality_score ?? r.qualityScore),
    verificationState: str(r.verification_state ?? r.verificationState),
    createdAt: str(r.created_at ?? r.createdAt),
  };
}

function normalizeLiteratureNote(row: unknown): LiteratureNote {
  const r = (row ?? {}) as Raw;
  return {
    noteId: str(r.note_id ?? r.noteId),
    itemId: str(r.item_id ?? r.itemId),
    body: str(r.body),
    kind: str(r.kind),
    createdAt: str(r.created_at ?? r.createdAt),
    updatedAt: str(r.updated_at ?? r.updatedAt),
  };
}

function normalizeSearchRecord(row: unknown): LiteratureSearchRecord {
  const r = (row ?? {}) as Raw;
  return {
    searchId: str(r.search_id ?? r.searchId),
    query: str(r.query),
    strategy: str(r.strategy),
    providers: asArray<string>(r.providers, "providers"),
    resultCount: num(r.result_count ?? r.resultCount),
    elapsedMs: num(r.elapsed_ms ?? r.elapsedMs),
    status: str(r.status),
    createdAt: str(r.created_at ?? r.createdAt),
  };
}

function normalizeReadingField(row: unknown): LiteratureReadingField {
  const r = (row ?? {}) as Raw;
  return {
    field: str(r.field),
    value: str(r.value),
    evidence: str(r.evidence),
    confidence: num(r.confidence),
    source: str(r.source),
  };
}

function normalizeReading(raw: unknown): LiteratureReading {
  const r = (raw ?? {}) as Raw;
  return {
    itemId: str(r.itemId),
    sourceTextLength: num(r.sourceTextLength),
    source: str(r.source),
    fields: asArray<unknown>(r.fields, "fields").map(normalizeReadingField),
  };
}

function normalizeLiteratureDocument(raw: unknown): LiteratureDocument {
  const r = (raw ?? {}) as Raw;
  return {
    documentId: str(r.documentId ?? r.document_id),
    relPath: str(r.relPath ?? r.rel_path),
    kind: str(r.kind),
    bytes: num(r.bytes),
    sha256: str(r.sha256),
    title: str(r.title),
    authors: asArray<string>(r.authors, "authors"),
    year: r.year === undefined || r.year === null ? null : num(r.year),
    pageCount: num(r.pageCount ?? r.page_count),
    sectionCount: num(r.sectionCount ?? r.section_count),
    tableCount: num(r.tableCount ?? r.table_count),
    textAvailable: bool(r.textAvailable ?? r.text_available),
    scanned: bool(r.scanned),
    printedPageAvailable: bool(r.printedPageAvailable ?? r.printed_page_available),
    abstract: str(r.abstract),
    references: asArray<string>(r.references, "references"),
    notes: asArray<string>(r.notes, "notes"),
    collectionItemId: str(r.collectionItemId ?? r.collection_item_id),
    sourceId: str(r.sourceId ?? r.source_id),
  };
}

// ------------------------------------------------------------ thesis studio helpers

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

function normalizeChapter(raw: Raw): ThesisWorkspace["chapters"][number] {
  return {
    chapterId: str(raw.chapterId ?? raw.chapter_id),
    title: str(raw.title),
    body: str(raw.body),
    orderIndex: num(raw.orderIndex ?? raw.order_index),
    version: num(raw.version),
  };
}

function normalizeNumbering(raw: Raw | null | undefined): {
  ok: boolean;
  items: Array<{ kind: string; number: string; chapter: string; caption: string }>;
  problems: Array<{ kind: string; target: string; chapter: string; reason: string }>;
  toc: Array<{ level: number; title: string; chapter: string }>;
} {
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

// ------------------------------------------------------------ registry / market helpers

function normalizeMarket(raw: Raw): MarketEntry {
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
  const item = (raw ?? {}) as Raw;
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

function normalizeResearchRun(raw: unknown): ResearchRun {
  const value = (raw ?? {}) as Raw;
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
    steps: asArray<Raw>(value.steps, "steps").map((item) => ({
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
  const value = (raw ?? {}) as Raw;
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

/** Normalize a capability declaration; unknown fields are kept as-is for display. */
function normalizeCapability(raw: unknown): ResearchCapabilityList["capabilities"][number] {
  const value = (raw && typeof raw === "object" ? (raw as Raw) : {}) as Raw;
  return {
    capabilityId: str(value.capabilityId, str(value.capability_id, "")),
    capabilityName: str(value.capabilityName, str(value.capability_name, "")),
    description: str(value.description),
    inputSchema: (value.inputSchema ?? value.input_schema ?? {}) as Record<string, unknown>,
    outputSchema: (value.outputSchema ?? value.output_schema ?? {}) as Record<string, unknown>,
    provider: str(value.provider),
    executionMode: str(value.executionMode, str(value.execution_mode, "")),
    timeout: num(value.timeout, 0),
    retryPolicy: (value.retryPolicy ?? value.retry_policy ?? {}) as Record<string, unknown>,
    permission: str(value.permission),
    costPolicy: (value.costPolicy ?? value.cost_policy ?? {}) as Record<string, unknown>,
    validationRules: asArray<string>(value.validationRules ?? value.validation_rules, "validationRules"),
  };
}
// ------------------------------------------------------------ evidence graph

function normalizeEvidenceClaim(row: Raw): EvidenceClaim {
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

function normalizeEvidenceSource(row: Raw): EvidenceSource {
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

function normalizeEvidenceSegment(row: Raw): EvidenceSegment {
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

function normalizeEvidenceLocator(row: Raw): EvidenceLocator {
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

function normalizeEvidenceVerification(row: Raw): EvidenceVerification {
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

function normalizeEvidenceCitation(row: Raw): EvidenceCitation {
  return {
    citationId: str(row.citation_id ?? row.citationId),
    claimId: str(row.claim_id ?? row.claimId),
    sourceId: str(row.source_id ?? row.sourceId),
    title: str(row.title) || undefined,
    doi: str(row.doi) || undefined,
    url: str(row.url) || undefined,
    doiVerification: str(row.doi_verification) || undefined,
    createdAt: str(row.created_at ?? row.createdAt),
  };
}

function normalizeEvidenceGraphNode(row: Raw): EvidenceGraphNode {
  return {
    ...normalizeEvidenceSegment(row),
    support: str(row.support),
    sources: asArray<Raw>(row.sources, "sources").map(normalizeEvidenceSource),
    locators: asArray<Raw>(row.locators, "locators").map(normalizeEvidenceLocator),
  };
}

function normalizeEvidenceTraceChain(row: Raw): EvidenceTraceChain {
  return {
    evidenceId: str(row.evidenceId ?? row.evidence_id),
    support: str(row.support),
    quote: str(row.quote),
    quoteSha256: str(row.quoteSha256 ?? row.quote_sha256),
    sourceId: str(row.sourceId ?? row.source_id),
    title: str(row.title),
    doi: str(row.doi),
    url: str(row.url),
    doiVerification: str(row.doiVerification ?? row.doi_verification),
    locators: asArray<Raw>(row.locators, "locators").map(normalizeEvidenceLocator),
    locatorPresent: bool(row.locatorPresent ?? row.locator_present),
    sourceVerified: bool(row.sourceVerified ?? row.source_verified),
  };
}

function normalizeEvidenceClaimGraph(raw: Raw): EvidenceClaimGraph {
  return {
    claim: normalizeEvidenceClaim((raw.claim as Raw) ?? {}),
    status: str(raw.status, "unverified"),
    evidence: asArray<Raw>(raw.evidence, "evidence").map(normalizeEvidenceGraphNode),
    citations: asArray<Raw>(raw.citations, "citations").map(normalizeEvidenceCitation),
    verifications: asArray<Raw>(raw.verifications, "verifications").map(normalizeEvidenceVerification),
  };
}

function normalizeEvidenceClaimTrace(raw: Raw): EvidenceClaimTrace {
  return {
    claimId: str(raw.claimId ?? raw.claim_id),
    claim: normalizeEvidenceClaim((raw.claim as Raw) ?? {}),
    status: str(raw.status, "unverified"),
    chains: asArray<Raw>(raw.chains, "chains").map(normalizeEvidenceTraceChain),
    fullyTraced: bool(raw.fullyTraced ?? raw.fully_traced),
    hasEvidence: bool(raw.hasEvidence ?? raw.has_evidence),
    hasSource: bool(raw.hasSource ?? raw.has_source),
    hasLocator: bool(raw.hasLocator ?? raw.has_locator),
  };
}

// ------------------------------------------------------------ workbench client

function synthSidecar(health: Raw, host: Raw) {
  const python = (host.python as Raw) ?? {};
  return {
    port: 0,
    pid: num(health.pid),
    python: str(python.executable),
    pythonVersion: str(python.version),
    source: "web-gateway",
    endpoint: "/v1",
    auth: "rf-token",
  };
}

export const liveWorkbenchClient: WorkbenchClient = {
  async bootstrap(): Promise<Bootstrap> {
    const [health, runs, history, host] = await Promise.all([
      call<Raw>("GET", "/v1/health"),
      call<Raw>("GET", "/v1/runs"),
      call<Raw>("GET", "/v1/history"),
      call<Raw>("GET", "/v1/host"),
    ]);
    return {
      app: {
        name: "ResearchForge Web (Live)",
        version: str(health.version, "0.1.0"),
        mode: "live",
        modeLabel: "本地侧车实时运行",
        liveRuntime: true,
        shell: "web-live",
        runtime: null,
      },
      root: str(health.workspaces),
      store: { dir: str(health.workspaces), degraded: false },
      history: {
        version: num(history.version, 1),
        entries: asArray<Raw>(history.entries, "entries").map((item) => ({
          runId: str(item.runId ?? item.run_id),
          title: str(item.title),
          openedAt: num(item.openedAt ?? item.opened_at),
          openCount: num(item.openCount ?? item.open_count),
          records: num(item.records),
          state: str(item.state),
        })),
      },
      runs: asArray<unknown>(runs.runs, "runs").map(normalizeRunInfo),
      sidecar: synthSidecar(health, host),
      sidecarError: null,
      contract: { schema: str(health.schema, "rf.task.event.v1"), runtime: "sidecar" },
    };
  },

  async listRuns(): Promise<RunInfo[]> {
    const raw = await call<Raw>("GET", "/v1/runs");
    return asArray<unknown>(raw.runs, "runs").map(normalizeRunInfo);
  },

  async readEvents(runId: string): Promise<EventLog> {
    const raw = await call<Raw>("GET", "/v1/runs/" + encodeURIComponent(runId) + "/events");
    return {
      runId: str(raw.runId, runId),
      records: num(raw.records),
      unparseable: num(raw.unparseable),
      events: asArray<RfEvent>(raw.events, "events"),
    };
  },

  // The sidecar keeps run logs on disk but exposes no run-scoped file listing
  // over HTTP; the UI must not invent files that do not exist.
  async listFiles(runId: string): Promise<{ runId: string; files: FileNode[] }> {
    return { runId, files: [] };
  },

  async previewFile(runId: string, path: string): Promise<Preview> {
    return {
      kind: "text",
      path,
      bytes: 0,
      text: `（web live 模式：运行 ${runId} 没有可通过 HTTP 预览的运行级文件，请在项目工作区中查看。）`,
    };
  },

  async recordOpen(runId: string, title: string, records: number, taskState: string): Promise<History> {
    const raw = await call<Raw>("POST", "/v1/history/open", { runId, title, records, state: taskState });
    return {
      version: num(raw.version, 1),
      entries: asArray<Raw>(raw.entries, "entries").map((item) => ({
        runId: str(item.runId ?? item.run_id),
        title: str(item.title),
        openedAt: num(item.openedAt ?? item.opened_at),
        openCount: num(item.openCount ?? item.open_count),
        records: num(item.records),
        state: str(item.state),
      })),
    };
  },

  async clearHistory(): Promise<History> {
    const raw = await call<Raw>("POST", "/v1/history/clear");
    return {
      version: num(raw.version, 1),
      entries: asArray<Raw>(raw.entries, "entries").map((item) => ({
        runId: str(item.runId ?? item.run_id),
        title: str(item.title),
        openedAt: num(item.openedAt ?? item.opened_at),
        openCount: num(item.openCount ?? item.open_count),
        records: num(item.records),
        state: str(item.state),
      })),
    };
  },

  async requestStop(runId: string): Promise<StopResult> {
    const raw = await call<Raw>("POST", "/v1/runs/" + encodeURIComponent(runId) + "/cancel", {
      reason: "operator cancelled from web workbench",
    });
    const state = str(raw.state);
    return {
      stopped: Boolean(raw.ok) && state !== "running",
      reason: "cancelled",
      detail: state,
    };
  },

  errorMessage,

  async runtimeInfo() {
    const [health, host] = await Promise.all([call<Raw>("GET", "/v1/health"), call<Raw>("GET", "/v1/host")]);
    const python = (host.python as Raw) ?? {};
    return {
      status: "live" as const,
      runtime: null,
      sidecar: synthSidecar(health, host),
      error: null,
      workspaceRoot: str(health.workspaces),
      pythonFromEnv: str(python.executable) || null,
      apiKeyPresent: false,
      processId: num(health.pid),
      capturedAtUnix: Math.floor(Date.now() / 1000),
    };
  },

  async retrySidecar() {
    return { ok: true, already: true };
  },

  async mcpStatus(): Promise<McpStatus> {
    const raw = await call<Raw>("GET", "/v1/mcp");
    return normalizeMcpStatus(raw);
  },
};
// ------------------------------------------------------------ live client

async function subscribeEvents(taskId: string, onEvent: (event: RfEvent) => void): Promise<() => void> {
  const controller = new AbortController();
  const url = "/v1/stream?task=" + encodeURIComponent(taskId);
  const emitError = (message: string) => {
    onEvent({
      schema: "rf.task.event.v1",
      task_id: taskId,
      seq: 0,
      ts: new Date().toISOString(),
      type: "error",
      source: { runtime: "web-gateway", raw_event_type: null, raw_event_id: null },
      payload: { error: message },
    } as RfEvent);
  };
  try {
    const response = await fetch(url, { headers: { Accept: "text/event-stream" }, signal: controller.signal });
    if (!response.ok || !response.body) {
      let detail = "";
      try {
        const body = (await response.json()) as Raw;
        detail = str(body.error);
      } catch {
        detail = "";
      }
      throw new Error(detail || "event stream failed (" + response.status + ")");
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    const pump = async () => {
      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const chunks = buffer.split("\n\n");
          buffer = chunks.pop() ?? "";
          for (const chunk of chunks) {
            const dataLine = chunk.split("\n").find((line) => line.startsWith("data:"));
            if (!dataLine) continue;
            const json = dataLine.slice(5).trim();
            if (!json) continue;
            try {
              onEvent(JSON.parse(json) as RfEvent);
            } catch {
              /* ignore a malformed frame rather than tearing down the stream */
            }
          }
        }
      } catch (error) {
        if (!controller.signal.aborted) emitError(errorMessage(error));
      }
    };
    void pump();
  } catch (error) {
    emitError(errorMessage(error));
  }
  return () => {
    controller.abort();
  };
}

async function hostInfo(): Promise<HostInfo> {
  const raw = (await call<Raw>("GET", "/v1/host")) ?? {};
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

export const liveLiveClient: LiveClient = {
  async listMarket(): Promise<MarketCatalog> {
    const raw = await call<Raw>("GET", "/v1/market");
    return {
      verified: bool(raw.verified),
      signed: bool(raw.signed),
      error: str(raw.error, ""),
      entries: asArray<Raw>(raw.entries, "entries").map(normalizeMarket),
    };
  },

  async installMarket(id: string, force?: boolean) {
    const raw = await call<Raw>("POST", "/v1/market/install", { id, force: force ?? false });
    return { entry: normalizeMarket((raw.entry ?? {}) as Raw), receipt: (raw.receipt as Record<string, unknown>) ?? {} };
  },

  async removeMarket(id: string) {
    const raw = await call<Raw>("DELETE", "/v1/market/" + encodeURIComponent(id));
    return { removed: bool(raw.removed) };
  },

  async setExtensionState(id: string, state: "enabled" | "disabled") {
    const raw = await call<Raw>("POST", "/v1/extensions/" + encodeURIComponent(id) + "/state", { state });
    return { extension: (raw.extension as Record<string, unknown>) ?? {} };
  },

  async listSkills() {
    const raw = await call<Raw>("GET", "/v1/skills");
    return { skills: asArray<Raw>(raw.skills, "skills").map(normalizeSkill) };
  },

  async runtimeInfo() {
    const [health, host] = await Promise.all([call<Raw>("GET", "/v1/health"), call<Raw>("GET", "/v1/host")]);
    const python = (host.python as Raw) ?? {};
    return {
      status: "live" as const,
      runtime: null,
      sidecar: synthSidecar(health, host),
      error: null,
      workspaceRoot: str(health.workspaces),
      pythonFromEnv: str(python.executable) || null,
      apiKeyPresent: false,
      processId: num(health.pid),
      capturedAtUnix: Math.floor(Date.now() / 1000),
    };
  },

  async retrySidecar() {
    return { ok: true, already: true };
  },

  hostInfo,

  async listProjects(): Promise<ProjectInfo[]> {
    const raw = await call<Raw>("GET", "/v1/projects");
    return asArray<unknown>(raw.projects, "projects").map(normalizeProject);
  },

  async createProject(name: string, options?: CreateProjectOptions): Promise<ProjectInfo> {
    const raw = await call<Raw>("POST", "/v1/projects", {
      name,
      ...(options?.attachExisting
        ? { attachExisting: true, root: options.root ?? "" }
        : {}),
    });
    return normalizeProject((raw.project ?? raw) as Raw);
  },

  async listTasks(projectId?: string): Promise<LiveTaskInfo[]> {
    const query = projectId ? "?project=" + encodeURIComponent(projectId) : "";
    const raw = await call<Raw>("GET", "/v1/tasks" + query);
    return asArray<unknown>(raw.tasks, "tasks").map(normalizeTask);
  },

  async getTask(taskId: string): Promise<LiveTaskInfo> {
    const raw = await call<Raw>("GET", "/v1/tasks/" + encodeURIComponent(taskId));
    return normalizeTask((raw.task ?? raw) as Raw);
  },

  async startRun(request: StartRunRequest): Promise<StartRunResult> {
    const raw = await call<Raw>("POST", "/v1/runs", {
      projectId: request.projectId,
      title: request.title,
      argv: request.argv,
      approvalMode: request.approvalMode,
      timeoutSeconds: request.timeoutSeconds,
    });
    return mapStarted(raw);
  },

  async startAgentRun(request: StartAgentRunRequest): Promise<StartRunResult> {
    const raw = await call<Raw>("POST", "/v1/agent/runs", {
      projectId: request.projectId,
      title: request.title,
      prompt: request.prompt,
      approvalMode: request.approvalMode,
      maxIterations: request.maxIterations ?? 8,
      timeoutSeconds: request.timeoutSeconds ?? 900,
    });
    return mapStarted(raw);
  },

  async agentRunAction(runId: string, action: "approve" | "deny" | "cancel", note?: string) {
    const raw = await call<Raw>("POST", "/v1/agent/runs/" + encodeURIComponent(runId) + "/" + action, { note: note ?? "" });
    return { ok: bool(raw.ok), state: str(raw.state, "unknown") };
  },

  async approveRun(runId: string) {
    const raw = await call<Raw>("POST", "/v1/runs/" + encodeURIComponent(runId) + "/approve");
    return { ok: bool(raw.ok), state: str(raw.state, "unknown") };
  },

  async denyRun(runId: string, note?: string) {
    const raw = await call<Raw>("POST", "/v1/runs/" + encodeURIComponent(runId) + "/deny", { note: note ?? "" });
    return { ok: bool(raw.ok), state: str(raw.state, "unknown") };
  },

  async cancelRun(runId: string, reason?: string) {
    const raw = await call<Raw>("POST", "/v1/runs/" + encodeURIComponent(runId) + "/cancel", { reason: reason ?? "" });
    return { ok: bool(raw.ok), state: str(raw.state, "unknown"), survivors: asArray<number>(raw.survivors, "survivors") };
  },

  subscribeEvents,

  async listApprovals(status: "pending" | "all" = "pending"): Promise<Approval[]> {
    const raw = await call<Raw>("GET", "/v1/approvals?status=" + encodeURIComponent(status));
    return asArray<Raw>(raw.approvals, "approvals").map(normalizeApproval);
  },

  async decideApproval(approvalId: string, decision: "approve" | "deny", note?: string): Promise<ApprovalResult> {
    const raw = await call<Raw>("POST", "/v1/approvals/" + encodeURIComponent(approvalId), { decision, note: note ?? "" });
    return {
      approval: normalizeApproval((raw.approval ?? {}) as Raw),
      applied: bool(raw.applied),
      reason: raw.reason === undefined ? undefined : String(raw.reason),
    };
  },

  async loadAgentProfile(): Promise<AgentProfile> {
    const raw = await call<Raw>("GET", "/v1/agent/profile");
    return normalizeProfile((raw.profile ?? raw) as Raw);
  },

  async saveAgentProfile(profile: AgentProfile): Promise<AgentProfile> {
    const raw = await call<Raw>("PUT", "/v1/agent/profile", { profile });
    return normalizeProfile((raw.profile ?? raw) as Raw);
  },
  async listProjectFiles(projectId: string): Promise<ProjectFile[]> {
    const raw = await call<Raw>("GET", "/v1/projects/" + encodeURIComponent(projectId) + "/files");
    return asArray<Raw>(raw.files, "files").map((item) => ({
      path: str(item.path ?? item.rel ?? item.name),
      bytes: num(item.bytes ?? item.size),
      modifiedMs: num(item.modifiedMs ?? item.modified_ms ?? item.modified),
    }));
  },

  async readProjectFile(projectId: string, rel: string): Promise<Preview> {
    const raw = await call<Raw>("GET", "/v1/projects/" + encodeURIComponent(projectId) + "/file?rel=" + encodeURIComponent(rel));
    return { ...(raw as unknown as Preview), path: str(raw.path ?? raw.rel, rel) } as Preview;
  },

  async writeProjectFile(projectId: string, rel: string, text: string) {
    const raw = await call<Raw>("POST", "/v1/projects/" + encodeURIComponent(projectId) + "/file", { rel, text });
    return normalizeMutation(raw, rel);
  },

  async renameProjectFile(projectId: string, rel: string, to: string) {
    const raw = await call<Raw>("PUT", "/v1/projects/" + encodeURIComponent(projectId) + "/file", { rel, to });
    return normalizeMutation(raw, rel);
  },

  async deleteProjectFile(projectId: string, rel: string) {
    const raw = await call<Raw>("DELETE", "/v1/projects/" + encodeURIComponent(projectId) + "/file?rel=" + encodeURIComponent(rel));
    return normalizeMutation(raw, rel);
  },

  async searchProjects(query: string, includeArchived?: boolean) {
    const params = new URLSearchParams();
    if (query) params.set("q", query);
    if (includeArchived) params.set("includeArchived", "1");
    const suffix = params.toString();
    const raw = await call<Raw>("GET", "/v1/projects" + (suffix ? "?" + suffix : ""));
    return asArray<unknown>(raw.projects, "projects").map(normalizeProject);
  },

  async updateProject(projectId: string, request: Partial<ProjectInfo>) {
    const raw = await call<Raw>("PATCH", "/v1/projects/" + encodeURIComponent(projectId), request as Raw);
    return normalizeProject((raw.project ?? raw) as Raw);
  },

  async cloneProject(projectId: string, name?: string) {
    const raw = await call<Raw>("POST", "/v1/projects/clone", { projectId, name: name ?? "" });
    return normalizeProject((raw.project ?? raw) as Raw);
  },

  async projectContext(projectId: string) {
    const raw = await call<Raw>("GET", "/v1/projects/" + encodeURIComponent(projectId) + "/context");
    return (raw.context ?? raw) as Raw;
  },

  async listProjectMemory(projectId: string, kind?: string) {
    const suffix = kind ? "?kind=" + encodeURIComponent(kind) : "";
    const raw = await call<Raw>("GET", "/v1/projects/" + encodeURIComponent(projectId) + "/memory" + suffix);
    return asArray<unknown>(raw.memories, "memories").map(normalizeMemory);
  },

  async addProjectMemory(projectId: string, request: { kind: string; body: string; title?: string }) {
    const raw = await call<Raw>("POST", "/v1/projects/" + encodeURIComponent(projectId) + "/memory", request);
    return normalizeMemory((raw.memory ?? raw) as Raw);
  },

  async listProjectRisks(projectId: string, status?: string) {
    const suffix = status ? "?status=" + encodeURIComponent(status) : "";
    const raw = await call<Raw>("GET", "/v1/projects/" + encodeURIComponent(projectId) + "/risks" + suffix);
    return asArray<unknown>(raw.risks, "risks").map(normalizeRisk);
  },

  async addProjectRisk(projectId: string, request: { title: string; detail?: string; severity?: string }) {
    const raw = await call<Raw>("POST", "/v1/projects/" + encodeURIComponent(projectId) + "/risks", request);
    return normalizeRisk((raw.risk ?? raw) as Raw);
  },

  async setProjectRiskStatus(projectId: string, riskId: string, status: string) {
    const raw = await call<Raw>("PUT", "/v1/projects/" + encodeURIComponent(projectId) + "/risks/" + encodeURIComponent(riskId) + "/status", { status });
    return normalizeRisk((raw.risk ?? raw) as Raw);
  },

  async projectBudget(projectId: string) {
    const raw = await call<Raw>("GET", "/v1/projects/" + encodeURIComponent(projectId) + "/budget");
    return normalizeBudget(raw.budget ?? raw);
  },

  async searchLiterature(projectId: string, request: { query: string; providers?: string[]; limit?: number; collect?: boolean; strategy?: string; keywords?: string[] }) {
    const raw = await call<Raw>("POST", "/v1/projects/" + encodeURIComponent(projectId) + "/literature/search", request as Raw);
    return { search: (raw.search ?? raw) as Raw };
  },

  async listLiteratureWorks(projectId: string): Promise<LiteratureWork[]> {
    const raw = await call<Raw>("GET", "/v1/projects/" + encodeURIComponent(projectId) + "/knowledge-base");
    const kb = (raw.knowledgeBase ?? raw) as Raw;
    const items = asArray<unknown>(kb.items, "items");
    return items.map(normalizeLiteratureWork);
  },

  async fetchLiteratureByDoi(projectId: string, request: { doi: string; providers?: string[]; collect?: boolean }) {
    const raw = await call<Raw>("POST", "/v1/projects/" + encodeURIComponent(projectId) + "/literature/doi", request as Raw);
    return { fetch: (raw.fetch ?? raw) as Raw };
  },

  async listLiteratureSearchHistory(projectId: string, limit?: number) {
    const suffix = limit ? "?limit=" + encodeURIComponent(String(limit)) : "";
    const raw = await call<Raw>("GET", "/v1/projects/" + encodeURIComponent(projectId) + "/literature/search-history" + suffix);
    return asArray<unknown>(raw.history, "history").map(normalizeSearchRecord);
  },

  async listLiteratureNotes(projectId: string, itemId: string) {
    const raw = await call<Raw>("GET", "/v1/projects/" + encodeURIComponent(projectId) + "/collect/" + encodeURIComponent(itemId) + "/notes");
    return asArray<unknown>(raw.notes, "notes").map(normalizeLiteratureNote);
  },

  async addLiteratureNote(projectId: string, itemId: string, request: { body: string; kind?: string }) {
    const raw = await call<Raw>("POST", "/v1/projects/" + encodeURIComponent(projectId) + "/collect/" + encodeURIComponent(itemId) + "/notes", request as Raw);
    return normalizeLiteratureNote((raw.note ?? raw) as Raw);
  },

  async updateLiteratureNote(projectId: string, itemId: string, noteId: string, request: { body: string; kind?: string }) {
    const raw = await call<Raw>("PUT", "/v1/projects/" + encodeURIComponent(projectId) + "/collect/" + encodeURIComponent(itemId) + "/notes/" + encodeURIComponent(noteId), request as Raw);
    return normalizeLiteratureNote((raw.note ?? raw) as Raw);
  },

  async removeLiteratureNote(projectId: string, itemId: string, noteId: string) {
    const raw = await call<Raw>("DELETE", "/v1/projects/" + encodeURIComponent(projectId) + "/collect/" + encodeURIComponent(itemId) + "/notes/" + encodeURIComponent(noteId));
    return { removed: str(raw.removed, noteId) };
  },

  async readLiterature(projectId: string, itemId: string, request: { text?: string }) {
    const raw = await call<Raw>("POST", "/v1/projects/" + encodeURIComponent(projectId) + "/literature/" + encodeURIComponent(itemId) + "/read", request as Raw);
    return normalizeReading((raw.reading ?? raw) as Raw);
  },

  async uploadLiteratureDocument(projectId: string, request: { kind: string; filename: string; data: string; doi?: string; url?: string }) {
    const raw = await call<Raw>("POST", "/v1/projects/" + encodeURIComponent(projectId) + "/literature/upload", request as Raw);
    return normalizeLiteratureDocument((raw.document ?? raw) as Raw);
  },

  async createThesis(request: { projectId: string; title: string; degree: string; discipline?: string }) {
    const raw = await call<Raw>("POST", "/v1/thesis", {
      projectId: request.projectId,
      title: request.title,
      degree: request.degree,
      discipline: request.discipline ?? "",
    });
    return normalizeWorkspace(raw);
  },

  async loadThesis(projectId: string) {
    const raw = await call<Raw>("GET", "/v1/thesis/" + encodeURIComponent(projectId));
    return normalizeWorkspace(raw);
  },

  async saveThesisChapter(projectId: string, chapterId: string, body: string) {
    const raw = await call<Raw>("PUT", "/v1/thesis/" + encodeURIComponent(projectId) + "/chapter", { chapterId, body });
    return {
      chapterId: str(raw.chapterId ?? raw.chapter_id, chapterId),
      version: num(raw.version),
      numbering: normalizeNumbering(raw.numbering as Raw),
      integrity: normalizeIntegrity(raw.integrity as Raw),
    };
  },

  async thesisSetTemplate(projectId: string, path: string): Promise<ThesisTemplate> {
    const raw = await call<Raw>("POST", "/v1/thesis/" + encodeURIComponent(projectId) + "/template", { path });
    return normalizeTemplate((raw.template ?? raw) as Raw) as ThesisTemplate;
  },

  async thesisExport(projectId: string, request?: { stem?: string }): Promise<ThesisExportResult> {
    const raw = await call<Raw>("POST", "/v1/thesis/" + encodeURIComponent(projectId) + "/export", {
      stem: request?.stem ?? "thesis",
    });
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
  },

  async listDagRuns(projectId?: string) {
    return call<{ runs: Record<string, unknown>[] }>("GET", "/v1/dag/runs" + (projectId ? "?project=" + encodeURIComponent(projectId) : ""));
  },

  async getDagRun(runId: string) {
    const raw = await call<Record<string, unknown>>("GET", "/v1/dag/runs/" + encodeURIComponent(runId));
    return { dag: (raw.dag as Record<string, unknown>) ?? raw, nodes: asArray<Record<string, unknown>>(raw.nodes, "nodes") };
  },

  async importZotero(projectId: string, request: { cslJson?: string; userId?: string; apiKey?: string; tag?: string; limit?: number }) {
    const raw = await call<Raw>("POST", "/v1/projects/" + encodeURIComponent(projectId) + "/zotero/import", request);
    return {
      imported: num(raw.imported),
      skipped: (raw.skipped ?? []) as string[],
      items: (raw.items ?? []) as Record<string, unknown>[],
    };
  },

  async exportZotero(projectId: string) {
    const raw = await call<Raw>("GET", "/v1/projects/" + encodeURIComponent(projectId) + "/zotero/export");
    return { format: str(raw.format, "csl-json"), text: str(raw.text), records: num(raw.records) };
  },

  async grobidStatus(projectId: string) {
    const raw = await call<Raw>("GET", "/v1/projects/" + encodeURIComponent(projectId) + "/grobid/status");
    return { available: bool(raw.available), configured: bool(raw.configured) };
  },

  async indexRetrieval(projectId: string, request: { kind?: string; chunks: { chunkKey: string; text: string }[] }) {
    return call<{ indexed: number; model: string }>(
      "POST", "/v1/projects/" + encodeURIComponent(projectId) + "/retrieval/index", request,
    );
  },

  async searchRetrieval(projectId: string, request: { kind?: string; query: string; texts?: Record<string, string>; limit?: number }) {
    return call<{ backend: string; query: string; results: { chunkKey: string; score: number; text: string }[]; indexedChunks: number }>(
      "POST", "/v1/projects/" + encodeURIComponent(projectId) + "/retrieval/search", request,
    );
  },

  async thesisSearch(projectId: string, query: string, provider: string) {
    const raw = await call<Raw>("POST", "/v1/thesis/" + encodeURIComponent(projectId) + "/search", { query, provider });
    return {
      provider: str(raw.provider, provider),
      works: asArray<Raw>(raw.works, "works").map(normalizeWork),
      dedup: (raw.dedup as Record<string, number>) ?? {},
      provenance: (raw.provenance as Record<string, unknown>) ?? {},
    };
  },

  async thesisVerify(projectId: string, works: ThesisWork[], provider: string) {
    const raw = await call<Raw>("POST", "/v1/thesis/" + encodeURIComponent(projectId) + "/verify", { works, provider });
    return { provider: str(raw.provider, provider), works: asArray<Raw>(raw.works, "works").map(normalizeWork) };
  },

  async thesisImportRecords(projectId: string, text: string, format: string) {
    const raw = await call<Raw>("POST", "/v1/thesis/" + encodeURIComponent(projectId) + "/records", { text, format });
    return { imported: num(raw.imported), records: asArray<Record<string, unknown>>(raw.records, "records") };
  },

  async thesisExportRecords(projectId: string, format: string) {
    const raw = await call<Raw>("GET", "/v1/thesis/" + encodeURIComponent(projectId) + "/records?format=" + encodeURIComponent(format));
    return { format: str(raw.format, format), text: str(raw.text), records: num(raw.records) };
  },

  async thesisChapterVersions(projectId: string, chapterId: string): Promise<ThesisChapterVersion[]> {
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/chapters/" + encodeURIComponent(chapterId) + "/versions",
    );
    return asArray<Raw>(raw.versions, "versions") as unknown as ThesisChapterVersion[];
  },

  async thesisChapterVersion(
    projectId: string,
    chapterId: string,
    versionId: string,
  ): Promise<ThesisChapterVersion> {
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" +
        encodeURIComponent(projectId) +
        "/chapters/" +
        encodeURIComponent(chapterId) +
        "/versions/" +
        encodeURIComponent(versionId),
    );
    return (raw.version ?? raw) as unknown as ThesisChapterVersion;
  },

  async thesisRestoreChapterVersion(projectId: string, chapterId: string, versionId: string) {
    const raw = await call<Raw>(
      "POST",
      "/v1/thesis/" +
        encodeURIComponent(projectId) +
        "/chapters/" +
        encodeURIComponent(chapterId) +
        "/versions/" +
        encodeURIComponent(versionId) +
        "/restore",
      {},
    );
    return {
      chapterId: str(raw.chapterId ?? raw.chapter_id, chapterId),
      version: num(raw.version),
      restoredFrom: str(raw.restoredFrom ?? raw.restored_from, versionId),
      body: str(raw.body),
    };
  },

  async thesisWritingRuns(projectId: string, chapterId?: string, limit?: number): Promise<ThesisWritingRun[]> {
    const query = new URLSearchParams();
    if (chapterId) query.set("chapter", chapterId);
    if (limit) query.set("limit", String(limit));
    const suffix = query.toString() ? "?" + query.toString() : "";
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/writing-runs" + suffix,
    );
    return asArray<Raw>(raw.runs, "runs") as unknown as ThesisWritingRun[];
  },

  async thesisQualityGate(
    projectId: string,
    request?: {
      paperRef?: string;
      requireVerifiedCitations?: boolean;
      minQualityScore?: number;
      createdBy?: string;
    },
  ): Promise<{ gate: ThesisQualityGateRun }> {
    const raw = await call<Raw>("POST", "/v1/thesis/" + encodeURIComponent(projectId) + "/quality-gate", {
      paperRef: request?.paperRef ?? "",
      requireVerifiedCitations: request?.requireVerifiedCitations ?? false,
      minQualityScore: request?.minQualityScore,
      createdBy: request?.createdBy ?? "",
    });
    return { gate: (raw.gate ?? raw) as unknown as ThesisQualityGateRun };
  },

  async thesisQualityGateRuns(projectId: string, limit?: number): Promise<ThesisQualityGateRun[]> {
    const suffix = limit ? "?limit=" + String(limit) : "";
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/quality-gate/runs" + suffix,
    );
    return asArray<Raw>(raw.runs, "runs") as unknown as ThesisQualityGateRun[];
  },

  async thesisQualityGateRun(projectId: string, runId: string): Promise<ThesisQualityGateRun> {
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" +
        encodeURIComponent(projectId) +
        "/quality-gate/runs/" +
        encodeURIComponent(runId),
    );
    return (raw.run ?? raw) as unknown as ThesisQualityGateRun;
  },

  async runCollaborationReview(
    projectId: string,
    request?: {
      paperRef?: string;
      roles?: string[];
      maxWorkers?: number;
      maxRetries?: number;
      createdBy?: string;
    },
  ): Promise<CollaborationReviewResult> {
    const raw = await call<Raw>(
      "POST",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/collaboration/review",
      {
        paperRef: request?.paperRef ?? "",
        roles: request?.roles,
        maxWorkers: request?.maxWorkers,
        maxRetries: request?.maxRetries,
        createdBy: request?.createdBy ?? "",
      },
    );
    return raw as unknown as CollaborationReviewResult;
  },

  async collaborationRuns(projectId: string, limit?: number): Promise<CollaborationRun[]> {
    const suffix = limit ? "?limit=" + String(limit) : "";
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/collaboration/runs" + suffix,
    );
    return asArray<Raw>(raw.runs, "runs") as unknown as CollaborationRun[];
  },

  async collaborationRun(
    projectId: string,
    runId: string,
  ): Promise<CollaborationReviewResult> {
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" +
        encodeURIComponent(projectId) +
        "/collaboration/runs/" +
        encodeURIComponent(runId),
    );
    return raw as unknown as CollaborationReviewResult;
  },

  async startResearchLoop(
    projectId: string,
    request?: {
      topic?: string;
      paperRef?: string;
      format?: "docx" | "pdf";
      createdBy?: string;
    },
  ): Promise<ResearchLoopResult> {
    const raw = await call<Raw>(
      "POST",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/research-loop",
      {
        topic: request?.topic ?? "",
        paperRef: request?.paperRef ?? "",
        format: request?.format ?? "docx",
        createdBy: request?.createdBy ?? "",
      },
    );
    return raw as unknown as ResearchLoopResult;
  },

  async resumeResearchLoop(projectId: string, runId: string): Promise<ResearchLoopResult> {
    const raw = await call<Raw>(
      "POST",
      "/v1/thesis/" +
        encodeURIComponent(projectId) +
        "/research-loop/runs/" +
        encodeURIComponent(runId) +
        "/resume",
      {},
    );
    return raw as unknown as ResearchLoopResult;
  },

  async researchLoopRuns(projectId: string, limit?: number): Promise<ResearchLoopRun[]> {
    const suffix = limit ? "?limit=" + String(limit) : "";
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/research-loop/runs" + suffix,
    );
    return asArray<Raw>(raw.runs, "runs") as unknown as ResearchLoopRun[];
  },

  async researchLoopRun(projectId: string, runId: string): Promise<ResearchLoopResult> {
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" +
        encodeURIComponent(projectId) +
        "/research-loop/runs/" +
        encodeURIComponent(runId),
    );
    return raw as unknown as ResearchLoopResult;
  },

  async evidenceClaims(projectId: string): Promise<EvidenceClaim[]> {
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/graph/claims",
    );
    return asArray<Raw>(raw.claims, "claims").map(normalizeEvidenceClaim);
  },

  async evidenceClaim(projectId: string, claimId: string): Promise<EvidenceClaim> {
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" +
        encodeURIComponent(projectId) +
        "/graph/claims/" +
        encodeURIComponent(claimId),
    );
    return normalizeEvidenceClaim((raw.claim as Raw) ?? raw);
  },

  async evidenceClaimGraph(projectId: string, claimId: string): Promise<EvidenceClaimGraph> {
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" +
        encodeURIComponent(projectId) +
        "/graph/claims/" +
        encodeURIComponent(claimId) +
        "/graph",
    );
    return normalizeEvidenceClaimGraph(raw);
  },

  async evidenceClaimTrace(projectId: string, claimId: string): Promise<EvidenceClaimTrace> {
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" +
        encodeURIComponent(projectId) +
        "/graph/claims/" +
        encodeURIComponent(claimId) +
        "/trace",
    );
    return normalizeEvidenceClaimTrace(raw);
  },

  async evidenceSources(projectId: string): Promise<EvidenceSource[]> {
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/graph/sources",
    );
    return asArray<Raw>(raw.sources, "sources").map(normalizeEvidenceSource);
  },

  async evidenceSegments(projectId: string): Promise<EvidenceSegment[]> {
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/graph/evidence",
    );
    return asArray<Raw>(raw.evidence, "evidence").map(normalizeEvidenceSegment);
  },

  async evidenceVerifications(projectId: string, claimId?: string): Promise<EvidenceVerification[]> {
    const suffix = claimId ? "?claimId=" + encodeURIComponent(claimId) : "";
    const raw = await call<Raw>(
      "GET",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/graph/verifications" + suffix,
    );
    return asArray<Raw>(raw.verifications, "verifications").map(normalizeEvidenceVerification);
  },

  async thesisClaims(projectId: string): Promise<ThesisClaim[]> {
    const raw = await call<Raw>("GET", "/v1/thesis/" + encodeURIComponent(projectId) + "/claims");
    return asArray<Raw>(raw.claims ?? raw, "claims").map(normalizeClaim);
  },

  async thesisAddClaim(
    projectId: string,
    claim: { text: string; sources?: ThesisClaimSource[]; simulated?: boolean; experiment?: string; notes?: string },
  ): Promise<ThesisClaim> {
    const raw = await call<Raw>("POST", "/v1/thesis/" + encodeURIComponent(projectId) + "/claims", {
      text: claim.text,
      sources: claim.sources ?? [],
      simulated: claim.simulated ?? false,
      experiment: claim.experiment ?? "",
      notes: claim.notes ?? "",
    });
    return normalizeClaim((raw.claim ?? raw) as Raw);
  },

  async thesisComments(projectId: string): Promise<ThesisComment[]> {
    const raw = await call<Raw>("GET", "/v1/thesis/" + encodeURIComponent(projectId) + "/comments");
    return asArray<Raw>(raw.comments ?? raw, "comments").map(normalizeComment);
  },

  async thesisAddComment(projectId: string, comment: { chapter: string; anchor: string; body: string; author?: string }) {
    const raw = await call<Raw>("POST", "/v1/thesis/" + encodeURIComponent(projectId) + "/comments", {
      chapter: comment.chapter,
      anchor: comment.anchor,
      body: comment.body,
      author: comment.author ?? "author",
    });
    return normalizeComment((raw.comment ?? raw) as Raw);
  },

  async thesisResolveComment(projectId: string, commentId: string, state: "addressed" | "dismissed") {
    const raw = await call<Raw>("POST", "/v1/thesis/" + encodeURIComponent(projectId) + "/comments/" + encodeURIComponent(commentId) + "/resolve", {
      state,
    });
    return normalizeComment((raw.comment ?? raw) as Raw);
  },

  async thesisDiff(projectId: string, chapterId: string, body: string) {
    const raw = await call<Raw>("POST", "/v1/thesis/" + encodeURIComponent(projectId) + "/diff", { chapterId, before: body });
    return {
      hunks: asArray<Raw>(raw.hunks, "hunks").map((item) => ({
        kind: str(item.kind),
        fromLine: num(item.fromLine ?? item.from_line),
        toLine: num(item.toLine ?? item.to_line),
        text: str(item.text),
      })) as ThesisDiffHunk[],
    };
  },

  async thesisOutline(projectId: string, requirement: string): Promise<ThesisWritingResult> {
    const raw = await call<Raw>("POST", "/v1/thesis/" + encodeURIComponent(projectId) + "/outline", { requirement });
    return normalizeWriting(raw, projectId, "outline");
  },

  async thesisWriteChapter(
    projectId: string,
    chapterId: string,
    request: { requirement: string; mode: "draft" | "rewrite" | "expand" | "polish"; instruction?: string; useLiterature?: boolean; save?: boolean },
  ): Promise<ThesisWritingResult> {
    const raw = await call<Raw>(
      "POST",
      "/v1/thesis/" + encodeURIComponent(projectId) + "/chapters/" + encodeURIComponent(chapterId) + "/write",
      {
        requirement: request.requirement,
        mode: request.mode,
        instruction: request.instruction ?? "",
        useLiterature: request.useLiterature ?? false,
        save: request.save ?? false,
      },
    );
    return normalizeWriting(raw, projectId, request.mode, chapterId);
  },

  async projectPdf(projectId: string, rel: string): Promise<PdfPageView> {
    const raw = await call<Raw>(
      "GET",
      "/v1/projects/" + encodeURIComponent(projectId) + "/pdf?rel=" + encodeURIComponent(rel),
    );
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
  },
  async projectPdfBytes(projectId: string, rel: string): Promise<PdfSourceFile> {
    const raw = await call<Raw>(
      "GET",
      "/v1/projects/" + encodeURIComponent(projectId) + "/pdf-bytes?rel=" + encodeURIComponent(rel),
    );
    return {
      rel: str(raw.rel),
      bytes: num(raw.bytes),
      mime: str(raw.mime, "application/pdf"),
      dataBase64: str(raw.dataBase64 ?? raw.data_base64),
    };
  },
  async listResearchRuns(): Promise<ResearchRun[]> {
    const raw = await call<Raw>("GET", "/v1/research/runs");
    return asArray<unknown>(raw.runs, "runs").map(normalizeResearchRun);
  },

  async startResearchRun(request: { projectId: string; title: string; degree: string; dataset: string }): Promise<ResearchRun> {
    const raw = await call<Raw>("POST", "/v1/research/runs", {
      projectId: request.projectId,
      title: request.title,
      degree: request.degree,
      dataset: request.dataset,
    });
    return normalizeResearchRun((raw.run ?? raw) as Raw);
  },

  async loadResearchRun(runId: string): Promise<ResearchRun> {
    const raw = await call<Raw>("GET", "/v1/research/runs/" + encodeURIComponent(runId));
    return normalizeResearchRun((raw.run ?? raw) as Raw);
  },

  async resumeResearchRun(runId: string, decision: "approve" | "reject"): Promise<ResearchRun> {
    const raw = await call<Raw>("POST", "/v1/research/runs/" + encodeURIComponent(runId) + "/resume", { decision });
    return normalizeResearchRun((raw.run ?? raw) as Raw);
  },

  async cancelResearchRun(runId: string): Promise<ResearchRun> {
    const raw = await call<Raw>("POST", "/v1/research/runs/" + encodeURIComponent(runId) + "/cancel");
    return normalizeResearchRun((raw.run ?? raw) as Raw);
  },

  async listResearchCommands(): Promise<ResearchCommand[]> {
    const raw = await call<Raw>("GET", "/v1/research/commands");
    return asArray<unknown>(raw.commands, "commands").map(normalizeResearchCommand);
  },

  async runResearchCommand(request: { projectId: string; argv: string[]; timeoutSeconds?: number }): Promise<ResearchCommand> {
    const raw = await call<Raw>("POST", "/v1/research/commands", {
      projectId: request.projectId,
      argv: request.argv,
      timeoutSeconds: request.timeoutSeconds ?? 600,
    });
    return normalizeResearchCommand((raw.command ?? raw) as Raw);
  },

  async cancelResearchCommand(runId: string): Promise<ResearchCommand> {
    const raw = await call<Raw>("POST", "/v1/research/commands/" + encodeURIComponent(runId) + "/cancel");
    return normalizeResearchCommand((raw.command ?? raw) as Raw);
  },

  async listCapabilities(): Promise<ResearchCapabilityList> {
    const raw = await call<Raw>("GET", "/v1/research/capabilities");
    const caps = asArray<unknown>(raw.capabilities, "capabilities").map(normalizeCapability);
    return { capabilities: caps, count: Number(num(raw.count, caps.length)) };
  },

  async executeCapability(capabilityId: string, request: Record<string, unknown>): Promise<ResearchCapabilityExecution> {
    const raw = await call<Raw>(
      "POST",
      "/v1/research/capabilities/" + encodeURIComponent(capabilityId) + "/execute",
      request,
    );
    return { capabilityId, result: ((raw.result ?? raw) as Raw) ?? {} };
  },

  async listConversations(): Promise<Conversation[]> {
    const raw = await call<Raw>("GET", "/v1/conversations");
    return asArray<Raw>(raw.conversations ?? raw, "conversations").map(normalizeConversation);
  },

  async createConversation(title?: string): Promise<Conversation> {
    const raw = await call<Raw>("POST", "/v1/conversations", { title: title ?? "新对话", kind: "general" });
    return normalizeConversation((raw.conversation ?? raw) as Raw);
  },

  async getConversation(id: string): Promise<{ conversation: Conversation; messages: ConversationMessage[] }> {
    const raw = await call<Raw>("GET", "/v1/conversations/" + encodeURIComponent(id));
    return {
      conversation: normalizeConversation((raw.conversation ?? raw) as Raw),
      messages: asArray<Raw>(raw.messages ?? (raw.conversation as Raw | undefined)?.messages, "messages").map(normalizeConversationMessage),
    };
  },

  async sendConversationMessage(id: string, content: string): Promise<SendMessageResult> {
    const raw = await call<Raw>("POST", "/v1/conversations/" + encodeURIComponent(id) + "/messages", { content });
    return {
      conversation: normalizeConversation((raw.conversation ?? raw) as Raw),
      userMessage: normalizeConversationMessage((raw.userMessage ?? raw.user_message ?? {}) as Raw),
      assistantMessage: normalizeConversationMessage((raw.assistantMessage ?? raw.assistant_message ?? {}) as Raw),
      plan: normalizePlan((raw.plan ?? {}) as Raw),
      status: str(raw.status, "plan_ready"),
    };
  },

  async confirmConversationPlan(id: string, plan?: TaskPlan): Promise<ConfirmPlanResult> {
    const raw = await call<Raw>("POST", "/v1/conversations/" + encodeURIComponent(id) + "/confirm", { plan: plan ?? null });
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
  },

  async listAgents(): Promise<AgentDefinition[]> {
    const raw = await call<Raw>("GET", "/v1/agents");
    return asArray<Raw>(raw.agents ?? raw, "agents").map(normalizeAgentDefinition);
  },

  async getAgent(id: string): Promise<AgentDefinition> {
    const raw = await call<Raw>("GET", "/v1/agents/" + encodeURIComponent(id));
    return normalizeAgentDefinition((raw.agent ?? raw) as Raw);
  },

  async runAgent(agentId: string, request: StartAgentByRegistryRequest): Promise<StartRunResult> {
    const raw = await call<Raw>("POST", "/v1/agents/" + encodeURIComponent(agentId) + "/run", {
      projectId: request.projectId,
      prompt: request.prompt,
      title: request.title ?? agentId + " task",
      approvalMode: request.approvalMode,
      maxIterations: request.maxIterations ?? 8,
      timeoutSeconds: request.timeoutSeconds ?? 900,
    });
    return mapStarted(raw);
  },

  async getProviderStatus(): Promise<ProviderStatus> {
    const raw = await call<Raw>("GET", "/v1/provider");
    return normalizeProviderStatus((raw.provider ?? raw) as Raw);
  },

  async setProviderConfig(request: ProviderConfigRequest): Promise<ProviderStatus> {
    const raw = await call<Raw>("POST", "/v1/provider", {
      provider: request.provider,
      baseUrl: request.baseUrl,
      model: request.model,
      keyEnv: request.keyEnv,
      apiKey: request.apiKey,
    });
    return normalizeProviderStatus((raw.provider ?? raw) as Raw);
  },

  async importProviderEnv(): Promise<{ provider: ProviderStatus; imported: Record<string, unknown> }> {
    const raw = await call<Raw>("POST", "/v1/provider/import-env", {});
    return {
      provider: normalizeProviderStatus((raw.provider ?? raw) as Raw),
      imported: (raw.imported as Record<string, unknown>) ?? {},
    };
  },

  async testProviderConnection(): Promise<ProviderTestResult> {
    const raw = await call<Raw>("POST", "/v1/provider/test", {});
    return {
      ok: bool(raw.ok),
      error: str(raw.error) || undefined,
      elapsedSeconds: num(raw.elapsedSeconds),
      reply: str(raw.reply) || undefined,
      provider: normalizeProviderStatus((raw.provider ?? raw) as Raw),
    };
  },

  errorMessage,
};

