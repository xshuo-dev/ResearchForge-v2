export type RunState = "completed" | "failed" | "cancelled" | "paused" | "running" | "unknown";

export interface RunInfo {
  id: string;
  workspace: string;
  records: number;
  gapless: boolean;
  task_id: string | null;
  state: RunState | string;
  bytes: number;
  modified_ms: number;
  artifacts: string[];
  event_types: string[];
  schema: string | null;
}

export interface EventSource {
  runtime: string;
  raw_event_type: string | null;
  raw_event_id: string | null;
}

/** One record of the `rf.task.event.v1` contract. */
export interface RfEvent {
  schema: string;
  task_id: string;
  seq: number;
  ts: string;
  type: string;
  source: EventSource;
  payload: Record<string, unknown>;
}

export interface EventLog {
  runId: string;
  records: number;
  unparseable: number;
  events: RfEvent[];
}

export interface FileNode {
  path: string;
  name: string;
  isDir: boolean;
  bytes: number;
}

export interface PreviewTable {
  kind: "table";
  path: string;
  bytes: number;
  columns: string[];
  rows: string[][];
  totalRows: number;
  shownRows: number;
  truncated: boolean;
}

export interface PreviewImage {
  kind: "image";
  path: string;
  bytes: number;
  mime: string;
  dataUrl: string;
}

export interface PreviewText {
  kind: "markdown" | "code" | "text" | "json";
  path: string;
  bytes: number;
  language?: string;
  text: string;
}

export type Preview = PreviewTable | PreviewImage | PreviewText | PdfPreview;

export interface HistoryEntry {
  runId: string;
  title: string;
  openedAt: number;
  openCount: number;
  records: number;
  state: string;
}

export interface History {
  version: number;
  entries: HistoryEntry[];
}

export type RuntimeSource = "override" | "packaged" | "repository" | "path";

export interface PythonRuntimeInfo {
  pythonPath: string;
  pythonVersion: string;
  source: RuntimeSource;
  packaged: boolean;
  repo: string;
  attempts: Array<Record<string, unknown>>;
}

export interface SidecarInfo {
  port: number;
  pid: number;
  python: string;
  pythonVersion?: string;
  source?: string;
  packaged?: boolean;
  repo?: string;
  readyMs?: number;
  endpoint: string;
  auth: string;
}

/** Lifecycle of the local runtime, as the shell actually observes it. */
export type RuntimeMode = "initializing" | "live" | "failed" | "replay";

export interface Bootstrap {
  app: {
    name: string;
    version: string;
    mode: RuntimeMode;
    modeLabel: string;
    liveRuntime: boolean;
    shell: string;
    runtime?: PythonRuntimeInfo | null;
  };
  root: string;
  store: { dir: string; degraded: boolean };
  history: History;
  runs: RunInfo[];
  sidecar?: SidecarInfo | null;
  sidecarError?: string | null;
  contract: { schema: string; runtime: string };
}

/** Diagnostics payload: no credential material is ever included. */
export interface RuntimeInfo {
  status: RuntimeMode;
  runtime: PythonRuntimeInfo | null;
  sidecar: SidecarInfo | null;
  error: string | null;
  workspaceRoot: string;
  pythonFromEnv: string | null;
  apiKeyPresent: boolean;
  processId: number;
  capturedAtUnix: number;
}

export interface StopResult {
  stopped: boolean;
  reason: string;
  detail?: string;
  pid?: number;
  stdout?: string;
  stderr?: string;
}

// ---------------------------------------------------------------- P1 live harness
export interface ProjectInfo {
  id: string;
  name: string;
  root: string;
  createdAt: string;
  archived: boolean;
  topic?: string;
  description?: string;
  discipline?: string;
  status?: string;
  researchQuestions?: string[];
  scope?: string;
  method?: string;
  tags?: string[];
  members?: string[];
  goals?: string[];
}

/** RC12.5: a project-scoped long-term memory entry. */
export interface ProjectMemory {
  memoryId: string;
  kind: string;
  title: string;
  body: string;
  createdAt: string;
  updatedAt: string;
}

