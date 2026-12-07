import { useMemo } from "react";

import type { FileNode, RfEvent, RunInfo } from "../lib/types";
import { formatBytes, stateTone, useStateLabel } from "../lib/format";
import { useT } from "../lib/i18n";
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
  const stateLabel = useStateLabel();
  const t = useT();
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
        <h3>{t("insp.overview")}</h3>
        <dl className="kv">
          <dt>{t("insp.taskId")}</dt>
          <dd className="mono">{run?.task_id ?? "—"}</dd>
          <dt>{t("insp.state")}</dt>
          <dd>
            <span className={`badge ${stateTone(run?.state ?? "unknown")}`}>{stateLabel(run?.state ?? "unknown")}</span>
          </dd>
          <dt>{t("insp.events")}</dt>
          <dd className="mono">{events.length}</dd>
          <dt>{t("insp.seq")}</dt>
          <dd>
            <span className={`badge ${run?.gapless ? "ok" : "bad"}`}>{run?.gapless ? t("insp.gapless") : t("insp.gapped")}</span>
          </dd>
          <dt>{t("insp.schema")}</dt>
          <dd className="mono">{run?.schema ?? "rf.task.event.v1"}</dd>
          <dt>{t("insp.duration")}</dt>
          <dd className="mono">{duration}</dd>
          <dt>{t("insp.workspace")}</dt>
          <dd className="mono wrap">{run?.workspace ?? "—"}</dd>
        </dl>
      </section>

      <section className="insp-section">
        <h3>
          {t("insp.stopTitle")}
          <span className="hint">{t("insp.replayMode")}</span>
        </h3>
        <button
          className="stop-button"
          onClick={onStop}
          disabled={stopping || !run || !liveRuntime}
          title={liveRuntime ? t("insp.stopHintLive") : t("insp.stopHintReplay")}
        >
          {stopping ? t("insp.stopping") : t("insp.stop")}
        </button>
        <p className="insp-note">{t("insp.stopNote")}</p>
      </section>

      <section className="insp-section">
        <h3>
          {t("insp.eventStats")}
          <span className="hint">{t("insp.kinds", { n: counts.length })}</span>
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
          {t("insp.files")}
          <span className="hint">
            {t("insp.fileTotals", { n: totals.files, size: formatBytes(totals.bytes) })}
          </span>
        </h3>
        <ul className="file-tree">
          {files.length === 0 && <li className="empty">{t("insp.emptyWorkspace")}</li>}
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
        <h3>{t("insp.security")}</h3>
        <ul className="sec-list">
          <li>{t("insp.sec1")}</li>
          <li>{t("insp.sec2")}</li>
          <li>{t("insp.sec3")}</li>
          <li>{t("insp.sec4")}</li>
        </ul>
      </section>
    </aside>
  );
}
