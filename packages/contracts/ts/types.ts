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