/** RC12.3: a project risk record. */
export interface ProjectRisk {
  riskId: string;
  title: string;
  detail: string;
  severity: string;
  status: string;
  createdAt: string;
  updatedAt: string;
}

/** RC12.3: project budget/cost aggregates read from the real ledger. */
export interface ProjectBudget {
  day: string;
  tasks: number;
  calls: number;
  tokens: number;
  costCny: number;
  ledgerEntries: number;
}

/** RC13.2: a collected literature work with its full metadata surface. */
export interface LiteratureWork {
  itemId: string;
  title: string;
  authors: string[];
  doi: string;
  year: number | null;
  url: string;
  venue: string;
  abstract: string;
  keywords: string[];
  citationCount: number;
  literatureType: string;
  dataSource: string;
  sourceTrust: string;
  qualityScore: number;
  verificationState: string;
  createdAt: string;
}

/** RC13.3: one recorded literature search. */
export interface LiteratureSearchRecord {
  searchId: string;
  query: string;
  strategy: string;
  providers: string[];
  resultCount: number;
  elapsedMs: number;
  status: string;
  createdAt: string;
}

/** RC13.5/RC13.6: a reader note on a literature item. */
export interface LiteratureNote {
  noteId: string;
  itemId: string;
  body: string;
  kind: string;
  createdAt: string;
  updatedAt: string;
}

/** RC13.5: one structured field extracted by the reading agent. */
export interface LiteratureReadingField {
  field: string;
  value: string;
  evidence: string;
  confidence: number;
  source: string;
}

/** RC13.5: the result of reading one literature item. */
export interface LiteratureReading {
  itemId: string;
  sourceTextLength: number;
  source: string;
  fields: LiteratureReadingField[];
}

/** RC13.4: a parsed uploaded document integrated into the project. */
export interface LiteratureDocument {
  documentId: string;
  relPath: string;
  kind: string;
  bytes: number;
  sha256: string;
  title: string;
  authors: string[];
  year: number | null;
  pageCount: number;
  sectionCount: number;
  tableCount: number;
  textAvailable: boolean;
  scanned: boolean;
  printedPageAvailable: boolean;
  abstract: string;
  references: string[];
  notes: string[];
  collectionItemId: string;
  sourceId: string;
}

export interface HostInfo {
  os: { platform: string; release: string; version: string; machine: string; hostname: string };
  cpu: { logical: number; physical: number | null; name: string | null; usagePercent: number };
  memory: { totalBytes: number; availableBytes: number; usedPercent: number };
  disk: { root: string; totalBytes: number; freeBytes: number } | null;
  python: { executable: string; version: string };
  gpu: Array<{ name?: string; driverVersion?: string; memoryBytes?: number }>;
  gpuNote?: string;
  tools: Record<string, string | null>;
}

export interface LiveRunInfo {
  id: string;
  taskId: string;
  attempt: number;
  state: string;
  cwd: string;
  startedAt: string | null;
  finishedAt: string | null;
}

/**
 * Options for creating a project.
 *
 * `attachExisting` tells the sidecar to register `root` — an absolute path the
 * operator picked on disk — instead of creating a folder under the workspace
 * root. Attaching is an explicit, audited action; every later file operation is
 * still confined to that root.
 */
export interface CreateProjectOptions {
  /** Absolute directory to attach. Required when `attachExisting` is true. */
  root?: string;
  /** Attach an existing folder rather than creating one in the workspace. */
  attachExisting?: boolean;
}

export interface LiveTaskInfo {
  id: string;
  projectId: string;
  title: string;
  state: string;
  createdAt: string;
  updatedAt: string;
  runs: LiveRunInfo[];
}

export interface StartRunRequest {
  projectId: string;
  title: string;
  argv: string[];
  approvalMode: "auto" | "always";
  timeoutSeconds: number;
}

