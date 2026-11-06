import { useCallback, useEffect, useRef, useState } from "react";

import type { HostInfo, LiveClient, LiveTaskInfo, ProjectInfo, RfEvent } from "../../../contracts/ts/index";
import { formatBytes, formatClock, stateLabel, stateTone } from "../lib/format";

/**
 * Live local execution panel.
 *
 * Everything shown here comes from the local runtime adapter: the project list,
 * the host facts and the event stream. The panel never invents an event - if the
 * runtime is unavailable it renders the real error instead.
 */
export interface LivePanelProps {
  live: LiveClient;
  onClose: () => void;
}

const TERMINAL = new Set(["task.completed", "task.failed", "task.cancelled", "task.cancellation_failed"]);

function shortTime(iso: string | null | undefined): string {
  if (!iso) return "--:--:--";
  const clock = formatClock(iso);
  return clock === "—" ? "--:--:--" : clock;
}

function payloadSummary(event: RfEvent): string {
  const payload = (event.payload ?? {}) as Record<string, unknown>;
  for (const key of ["message", "text", "command", "error", "reason", "path", "stdout"]) {
    const value = payload[key];
    if (typeof value === "string" && value.trim()) return value.trim().split("\n")[0].slice(0, 220);
  }
  return "";
}

/** Split a command line into argv, honouring single and double quotes.
 *
 * The harness never runs a shell, so quoting has to be resolved here:
 * `python -c "import time; time.sleep(120)"` must stay three arguments.
 */
export function splitCommand(command: string): string[] {
  const argv: string[] = [];
  let current = "";
  let quote: '"' | "'" | null = null;
  let started = false;
  for (const char of command) {
    if (quote) {
      if (char === quote) quote = null;
      else current += char;
      continue;
    }
    if (char === '"' || char === "'") {
      quote = char;
      started = true;
      continue;
    }
    if (/\s/.test(char)) {
      if (started) {
        argv.push(current);
        current = "";
        started = false;
      }
      continue;
    }
    current += char;
    started = true;
  }
  if (started) argv.push(current);
  return argv;
}

