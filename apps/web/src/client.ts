import type {
  Bootstrap,
  EventLog,
  FileNode,
  History,
  HistoryEntry,
  Preview,
  RunInfo,
  StopResult,
  WorkbenchClient,
} from "@rf/contracts";

import sample from "./sample.json";

/**
 * Static replay client for the web build.
 *
 * It serves exactly what `scripts/make_web_sample.py` extracted from the real P0-B
 * `execution.log` files. There is no backend here, so every mutating call either
 * updates browser memory (history) or refuses with an explicit reason (stop).
 * The UI is told this is a replay sample through `app.mode`/`modeLabel`.
 */

interface SampleRun extends RunInfo {
  unparseable: number;
}

interface SampleBundle {
  contract: { schema: string; runtime: string };
  runs: SampleRun[];
  events: Record<string, EventLog["events"]>;
  files: Record<string, FileNode[]>;
  previews: Record<string, Record<string, Preview>>;
  titles: Record<string, string>;
}

const bundle = sample as unknown as SampleBundle;
const KEY = "rf.web.history.v1";

function readHistory(): History {
  try {
    const raw = window.localStorage.getItem(KEY);
    if (raw) return JSON.parse(raw) as History;
  } catch {
    /* localStorage may be blocked; fall through to an empty history */
  }
  return { version: 1, entries: [] };
}

function writeHistory(history: History): History {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(history));
  } catch {
    /* ignore quota/blocked storage: the UI still reflects the in-memory value */
  }
  return history;
}

function titleOf(runId: string) {
  return bundle.titles[runId] ?? runId;
}

export const webClient: WorkbenchClient = {
  async bootstrap(): Promise<Bootstrap> {
    const history = readHistory();
    return {
      app: {
        name: "ResearchForge Web",
        version: "0.1.0",
        mode: "replay",
        modeLabel: "静态历史事件回放",
        liveRuntime: false,
        shell: "web-static",
      },
      // A real relative path, not a description: the sidebar abbreviates this value as a
    // path, so a sentence here produced a dangling "…/sample.json）" in the status bar.
    root: "apps/web/src/sample.json",
      store: { dir: "浏览器 localStorage", degraded: true },
      history,
      runs: bundle.runs,
      contract: bundle.contract,
    };
  },

  async listRuns(): Promise<RunInfo[]> {
    return bundle.runs;
  },

  async readEvents(runId: string): Promise<EventLog> {
    const events = bundle.events[runId];
    if (!events) throw new Error(`sample has no run: ${runId}`);
    const run = bundle.runs.find((item) => item.id === runId);
    return {
      runId,
      records: run?.records ?? events.length,
      unparseable: run?.unparseable ?? 0,
      events,
    };
  },

  async listFiles(runId: string): Promise<{ runId: string; files: FileNode[] }> {
    return { runId, files: bundle.files[runId] ?? [] };
  },

  async previewFile(runId: string, path: string): Promise<Preview> {
    const payload = bundle.previews[runId]?.[path];
    if (!payload) throw new Error(`static sample has no preview for ${path}`);
    return payload;
  },

  async recordOpen(runId: string, _title: string, records: number, taskState: string) {
    const history = readHistory();
    const existing = history.entries.find((entry) => entry.runId === runId);
    const stamp = Date.now();
    if (existing) {
      existing.openCount += 1;
      existing.openedAt = stamp;
      existing.records = records;
      existing.state = taskState;
    } else {
      const entry: HistoryEntry = {
        runId,
        title: titleOf(runId),
        openedAt: stamp,
        openCount: 1,
        records,
        state: taskState,
      };
      history.entries.unshift(entry);
    }
    history.entries = history.entries
      .sort((a, b) => b.openedAt - a.openedAt)
      .slice(0, 50);
    return writeHistory(history);
  },

  async clearHistory(): Promise<History> {
    return writeHistory({ version: 1, entries: [] });
  },

  async requestStop(_runId: string): Promise<StopResult> {
    // Never fake a cancellation: the static sample has no executor to stop.
    return {
      stopped: false,
      reason: "no_live_task",
      detail: "Web 静态样本没有后端执行器：这里只回放已记录的事件，无法停止任何进程。",
    };
  },

  errorMessage(error: unknown): string {
    if (typeof error === "string") return error;
    if (error instanceof Error) return error.message;
    return JSON.stringify(error);
  },
};
