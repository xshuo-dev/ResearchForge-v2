/**
 * Deep-research console (P4-13).
 *
 * The stages are owned by the LangGraph workflow in the sidecar; this panel only
 * starts a run, shows the real stage records, asks the operator to approve or
 * reject the pending review point, and displays the measured metrics and files.
 * Nothing here invents numbers: every value comes from the run payload.
 */

import { useCallback, useEffect, useMemo, useState } from "react";

import type { LiveClient, ResearchCommand, ResearchRun } from "../../../contracts/ts/index";
import { formatClock } from "../lib/format";
import { Button } from "./ui/Button";
import { StatusBadge, type BadgeTone } from "./ui/Data";

function shortPath(value: string): string {
  const parts = value.split(/[\\/]/).filter(Boolean);
  return parts.length > 2 ? `…/${parts.slice(-2).join("/")}` : value;
}

interface Props {
  live: LiveClient;
  projectId: string;
  onClose: () => void;
}


/** Split a command line the way the operator typed it: quotes group, nothing else is special. */
export function splitArgv(line: string): string[] {
  const out: string[] = [];
  let current = "";
  let quote: string | null = null;
  let started = false;
  for (const char of line) {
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
      if (started || current) out.push(current);
      current = "";
      started = false;
      continue;
    }
    current += char;
  }
  if (started || current) out.push(current);
  return out;
}

const DEGREES = [
  { value: "undergraduate", label: "本科（6 阶段）" },
  { value: "postgraduate", label: "硕士（含复现阶段）" },
];

function stageNote(step: { note?: string; detail?: Record<string, unknown> }): string {
  if (step.note) return step.note;
  const notes = step.detail?.notes;
  if (Array.isArray(notes) && notes.length) return String(notes[0]).slice(0, 90);
  const stageList = step.detail?.stages;
  if (Array.isArray(stageList)) return `${stageList.length} stages planned`;
  return "";
}

function tone(status: string): string {
  if (["done", "approved", "pass", "ok", "supported"].includes(status)) return "tone-ok";
  if (["failed", "rejected", "mismatch", "unsupported"].includes(status)) return "tone-bad";
  if (["waiting", "partial", "needs_review"].includes(status)) return "tone-warn";
  if (["running", "queued", "pending", "in_progress", "active"].includes(status)) return "tone-warn";
  if (["cancelled", "canceled", "skipped", "idle"].includes(status)) return "tone-muted";
  return "";
}

/** Map the legacy tone class to the semantic badge tone used by StatusBadge. */
function badgeTone(status: string): BadgeTone {
  const value = tone(status);
  if (value === "tone-ok") return "ok";
  if (value === "tone-bad") return "bad";
  if (value === "tone-warn") return "warn";
  return "mute";
}

const TERMINAL_STAGE_STATUSES = ["done", "failed", "skipped", "cancelled", "completed", "pass", "approved", "rejected", "ok", "supported", "mismatch", "unsupported"];

/** Derive the visible lifecycle label of a run: waiting > decision > finished > running. */
function runState(run: ResearchRun | null): { label: string; tone: BadgeTone } {
  if (!run) return { label: "未开始", tone: "mute" };
  if (run.waiting) return { label: "等待审核", tone: "warn" };
  if (run.decision === "approved") return { label: "已批准", tone: "ok" };
  if (run.decision === "rejected") return { label: "已拒绝", tone: "bad" };
  const statuses = (run.steps ?? []).map((step) => step.status ?? "");
  if (statuses.length > 0 && statuses.every((status) => TERMINAL_STAGE_STATUSES.includes(status))) {
    return { label: "已完成", tone: "ok" };
  }
  return { label: "运行中", tone: "warn" };
}

