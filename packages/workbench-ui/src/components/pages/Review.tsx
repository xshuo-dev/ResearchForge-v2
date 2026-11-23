import { useState } from "react";

import type { Approval, ResearchRun } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { formatClock } from "../../lib/format";
import { PageBody, PageHeader, LiveGuard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input } from "../ui/Form";

/** Turn a free-form approval detail into a short human summary. */
function detailText(item: Approval): string {
  const detail = (item.detail ?? {}) as Record<string, unknown>;
  for (const key of ["path", "rel", "to", "message", "action"]) {
    const value = detail[key];
    if (typeof value === "string" && value.trim()) return value;
  }
  return JSON.stringify(detail);
}

export default function Review() {
  const { live, notify } = useWorkbench();
  const [mode, setMode] = useState<"pending" | "all">("pending");
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState("");

  const approvals = useAsync(
    () => (live ? live.listApprovals(mode) : Promise.resolve<Approval[]>([])),
    [Boolean(live), mode],
  );
  const research = useAsync(
    () => (live ? live.listResearchRuns() : Promise.resolve<ResearchRun[]>([])),
    [Boolean(live)],
  );

  const decide = async (approvalId: string, decision: "approve" | "deny") => {
    if (!live) return;
    setBusy(approvalId);
    try {
      const result = await live.decideApproval(approvalId, decision, note.trim() || undefined);
      notify({
        tone: decision === "approve" ? "ok" : "warn",
        title: decision === "approve" ? "已批准" : "已拒绝",
        message: result.applied ? "变更已生效" : result.reason ?? "已记录",
      });
      setNote("");
      approvals.reload();
    } catch (cause) {
      notify({ tone: "bad", title: "操作失败", message: live.errorMessage(cause) });
    } finally {
      setBusy(null);
    }
  };

  const resume = async (run: ResearchRun, decision: "approve" | "reject") => {
    if (!live) return;
    setBusy(run.runId);
    try {
      await live.resumeResearchRun(run.runId, decision);
      notify({
        tone: decision === "approve" ? "ok" : "warn",
        title: decision === "approve" ? "已批准，流程继续" : "已拒绝，报告不写出",
      });
      research.reload();
    } catch (cause) {
      notify({ tone: "bad", title: "操作失败", message: live.errorMessage(cause) });
    } finally {
      setBusy(null);
    }
  };

  const waiting = research.data?.filter((run) => run.waiting) ?? [];

  return (
    <>
      <PageHeader icon="review" title="审核" subtitle="待决的人工审批与科研流程审核点" />
      <PageBody>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="审批与科研审核依赖本机侧车进程，当前宿主没有可用运行时。" />
        {live ? (
          <>
            <div className="rf-writing">
              <DataCard
                title="人工审批"
                subtitle="文件写入、删除与工具调用等待人工确认"
                icon="review"
                actions={
                  <select className="rf-select" value={mode} onChange={(event) => { setMode(event.target.value as "pending" | "all"); approvals.reload(); }}>
                    <option value="pending">仅待决</option>
                    <option value="all">全部</option>
                  </select>
                }
              >
                <Field label="审批备注" hint="批准或拒绝时会一并记录，便于审计追溯。">
                  <Input value={note} onChange={(event) => setNote(event.target.value)} placeholder="例如：已核对目标路径，允许写入" />
                </Field>
                {approvals.loading ? (
                  <LoadingState label="读取审批…" />
                ) : approvals.error ? (
                  <ErrorState message={approvals.error} onRetry={approvals.reload} />
                ) : approvals.data && approvals.data.length ? (
                  <ul className="rf-review-list">
                    {approvals.data.map((item) => (
                      <li key={item.approvalId} className="rf-review-item">
                        <div className="rf-review-main">
                          <StatusBadge tone={item.decision === "pending" ? "warn" : item.decision === "approved" ? "ok" : "bad"} label={item.decision} dot />
                          <span className="rf-review-title">{detailText(item)}</span>
                          <span className="rf-review-meta">{item.kind} · {formatClock(item.requestedAt)}</span>
                        </div>
                        <div className="rf-review-actions">
                          <Button size="sm" icon="check" onClick={() => void decide(item.approvalId, "approve")} loading={busy === item.approvalId}>批准</Button>
                          <Button size="sm" variant="danger" icon="close" onClick={() => void decide(item.approvalId, "deny")} loading={busy === item.approvalId}>拒绝</Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="check" title="没有待决审批" message="当前没有需要人工确认的文件或工具操作。" />
                )}
              </DataCard>

              <DataCard title="科研审核点" subtitle="需要人工决策才能继续的科研流程" icon="research">
                {research.loading ? (
                  <LoadingState label="读取科研运行…" />
                ) : research.error ? (
                  <ErrorState message={research.error} onRetry={research.reload} />
                ) : waiting.length ? (
                  <ul className="rf-review-list">
                    {waiting.map((run) => (
                      <li key={run.runId} className="rf-review-item">
                        <div className="rf-review-main">
                          <StatusBadge tone="warn" label="等待审核" dot />
                          <span className="rf-review-title">{run.runId}</span>
                          <span className="rf-review-meta">{run.reportPath}</span>
                          {run.request ? <p className="rf-review-question">{run.request.question}</p> : null}
                        </div>
                        <div className="rf-review-actions">
                          <Button size="sm" icon="check" onClick={() => void resume(run, "approve")} loading={busy === run.runId}>批准</Button>
                          <Button size="sm" variant="danger" icon="close" onClick={() => void resume(run, "reject")} loading={busy === run.runId}>拒绝</Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="research" title="没有等待审核的流程" message="科研流程会在此列出需要人工决策的审核点。" />
                )}
              </DataCard>
            </div>

            <div style={{ height: 18 }} />
            <SectionTitle title="已决审批" hint="本次会话内的审批记录" />
            <DataCard title="决策历史" icon="clock">
              {approvals.data && approvals.data.length ? (
                <ul className="rf-kv-list">
                  {approvals.data.slice().reverse().map((item) => (
                    <li key={item.approvalId}>
                      <span>{detailText(item)}</span>
                      <strong>{item.decision} · {formatClock(item.requestedAt)}</strong>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState icon="clock" title="暂无记录" message="审批决策会在此留痕。" />
              )}
            </DataCard>
          </>
        ) : null}
      </PageBody>
    </>
  );
}
