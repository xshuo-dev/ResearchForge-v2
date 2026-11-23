import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

import type {
  RuntimeInfo,
  ResearchCommand,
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
  ThesisChapter,
  ThesisClaim,
  ThesisClaimSource,
  ThesisComment,
  ThesisExportResult,
  ThesisTemplate,
  ThesisWritingResult,
  ThesisWork,
  ThesisWorkspace,
  WorkbenchClient,
  McpStatus,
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
  projectPdf,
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
