import { useMemo } from "react";

import type { FileNode, RfEvent, RunInfo } from "../lib/types";
import { formatBytes, stateLabel, stateTone } from "../lib/format";
import { iconFor } from "./Conversation";

interface Props {
  run: RunInfo | null;
  events: RfEvent[];
  files: FileNode[];
  onOpenFile: (path: string) => void;
  onStop: () => void;
  stopping: boolean;
  /** False in replay mode: the control must show as unarmed, not just fail later. */
  liveRuntime: boolean;
}

export default function Inspector({
  run,
  events,
  files,
  onOpenFile,
  onStop,
  stopping,
  liveRuntime,
}: Props) {
  const counts = useMemo(() => {
    const map = new Map<string, number>();
    for (const event of events) map.set(event.type, (map.get(event.type) ?? 0) + 1);
    return [...map.entries()].sort((a, b) => b[1] - a[1]);
  }, [events]);

  const duration = useMemo(() => {
    if (events.length < 2) return "—";
    const start = Date.parse(events[0].ts);
    const end = Date.parse(events[events.length - 1].ts);
    if (Number.isNaN(start) || Number.isNaN(end)) return "—";
    return `${((end - start) / 1000).toFixed(1)}s`;
  }, [events]);

  const totals = useMemo(() => {
    let bytes = 0;
    let files_ = 0;
    for (const file of files) {
      if (!file.isDir) {
        bytes += file.bytes;
        files_ += 1;
      }
    }
    return { bytes, files: files_ };
  }, [files]);

  return (
    <aside className="inspector">
      <section className="insp-section">
        <h3>运行概览</h3>
        <dl className="kv">
          <dt>任务 ID</dt>
          <dd className="mono">{run?.task_id ?? "—"}</dd>
          <dt>状态</dt>
          <dd>
            <span className={`badge ${stateTone(run?.state ?? "unknown")}`}>{stateLabel(run?.state ?? "unknown")}</span>
          </dd>
          <dt>事件数</dt>
          <dd className="mono">{events.length}</dd>
          <dt>seq 连续性</dt>
          <dd>
            <span className={`badge ${run?.gapless ? "ok" : "bad"}`}>{run?.gapless ? "无缺口" : "有缺口"}</span>
          </dd>
          <dt>协议</dt>
          <dd className="mono">{run?.schema ?? "rf.task.event.v1"}</dd>
          <dt>时长</dt>
          <dd className="mono">{duration}</dd>
          <dt>工作区</dt>
          <dd className="mono wrap">{run?.workspace ?? "—"}</dd>
        </dl>
      </section>

      <section className="insp-section">
        <h3>
          停止控制
          <span className="hint">P0-C 回放模式</span>
        </h3>
        <button
          className="stop-button"
          onClick={onStop}
          disabled={stopping || !run || !liveRuntime}
          title={liveRuntime ? "向监督器发送停止请求" : "回放模式：没有正在运行的进程可停止"}
        >
          {stopping ? "请求中…" : "停止任务"}
        </button>
        <p className="insp-note">
          后端只接受运行 ID；它会查自己的活动进程登记表。回放模式下没有登记进程，请求会被明确拒绝，
          不会伪造“已停止”。真实取消路径见 P0-B 的两阶段实现：优雅中断 → 宽限 → 硬停进程树。
        </p>
      </section>

      <section className="insp-section">
        <h3>
          事件统计
          <span className="hint">{counts.length} 类</span>
        </h3>
        <ul className="count-list">
          {counts.map(([type, count]) => {
            const max = counts[0]?.[1] ?? 1;
            return (
              <li key={type}>
                <span className="count-label">{type}</span>
                <span className="count-bar">
                  <span style={{ width: `${Math.max(6, (count / max) * 100)}%` }} />
                </span>
                <span className="count-value mono">{count}</span>
              </li>
            );
          })}
        </ul>
      </section>

      <section className="insp-section insp-files">
        <h3>
          科研文件
          <span className="hint">
            {totals.files} 个 · {formatBytes(totals.bytes)}
          </span>
        </h3>
        <ul className="file-tree">
          {files.length === 0 && <li className="empty">工作区为空</li>}
          {files.map((file) => (
            <li key={file.path}>
              <button
                className={`file-row ${file.isDir ? "is-dir" : ""}`}
                disabled={file.isDir}
                onClick={() => onOpenFile(file.path)}
                title={file.isDir ? file.path : `${file.path} · ${formatBytes(file.bytes)}`}
                style={{ paddingLeft: `${8 + (file.path.split("/").length - 1) * 14}px` }}
              >
                <span className="file-icon">{file.isDir ? "▸" : iconFor(file.name)}</span>
                <span className="file-name">{file.name}</span>
                {!file.isDir && <span className="file-bytes mono">{formatBytes(file.bytes)}</span>}
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="insp-section insp-security">
        <h3>执行安全</h3>
        <ul className="sec-list">
          <li>前端无 Shell 执行面：所有命令均为固定签名，无字符串命令参数。</li>
          <li>路径受限于运行工作区，拒绝绝对路径与 <code>..</code> 穿越。</li>
          <li>IPC 为 Tauri 进程内通道，未启用 loopback HTTP。</li>
          <li>受限写入不等于恶意代码隔离；真实执行需沙箱/容器另行评估。</li>
        </ul>
      </section>
    </aside>
  );
}