export interface StartAgentRunRequest {
  projectId: string;
  title: string;
  prompt: string;
  approvalMode: "auto" | "always";
  maxIterations?: number;
  timeoutSeconds?: number;
}

export interface StartRunResult {
  taskId: string;
  runId: string;
  state: string;
  approvalRequired?: boolean;
}


export interface PdfPreview {
  kind: "pdf";
  rel: string;
  bytes: number;
  pages: number;
  text: string;
  note: string;
  truncated: boolean;
}

export interface ProjectFile {
  path: string;
  bytes: number;
  modifiedMs?: number;
}

export interface Approval {
  approvalId: string;
  kind: string;
  decision: "pending" | "approved" | "denied";
  detail: Record<string, unknown>;
  requestedAt: string;
  note?: string | null;
}

export interface ApprovalResult {
  approval: Approval;
  applied: boolean;
  reason?: string;
}

export interface AgentProfile {
  prompt: string;
  model: string;
  approvalMode: "auto" | "always";
  maxIterations: number;
  writeApproval?: "auto" | "always";
  writeApprovalMode?: "auto" | "always";
}


export interface MarketEntry {
  id: string;
  name: string;
  version: string;
  publisher: string;
  licence: string;
  digest: string;
  archive: string;
  description: string;
  category: string;
  permissions: string[];
  available: boolean;
  unavailableReason: string;
  bytes: number;
  installed: boolean;
  installedState: string | null;
  installedVersion: string | null;
}

export interface MarketCatalog {
  verified: boolean;
  signed: boolean;
  error: string;
  entries: MarketEntry[];
}

export interface SkillSummary {
  id: string;
  name: string;
  version: string;
  state: string;
  licence: string;
  publisher: string;
  enabled: boolean;
}

/* --- MCP integration ----------------------------------------------------------------------- */

export interface McpToolSpec {
  name: string;
  description: string;
  schema: Record<string, unknown>;
  schemaHash: string;
}

export interface McpServerStatus {
  id: string;
  name: string;
  transport: string;
  running: boolean;
  tools: McpToolSpec[];
  approved: Record<string, string>;
  handshake: Record<string, unknown> | null;
}

/** Read-only view of the configured MCP servers and their live sessions. */
export interface McpStatus {
  servers: McpServerStatus[];
  live: string[];
}
/* --- Thesis studio (P3) -------------------------------------------------------------------- */

export interface ThesisChapter {
  chapterId: string;
  title: string;
  body: string;
  orderIndex: number;
  version: number;
}

export interface ThesisTemplate {
  path: string;
  sha256: string;
  bodyStyle: string;
  styleKeys: string[];
  parsedAt: string;
}

export interface ThesisProject {
  projectId: string;
  title: string;
  degree: string;
  degreeLabel: string;
  discipline: string;
  school: string;
  language: string;
  template: ThesisTemplate | null;
}

export interface NumberingItem {
  kind: string;
  number: string;
  chapter: string;
  caption: string;
}

export interface NumberingProblem {
  kind: string;
  target: string;
  chapter: string;
  reason: string;
}

export interface NumberingReport {
  ok: boolean;
  items: NumberingItem[];
  problems: NumberingProblem[];
  toc: { level: number; title: string; chapter: string }[];
}

export interface IntegrityFlag {
  kind: string;
  severity: "high" | "warning";
  detail: string;
  claim?: string;
}

export interface ThesisWorkspace {
  project: ThesisProject;
  chapters: ThesisChapter[];
  numbering: NumberingReport;
  integrity: { flags: IntegrityFlag[]; stats: Record<string, number> };
  words: { total: number; chapters: number };
}

export interface ThesisWork {
  title: string;
  authors: string[];
  year: number | null;
  doi: string;
  venue: string;
  abstract: string;
  url: string;
  source: string;
  verification: string;
  verificationNote: string;
  provenance: Record<string, unknown> | null;
}

export interface ThesisClaimSource {
  sourceId: string;
  kind: string;
  locator: string;
  page?: number | null;
  quote?: string;
}

