import type { ResearchRun } from "../../../contracts/ts/index";
import type { BadgeTone } from "../components/ui/Data";
import { tStatic } from "./i18n";

/**
 * Status → tone mapping for research runs, claims and stages.
 *
 * Kept as a pure module (no React) so the lifecycle rules can be unit-tested;
 * ResearchPanel imports it for rendering.
 */

const TERMINAL_STAGE_STATUSES = [
  "done",
  "failed",
  "skipped",
  "cancelled",
  "completed",
  "pass",
  "approved",
  "rejected",
  "ok",
  "supported",
  "mismatch",
  "unsupported",
] as const;

const OK_STATUSES = ["done", "approved", "pass", "ok", "supported"];
const BAD_STATUSES = ["failed", "rejected", "mismatch", "unsupported"];
const WARN_STATUSES = ["waiting", "partial", "needs_review", "running", "queued", "pending", "in_progress", "active"];
const MUTED_STATUSES = ["cancelled", "canceled", "skipped", "idle"];

/** CSS tone class used by lists that still colour their rows. */
export function tone(status: string): string {
  if (OK_STATUSES.includes(status)) return "tone-ok";
  if (BAD_STATUSES.includes(status)) return "tone-bad";
  if (WARN_STATUSES.includes(status)) return "tone-warn";
  if (MUTED_STATUSES.includes(status)) return "tone-muted";
  return "";
}

/** Map the tone class to the semantic badge tone used by StatusBadge. */
export function badgeTone(status: string): BadgeTone {
  const value = tone(status);
  if (value === "tone-ok") return "ok";
  if (value === "tone-bad") return "bad";
  if (value === "tone-warn") return "warn";
  return "mute";
}

/** Derive the visible lifecycle label of a run: waiting > decision > finished > running. */
export function runState(run: ResearchRun | null): { label: string; tone: BadgeTone } {
  if (!run) return { label: tStatic("rs.notStarted"), tone: "mute" };
  if (run.waiting) return { label: tStatic("rs.waitingReview"), tone: "warn" };
  if (run.decision === "approved") return { label: tStatic("rs.approved"), tone: "ok" };
  if (run.decision === "rejected") return { label: tStatic("rs.rejected"), tone: "bad" };
  const statuses = (run.steps ?? []).map((step) => step.status ?? "");
  if (statuses.length > 0 && statuses.every((status) => (TERMINAL_STAGE_STATUSES as readonly string[]).includes(status))) {
    return { label: tStatic("rs.completed"), tone: "ok" };
  }
  return { label: tStatic("rs.running"), tone: "warn" };
}