export default function LivePanel({ live, onClose }: LivePanelProps) {
  const [host, setHost] = useState<HostInfo | null>(null);
  const [projects, setProjects] = useState<ProjectInfo[]>([]);
  const [tasks, setTasks] = useState<LiveTaskInfo[]>([]);
  const [projectId, setProjectId] = useState<string>("");
  const [projectName, setProjectName] = useState("新研究项目");
  const [mode, setMode] = useState<"command" | "agent">("command");
  const [command, setCommand] = useState("python --version");
  const [prompt, setPrompt] = useState(
    "Run exactly one command: python -c \"print(2+2)\". Then reply with one line: the number it printed.",
  );
  const [approvalMode, setApprovalMode] = useState<"auto" | "always">("auto");
  const [events, setEvents] = useState<RfEvent[]>([]);
  const [taskId, setTaskId] = useState<string>("");
  const [runId, setRunId] = useState<string>("");
  const [state, setState] = useState<string>("idle");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const streamRef = useRef<HTMLDivElement | null>(null);
  const unsubscribe = useRef<(() => void) | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [hostInfo, projectList, taskList] = await Promise.all([
        live.hostInfo(),
        live.listProjects(),
        live.listTasks(),
      ]);
      setHost(hostInfo);
      setProjects(projectList);
      setTasks(taskList);
      setProjectId((current) => current || projectList[0]?.id || "");
    } catch (err) {
      setError(live.errorMessage(err));
    }
  }, [live]);

  useEffect(() => {
    void refresh();
    return () => {
      unsubscribe.current?.();
    };
  }, [refresh]);

  useEffect(() => {
    const node = streamRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [events]);

  const createProject = async () => {
    setBusy(true);
    setError(null);
    try {
      const project = await live.createProject(projectName.trim() || "新研究项目");
      setProjects((list) => [project, ...list]);
      setProjectId(project.id);
    } catch (err) {
      setError(live.errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const start = async () => {
    setBusy(true);
    setError(null);
    setEvents([]);
    unsubscribe.current?.();
    try {
      let started;
      if (mode === "agent") {
        const text = prompt.trim();
        if (!text) throw new Error("prompt is empty");
        started = await live.startAgentRun({
          projectId,
          title: text.split("\n")[0].slice(0, 60) || "Agent task",
          prompt: text,
          approvalMode,
          maxIterations: 8,
          timeoutSeconds: 900,
        });
      } else {
        const argv = splitCommand(command);
        if (argv.length === 0) throw new Error("command is empty");
        started = await live.startRun({
          projectId,
          title: argv.slice(0, 2).join(" ") || "local run",
          argv,
          approvalMode,
          timeoutSeconds: 120,
        });
      }
      setTaskId(started.taskId);
      setRunId(started.runId);
      setState(started.state);
      const stop = await live.subscribeEvents(started.taskId, (event) => {
        setEvents((list) => [...list, event]);
        if (event.type.startsWith("task.")) {
          setState(event.type.replace("task.", ""));
        }
        if (TERMINAL.has(event.type)) {
          setState(event.type === "task.completed" ? "completed" : event.type.replace("task.", ""));
          void refresh();
        }
      });
      unsubscribe.current = stop;
    } catch (err) {
      setError(live.errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const action = async (kind: "approve" | "deny" | "cancel") => {
    if (!runId) return;
    setBusy(true);
    try {
      const note = kind === "deny" ? "operator denied from the workbench" : "operator cancelled from the workbench";
      if (isAgent) await live.agentRunAction(runId, kind, note);
      else if (kind === "approve") await live.approveRun(runId);
      else if (kind === "deny") await live.denyRun(runId, note);
      else await live.cancelRun(runId, note);
    } catch (err) {
      setError(live.errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const isAgent = events.some((event) => event.type === "runtime.log" &&
    String((event.payload as Record<string, unknown> | undefined)?.message ?? "").includes("openhands conversation created"));
  const usage = events
    .filter((event) => event.type === "token.usage")
    .map((event) => event.payload as Record<string, unknown>)
    .reduce<Record<string, unknown> | undefined>((best, current) => {
      if (!best) return current;
      return Number(current?.["total"] ?? current?.["total_tokens"] ?? 0) >=
        Number(best?.["total"] ?? best?.["total_tokens"] ?? 0)
        ? current
        : best;
    }, undefined);
  const lastEventType = events.length > 0 ? events[events.length - 1].type : "";
  useEffect(() => {
    if (!projectId || !lastEventType || !TERMINAL.has(lastEventType)) return;
    let cancelled = false;
    void live
      .listTasks(projectId)
      .then((rows) => {
        if (!cancelled) setTasks(rows);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, lastEventType]);
  const waitingApproval = events.some((event) => event.type === "approval.requested") &&
    !events.some((event) => event.type === "approval.granted" || event.type === "approval.denied");
  const live_ = runId !== "" && !TERMINAL.has(`task.${state}`) && state !== "completed";

  return (
    <section className="live-overlay" aria-label="本地实时执行">
      <header className="live-head">
        <div>
          <h2>本地执行 · 实时</h2>
          <p>以下内容来自本机 sidecar 实时事件流，不是历史回放。</p>
        </div>
        <div className="live-head-actions">
          <span className={`state-pill tone-${stateTone(state)}`}>{stateLabel(state)}</span>
          <button type="button" className="ghost-button" onClick={onClose}>
            关闭
          </button>
        </div>
      </header>

      {error ? <p className="live-error">{error}</p> : null}

      <div className="live-grid">
        <div className="live-form">
          <label>
            项目
            <select value={projectId} onChange={(event) => setProjectId(event.target.value)}>
              {projects.length === 0 ? <option value="">尚无项目</option> : null}
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          </label>
          <div className="live-row">
            <input value={projectName} onChange={(event) => setProjectName(event.target.value)} placeholder="新项目名称" />
            <button type="button" className="ghost-button" onClick={createProject} disabled={busy}>
              新建项目
            </button>
          </div>
          <label>
            执行方式
            <select value={mode} onChange={(event) => setMode(event.target.value as "command" | "agent")}>
              <option value="command">直接命令（白名单，无 shell）</option>
              <option value="agent">Agent 任务（OpenHands SDK + 模型）</option>
            </select>
          </label>
          {mode === "agent" ? (
            <label>
              Agent 指令
              <textarea
                className="live-prompt"
                value={prompt}
                onChange={(event) => setPrompt(event.target.value)}
                rows={4}
                spellCheck={false}
              />
            </label>
          ) : (
            <label>
              命令（仅允许白名单程序，无 shell）
              <input value={command} onChange={(event) => setCommand(event.target.value)} spellCheck={false} />
            </label>
          )}
          <label>
            审批
            <select value={approvalMode} onChange={(event) => setApprovalMode(event.target.value as "auto" | "always")}>
              <option value="auto">自动执行</option>
              <option value="always">执行前审批</option>
            </select>
          </label>
          <div className="live-row">
            <button type="button" className="primary-button" onClick={start} disabled={busy || !projectId}>
              启动本地任务
            </button>
            <button type="button" className="ghost-button" onClick={() => action("cancel")} disabled={busy || !live_}>
              停止
            </button>
          </div>
          {waitingApproval ? (
            <div className="live-approval">
              <span>运行时正在等待审批</span>
              <button type="button" className="primary-button" onClick={() => action("approve")} disabled={busy}>
                批准
              </button>
              <button type="button" className="ghost-button" onClick={() => action("deny")} disabled={busy}>
                拒绝
              </button>
            </div>
          ) : null}

          <dl className="live-host">
            <dt>CPU</dt>
            <dd>
              {host ? `${host.cpu.logical} 线程 · ${host.cpu.usagePercent}%` : "读取中"}
            </dd>
            <dt>内存</dt>
            <dd>{host ? `${formatBytes(host.memory.totalBytes)}（可用 ${formatBytes(host.memory.availableBytes)}）` : "读取中"}</dd>
            <dt>Python</dt>
            <dd>{host ? host.python.version : "读取中"}</dd>
            <dt>GPU</dt>
            <dd>{host ? (host.gpu.length ? host.gpu.map((item) => item.name ?? "GPU").join(" / ") : host.gpuNote ?? "未检测到") : "读取中"}</dd>
          </dl>

          <div className="live-tasks">
            <h3>本机任务（{tasks.length}）</h3>
            {tasks.slice(0, 6).map((task) => (
              <div key={task.id} className="live-task-row">
                <span className={`dot tone-${stateTone(task.state)}`} />
                <span className="live-task-title">{task.title}</span>
                <span className="live-task-state">{stateLabel(task.state)}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="live-stream" ref={streamRef} aria-live="polite">
          {events.length === 0 ? (
            <p className="live-empty">尚无事件。启动任务后，运行时事件会实时出现在这里。</p>
          ) : (
            events.map((event, index) => (
              <article key={`${event.seq}-${index}`} className={`live-event tone-${event.type.startsWith("tool.error") ? "bad" : "info"}`}>
                <span className="live-seq">{event.seq}</span>
                <span className="live-type">{event.type}</span>
                <span className="live-time">{shortTime(event.ts)}</span>
                <p className="live-payload">{payloadSummary(event)}</p>
              </article>
            ))
          )}
        </div>
      </div>
      <p className="live-foot">
        task {taskId || "—"} · run {runId || "—"} · 事件 {events.length}
        {usage
          ? ` · tokens ${String(usage.total ?? 0)}（prompt ${String(usage.prompt ?? 0)} / completion ${String(
              usage.completion ?? 0,
            )} / reasoning ${String(usage.reasoning ?? 0)}） · 费用 ${
              usage.cost_is_known === true ? `$${String(usage.accumulated_cost_usd)}` : "未知（模型未定价）"
            }`
          : ""}
      </p>
    </section>
  );
}