export interface ThesisClaim {
  claimId: string;
  text: string;
  kind: string;
  status: string;
  simulated: boolean;
  experiment: string;
  sources: ThesisClaimSource[];
}

export interface ThesisExportResult {
  path: string;
  format: string;
  bytes: number;
  sha256: string;
  sha256OnDisk: string;
  fallback: boolean;
  error: string;
  report?: Record<string, unknown>;
}

export interface ThesisComment {
  commentId: string;
  chapter: string;
  anchor: string;
  author: string;
  body: string;
  state: string;
  createdAt: string;
}

export interface ThesisDiffHunk {
  kind: string;
  fromLine: number;
  toLine: number;
  text: string;
}

export interface ThesisWritingResult {
  projectId: string;
  chapterId?: string;
  mode: string;
  text: string;
  model: string;
  provider: string;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  elapsedMs: number;
  source: string;
  saved: boolean;
  version?: number;
}

export interface ThesisChapterVersion {
  versionId: string;
  projectId: string;
  chapterId: string;
  version: number;
  title: string;
  body?: string;
  bodySha256: string;
  createdAt: string;
  createdBy: string;
}

export interface ThesisWritingRun {
  runId: string;
  projectId: string;
  chapterId: string;
  kind: string;
  mode: string;
  model: string;
  provider: string;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  elapsedMs: number;
  saved: boolean;
  outputSha256: string;
  createdAt: string;
}

export interface ThesisQualityGateReason {
  code: string;
  detail: string;
}

export interface ThesisQualityGateRun {
  runId: string;
  projectId: string;
  paperRef: string;
  verdict: "PASS" | "NEEDS_REVISION" | "BLOCKED";
  reasons: ThesisQualityGateReason[];
  citationSummary: Record<string, number>;
  claimSummary: Record<string, unknown>;
  qualityRunId: string;
  createdAt: string;
  createdBy: string;
  chapterSummary?: Record<string, number>;
  quality?: Record<string, unknown> | null;
  rework?: Record<string, unknown>[];
}

export interface CollaborationRun {
  runId: string;
  projectId: string;
  paperRef: string;
  state: string;
  reviewerCount: number;
  taskCount: number;
  failedTasks: number;
  totalTokens: number;
  estimatedCostUsd: number;
  executionMode: string;
  reviewRunId: string;
  createdAt: string;
  finishedAt: string;
  createdBy: string;
}

export interface CollaborationTask {
  taskId: string;
  runId: string;
  projectId: string;
  agentId: string;
  role: string;
  state: string;
  attempts: number;
  elapsedMs: number;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  findingCount: number;
  error: string;
  startedAt: string;
  finishedAt: string;
}

export interface CollaborationReviewResult {
  run: CollaborationRun;
  tasks: CollaborationTask[];
  review: Record<string, unknown> | null;
}

export interface ResearchLoopStep {
  stepId: string;
  runId: string;
  projectId: string;
  name: string;
  ordinal: number;
  state: string;
  detail: Record<string, unknown>;
  error: string;
  startedAt: string;
  finishedAt: string;
}

export interface ResearchLoopRun {
  runId: string;
  projectId: string;
  topic: string;
  paperRef: string;
  state: string;
  stepCount: number;
  completedSteps: number;
  blockedSteps: number;
  failedSteps: number;
  options: Record<string, unknown>;
  createdAt: string;
  finishedAt: string;
  createdBy: string;
}

export interface ResearchLoopResult {
  run: ResearchLoopRun;
  steps: ResearchLoopStep[];
}

/* ---------------------------------------------------------------- RC6.1 evidence graph */

export interface EvidenceClaim {
  claimId: string;
  projectId: string;
  text: string;
  kind: string;
  confidence: number;
  createdAt: string;
  createdBy: string;
}

export interface EvidenceSource {
  sourceId: string;
  projectId: string;
  kind: string;
  title: string;
  authors: string[];
  doi: string;
  url: string;
  year: number | null;
  doiVerification: string;
  doiVerifiedAt: string;
  doiSource: string;
  confidence: number;
  createdAt: string;
  createdBy: string;
}

