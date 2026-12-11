import { useCallback, useEffect, useRef, useState } from "react";

import type {
  AgentProfile,
  Approval,
  HostInfo,
  LiveClient,
  LiveTaskInfo,
  ProjectFile,
  ProjectInfo,
  RfEvent,
} from "../../../contracts/ts/index";
import { formatBytes, formatClock, stateTone, useStateLabel } from "../lib/format";
import { useT } from "../lib/i18n";
import { Button } from "./ui/Button";
import { StatusBadge, type BadgeTone } from "./ui/Data";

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
  /** Open a file that lives inside the selected project directory. */
  onOpenFile?: (projectId: string, rel: string) => void;
  /** Tells the workbench which project the operator is looking at. */
  onProjectChange?: (projectId: string) => void;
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

/** Approvals carry a free-form JSON detail; render a short human summary. */
function detailText(item: Approval): string {
  const detail = (item.detail ?? {}) as Record<string, unknown>;
  for (const key of ["path", "rel", "to", "message", "action"]) {
    const value = detail[key];
    if (typeof value === "string" && value.trim()) return value;
  }
  return item.kind;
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

export default function LivePanel({ live, onClose, onOpenFile, onProjectChange }: LivePanelProps) {
  const t = useT();
  const stateLabel = useStateLabel();
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const [host, setHost] = useState<HostInfo | null>(null);
  const [projects, setProjects] = useState<ProjectInfo[]>([]);
  const [tasks, setTasks] = useState<LiveTaskInfo[]>([]);
  const [projectId, setProjectId] = useState<string>("");
  const [projectName, setProjectName] = useState(() => t("lp.defaultProjectName"));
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
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [files, setFiles] = useState<ProjectFile[]>([]);
  const [profile, setProfile] = useState<AgentProfile | null>(null);
  const [profileNote, setProfileNote] = useState("");
  const streamRef = useRef<HTMLDivElement | null>(null);
  const unsubscribe = useRef<(() => void) | null>(null);
  const agentRunRef = useRef(false);
  const seededRef = useRef(false);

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
      setProjectId((current) => {
        if (current) return current;
        if (!seededRef.current && projectList[0]?.id) {
          seededRef.current = true;
          return projectList[0].id;
        }
        return current;
      });
      setApprovals(await live.listApprovals("pending"));
      const loaded = await live.loadAgentProfile();
      setProfile({ ...loaded, writeApproval: loaded.writeApproval ?? loaded.writeApprovalMode ?? "auto" });
    } catch (err) {
      setError(live.errorMessage(err));
    }
  }, [live]);

  // the workbench needs to know which project the operator is looking at (thesis studio, market)
  useEffect(() => {
    onProjectChange?.(projectId);
  }, [projectId, onProjectChange]);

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

  const refreshFiles = useCallback(async () => {
    if (!projectId) {
      setFiles([]);
      return;
    }
    try {
      setFiles(await live.listProjectFiles(projectId));
      setApprovals(await live.listApprovals("pending"));
    } catch (err) {
      setError(live.errorMessage(err));
    }
  }, [live, projectId]);

  useEffect(() => {
    void refreshFiles();
    // The SSE stream refreshes this list on file-touching events (see onEvent below);
    // this timer is only an idle fallback for a silently dropped stream, so it can
    // afford to be slow instead of hitting two endpoints every 2.5 s forever.
    const timer = window.setInterval(() => void refreshFiles(), 15000);
    return () => window.clearInterval(timer);
  }, [refreshFiles]);

  const decide = async (approvalId: string, decision: "approve" | "deny") => {
    setBusy(true);
    try {
      await live.decideApproval(approvalId, decision, `operator ${decision} from the workbench`);
      await refreshFiles();
    } catch (err) {
      setError(live.errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const saveProfile = async () => {
    if (!profile) return;
    setBusy(true);
    try {
      setProfile(await live.saveAgentProfile(profile));
      setProfileNote(t("lp.profileSaved"));
    } catch (err) {
      setProfileNote(live.errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const createProject = async () => {
    setBusy(true);
    setError(null);
    try {
      const project = await live.createProject(projectName.trim() || t("lp.defaultProjectName"));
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
        agentRunRef.current = true;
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
        agentRunRef.current = false;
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
      const onEvent = (event: RfEvent) => {
        setEvents((list) => [...list, event]);
        if (event.type.startsWith("task.")) {
          const suffix = event.type.replace("task.", "");
          setState(suffix === "started" ? "running" : suffix);
        }
        if (TERMINAL.has(event.type)) {
          setState(
            event.type === "task.completed"
              ? "completed"
              : event.type === "task.cancellation_failed"
                ? "failed"
                : event.type.replace("task.", ""),
          );
          void refresh();
        }
        // Any agent activity can queue or resolve a file mutation, so the file and
        // approval lists follow the stream instead of a fixed-interval poll.
        if (event.type !== "stream.heartbeat") {
          void refreshFiles();
        }
      };
      let stop: (() => void) | undefined;
      for (let attempt = 0; attempt < 2; attempt += 1) {
        try {
          stop = await live.subscribeEvents(started.taskId, onEvent);
          break;
        } catch (err) {
          if (attempt === 1) setError(live.errorMessage(err));
        }
      }
      if (stop) unsubscribe.current = stop;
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

  const isAgent = agentRunRef.current;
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
    // a finished run usually wrote files, so the tree must catch up too
    void live
      .listProjectFiles(projectId)
      .then((rows) => {
        if (!cancelled) setFiles(rows);
      })
      .catch(() => undefined);
    void live
      .listApprovals("pending")
      .then((rows) => {
        if (!cancelled) setApprovals(rows);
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
    <section className="live-overlay" role="dialog" aria-modal="true" aria-label={t("lp.overlayAria")}>
      <header className="live-head">
        <div>
          <h2>{t("lp.title")}</h2>
          <p>{t("lp.subtitle")}</p>
        </div>
        <div className="live-head-actions">
          <StatusBadge tone={stateTone(state) as BadgeTone} label={stateLabel(state)} dot />
          <Button size="sm" variant="ghost" onClick={onClose}>
            {t("lp.close")}
          </Button>
        </div>
      </header>

      {error ? <p className="live-error">{error}</p> : null}

      <div className="live-grid">
        <div className="live-form">
          <label>
            {t("lp.project")}
            <select value={projectId} onChange={(event) => setProjectId(event.target.value)}>
              {projects.length === 0 ? <option value="">{t("lp.noProjects")}</option> : null}
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          </label>
          <div className="live-row">
            <input value={projectName} onChange={(event) => setProjectName(event.target.value)} placeholder={t("lp.newProjectName")} />
            <Button size="sm" variant="secondary" onClick={createProject} disabled={busy}>
              {t("lp.createProject")}
            </Button>
          </div>
          <label>
            {t("lp.mode")}
            <select value={mode} onChange={(event) => setMode(event.target.value as "command" | "agent")}>
              <option value="command">{t("lp.modeCommand")}</option>
              <option value="agent">{t("lp.modeAgent")}</option>
            </select>
          </label>
          {mode === "agent" ? (
            <label>
              {t("lp.agentPrompt")}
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
              {t("lp.commandLabel")}
              <input value={command} onChange={(event) => setCommand(event.target.value)} spellCheck={false} />
            </label>
          )}
          <label>
            {t("lp.approval")}
            <select value={approvalMode} onChange={(event) => setApprovalMode(event.target.value as "auto" | "always")}>
              <option value="auto">{t("lp.approvalAuto")}</option>
              <option value="always">{t("lp.approvalAlways")}</option>
            </select>
          </label>
          <div className="live-row">
            <Button size="sm" variant="primary" onClick={start} disabled={busy || !projectId}>
              {t("lp.startTask")}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => action("cancel")} disabled={busy || !live_}>
              {t("lp.stop")}
            </Button>
          </div>
          {approvals.length > 0 ? (
            <div className="live-approvals">
              <h3>{t("lp.pendingApprovals", { n: approvals.length })}</h3>
              {approvals.slice(0, 4).map((item) => (
                <div key={item.approvalId} className="live-approval-row">
                  <span className="live-task-title">{detailText(item)}</span>
                  <Button size="sm" variant="primary" onClick={() => void decide(item.approvalId, "approve")} disabled={busy}>
                    {t("lp.approve")}
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => void decide(item.approvalId, "deny")} disabled={busy}>
                    {t("lp.deny")}
                  </Button>
                </div>
              ))}
            </div>
          ) : null}
          {waitingApproval ? (
            <div className="live-approval">
              <span>{t("lp.waitingApproval")}</span>
              <Button size="sm" variant="primary" onClick={() => action("approve")} disabled={busy}>
                {t("lp.approve")}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => action("deny")} disabled={busy}>
                {t("lp.deny")}
              </Button>
            </div>
          ) : null}

          <dl className="live-host">
            <dt>CPU</dt>
            <dd>
              {host ? `${host.cpu.logical} ${t("lp.threads")} · ${host.cpu.usagePercent}%` : t("lp.reading")}
            </dd>
            <dt>{t("lp.memory")}</dt>
            <dd>{host ? t("lp.memoryDetail", { total: formatBytes(host.memory.totalBytes), available: formatBytes(host.memory.availableBytes) }) : t("lp.reading")}</dd>
            <dt>Python</dt>
            <dd>{host ? host.python.version : t("lp.reading")}</dd>
            <dt>GPU</dt>
            <dd>{host ? (host.gpu.length ? host.gpu.map((item) => item.name ?? "GPU").join(" / ") : host.gpuNote ?? t("lp.gpuNone")) : t("lp.reading")}</dd>
          </dl>

          <div className="live-tasks">
            <h3>{t("lp.projectFiles", { n: files.length })}</h3>
            {files.slice(0, 8).map((file) => (
              <button
                key={file.path}
                type="button"
                className="live-file-row"
                onClick={() => onOpenFile?.(projectId, file.path)}
                disabled={!onOpenFile}
                title={onOpenFile ? t("lp.openInWorkbench") : t("lp.cannotOpen")}
              >
                <span className="live-task-title">{file.path}</span>
                <span className="live-task-state">{formatBytes(file.bytes)}</span>
              </button>
            ))}
            {files.length === 0 ? <p className="live-empty">{t("lp.noFiles")}</p> : null}
          </div>

          {profile ? (
            <div className="live-profile">
              <h3>Agent Profile</h3>
              <label>
                {t("lp.model")}
                <input
                  value={String(profile.model)}
                  onChange={(event) => setProfile({ ...profile, model: event.target.value })}
                  spellCheck={false}
                />
              </label>
              <label>
                {t("lp.approvalMode")}
                <select
                  value={profile.approvalMode}
                  onChange={(event) => setProfile({ ...profile, approvalMode: event.target.value as "auto" | "always" })}
                >
                  <option value="auto">{t("lp.approvalAuto")}</option>
                  <option value="always">{t("lp.approvalAlways")}</option>
                </select>
              </label>
              <label>
                {t("lp.writeApproval")}
                <select
                  value={profile.writeApproval ?? profile.writeApprovalMode ?? "auto"}
                  onChange={(event) => setProfile({ ...profile, writeApproval: event.target.value as "auto" | "always" })}
                >
                  <option value="auto">{t("lp.writeAuto")}</option>
                  <option value="always">{t("lp.writeAlways")}</option>
                </select>
              </label>
              <label>
                {t("lp.maxIterations")}
                <input
                  type="number"
                  min={1}
                  max={40}
                  value={profile.maxIterations}
                  onChange={(event) => setProfile({ ...profile, maxIterations: Number(event.target.value) })}
                />
              </label>
              <div className="live-row">
                <Button size="sm" variant="primary" onClick={() => void saveProfile()} disabled={busy}>
                  {t("lp.saveProfile")}
                </Button>
                <span className="live-profile-note">{profileNote}</span>
              </div>
            </div>
          ) : null}

          <div className="live-tasks">
            <h3>{t("lp.localTasks", { n: tasks.length })}</h3>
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
            <p className="live-empty">{t("lp.noEvents")}</p>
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
        task {taskId || "—"} · run {runId || "—"} · {t("lp.footEvents", { n: events.length })}
        {usage
          ? ` · tokens ${String(usage.total ?? 0)} (prompt ${String(usage.prompt ?? 0)} / completion ${String(
              usage.completion ?? 0,
            )} / reasoning ${String(usage.reasoning ?? 0)}) · ${
              usage.cost_is_known === true ? `$${String(usage.accumulated_cost_usd)}` : t("lp.costUnknown")
            }`
          : ""}
      </p>
    </section>
  );
}
