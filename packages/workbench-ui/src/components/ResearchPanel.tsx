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
import { useT } from "../lib/i18n";
import { badgeTone, runState, tone } from "../lib/researchState";
import { Button } from "./ui/Button";
import { StatusBadge } from "./ui/Data";
import { TaskTimeline, type TimelineStep, type TimelineStepState } from "./ui/Flow";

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

function stageNote(step: { note?: string; detail?: Record<string, unknown> }): string {
  if (step.note) return step.note;
  const notes = step.detail?.notes;
  if (Array.isArray(notes) && notes.length) return String(notes[0]).slice(0, 90);
  const stageList = step.detail?.stages;
  if (Array.isArray(stageList)) return `${stageList.length} stages planned`;
  return "";
}

export function ResearchPanel({ live, projectId, onClose }: Props) {
  const t = useT();
  const DEGREES = [
    { value: "undergraduate", label: t("rp.ug") },
    { value: "postgraduate", label: t("rp.pg") },
  ];
  const [title, setTitle] = useState(t("rp.defaultTitle"));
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
        return list.find((item) => item.runId === previous.runId) ?? list[0] ?? null;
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
      setNotice(run.waiting ? t("rp.stoppedAtReview") : t("rp.runDone"));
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
        setNotice(decision === "approve" ? t("rp.approved") : t("rp.rejected"));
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
      setNotice(t("rp.cancelled"));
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
      if (!argv.length) throw new Error(t("rp.cmdEmpty"));
      const command = await live.runResearchCommand({ projectId, argv, timeoutSeconds: 120 });
      setNotice(t("rp.cmdExit", { code: command.exitCode ?? "?" }));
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
        setNotice(command.survivors && command.survivors.length ? t("rp.survivors", { list: command.survivors.join(", ") }) : t("rp.cmdTerminated"));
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
    <div className="research-overlay" role="dialog" aria-modal="true" aria-label={t("rp.overlayAria")}>
      <header className="research-head">
        <div>
          <strong>{t("rp.title")}</strong>
          <span className="muted">{t("rp.subtitle")}</span>
        </div>
        <div className="research-head-actions">
          <StatusBadge tone={runState(current).tone} label={runState(current).label} dot />
          <Button size="sm" variant="secondary" onClick={onClose}>
            {t("rp.close")}
          </Button>
        </div>
      </header>

      {error && <div className="banner bad">{error}</div>}
      {notice && <div className="banner ok">{notice}</div>}

      <div className="research-grid">
        <section className="research-col">
          <div className="research-card">
            <strong>{t("rp.newRun")}</strong>
            <label className="field">
              <span>{t("rp.formTitle")}</span>
              <input value={title} onChange={(event) => setTitle(event.target.value)} />
            </label>
            <label className="field">
              <span>{t("rp.formDegree")}</span>
              <select value={degree} onChange={(event) => setDegree(event.target.value)}>
                {DEGREES.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>{t("rp.formDataset")}</span>
              <input value={dataset} onChange={(event) => setDataset(event.target.value)} />
            </label>
            <div className="research-actions">
              <Button size="sm" variant="primary" disabled={busy} onClick={() => void start()}>
                {t("rp.start")}
              </Button>
              <Button size="sm" variant="secondary" disabled={busy || !current || !current.waiting} onClick={() => void decide("approve")}>
                {t("rp.approve")}
              </Button>
              <Button size="sm" variant="danger" disabled={busy || !current || !current.waiting} onClick={() => void decide("reject")}>
                {t("rp.reject")}
              </Button>
              <Button size="sm" variant="secondary" disabled={busy || !current || !current.waiting} onClick={() => void cancelRun()}>
                {t("rp.cancel")}
              </Button>
            </div>
            <p className="muted small">{t("rp.noProject", { id: projectId || "—" })}</p>
          </div>

          {current?.waiting && current.request && (
            <div className="research-card review">
              <strong>{t("rp.reviewPoint")}</strong>
              <p>{current.request.question}</p>
              <p className="muted small">
                {t("rp.currentMetrics", { metrics: Object.entries(current.request.metrics ?? {}).slice(0, 4).map(([key, value]) => `${key}=${value}`).join(" · ") || t("rp.noMetricValue") })}
              </p>
            </div>
          )}

          <div className="research-card">
            <strong>{t("rp.stages")}</strong>
            {current?.steps?.length ? (
              <TaskTimeline
                className="research-timeline"
                steps={(["plan", "retrieve", "experiment", "verify", "review", "write"] as const).map((name, index) => {
                  const step = current?.steps.find((item) => item.stage === name);
                  let state: TimelineStepState = "pending";
                  if (step) {
                    const status = step.status ?? "done";
                    if (["failed", "rejected", "mismatch", "unsupported"].includes(status)) state = "error";
                    else if (["done", "approved", "pass", "ok", "supported"].includes(status)) state = "done";
                    else state = "active";
                  }
                  return {
                    id: `${name}-${index}`,
                    label: ({ plan: t("rp.stagePlan"), retrieve: t("rp.stageRetrieve"), experiment: t("rp.stageExperiment"), verify: t("rp.stageVerify"), review: t("rp.stageReview"), write: t("rp.stageWrite") } as const)[name],
                    state,
                    note: step?.note || (step?.at ? formatClock(step.at) : undefined),
                  } satisfies TimelineStep;
                })}
              />
            ) : null}
            <ol className="research-stages">
              {(current?.steps ?? []).map((step, index) => (
                <li key={`${step.stage}-${index}`} className={tone(step.status ?? "done")}>
                  <span className="stage-name">{step.stage}</span>
                  <span className="stage-status">{step.status ?? "done"}</span>
                  <span className="muted small">{step.at ? formatClock(step.at) : ""}</span>
                  <span className="muted small">{stageNote(step)}</span>
                </li>
              ))}
              {!current?.steps?.length && <li className="muted">{t("rp.noStages")}</li>}
            </ol>
          </div>

          <div className="research-card">
            <strong>{t("rp.supervise")}</strong>
            <div className="research-row">
              <input value={argvText} onChange={(event) => setArgvText(event.target.value)} />
              <Button size="sm" variant="secondary" disabled={busy || !projectId} onClick={() => void runCommand()}>
                {t("rp.run")}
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
                        ? t("rp.running")
                        : `exit ${command.exitCode === null || command.exitCode === undefined ? "?" : command.exitCode}`
                    }
                  />
                  <span className="muted small">{command.seconds ? `${command.seconds}s` : ""}</span>
                  {command.running && (
                    <Button size="sm" variant="danger" onClick={() => void cancelCommand(command.runId)}>
                      {t("rp.terminate")}
                    </Button>
                  )}
                </li>
              ))}
              {!commands.length && <li className="muted">{t("rp.noCommands")}</li>}
            </ul>
          </div>
        </section>

        <section className="research-col">
          <div className="research-card">
            <strong>{t("rp.metrics")}</strong>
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
                    <td className="muted">{t("rp.noMetrics")}</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="research-card">
            <strong>{t("rp.claims")}</strong>
            <p className="muted small">
              verified {counts.verified ?? 0} · mismatch {counts.mismatch ?? 0} · unverified {counts.unverified ?? 0}
            </p>
            <ul className="research-list">
              {claims.map((claim, index) => (
                <li key={`${claim.label}-${index}`} className={tone(claim.status)}>
                  <code>{claim.label}</code>
                  <span>{claim.claimed}</span>
                  <span className="muted small">{claim.actual === null || claim.actual === undefined ? t("rp.notFound") : claim.actual}</span>
                  <StatusBadge tone={badgeTone(claim.status)} label={claim.status} />
                </li>
              ))}
              {!claims.length && <li className="muted">{t("rp.noClaims")}</li>}
            </ul>
          </div>

          <div className="research-card">
            <strong>{t("rp.artifacts")}</strong>
            <ul className="research-list">
              {(current?.artifacts ?? []).map((item) => (
                <li key={item}>
                  <span title={item}>{shortPath(item)}</span>
                </li>
              ))}
              {!current?.artifacts?.length && <li className="muted">{t("rp.noArtifacts")}</li>}
            </ul>
            {current?.reportPath && (
              <p className="muted small" title={current.reportPath}>
                {t("rp.report", { path: shortPath(current.reportPath) })}
              </p>
            )}
          </div>

          <div className="research-card">
            <strong>{t("rp.recent")}</strong>
            <ul className="research-list">
              {runs.slice(0, 6).map((run) => (
                <li key={run.runId}>
                  <button className="link" onClick={() => setCurrent(run)}>
                    {run.createdAt ? formatClock(run.createdAt) : run.runId.slice(0, 10)}
                  </button>
                  <StatusBadge tone={runState(run).tone} label={runState(run).label} dot />
                  <span className="muted small">{run.degree === "postgraduate" ? t("rp.master") : t("rp.bachelor")}</span>
                </li>
              ))}
              {!runs.length && <li className="muted">{t("rp.noRuns")}</li>}
            </ul>
          </div>
        </section>
      </div>
    </div>
  );
}

export default ResearchPanel;