export interface EvidenceSegment {
  evidenceId: string;
  projectId: string;
  quote: string;
  quoteSha256: string;
  confidence: number;
  createdAt: string;
  createdBy: string;
  extensions: Record<string, unknown>;
}

export interface EvidenceLocator {
  locatorId: string;
  projectId: string;
  sourceId: string;
  kind: string;
  page: number | null;
  section: string;
  ref: string;
  createdAt: string;
}

export interface EvidenceVerification {
  verificationId: string;
  projectId: string;
  claimId: string;
  evidenceId: string;
  status: string;
  method: string;
  detail: Record<string, unknown>;
  verifier: string;
  createdAt: string;
}

export interface EvidenceCitation {
  citationId: string;
  claimId: string;
  sourceId: string;
  title?: string;
  doi?: string;
  url?: string;
  doiVerification?: string;
  createdAt: string;
}

export interface EvidenceGraphNode extends EvidenceSegment {
  support: string;
  sources: EvidenceSource[];
  locators: EvidenceLocator[];
}

export interface EvidenceClaimGraph {
  claim: EvidenceClaim;
  status: string;
  evidence: EvidenceGraphNode[];
  citations: EvidenceCitation[];
  verifications: EvidenceVerification[];
}

export interface EvidenceTraceChain {
  evidenceId: string;
  support: string;
  quote: string;
  quoteSha256: string;
  sourceId: string;
  title: string;
  doi: string;
  url: string;
  doiVerification: string;
  locators: EvidenceLocator[];
  locatorPresent: boolean;
  sourceVerified: boolean;
}

export interface EvidenceClaimTrace {
  claimId: string;
  claim: EvidenceClaim;
  status: string;
  chains: EvidenceTraceChain[];
  fullyTraced: boolean;
  hasEvidence: boolean;
  hasSource: boolean;
  hasLocator: boolean;
}

export interface PdfAnchor {
  page: number;
  offset: number;
  rect: number[];
  text: string;
}

export interface PdfPageView {
  pages: number;
  anchors: PdfAnchor[];
  paragraphs: { page: number; offset: number; text: string }[];
  notes: string[];
}

/** The raw bytes of a project PDF, so the reader can render the original page
 *  layout instead of only the extracted text. */
export interface PdfSourceFile {
  rel: string;
  bytes: number;
  mime: string;
  dataBase64: string;
}

/** P4: one staged research run (LangGraph owns the stages). */
export interface ResearchStage {
  stage: string;
  status?: string;
  at?: string;
  seconds?: number;
  note?: string;
  detail?: Record<string, unknown>;
}

export interface ResearchReviewRequest {
  question: string;
  metrics?: Record<string, number>;
  verification?: { ok?: boolean; counts?: Record<string, number> };
}

export interface ResearchRun {
  runId: string;
  projectId: string;
  degree: string;
  createdAt?: string;
  seconds?: number;
  waiting: boolean;
  next: string[];
  request: ResearchReviewRequest | null;
  decision?: string | null;
  steps: ResearchStage[];
  metrics: Record<string, number>;
  verification: { ok?: boolean; counts?: Record<string, number>; claims?: ResearchClaim[] };
  artifacts: string[];
  reportPath: string;
  sources?: number;
}

export interface ResearchClaim {
  label: string;
  claimed: number;
  actual?: number | null;
  status: string;
  note?: string;
}

export interface ResearchCommand {
  runId: string;
  projectId: string;
  argv: string[];
  running: boolean;
  exitCode?: number | null;
  timedOut?: boolean;
  cancelled?: boolean;
  seconds?: number;
  survivors?: number[];
  stdoutTail?: string;
}

/* --- P4 Research Capability Registry -------------------------------------------------- */

/** One declared research capability. Every field is the registry's real declaration. */
export interface ResearchCapability {
  capabilityId: string;
  capabilityName: string;
  description: string;
  inputSchema: Record<string, unknown>;
  outputSchema: Record<string, unknown>;
  provider: string;
  executionMode: string;
  timeout: number;
  retryPolicy: Record<string, unknown>;
  permission: string;
  costPolicy: Record<string, unknown>;
  validationRules: string[];
}

