import { useState } from "react";

import type { ProjectInfo, ThesisQualityGateRun } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, PageGrid, StatCard, SectionTitle, LiveGuard } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge, Table, type TableColumn } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";

const VERDICT_TONE: Record<string, "ok" | "warn" | "bad"> = {
  PASS: "ok",
  NEEDS_REVISION: "warn",
  BLOCKED: "bad",
};

export default function QualityGate() {
  const { live, notify } = useWorkbench();
  const [projectId, setProjectId] = useState("");
  const [paperRef, setPaperRef] = useState("");
  const [minScore, setMinScore] = useState("");
  const [requireVerified, setRequireVerified] = useState("true");
  const [running, setRunning] = useState(false);
  const [lastRun, setLastRun] = useState<ThesisQualityGateRun | null>(null);

  const projects = useAsync(
    () => (live ? live.searchProjects("") : Promise.resolve<ProjectInfo[]>([])),
    [Boolean(live)],
  );

  const runs = useAsync(
    () =>
      projectId && live
        ? live.thesisQualityGateRuns(projectId, 25)
        : Promise.resolve<ThesisQualityGateRun[]>([]),
    [projectId, Boolean(live)],
  );

  const runGate = async () => {
    if (!live || !projectId) return;
    const score = minScore.trim() ? Number(minScore) : NaN;
    if (!Number.isFinite(score) && minScore.trim() !== "") {
      notify({ tone: "bad", title: "参数无效", message: "最低质量分必须是数字" });
      return;
    }
    if (Number.isFinite(score) && (score < 0 || score > 100)) {
      notify({ tone: "bad", title: "参数无效", message: "最低质量分必须在 0–100 之间" });
      return;
    }
    setRunning(true);
    try {
      const result = await live.thesisQualityGate(projectId, {
        paperRef: paperRef.trim() || undefined,
        requireVerifiedCitations: requireVerified === "true",
        minQualityScore: Number.isFinite(score) ? score : undefined,
      });
      setLastRun(result.gate);
      runs.reload();
      notify({
        tone: result.gate.verdict === "PASS" ? "ok" : "warn",
        title: `质量门禁：${result.gate.verdict}`,
        message: result.gate.reasons.map((reason) => reason.code).join(", ") || "无阻断原因",
      });
    } catch (cause) {
      notify({ tone: "bad", title: "质量门禁执行失败", message: live.errorMessage(cause) });
    } finally {
      setRunning(false);
    }
  };

  const runColumns: TableColumn<ThesisQualityGateRun>[] = [
    {
      key: "verdict",
      label: "结论",
      width: "140px",
      render: (row) => <StatusBadge tone={VERDICT_TONE[row.verdict] ?? "mute"} label={row.verdict} dot />,
    },
    { key: "paperRef", label: "论文", render: (row) => row.paperRef || "—" },
    {
      key: "reasons",
      label: "原因",
      render: (row) => row.reasons.map((reason) => reason.code).join(", ") || "—",
    },
    { key: "createdAt", label: "时间", width: "180px" },
  ];

  const active = lastRun ?? (runs.data && runs.data.length ? runs.data[0] : null);

  return (
    <>
      <PageHeader
        icon="shield"
        title="质量门禁"
        subtitle="引用核验 + 论点核验 + 质量评分 + 自动返工"
        actions={
          <Button size="sm" icon="play" variant="primary" disabled={!projectId || running} onClick={() => void runGate()}>
            {running ? "执行中…" : "运行门禁"}
          </Button>
        }
      />
      <PageBody>
        <LiveGuard
          live={Boolean(live)}
          title="需要本地运行时"
          message="质量门禁由本机侧车执行，当前宿主没有可用运行时。"
        />

        <DataCard title="门禁参数" icon="settings" subtitle="不满足条件时返回 NEEDS_REVISION，而不是伪造 PASS">
          <div className="rf-form-grid">
            <Field label="科研项目" required>
              <Select
                value={projectId}
                onChange={(event) => {
                  setProjectId(event.target.value);
                  setLastRun(null);
                }}
                options={(projects.data ?? []).map((item) => ({ value: item.id, label: item.name || item.id }))}
              />
            </Field>
            <Field label="论文标识" hint="留空使用默认论文">
              <Input value={paperRef} onChange={(event) => setPaperRef(event.target.value)} placeholder="paper-..." />
            </Field>
            <Field label="最低质量分" hint="0-100，留空不限制">
              <Input value={minScore} onChange={(event) => setMinScore(event.target.value)} placeholder="如 70" />
            </Field>
            <Field label="要求引用已核验">
              <Select
                value={requireVerified}
                onChange={(event) => setRequireVerified(event.target.value)}
                options={[
                  { value: "true", label: "是" },
                  { value: "false", label: "否" },
                ]}
              />
            </Field>
          </div>
          {projects.error ? <p className="rf-form-error">{projects.error}</p> : null}
        </DataCard>

        <div className="rf-spacer-md" />

        <SectionTitle title="最近一次门禁结果" />
        {running ? (
          <LoadingState label="执行质量门禁…" />
        ) : !active ? (
          <EmptyState icon="shield" title="暂无门禁记录" message="选择项目后运行质量门禁。" />
        ) : (
          <>
            <PageGrid cols={4}>
              <StatCard label="结论" value={active.verdict} icon="shield" tone={VERDICT_TONE[active.verdict] ?? "mute"} />
              <StatCard label="阻断原因" value={active.reasons.length} icon="alert" tone={active.reasons.length ? "warn" : "ok"} />
              <StatCard label="引用统计" value={Object.keys(active.citationSummary ?? {}).length} icon="literature" />
              <StatCard label="返工项" value={active.rework?.length ?? 0} icon="refresh" />
            </PageGrid>

            <div className="rf-spacer-sm" />

            <DataCard title="原因明细" icon="alert" subtitle={`run ${active.runId}`}>
              {active.reasons.length === 0 ? (
                <EmptyState icon="check" title="暂无阻断原因" message="所有检查项均通过。" />
              ) : (
                <ul className="rf-kv-list">
                  {active.reasons.map((reason, index) => (
                    <li key={`${reason.code}-${index}`}>
                      <span>{reason.code}</span>
                      <strong>{reason.detail}</strong>
                    </li>
                  ))}
                </ul>
              )}
            </DataCard>
          </>
        )}

        <div className="rf-spacer-md" />

        <SectionTitle title="历史记录" hint={runs.data ? `${runs.data.length} 条` : undefined} />
        <DataCard title="门禁运行历史" icon="list">
          {runs.loading ? (
            <LoadingState label="读取历史…" />
          ) : runs.error ? (
            <ErrorState message={runs.error} onRetry={runs.reload} />
          ) : (
            <Table
              columns={runColumns}
              rows={runs.data ?? []}
              rowKey={(row) => row.runId}
              onRowClick={(row) => setLastRun(row)}
              empty={<EmptyState icon="inbox" title="暂无历史" />}
            />
          )}
        </DataCard>
      </PageBody>
    </>
  );
}
