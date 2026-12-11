/**
 * Field mapping shared by the web and desktop clients.
 *
 * Both clients decode the same sidecar JSON into the same contract types. The
 * functions here were extracted from the two clients after verifying their bodies were
 * identical there (whitespace apart); the clients still carry their own thin helpers
 * (`str`/`num`/`bool`/`asArray`), whose small textual differences are not worth a
 * cross-package API.
 *
 * A host-specific transport (fetch vs Tauri invoke) never belongs in this file.
 */

import type {
  AgentProfile,
  Approval,
  McpStatus,
  ThesisClaim,
  ThesisComment,
  ThesisTemplate,
  ThesisWritingResult,
  ThesisWork,
} from "./types";
import type { FileMutation } from "./client";

type Raw = Record<string, unknown>;

const str = (value: unknown, fallback = ""): string => (typeof value === "string" ? value : fallback);
const num = (value: unknown, fallback = 0): number => (typeof value === "number" ? value : fallback);
const bool = (value: unknown, fallback = false): boolean => (typeof value === "boolean" ? value : fallback);
const asArray = <T>(value: unknown, key: string): T[] => {
  const row = (value ?? {}) as Raw;
  const list = row[key];
  return Array.isArray(list) ? (list as T[]) : [];
};

export function normalizeApproval(raw: unknown): Approval {
  const row = (raw ?? {}) as Raw;
  return {
    approvalId: str(row.approvalId ?? row.approval_id),
    kind: str(row.kind),
    decision: (str(row.decision, "pending") as Approval["decision"]) ?? "pending",
    detail: (row.detail && typeof row.detail === "object" ? (row.detail as Record<string, unknown>) : {}),
    requestedAt: str(row.requestedAt ?? row.requested_at),
    note: row.note === undefined || row.note === null ? null : String(row.note),
  };
}

export function normalizeClaim(raw: unknown): ThesisClaim {
  const row = (raw ?? {}) as Raw;
  return {
    claimId: str(row.claimId ?? row.claim_id),
    text: str(row.text),
    kind: str(row.kind, "claim"),
    status: str(row.status, "unsupported"),
    simulated: bool(row.simulated),
    experiment: str(row.experiment, ""),
    sources: asArray<Raw>(row.sources, "sources").map((item) => ({
      sourceId: str(item.sourceId ?? item.source_id),
      kind: str(item.kind),
      locator: str(item.locator),
      page: item.page === null || item.page === undefined ? null : num(item.page),
      quote: str(item.quote, ""),
    })),
  };
}

export function normalizeComment(raw: unknown): ThesisComment {
  const row = (raw ?? {}) as Raw;
  return {
    commentId: str(row.commentId ?? row.comment_id),
    chapter: str(row.chapter, ""),
    anchor: str(row.anchor, ""),
    author: str(row.author, ""),
    body: str(row.body, ""),
    state: str(row.state, "open"),
    createdAt: str(row.createdAt ?? row.created_at, ""),
  };
}

export function normalizeMcpStatus(raw: unknown): McpStatus {
  const row = (raw ?? {}) as Raw;
  return {
    servers: asArray<Raw>(row.servers, "servers").map((item) => {
      const server = (item ?? {}) as Raw;
      return {
        id: str(server.id),
        name: str(server.name ?? server.id),
        transport: str(server.transport),
        running: bool(server.running),
        tools: asArray<Raw>(server.tools, "tools").map((tool) => {
          const entry = (tool ?? {}) as Raw;
          return {
            name: str(entry.name),
            description: str(entry.description),
            schema: (entry.schema as Record<string, unknown>) ?? {},
            schemaHash: str(entry.schemaHash ?? entry.schema_hash),
          };
        }),
        approved: (server.approved as Record<string, string>) ?? {},
        handshake: (server.handshake as Record<string, unknown> | null) ?? null,
      };
    }),
    live: asArray<string>(row.live, "live"),
  };
}

export function normalizeMutation(raw: unknown, rel: string): FileMutation {
  const row = (raw ?? {}) as Raw;
  const pending = row.status === "pending" || Boolean(row.approvalId ?? row.approval_id);
  return {
    status: pending ? "pending" : "applied",
    rel: str(row.rel ?? row.written ?? row.deleted ?? row.renamed, rel),
    approvalId: row.approvalId === undefined && row.approval_id === undefined ? undefined : str(row.approvalId ?? row.approval_id),
    message: row.message === undefined ? undefined : String(row.message),
  };
}

export function normalizeProfile(raw: unknown): AgentProfile {
  const row = (raw ?? {}) as Raw;
  return {
    prompt: str(row.prompt),
    model: str(row.model),
    approvalMode: str(row.approvalMode ?? row.approval_mode, "auto") === "always" ? "always" : "auto",
    maxIterations: num(row.maxIterations ?? row.max_iterations) ?? 8,
    writeApprovalMode:
      str(row.writeApprovalMode ?? row.write_approval_mode, "auto") === "always" ? "always" : "auto",
  };
}

export function normalizeTemplate(raw: Raw | null | undefined): ThesisTemplate | null {
  if (!raw) return null;
  return {
    path: str(raw.path),
    sha256: str(raw.sha256),
    bodyStyle: str(raw.bodyStyle ?? raw.body_style, ""),
    styleKeys: asArray<string>(raw.styleKeys ?? raw.style_keys, "styleKeys").map((item) => String(item)),
    parsedAt: str(raw.parsedAt ?? raw.parsed_at, ""),
  };
}

export function normalizeWork(raw: Raw): ThesisWork {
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

/**
 * normalizeWorkspace is intentionally NOT shared: it depends on normalizeChapter and
 * normalizeNumbering, whose bodies (and, for numbering, the level of detail) differ
 * between the two clients. Sharing it here would force one behaviour onto both hosts.
 */

export function normalizeWriting(raw: Raw, projectId: string, mode: string, chapterId?: string): ThesisWritingResult {
  return {
    projectId,
    chapterId: chapterId ?? str(raw.chapterId ?? raw.chapter_id, ""),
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
    version: raw.version === undefined || raw.version === undefined ? undefined : num(raw.version),
  };
}