export function ResearchPanel({ live, projectId, onClose }: Props) {
  const [title, setTitle] = useState("x 对 y 的影响（固定种子模拟数据）");
  const [degree, setDegree] = useState("undergraduate");
  const [dataset, setDataset] = useState("dataset.csv");
  const [runs, setRuns] = useState<ResearchRun[]>([]);
  const [current, setCurrent] = useState<ResearchRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [commands, setCommands] = useState<ResearchCommand[]>([]);
  const [argvText, setArgvText] = useState("python -c \"print(6 * 7)\"");

  const refreshRuns = useCallback(async () => {
    try {
      const list = await live.listResearchRuns();
      setRuns(list);
      setCurrent((previous) => {
        if (!previous) return list[0] ?? null;
        return list.find((item) => item.runId === previous.runId) ?? previous;
      });
    } catch (error) {
      setError(live.errorMessage(error));
    }
  }, [live]);

  const refreshCommands = useCallback(async () => {
    try {
      setCommands(await live.listResearchCommands());
    } catch {
      /* the command history is advisory: a failure here must not hide the run */
    }
  }, [live]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  useEffect(() => {
    void refreshRuns();
    void refreshCommands();
  }, [refreshRuns, refreshCommands]);

  const start = useCallback(async () => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const run = await live.startResearchRun({ projectId, title, degree, dataset });
      setCurrent(run);
      setNotice(run.waiting ? "已停在人工审核点" : "运行完成");
      await refreshRuns();
    } catch (error) {
      setError(live.errorMessage(error));
    } finally {
      setBusy(false);
    }
  }, [dataset, degree, live, projectId, refreshRuns, title]);

  const decide = useCallback(
    async (decision: "approve" | "reject") => {
      if (!current) return;
      setBusy(true);
      setError("");
      try {
        const run = await live.resumeResearchRun(current.runId, decision);
        setCurrent(run);
        setNotice(decision === "approve" ? "已批准，流程继续" : "已拒绝：报告不会写出");
        await refreshRuns();
      } catch (error) {
        setError(live.errorMessage(error));
      } finally {
        setBusy(false);
      }
    },
    [current, live, refreshRuns],
  );

  const cancelRun = useCallback(async () => {
    if (!current) return;
    setBusy(true);
    try {
      setCurrent(await live.cancelResearchRun(current.runId));
      setNotice("运行已取消（checkpoint 保留，但不允许恢复）");
      await refreshRuns();
    } catch (error) {
      setError(live.errorMessage(error));
    } finally {
      setBusy(false);
    }
  }, [current, live, refreshRuns]);

  const runCommand = useCallback(async () => {
    setBusy(true);
    setError("");
    try {
      const argv = splitArgv(argvText.trim());
      if (!argv.length) throw new Error("命令不能为空");
      const command = await live.runResearchCommand({ projectId, argv, timeoutSeconds: 120 });
      setNotice(`命令退出码 ${command.exitCode}`);
      await refreshCommands();
    } catch (error) {
      setError(live.errorMessage(error));
    } finally {
      setBusy(false);
    }
  }, [argvText, live, projectId, refreshCommands]);

  const cancelCommand = useCallback(
    async (runId: string) => {
      try {
        const command = await live.cancelResearchCommand(runId);
        setNotice(command.survivors && command.survivors.length ? `仍有存活进程：${command.survivors.join(", ")}` : "命令与子进程已终止");
        await refreshCommands();
      } catch (error) {
        setError(live.errorMessage(error));
      }
    },
    [live, refreshCommands],
  );

  const metrics = useMemo(() => Object.entries(current?.metrics ?? {}), [current]);
  const claims = current?.verification?.claims ?? [];
  const counts = current?.verification?.counts ?? {};

  return (
    <div className="research-overlay" role="dialog" aria-modal="true" aria-label="深度科研">
      <header className="research-head">
        <div>
          <strong>深度科研</strong>
          <span className="muted">LangGraph 阶段图 + 本地执行器；人工审核点必须由你决定</span>
        </div>
        <div className="research-head-actions">
          <StatusBadge tone={runState(current).tone} label={runState(current).label} dot />
          <Button size="sm" variant="secondary" onClick={onClose}>
            关闭
          </Button>
        </div>
      </header>

      {error && <div className="banner bad">{error}</div>}
      {notice && <div className="banner ok">{notice}</div>}

      <div className="research-grid">
        <section className="research-col">
          <div className="research-card">
            <strong>新建运行</strong>
            <label className="field">
              <span>标题</span>
              <input value={title} onChange={(event) => setTitle(event.target.value)} />
            </label>
            <label className="field">
              <span>学位</span>
              <select value={degree} onChange={(event) => setDegree(event.target.value)}>
                {DEGREES.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>数据集（项目内相对路径）</span>
              <input value={dataset} onChange={(event) => setDataset(event.target.value)} />
            </label>
            <div className="research-actions">
              <Button size="sm" variant="primary" disabled={busy} onClick={() => void start()}>
                开始运行
              </Button>
              <Button size="sm" variant="secondary" disabled={busy || !current || !current.waiting} onClick={() => void decide("approve")}>
                批准
              </Button>
              <Button size="sm" variant="danger" disabled={busy || !current || !current.waiting} onClick={() => void decide("reject")}>
                拒绝
              </Button>
              <Button size="sm" variant="secondary" disabled={busy || !current || !current.waiting} onClick={() => void cancelRun()}>
                取消
              </Button>
            </div>
            <p className="muted small">项目：{projectId || "（先在“本地执行”里选择项目）"}</p>
          </div>

          {current?.waiting && current.request && (
            <div className="research-card review">
              <strong>人工审核点</strong>
              <p>{current.request.question}</p>
              <p className="muted small">
                当前指标：{Object.entries(current.request.metrics ?? {}).slice(0, 4).map(([key, value]) => `${key}=${value}`).join(" · ") || "（无）"}
              </p>
            </div>
          )}

          <div className="research-card">
            <strong>阶段</strong>
            <ol className="research-stages">
              {(current?.steps ?? []).map((step, index) => (
                <li key={`${step.stage}-${index}`} className={tone(step.status ?? "done")}>
                  <span className="stage-name">{step.stage}</span>
                  <span className="stage-status">{step.status ?? "done"}</span>
                  <span className="muted small">{step.at ? formatClock(step.at) : ""}</span>
                  <span className="muted small">{stageNote(step)}</span>
                </li>
              ))}
              {!current?.steps?.length && <li className="muted">还没有阶段记录</li>}
            </ol>
          </div>

          <div className="research-card">
            <strong>监督命令</strong>
            <div className="research-row">
              <input value={argvText} onChange={(event) => setArgvText(event.target.value)} />
              <Button size="sm" variant="secondary" disabled={busy || !projectId} onClick={() => void runCommand()}>
                运行
              </Button>
            </div>
            <ul className="research-list commands">
              {commands.slice(0, 6).map((command) => (
                <li key={command.runId}>
                  <code>{command.argv.join(" ")}</code>
                  <StatusBadge
                    tone={command.running ? "warn" : command.exitCode === 0 ? "ok" : "bad"}
                    label={
                      command.running
                        ? "运行中"
                        : `exit ${command.exitCode === null || command.exitCode === undefined ? "?" : command.exitCode}`
                    }
                  />
                  <span className="muted small">{command.seconds ? `${command.seconds}s` : ""}</span>
                  {command.running && (
                    <Button size="sm" variant="danger" onClick={() => void cancelCommand(command.runId)}>
                      终止
                    </Button>
                  )}
                </li>
              ))}
              {!commands.length && <li className="muted">还没有命令</li>}
            </ul>
          </div>
        </section>

        <section className="research-col">
          <div className="research-card">
            <strong>指标（来自真实执行）</strong>
            <table className="research-table">
              <tbody>
                {metrics.map(([key, value]) => (
                  <tr key={key}>
                    <th>{key}</th>
                    <td>{typeof value === "number" ? value.toFixed(6) : String(value)}</td>
                  </tr>
                ))}
                {!metrics.length && (
                  <tr>
                    <td className="muted">还没有指标</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="research-card">
            <strong>报告数字核验</strong>
            <p className="muted small">
              verified {counts.verified ?? 0} · mismatch {counts.mismatch ?? 0} · unverified {counts.unverified ?? 0}
            </p>
            <ul className="research-list">
              {claims.map((claim, index) => (
                <li key={`${claim.label}-${index}`} className={tone(claim.status)}>
                  <code>{claim.label}</code>
                  <span>{claim.claimed}</span>
                  <span className="muted small">{claim.actual === null || claim.actual === undefined ? "未找到" : claim.actual}</span>
                  <StatusBadge tone={badgeTone(claim.status)} label={claim.status} />
                </li>
              ))}
              {!claims.length && <li className="muted">没有可核验的数字</li>}
            </ul>
          </div>

          <div className="research-card">
            <strong>产物</strong>
            <ul className="research-list">
              {(current?.artifacts ?? []).map((item) => (
                <li key={item}>
                  <span title={item}>{shortPath(item)}</span>
                </li>
              ))}
              {!current?.artifacts?.length && <li className="muted">还没有产物</li>}
            </ul>
            {current?.reportPath && (
              <p className="muted small" title={current.reportPath}>
                报告：{shortPath(current.reportPath)}
              </p>
            )}
          </div>

          <div className="research-card">
            <strong>最近运行</strong>
            <ul className="research-list">
              {runs.slice(0, 6).map((run) => (
                <li key={run.runId}>
                  <button className="link" onClick={() => setCurrent(run)}>
                    {run.createdAt ? formatClock(run.createdAt) : run.runId.slice(0, 10)}
                  </button>
                  <StatusBadge tone={runState(run).tone} label={runState(run).label} dot />
                  <span className="muted small">{run.degree === "postgraduate" ? "硕士" : "本科"}</span>
                </li>
              ))}
              {!runs.length && <li className="muted">还没有运行记录</li>}
            </ul>
          </div>
        </section>
      </div>
    </div>
  );
}

export default ResearchPanel;
