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

const ROLES = [
  { value: "", label: "全部专业审稿人" },
  { value: "literature-reviewer", label: "文献审稿人" },
  { value: "evidence-reviewer", label: "证据审稿人" },
  { value: "methodology-reviewer", label: "方法审稿人" },
  { value: "data-reviewer", label: "数据审稿人" },
];

const STATE_TONE: Record<string, "ok" | "warn" | "bad" | "mute" | "info"> = {
  completed: "ok",
  running: "info",
  failed: "bad",
  partial: "warn",
  blocked: "warn",
};

export default function Collaboration() {
  const { live, notify } = useWorkbench();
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
      notify({ tone: "bad", title: "参数无效", message: "最大并发数必须是数字" });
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
        title: `审稿完成 · ${next.run.state}`,
        message: `${next.tasks.length} 个任务，失败 ${next.run.failedTasks} 个`,
      });
    } catch (cause) {
      notify({ tone: "bad", title: "审稿执行失败", message: live.errorMessage(cause) });
    } finally {
      setRunning(false);
    }
  };

  const runColumns: TableColumn<CollaborationRun>[] = [
    {
      key: "state",
      label: "状态",
      width: "120px",
      render: (row) => <StatusBadge tone={STATE_TONE[row.state] ?? "mute"} label={row.state} dot />,
    },
    { key: "paperRef", label: "论文", render: (row) => row.paperRef || "—" },
    { key: "reviewerCount", label: "审稿人", width: "90px", align: "right" },
    { key: "taskCount", label: "任务", width: "80px", align: "right" },
    {
      key: "failedTasks",
      label: "失败",
      width: "80px",
      align: "right",
      render: (row) => (
        <StatusBadge tone={row.failedTasks ? "bad" : "ok"} label={String(row.failedTasks)} />
      ),
    },
    { key: "totalTokens", label: "Tokens", width: "100px", align: "right" },
    { key: "createdAt", label: "时间", width: "180px" },
  ];

  const taskColumns: TableColumn<CollaborationTask>[] = [
    { key: "role", label: "角色", width: "180px" },
    {
      key: "state",
      label: "状态",
      width: "110px",
      render: (row) => <StatusBadge tone={STATE_TONE[row.state] ?? "mute"} label={row.state} />,
    },
    { key: "attempts", label: "尝试", width: "80px", align: "right" },
    { key: "elapsedMs", label: "耗时(ms)", width: "100px", align: "right" },
    { key: "totalTokens", label: "Tokens", width: "90px", align: "right" },
    { key: "findingCount", label: "问题数", width: "90px", align: "right" },
    { key: "error", label: "错误", render: (row) => row.error || "—" },
  ];

  const active = result ?? null;

  return (
    <>
      <PageHeader
        icon="agent"
        title="多 Agent 协作审稿"
        subtitle="专业审稿人独立并行审查，结果持久化且可追溯"
        actions={
          <Button size="sm" icon="play" variant="primary" disabled={!projectId || running} onClick={() => void start()}>
            {running ? "审稿中…" : "开始审稿"}
          </Button>
        }
      />
      <PageBody>
        <LiveGuard
          live={Boolean(live)}
          title="需要本地运行时"
          message="多 Agent 审稿由本机侧车调度，当前宿主没有可用运行时。"
        />

        <DataCard title="审稿参数" icon="settings" subtitle="单个审稿人失败不会静默丢弃，会记录为失败任务">
          <div className="rf-form-grid">
            <Field label="科研项目" required>
              <Select
                value={projectId}
                onChange={(event) => {
                  setProjectId(event.target.value);
                  setResult(null);
                }}
                options={(projects.data ?? []).map((item) => ({ value: item.id, label: item.name || item.id }))}
              />
            </Field>
            <Field label="论文标识">
              <Input value={paperRef} onChange={(event) => setPaperRef(event.target.value)} placeholder="paper-..." />
            </Field>
            <Field label="审稿角色">
              <Select value={role} onChange={(event) => setRole(event.target.value)} options={ROLES} />
            </Field>
            <Field label="并发数" hint="1-8">
              <Input value={maxWorkers} onChange={(event) => setMaxWorkers(event.target.value)} placeholder="4" />
            </Field>
          </div>
          {projects.error ? <p className="rf-form-error">{projects.error}</p> : null}
        </DataCard>

        <div className="rf-spacer-md" />

        <SectionTitle title="本次结果" />
        {running ? (
          <LoadingState label="并行审稿中…" />
        ) : !active ? (
          <EmptyState icon="agent" title="暂无审稿结果" message="选择项目后开始多 Agent 审稿。" />
        ) : (
          <>
            <PageGrid cols={4}>
              <StatCard label="运行状态" value={active.run.state} icon="agent" tone={STATE_TONE[active.run.state] ?? "mute"} />
              <StatCard label="任务数" value={active.tasks.length} icon="list" />
              <StatCard label="失败任务" value={active.run.failedTasks} icon="alert" tone={active.run.failedTasks ? "bad" : "ok"} />
              <StatCard label="Token 总量" value={active.run.totalTokens} icon="usage" />
            </PageGrid>

            <div className="rf-spacer-sm" />

            <DataCard title="任务明细" icon="branch" subtitle={`run ${active.run.runId}`}>
              <Table
                columns={taskColumns}
                rows={active.tasks}
                rowKey={(row) => row.taskId}
                empty={<EmptyState icon="inbox" title="暂无任务" />}
              />
            </DataCard>

            <div className="rf-spacer-sm" />

            <DataCard title="审稿意见" icon="review" subtitle="每条意见都应带证据引用">
              {active.review ? (
                <pre style={{ whiteSpace: "pre-wrap", margin: 0 }}>
                  {JSON.stringify(active.review, null, 2)}
                </pre>
              ) : (
                <EmptyState icon="review" title="暂无审稿意见" />
              )}
            </DataCard>
          </>
        )}

        <div className="rf-spacer-md" />

        <SectionTitle title="历史运行" hint={runs.data ? `${runs.data.length} 条` : undefined} />
        <DataCard title="协作审稿历史" icon="list">
          {runs.loading ? (
            <LoadingState label="读取历史…" />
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
                    notify({ tone: "bad", title: "读取运行失败", message: live.errorMessage(cause) }),
                  );
              }}
              empty={<EmptyState icon="inbox" title="暂无历史" />}
            />
          )}
        </DataCard>
      </PageBody>
    </>
  );
}
