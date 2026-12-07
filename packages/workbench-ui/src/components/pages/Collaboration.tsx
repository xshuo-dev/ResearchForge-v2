import { useState } from "react";

import type {
  CollaborationReviewResult,
  CollaborationRun,
  CollaborationTask,
  ProjectInfo,
} from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, PageGrid, StatCard, SectionTitle, LiveGuard } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge, Table, type TableColumn } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";
import { useT } from "../../lib/i18n";


const STATE_TONE: Record<string, "ok" | "warn" | "bad" | "mute" | "info"> = {
  completed: "ok",
  running: "info",
  failed: "bad",
  partial: "warn",
  blocked: "warn",
};

/** Per-reviewer presentation: the badge tone and the label key for each role. */
const ROLE_META: Record<string, { tone: "ok" | "warn" | "bad" | "mute" | "info"; labelKey: string }> = {
  "literature-reviewer": { tone: "info", labelKey: "collab.roleLiterature" },
  "evidence-reviewer": { tone: "ok", labelKey: "collab.roleEvidence" },
  "methodology-reviewer": { tone: "warn", labelKey: "collab.roleMethodology" },
  "data-reviewer": { tone: "mute", labelKey: "collab.roleData" },
};

export default function Collaboration() {
  const { live, notify } = useWorkbench();
  const t = useT();
  const [projectId, setProjectId] = useState("");
  const [paperRef, setPaperRef] = useState("");
  const [role, setRole] = useState("");
  const [maxWorkers, setMaxWorkers] = useState("4");
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<CollaborationReviewResult | null>(null);

  const projects = useAsync(
    () => (live ? live.searchProjects("") : Promise.resolve<ProjectInfo[]>([])),
    [Boolean(live)],
  );

  const runs = useAsync(
    () => (projectId && live ? live.collaborationRuns(projectId, 25) : Promise.resolve<CollaborationRun[]>([])),
    [projectId, Boolean(live)],
  );

  const start = async () => {
    if (!live || !projectId) return;
    const workers = maxWorkers.trim() ? Number(maxWorkers) : NaN;
    if (maxWorkers.trim() && !Number.isFinite(workers)) {
      notify({ tone: "bad", title: t("collab.invalidParam"), message: t("collab.invalidWorkers") });
      return;
    }
    setRunning(true);
    try {
      const next = await live.runCollaborationReview(projectId, {
        paperRef: paperRef.trim() || undefined,
        roles: role ? [role] : undefined,
        maxWorkers: workers || undefined,
      });
      setResult(next);
      runs.reload();
      notify({
        tone: next.run.failedTasks > 0 ? "warn" : "ok",
        title: t("collab.reviewDone", { state: next.run.state }),
        message: t("collab.tasksSummary", { tasks: next.tasks.length, failed: next.run.failedTasks }),
      });
    } catch (cause) {
      notify({ tone: "bad", title: t("collab.reviewFailed"), message: live.errorMessage(cause) });
    } finally {
      setRunning(false);
    }
  };

  const runColumns: TableColumn<CollaborationRun>[] = [
    {
      key: "state",
      label: t("collab.state"),
      width: "120px",
      render: (row) => <StatusBadge tone={STATE_TONE[row.state] ?? "mute"} label={row.state} dot />,
    },
    { key: "paperRef", label: t("collab.paper"), render: (row) => row.paperRef || "—" },
    { key: "reviewerCount", label: t("collab.reviewers"), width: "90px", align: "right" },
    { key: "taskCount", label: t("collab.taskCountShort"), width: "80px", align: "right" },
    {
      key: "failedTasks",
      label: t("collab.failed"),
      width: "80px",
      align: "right",
      render: (row) => (
        <StatusBadge tone={row.failedTasks ? "bad" : "ok"} label={String(row.failedTasks)} />
      ),
    },
    { key: "totalTokens", label: t("collab.tokens"), width: "100px", align: "right" },
    { key: "createdAt", label: t("collab.time"), width: "180px" },
  ];

  const taskColumns: TableColumn<CollaborationTask>[] = [
    { key: "role", label: t("collab.roleLabel"), width: "180px" },
    {
      key: "state",
      label: t("collab.stateCol"),
      width: "110px",
      render: (row) => <StatusBadge tone={STATE_TONE[row.state] ?? "mute"} label={row.state} />,
    },
    { key: "attempts", label: t("collab.attempts"), width: "80px", align: "right" },
    { key: "elapsedMs", label: t("collab.elapsedMs"), width: "100px", align: "right" },
    { key: "totalTokens", label: t("collab.tokens"), width: "90px", align: "right" },
    { key: "findingCount", label: t("collab.findingCount"), width: "90px", align: "right" },
    { key: "error", label: t("collab.error"), render: (row) => row.error || "—" },
  ];

  const active = result ?? null;

  const coverage = (() => {
    const counts = new Map<string, number>();
    for (const task of active?.tasks ?? []) {
      counts.set(task.role, (counts.get(task.role) ?? 0) + task.findingCount);
    }
    const max = Math.max(1, ...counts.values());
    return Array.from(counts.entries()).map(([role, count]) => ({
      role,
      label: t(ROLE_META[role]?.labelKey ?? "collab.roleUnknown"),
      tone: ROLE_META[role]?.tone ?? "info",
      count,
      percent: Math.round((count / max) * 100),
    }));
  })();

  const reviewList = (active?.review ?? null) as Record<string, unknown> | null;
  const reviewArray = Array.isArray(reviewList?.conflicts)
    ? reviewList.conflicts
    : Array.isArray(reviewList?.findings)
      ? reviewList.findings
      : [];
  const conflictCount = reviewArray.length;

  const coverageSummary = coverage.map((row) => `${row.label} ${row.count}`).join(" · ");

  return (
    <>
      <PageHeader
        icon="agent"
        title={t("collab.title")}
        subtitle={t("collab.subtitle")}
        actions={
          <Button size="sm" icon="play" variant="primary" disabled={!projectId || running} loading={running} onClick={() => void start()}>
            {running ? t("collab.reviewing") : t("collab.startReview")}
          </Button>
        }
      />
      <PageBody>
        <LiveGuard
          live={Boolean(live)}
          title={t("collab.needLocalRuntime")}
          message={t("collab.needLocalRuntimeMsg")}
        />

        <DataCard title={t("collab.params")} icon="settings" subtitle={t("collab.paramsSub")}>
          <div className="rf-form-grid">
            <Field label={t("collab.project")} required>
              <Select
                value={projectId}
                onChange={(event) => {
                  setProjectId(event.target.value);
                  setResult(null);
                }}
                options={(projects.data ?? []).map((item) => ({ value: item.id, label: item.name || item.id }))}
              />
            </Field>
            <Field label={t("collab.paperRef")}>
              <Input value={paperRef} onChange={(event) => setPaperRef(event.target.value)} placeholder="paper-..." />
            </Field>
            <Field label={t("collab.role")}>
              <Select value={role} onChange={(event) => setRole(event.target.value)} options={[
                  { value: "", label: t("collab.allRoles") },
                  { value: "literature-reviewer", label: t("collab.roleLiterature") },
                  { value: "evidence-reviewer", label: t("collab.roleEvidence") },
                  { value: "methodology-reviewer", label: t("collab.roleMethodology") },
                  { value: "data-reviewer", label: t("collab.roleData") },
                ]} />
            </Field>
            <Field label={t("collab.maxWorkers")} hint={t("collab.maxWorkersHint")}>
              <Input value={maxWorkers} onChange={(event) => setMaxWorkers(event.target.value)} placeholder="4" />
            </Field>
          </div>
          {projects.error ? <p className="rf-form-error">{projects.error}</p> : null}
        </DataCard>

        <div className="rf-spacer-md" />

        <SectionTitle title={t("collab.currentResult")} />
        {running ? (
          <LoadingState label={t("collab.reviewingParallel")} />
        ) : !active ? (
          <EmptyState icon="agent" title={t("collab.noResultTitle")} message={t("collab.noResultMsg")} />
        ) : (
          <>
            <PageGrid cols={4}>
              <StatCard label={t("collab.runState")} value={active.run.state} icon="agent" tone={STATE_TONE[active.run.state] ?? "mute"} />
              <StatCard label={t("collab.taskCount")} value={active.tasks.length} icon="list" />
              <StatCard label={t("collab.failedTasks")} value={active.run.failedTasks} icon="alert" tone={active.run.failedTasks ? "bad" : "ok"} />
              <StatCard label={t("collab.totalTokens")} value={active.run.totalTokens} icon="usage" />
            </PageGrid>

            <div className="rf-spacer-sm" />

            <DataCard title={t("collab.taskDetail")} icon="branch" subtitle={t("collab.run", { id: active.run.runId })}>
              <Table
                columns={taskColumns}
                rows={active.tasks}
                rowKey={(row) => row.taskId}
                empty={<EmptyState icon="inbox" title={t("collab.noTasks")} />}
              />
            </DataCard>

            <div className="rf-spacer-sm" />

            <DataCard title={t("collab.reviewerCoverage")} icon="list" subtitle={t("collab.reviewerCoverageSub")}>
              {coverage.length === 0 ? (
                <p className="rf-hint">{t("collab.noTaskData")}</p>
              ) : (
                <div className="rf-reviewer-bars">
                  {coverage.map((row) => (
                    <div key={row.role} className="rf-reviewer-bar">
                      <span className="rf-reviewer-label">{row.label}</span>
                      <div className="rf-reviewer-track">
                        <div className={`rf-reviewer-fill rf-reviewer-fill--${row.tone}`} style={{ width: `${row.percent}%` }} />
                      </div>
                      <span className="rf-reviewer-count">{row.count}</span>
                    </div>
                  ))}
                </div>
              )}
            </DataCard>

            <div className="rf-spacer-sm" />

            <DataCard title={t("collab.reviewComments")} icon="review" subtitle={t("collab.reviewCommentsSub")}>
              {active.review ? (
                <>
                  {conflictCount > 0 ? (
                    <p className="rf-conflict-badge">
                      <StatusBadge tone="warn" label={t("collab.conflictsDetected", { count: conflictCount })} dot />
                    </p>
                  ) : (
                    <p className="rf-hint">{t("collab.summaryPrefix")}{coverageSummary || t("collab.noFindings")}</p>
                  )}
                  <pre style={{ whiteSpace: "pre-wrap", margin: "8px 0 0" }}>
                    {JSON.stringify(active.review, null, 2)}
                  </pre>
                </>
              ) : (
                <EmptyState icon="review" title={t("collab.noReview")} />
              )}
            </DataCard>
          </>
        )}

        <div className="rf-spacer-md" />

        <SectionTitle title={t("collab.historyRuns")} hint={runs.data ? t("collab.historyRunsHint", { count: runs.data.length }) : undefined} />

        <DataCard title={t("collab.historyTitle")} icon="list">
          {runs.loading ? (
            <LoadingState label={t("collab.readingHistory")} />
          ) : runs.error ? (
            <ErrorState message={runs.error} onRetry={runs.reload} />
          ) : (
            <Table
              columns={runColumns}
              rows={runs.data ?? []}
              rowKey={(row) => row.runId}
              onRowClick={(row) => {
                if (!live || !projectId) return;
                void live
                  .collaborationRun(projectId, row.runId)
                  .then(setResult)
                  .catch((cause: unknown) =>
                    notify({ tone: "bad", title: t("collab.readRunFailed"), message: live.errorMessage(cause) }),
                  );
              }}
              empty={<EmptyState icon="inbox" title={t("collab.noHistory")} />}
            />
          )}
        </DataCard>
      </PageBody>
    </>
  );
}
