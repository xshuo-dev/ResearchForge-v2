import { useMemo } from "react";

import type { FileNode, History, RunInfo } from "../lib/types";
import { BrandMark, BrandWordmark } from "./Brand";
import { formatBytes, relativeTime, stateLabel, stateTone } from "../lib/format";

interface Props {
  runs: RunInfo[];
  history: History;
  selected: string | null;
  root: string;
  storeDir: string;
  onSelect: (runId: string) => void;
  onClearHistory: () => void;
}

export default function Sidebar({
  runs,
  history,
  selected,
  root,
  storeDir,
  onSelect,
  onClearHistory,
}: Props) {
  const historyById = useMemo(() => {
    const map = new Map<string, History["entries"][number]>();
    for (const entry of history.entries) map.set(entry.runId, entry);
    return map;
  }, [history]);

  const ordered = useMemo(() => {
    const historyOrder = history.entries.map((entry) => entry.runId);
    return [...runs].sort((a, b) => {
      const ai = historyOrder.indexOf(a.id);
      const bi = historyOrder.indexOf(b.id);
      if (ai !== -1 && bi !== -1) return ai - bi;
      if (ai !== -1) return -1;
      if (bi !== -1) return 1;
      return b.modified_ms - a.modified_ms;
    });
  }, [runs, history]);

  return (
    <aside className="sidebar">
      <div className="brand">
        <BrandMark variant="dark" size={32} className="brand-mark" />
        <div className="brand-text">
          <BrandWordmark variant="dark" size={13.5} className="rf-brand-wordmark" />
          <span>RESEARCH OS · DESKTOP</span>
        </div>
      </div>

      <div className="side-section">
        <div className="side-heading">
          <span>运行记录</span>
          <span className="counter">{runs.length}</span>
        </div>
        <div className="run-list">
          {ordered.length === 0 && <p className="side-empty">未发现 execution.log</p>}
          {ordered.map((run) => {
            const entry = historyById.get(run.id);
            return (
              <button
                key={run.id}
                className={`run-item ${selected === run.id ? "is-active" : ""}`}
                onClick={() => onSelect(run.id)}
                title={`${run.workspace}\n${run.records} 条事件`}
              >
                <span className={`dot ${stateTone(run.state)}`} />
                <span className="run-body">
                  <span className="run-name">{run.id}</span>
                  <span className="run-meta">
                    {stateLabel(run.state)} · {run.records} 事件 · {formatBytes(run.bytes)}
                  </span>
                </span>
                {entry && <span className="run-count">{entry.openCount}×</span>}
              </button>
            );
          })}
        </div>
      </div>

      <div className="side-section side-history">
        <div className="side-heading">
          <span>本地历史</span>
          <button className="link" onClick={onClearHistory} disabled={history.entries.length === 0}>
            清空
          </button>
        </div>
        {history.entries.length === 0 ? (
          <p className="side-empty">打开运行后会写入本地历史，重启桌面应用仍会恢复。</p>
        ) : (
          <ul className="history-list">
            {history.entries.slice(0, 8).map((entry) => (
              <li key={entry.runId}>
                <button className="history-item" onClick={() => onSelect(entry.runId)}>
                  <span className="history-name">{entry.runId}</span>
                  <span className="history-meta">
                    {relativeTime(entry.openedAt)} · 打开 {entry.openCount} 次
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="side-foot">
        <div className="side-foot-row">
          <span>工作区根</span>
          <code title={root}>{shortPath(root)}</code>
        </div>
        <div className="side-foot-row">
          <span>历史存储</span>
          <code title={storeDir}>{shortPath(storeDir)}</code>
        </div>
      </div>
    </aside>
  );
}

export function shortPath(path: string): string {
  if (!path) return "—";
  const parts = path.split(/[\\/]/).filter(Boolean);
  if (parts.length <= 2) return path;
  return `…/${parts.slice(-2).join("/")}`;
}

/** Files that matter in a run workspace, ordered for scanning. */
export function artifactSummary(files: FileNode[]): { name: string; bytes: number }[] {
  return files
    .filter((file) => !file.isDir && !file.path.startsWith("."))
    .sort((a, b) => a.path.localeCompare(b.path))
    .map((file) => ({ name: file.path, bytes: file.bytes }));
}
