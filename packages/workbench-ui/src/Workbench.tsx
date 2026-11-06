import { useCallback, useEffect, useMemo, useState } from "react";

import type {
  Bootstrap,
  FileNode,
  History,
  Preview,
  RfEvent,
  RunInfo,
  StopResult,
} from "../../contracts/ts/index";
import type { WorkbenchClient } from "../../contracts/ts/index";
import { stateLabel } from "./lib/format";
import PreviewOverlay from "./components/PreviewOverlay";
import RunView, { type TabKey } from "./components/RunView";
import Sidebar from "./components/Sidebar";

interface Toast {
  tone: "ok" | "warn" | "bad" | "info";
  title: string;
  body: string;
}

export interface WorkbenchProps {
  client: WorkbenchClient;
}

export default function Workbench({ client: api }: WorkbenchProps) {
  const [boot, setBoot] = useState<Bootstrap | null>(null);
  const [runs, setRuns] = useState<RunInfo[]>([]);
  const [history, setHistory] = useState<History>({ version: 1, entries: [] });
  const [selected, setSelected] = useState<string | null>(null);
  const [events, setEvents] = useState<RfEvent[]>([]);
  const [files, setFiles] = useState<FileNode[]>([]);
  const [tab, setTab] = useState<TabKey>("conversation");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewPath, setPreviewPath] = useState("");
  const [previewLoading, setPreviewLoading] = useState(false);
  const [loading, setLoading] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [fatal, setFatal] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<Toast | null>(null);

  const run = useMemo(() => runs.find((item) => item.id === selected) ?? null, [runs, selected]);

  const openRun = useCallback(async (runId: string) => {
    setSelected(runId);
    setLoading(true);
    setError(null);
    setTab("conversation");
    try {
      const [log, fileList] = await Promise.all([api.readEvents(runId), api.listFiles(runId)]);
      setEvents(log.events);
      setFiles(fileList.files);
      const lastType = log.events[log.events.length - 1]?.type ?? "";
      const derivedState = lastType.startsWith("task.")
        ? lastType.replace("task.", "")
        : "unknown";
      const nextHistory = await api.recordOpen(runId, runId, log.records, derivedState);
      setHistory(nextHistory);
    } catch (cause) {
      setError(api.errorMessage(cause));
      setEvents([]);
      setFiles([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const payload = await api.bootstrap();
        if (cancelled) return;
        setBoot(payload);
        setRuns(payload.runs);
        setHistory(payload.history);
        const first = payload.history.entries[0]?.runId;
        // Prefer the last run the operator opened, then the newest completed
        // run, and only fall back to whatever exists: opening a cancelled or
        // failed run by default would hide the successful evidence.
        const completed = payload.runs.filter((item) => item.state === "completed");
        const target =
          payload.runs.find((item) => item.id === first) ??
          completed.find((item) => item.artifacts.length > 0) ??
          completed[0] ??
          payload.runs[0];
        if (target) await openRun(target.id);
      } catch (cause) {
        if (!cancelled) setFatal(api.errorMessage(cause));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [openRun]);

  const openFile = useCallback(
    async (path: string) => {
      if (!selected) return;
      setPreviewPath(path);
      setPreview(null);
      setPreviewLoading(true);
      try {
        const payload = await api.previewFile(selected, path);
        setPreview(payload);
      } catch (cause) {
        setPreview(null);
        setToast({ tone: "bad", title: "无法预览", body: api.errorMessage(cause) });
      } finally {
        setPreviewLoading(false);
      }
    },
    [selected],
  );

  const handleStop = useCallback(async () => {
    if (!selected) return;
    setStopping(true);
    try {
      const result: StopResult = await api.requestStop(selected);
      setToast({
        tone: result.stopped ? "ok" : "warn",
        title: result.stopped ? "已向进程树发送终止信号" : "停止请求被拒绝",
        body: result.detail ?? `reason: ${result.reason}`,
      });
    } catch (cause) {
      setToast({ tone: "bad", title: "停止请求失败", body: api.errorMessage(cause) });
    } finally {
      setStopping(false);
    }
  }, [selected]);

  const handleClearHistory = useCallback(async () => {
    try {
      const next = await api.clearHistory();
      setHistory(next);
      setToast({ tone: "info", title: "本地历史已清空", body: "运行记录本身不受影响。" });
    } catch (cause) {
      setToast({ tone: "bad", title: "清空失败", body: api.errorMessage(cause) });
    }
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 6000);
    return () => window.clearTimeout(timer);
  }, [toast]);

  if (fatal) {
    return (
      <div className="fatal">
        <h1>ResearchForge Desktop 启动失败</h1>
        <pre>{fatal}</pre>
        <p>请确认已设置 RF_WORKSPACES_ROOT，或 workspaces 目录存在。</p>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <Sidebar
        runs={runs}
        history={history}
        selected={selected}
        root={boot?.root ?? ""}
        storeDir={boot?.store.dir ?? ""}
        onSelect={(runId) => void openRun(runId)}
        onClearHistory={() => void handleClearHistory()}
      />

      <main className="app-main">
        <div className="topbar">
          <div className="topbar-left">
            <span className="topbar-brand">ResearchForge Desktop</span>
            <span className="topbar-sep">/</span>
            <span className="topbar-page">科研工作台</span>
          </div>
          <div className="topbar-right">
            <span className="status-chip warn">历史事件回放 · 非实时执行</span>
            <span className="status-chip mute">执行器 未连接</span>
            <span className="status-chip mute">v{boot?.app.version ?? "0.1.0"}</span>
            <span className="status-chip info">{boot?.contract.schema ?? "rf.task.event.v1"}</span>
          </div>
        </div>

        <RunView
          run={run}
          events={events}
          files={files}
          tab={tab}
          loading={loading}
          stopping={stopping}
          liveRuntime={boot?.app.liveRuntime ?? false}
          error={error}
          onTab={setTab}
          onOpenFile={(path) => void openFile(path)}
          onStop={() => void handleStop()}
        />

        <footer className="statusbar">
          <span>
            工作区根：<code>{boot?.root ?? "—"}</code>
          </span>
          <span className="spacer" />
          <span>{run ? `状态 ${stateLabel(run.state)}` : "未选择运行"}</span>
          <span>
            历史存储：
            <code>{boot?.store.degraded ? `${boot.store.dir}（降级）` : boot?.store.dir ?? "—"}</code>
          </span>
        </footer>
      </main>

      {(preview || previewLoading) && (
        <PreviewOverlay
          preview={preview}
          path={previewPath}
          loading={previewLoading}
          onClose={() => {
            setPreview(null);
            setPreviewPath("");
          }}
        />
      )}

      {toast && (
        <div className={`toast tone-${toast.tone}`} role="status">
          <strong>{toast.title}</strong>
          <span>{toast.body}</span>
        </div>
      )}
    </div>
  );
}
