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
import type { LiveClient, WorkbenchClient } from "../../contracts/ts/index";
import { BrandLogo } from "./components/Brand";
import { stateLabel } from "./lib/format";
import LivePanel from "./components/LivePanel";
import MarketPanel from "./components/MarketPanel";
import { ThesisPanel } from "./components/ThesisPanel";
import { ResearchPanel } from "./components/ResearchPanel";
import RuntimePanel from "./components/RuntimePanel";
import PreviewOverlay from "./components/PreviewOverlay";
import RunView, { type TabKey } from "./components/RunView";
import Sidebar from "./components/Sidebar";

/** The host may report history either bare or wrapped; never crash the tree. */
function normalizeHistory(value: History | { entries?: History["entries"] } | null | undefined): History {
  if (!value) return { version: 1, entries: [] };
  const entries = Array.isArray((value as History).entries) ? (value as History).entries : [];
  return { version: (value as History).version ?? 1, entries };
}

/** Colour the status chip by lifecycle state instead of by a fixed label. */
function modeTone(mode: string | undefined): string {
  switch (mode) {
    case "live":
      return "ok";
    case "failed":
      return "bad";
    case "replay":
      return "warn";
    default:
      return "mute";
  }
}

interface Toast {
  tone: "ok" | "warn" | "bad" | "info";
  title: string;
  body: string;
}

export interface WorkbenchProps {
  client: WorkbenchClient;
  /** Present only in hosts that really own a local runtime. */
  live?: LiveClient;
}

