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

export type Preview = PreviewTable | PreviewImage | PreviewText;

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

export interface Bootstrap {
  app: {
    name: string;
    version: string;
    mode: "replay";
    modeLabel: string;
    liveRuntime: boolean;
    shell: string;
  };
  root: string;
  store: { dir: string; degraded: boolean };
  history: History;
  runs: RunInfo[];
  contract: { schema: string; runtime: string };
}

export interface StopResult {
  stopped: boolean;
  reason: string;
  detail?: string;
  pid?: number;
  stdout?: string;
  stderr?: string;
}
