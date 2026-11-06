import type { FileNode, RfEvent, RunInfo } from "../lib/types";
import { formatBytes, formatTime, stateLabel, stateTone } from "../lib/format";
import Conversation from "./Conversation";
import Inspector from "./Inspector";
import RawLog from "./RawLog";
import Timeline from "./Timeline";
import ToolCalls from "./ToolCalls";

export type TabKey = "conversation" | "timeline" | "tools" | "rawlog";

const TABS: { key: TabKey; label: string; hint: string }[] = [
  { key: "conversation", label: "会话", hint: "任务输入与 Agent 回复" },
  { key: "timeline", label: "执行轨迹", hint: "全部 rf.task.event.v1 事件" },
  { key: "tools", label: "工具调用", hint: "调用配对与耗时" },
  { key: "rawlog", label: "原始日志", hint: "execution.log 逐行" },
];

interface Props {
  run: RunInfo | null;
  events: RfEvent[];
  files: FileNode[];
  tab: TabKey;
  loading: boolean;
  stopping: boolean;
  /** False in replay mode: the stop control must never look armed. */
  liveRuntime: boolean;
  error: string | null;
  onTab: (tab: TabKey) => void;
  onOpenFile: (path: string) => void;
  onStop: () => void;
}

export default function RunView({
  run,
  events,
  files,
  tab,
  loading,
  stopping,
  liveRuntime,
  error,
  onTab,
  onOpenFile,
  onStop,
}: Props) {
  return (
    <div className="main-grid">
      <section className="workbench">
        <header className="run-header">
          <div className="run-title-row">
            <div>
              <div className="crumb">
                <span>科研工作台</span>
                <span className="crumb-sep">/</span>
                <span className="crumb-current">{run?.id ?? "未选择运行"}</span>
              </div>
              <h1>{run ? titleFor(run) : "选择一个运行记录"}</h1>
            </div>
            <div className="run-actions">
              <span className="badge warn" title="本阶段不启动真实 Agent 进程">
                历史事件回放
              </span>
              <span className="badge mute" title="本地执行器状态">
                本地执行器 · 未连接
              </span>
              <button
                className="stop-header"
                onClick={onStop}
                disabled={!run || stopping || !liveRuntime}
                title={
                  liveRuntime
                    ? "向监督器发送停止请求"
                    : "回放模式：没有正在运行的进程可停止"
                }
              >
                {stopping ? "请求中…" : "停止"}
              </button>
            </div>
          </div>
          <div className="chips">
            {run && (
              <>
                <span className={`chip dot-${stateTone(run.state)}`}>{stateLabel(run.state)}</span>
                <span className="chip">{run.records} 条事件</span>
                <span className="chip">{formatBytes(run.bytes)}</span>
                <span className="chip">更新于 {formatTime(run.modified_ms)}</span>
                <span className="chip mono">{run.task_id ?? "no-task-id"}</span>
              </>
            )}
          </div>
          <nav className="tabs">
            {TABS.map((item) => (
              <button
                key={item.key}
                className={`tab ${tab === item.key ? "is-active" : ""}`}
                onClick={() => onTab(item.key)}
                title={item.hint}
              >
                {item.label}
              </button>
            ))}
            <span className="tabs-spacer" />
            {loading && <span className="loading">读取中…</span>}
          </nav>
        </header>

        {error && <div className="error-banner">{error}</div>}

        <div className="run-body">
          {tab === "conversation" && <Conversation events={events} onOpenFile={onOpenFile} />}
          {tab === "timeline" && <Timeline events={events} />}
          {tab === "tools" && <ToolCalls events={events} />}
          {tab === "rawlog" && <RawLog events={events} />}
        </div>
      </section>

      <Inspector
        run={run}
        events={events}
        files={files}
        onOpenFile={onOpenFile}
        onStop={onStop}
        stopping={stopping}
        liveRuntime={liveRuntime}
      />
    </div>
  );
}

function titleFor(run: RunInfo): string {
  const has = (name: string) => run.artifacts.some((artifact) => artifact === name);
  if (has("dataset.csv") && has("result.png")) return "可复现数据分析实验";
  if (run.artifacts.length > 0) return `${run.id} · ${run.artifacts.length} 个产物`;
  return run.id;
}
