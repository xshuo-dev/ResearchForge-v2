/**
 * Handoff contract between the Agent-first home and the conversation page.
 *
 * The home collects a goal, project, agent and model; the conversation page
 * consumes them once on mount and clears the slot, so a later visit never
 * replays a stale draft.
 */
export const AGENT_DRAFT_KEY = "rf-agent-draft";

export interface AgentDraft {
  goal: string;
  projectId: string;
  agentId: string;
}

export function writeAgentDraft(draft: AgentDraft): void {
  try {
    window.sessionStorage.setItem(AGENT_DRAFT_KEY, JSON.stringify(draft));
  } catch {
    /* storage unavailable: the conversation page simply opens empty */
  }
}

/** Read and clear the draft in one step; null when absent or malformed. */
export function takeAgentDraft(): AgentDraft | null {
  let raw: string | null = null;
  try {
    raw = window.sessionStorage.getItem(AGENT_DRAFT_KEY);
    if (raw) window.sessionStorage.removeItem(AGENT_DRAFT_KEY);
  } catch {
    return null;
  }
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as Partial<AgentDraft>;
    if (typeof parsed.goal !== "string" || !parsed.goal.trim()) return null;
    return {
      goal: parsed.goal,
      projectId: typeof parsed.projectId === "string" ? parsed.projectId : "",
      agentId: typeof parsed.agentId === "string" ? parsed.agentId : "",
    };
  } catch {
    return null;
  }
}