/** The capability registry listing returned by the sidecar. */
export interface ResearchCapabilityList {
  capabilities: ResearchCapability[];
  count: number;
}

/** The outcome of executing one capability. `result` is whatever the capability returned. */
export interface ResearchCapabilityExecution {
  capabilityId: string;
  result: Record<string, unknown>;
}

/* --- Conversation-first workspace (P0 harness) ------------------------------------- */

export interface Conversation {
  conversationId: string;
  projectId: string;
  title: string;
  kind: string;
  createdAt: string;
  updatedAt: string;
}

export interface ConversationMessage {
  messageId: string;
  conversationId: string;
  role: "user" | "assistant";
  content: string;
  meta: Record<string, unknown>;
  createdAt: string;
}

export interface TaskPlanItem {
  id: string;
  title: string;
  description: string;
  agent: string;
  dependsOn: string[];
}

export interface TaskPlan {
  projectTitle: string;
  researchDirection: string;
  discipline: string;
  degree: string;
  goals: string[];
  researchQuestions: string[];
  scope: string;
  method: string;
  tasks: TaskPlanItem[];
}

export interface SendMessageResult {
  conversation: Conversation;
  userMessage: ConversationMessage;
  assistantMessage: ConversationMessage;
  plan: TaskPlan;
  status: string;
}

export interface ConfirmPlanResult {
  conversation: Conversation;
  project: ProjectInfo;
  tasks: Array<{ taskId: string; title: string; agent: string; dependsOn: string[] }>;
  message: ConversationMessage;
  status: string;
}

/* --- Specialized Agent Registry (P0 harness) --------------------------------------- */

export interface AgentDefinition {
  id: string;
  name: string;
  role: string;
  systemInstructions: string;
  supportedTasks: string[];
  allowedTools: string[];
  modelPreference: string;
  inputSchema: Record<string, unknown>;
  outputSchema: Record<string, unknown>;
  executionPolicy: string;
  timeoutSeconds: number;
  retryPolicy: Record<string, unknown>;
}

export interface StartAgentByRegistryRequest {
  projectId: string;
  prompt: string;
  title?: string;
  approvalMode: "auto" | "always";
  maxIterations?: number;
  timeoutSeconds?: number;
}

/* --- Multi-model Provider Gateway (P1) --------------------------------------------- */

export interface ProviderStatus {
  provider: string;
  baseUrl: string;
  model: string;
  /** All configured model ids for this provider (active first). Backward compatible: older sidecars omit this. */
  models?: string[];
  /** The currently active model id (same as `model` on older sidecars). */
  activeModel?: string;
  keyEnv: string;
  keySource: string;
  keyPresent: boolean;
  keyLength: number;
  keyPrefix: string;
  /** ISO timestamp of the last time a key was written, or "" when unknown. */
  keyRotatedAt?: string;
}

export interface ProviderConfigRequest {
  provider: string;
  baseUrl?: string;
  model?: string;
  keyEnv?: string;
  apiKey?: string;
}

/** A configured LLM provider in the Magpie-style account pool. */
export interface LlmProvider {
  id: string;
  name: string;
  baseUrl: string;
  protocol: "openai" | "responses" | "anthropic" | "gemini" | "system-one";
  models: string[];
  selectedModels: string[];
}

/** An account (API key) belonging to a provider. The key itself is never returned. */
export interface LlmAccount {
  id: string;
  providerId: string;
  label: string;
  keyPrefix: string;
  keySource: string;
}

export interface ProviderRegistry {
  providers: LlmProvider[];
  accounts: LlmAccount[];
  activeProviderId: string;
  activeAccountId: string;
}

export interface ProviderTestResult {
  ok: boolean;
  error?: string;
  elapsedSeconds?: number;
  reply?: string;
  provider: ProviderStatus;
}