export default function Workbench({ client: api, live }: WorkbenchProps) {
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
  const [liveFile, setLiveFile] = useState<{ projectId: string; rel: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [fatal, setFatal] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<Toast | null>(null);
  const [liveOpen, setLiveOpen] = useState(false);
  const [marketOpen, setMarketOpen] = useState(false);
  const [thesisOpen, setThesisOpen] = useState(false);
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false);
  const [researchOpen, setResearchOpen] = useState(false);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");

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
      setHistory(normalizeHistory(nextHistory));
    } catch (cause) {
      setError(api.errorMessage(cause));
      setEvents([]);
      setFiles([]);
    } finally {
      setLoading(false);
    }
  }, []);

  const refresh = useCallback(async () => {
    try {
      const payload = await api.bootstrap();
      setBoot(payload);
      setRuns(payload.runs);
    } catch (failure) {
      setFatal(api.errorMessage(failure));
    }
  }, [api]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const payload = await api.bootstrap();
        if (cancelled) return;
        setBoot(payload);
        setRuns(payload.runs);
        setHistory(normalizeHistory(payload.history));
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

  const openProjectFile = useCallback(
    async (projectId: string, rel: string) => {
      if (!live) return;
      setLiveFile({ projectId, rel });
      setPreviewPath(rel);
      setPreview(null);
      setPreviewLoading(true);
      try {
        setPreview(await live.readProjectFile(projectId, rel));
      } catch (error) {
        setPreview(null);
        setToast({ tone: "bad", title: "无法读取文件", body: live.errorMessage(error) });
      } finally {
        setPreviewLoading(false);
      }
    },
    [live],
  );

  const saveProjectFile = useCallback(
    async (text: string) => {
      if (!live || !liveFile) throw new Error("no live project file is open");
      const result = await live.writeProjectFile(liveFile.projectId, liveFile.rel, text);
      if (result.status === "pending") {
        return `已提交审批（${result.approvalId ?? "pending"}）；批准后才会写入磁盘。`;
      }
      setPreview((current) => (current && "text" in current ? { ...current, text } : current));
      return "已保存到工作区。";
    },
    [live, liveFile],
  );

  const deleteProjectFile = useCallback(async () => {
    if (!live || !liveFile) throw new Error("no live project file is open");
    const result = await live.deleteProjectFile(liveFile.projectId, liveFile.rel);
    if (result.status === "pending") {
      return `已提交删除审批（${result.approvalId ?? "pending"}）；批准后才会删除。`;
    }
    setPreview(null);
    setPreviewPath("");
    setLiveFile(null);
    return "文件已删除。";
  }, [live, liveFile]);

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
      setHistory(normalizeHistory(next));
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
            <BrandLogo variant="dark" showWordmark className="topbar-brand" />
            <span className="topbar-sep">/</span>
            <span className="topbar-page">科研工作台</span>
          </div>
          <div className="topbar-right">
            <button
              type="button"
              className={`status-chip diag ${modeTone(boot?.app.mode)}`}
              onClick={() => setDiagnosticsOpen(true)}
              title="查看 Python 运行时、Sidecar 与工作区诊断（不含任何密钥）"
            >
              {boot?.app.modeLabel ?? "正在初始化"}
            </button>
            <span className={`status-chip ${boot?.app.mode === "live" ? "ok" : boot?.app.mode === "failed" ? "bad" : "mute"}`}>
              {boot?.app.mode === "live"
                ? `执行器已连接${boot?.sidecar ? ` :${boot.sidecar.port}` : ""}`
                : boot?.app.mode === "failed"
                  ? "执行器 启动失败"
                  : boot?.app.mode === "replay"
                    ? "执行器 未连接"
                    : "执行器 正在启动"}
            </span>
            <span className="status-chip mute">v{boot?.app.version ?? "0.1.0"}</span>
            <span className="status-chip mute">Python {boot?.app.runtime?.pythonVersion ?? "—"}</span>
            <span className="status-chip info">{boot?.contract.schema ?? "rf.task.event.v1"}</span>
          </div>
        </div>

        <div className="live-launch">
          <button
            type="button"
            className="ghost-button"
            onClick={() => setLiveOpen(true)}
            disabled={!live}
            title={live ? "启动本机真实任务并观察实时事件" : "该宿主没有本地运行时"}
          >
            本地执行
          </button>
          <button
            type="button"
            className="ghost-button"
            onClick={() => setResearchOpen(true)}
            disabled={!live}
            title="深度科研：阶段图 + 人工审核点"
          >
            深度科研
          </button>
          <button
            type="button"
            className="ghost-button"
            onClick={() => setThesisOpen(true)}
            disabled={!live}
            title={
              !live
                ? "该宿主没有本地运行时"
                : selectedProjectId
                  ? "打开论文工作室（章节、文献、证据、Word 导出）"
                  : "请先在本地执行面板里选择一个项目"
            }
          >
            论文工作室
          </button>
          <button
            type="button"
            className="ghost-button"
            onClick={() => setMarketOpen(true)}
            disabled={!live}
            title={live ? "查看已签名的扩展目录并安装技能" : "该宿主没有本地运行时"}
          >
            扩展中心
          </button>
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

      {marketOpen && live && <MarketPanel live={live} onClose={() => setMarketOpen(false)} />}
        {researchOpen && live && (
          <ResearchPanel live={live} projectId={selectedProjectId} onClose={() => setResearchOpen(false)} />
        )}
      {thesisOpen && live && (
        <ThesisPanel
          live={live}
          projectId={selectedProjectId ?? ""}
          onProjectChange={setSelectedProjectId}
          onClose={() => setThesisOpen(false)}
        />
      )}
      {diagnosticsOpen && (
        <RuntimePanel
          client={api}
          boot={boot}
          onClose={() => setDiagnosticsOpen(false)}
          onRefresh={() => void refresh()}
        />
      )}
        {liveOpen && live && (
        <LivePanel
          live={live}
          onClose={() => setLiveOpen(false)}
          onOpenFile={(projectId, rel) => void openProjectFile(projectId, rel)}
          onProjectChange={setSelectedProjectId}
        />
      )}

      {(preview || previewLoading) && (
        <PreviewOverlay
          preview={preview}
          path={previewPath}
          loading={previewLoading}
          onSave={liveFile ? saveProjectFile : undefined}
          onDelete={liveFile ? deleteProjectFile : undefined}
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
