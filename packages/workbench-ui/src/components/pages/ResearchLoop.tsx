import { useState } from "react";

import type {
  ProjectInfo,
  ResearchLoopResult,
  ResearchLoopRun,
  ResearchLoopStep,
} from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, PageGrid, StatCard, SectionTitle, LiveGuard } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, ProgressBar, StatusBadge, Table, type TableColumn } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";

const STEP_TONE: Record<string, "ok" | "warn" | "bad" | "mute" | "info"> = {
  completed: "ok",
  running: "info",
  blocked: "warn",
  failed: "bad",
  pending: "mute",
  skipped: "mute",
};

export default function ResearchLoop() {
  const { live, notify } = useWorkbench();
  const [projectId, setProjectId] = useState("");
  const [topic, setTopic] = useState("");
  const [paperRef, setPaperRef] = useState("");
  const [format, setFormat] = useState<"docx" | "pdf">("docx");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ResearchLoopResult | null>(null);

  const projects = useAsync(
    () => (live ? live.searchProjects("") : Promise.resolve<ProjectInfo[]>([])),
    [Boolean(live)],
  );

  const runs = useAsync(
    () => (projectId && live ? live.researchLoopRuns(projectId, 25) : Promise.resolve<ResearchLoopRun[]>([])),
    [projectId, Boolean(live)],
  );

  const start = async () => {
    if (!live || !projectId) return;
    setBusy(true);
    try {
      const next = await live.startResearchLoop(projectId, {
        topic: topic.trim() || undefined,
        paperRef: paperRef.trim() || undefined,
        format,
      });
      setResult(next);
      runs.reload();
      notify({
        tone: next.run.blockedSteps || next.run.failedSteps ? "warn" : "ok",
        title: `科研闭环 · ${next.run.state}`,
        message: `${next.run.completedSteps}/${next.run.stepCount} 步完成`,
      });
    } catch (cause) {
      notify({ tone: "bad", title: "科研闭环执行失败", message: live.errorMessage(cause) });
    } finally {
      setBusy(false);
    }
  };

  const resume = async (runId: string) => {
    if (!live || !projectId) return;
    setBusy(true);
    try {
      const next = await live.resumeResearchLoop(projectId, runId);
      setResult(next);
      runs.reload();
      notify({ tone: "ok", title: "已从断点恢复", message: `${next.run.completedSteps}/${next.run.stepCount} 步完成` });
    } catch (cause) {
      notify({ tone: "bad", title: "恢复失败", message: live.errorMessage(cause) });
    } finally {
      setBusy(false);
    }
  };

  const stepColumns: TableColumn<ResearchLoopStep>[] = [
    { key: "ordinal", label: "#", width: "56px", align: "right" },
    { key: "name", label: "步骤" },
    {
      key: "state",
      label: "状态",
      width: "110px",
      render: (row) => <StatusBadge tone={STEP_TONE[row.state] ?? "mute"} label={row.state} dot />,
    },
    {
      key: "detail",
      label: "详情",
      render: (row) => {
        const entries = Object.entries(row.detail ?? {});
        if (!entries.length) return "—";
        return entries
          .slice(0, 3)
          .map(([key, value]) => `${key}=${typeof value === "object" ? JSON.stringify(value) : String(value)}`)
          .join(" · ");
      },
    },
    { key: "error", label: "错误", render: (row) => row.error || "—" },
  ];

  const runColumns: TableColumn<ResearchLoopRun>[] = [
    {
      key: "state",
      label: "状态",
      width: "120px",
      render: (row) => <StatusBadge tone={STEP_TONE[row.state] ?? "mute"} label={row.state} dot />,
    },
    { key: "topic", label: "课题", render: (row) => row.topic || "—" },
    {
      key: "progress",
      label: "进度",
      width: "160px",
      render: (row) => (
        <ProgressBar
          value={row.stepCount ? (row.completedSteps / row.stepCount) * 100 : 0}
          showValue
        />
      ),
    },
    {
      key: "blocked",
      label: "阻塞/失败",
      width: "110px",
      align: "right",
      render: (row) => `${row.blockedSteps}/${row.failedSteps}`,
    },
    { key: "createdAt", label: "时间", width: "180px" },
  ];

  const active = result ?? null;

  return (
    <>
      <PageHeader
        icon="research"
        title="科研闭环工作台"
        subtitle="自然语言课题 → 检索 → 证据 → 写作 → 质量门禁 → 交付"
        actions={
          <Button size="sm" icon="play" variant="primary" disabled={!projectId || busy} onClick={() => void start()}>
            {busy ? "执行中…" : "启动闭环"}
          </Button>
        }
      />
      <PageBody>
        <LiveGuard
          live={Boolean(live)}
          title="需要本地运行时"
          message="科研闭环由本机侧车编排，当前宿主没有可用运行时。"
        />

        <DataCard title="闭环参数" icon="settings" subtitle="每一步都会落库，失败可断点恢复">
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
            <Field label="研究课题">
              <Input value={topic} onChange={(event) => setTopic(event.target.value)} placeholder="如：多模态检索增强生成" />
            </Field>
            <Field label="论文标识">
              <Input value={paperRef} onChange={(event) => setPaperRef(event.target.value)} placeholder="paper-..." />
            </Field>
            <Field label="导出格式">
              <Select
                value={format}
                onChange={(event) => setFormat(event.target.value === "pdf" ? "pdf" : "docx")}
                options={[
                  { value: "docx", label: "DOCX" },
                  { value: "pdf", label: "PDF" },
                ]}
              />
            </Field>
          </div>
          {projects.error ? <p className="rf-form-error">{projects.error}</p> : null}
        </DataCard>

        <div className="rf-spacer-md" />

        <SectionTitle title="本次运行" />
        {busy ? (
          <LoadingState label="执行科研闭环…" />
        ) : !active ? (
          <EmptyState icon="research" title="暂无闭环运行" message="选择项目并启动闭环。" />
        ) : (
          <>
            <PageGrid cols={4}>
              <StatCard label="运行状态" value={active.run.state} icon="research" tone={STEP_TONE[active.run.state] ?? "mute"} />
              <StatCard label="完成步骤" value={`${active.run.completedSteps}/${active.run.stepCount}`} icon="check" />
              <StatCard label="阻塞步骤" value={active.run.blockedSteps} icon="alert" tone={active.run.blockedSteps ? "warn" : "ok"} />
              <StatCard label="失败步骤" value={active.run.failedSteps} icon="alert" tone={active.run.failedSteps ? "bad" : "ok"} />
            </PageGrid>

            <div className="rf-spacer-sm" />

            <DataCard
              title="步骤明细"
              icon="workflow"
              subtitle={`run ${active.run.runId}`}
              actions={
                active.run.blockedSteps || active.run.failedSteps ? (
                  <Button size="sm" icon="refresh" disabled={busy} onClick={() => void resume(active.run.runId)}>
                    断点恢复
                  </Button>
                ) : null
              }
            >
              <Table
                columns={stepColumns}
                rows={[...active.steps].sort((a, b) => a.ordinal - b.ordinal)}
                rowKey={(row) => row.stepId}
                empty={<EmptyState icon="inbox" title="暂无步骤" />}
              />
            </DataCard>
          </>
        )}

        <div className="rf-spacer-md" />

        <SectionTitle title="历史运行" hint={runs.data ? `${runs.data.length} 条` : undefined} />
        <DataCard title="科研闭环历史" icon="list">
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
                  .researchLoopRun(projectId, row.runId)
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
