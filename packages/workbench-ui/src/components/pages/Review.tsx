import { useState } from "react";

import type { Approval, ResearchRun } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { useAsync } from "../../lib/useAsync";
import { formatClock } from "../../lib/format";
import { PageBody, PageHeader, LiveGuard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Input } from "../ui/Form";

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
  const t = useT();
  const [mode, setMode] = useState<"pending" | "all">("pending");
  const [busy, setBusy] = useState<string | null>(null);
  // One draft note per approval: writing a note on one item never bleeds into
  // another item's decision.
  const [notes, setNotes] = useState<Record<string, string>>({});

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
      const result = await live.decideApproval(approvalId, decision, (notes[approvalId] ?? "").trim() || undefined);
      notify({
        tone: decision === "approve" ? "ok" : "warn",
        title: decision === "approve" ? t("review.approved") : t("review.denied"),
        message: result.applied ? t("review.applied") : result.reason ?? t("review.recorded"),
      });
      setNotes((previous) => {
        const next = { ...previous };
        delete next[approvalId];
        return next;
      });
      approvals.reload();
    } catch (cause) {
      notify({ tone: "bad", title: t("review.opFailed"), message: live.errorMessage(cause) });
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
        title: decision === "approve" ? t("review.approvedFlow") : t("review.rejectedFlow"),
      });
      research.reload();
    } catch (cause) {
      notify({ tone: "bad", title: t("review.opFailed"), message: live.errorMessage(cause) });
    } finally {
      setBusy(null);
    }
  };

  const waiting = research.data?.filter((run) => run.waiting) ?? [];

  return (
    <>
      <PageHeader icon="review" title={t("review.title")} subtitle={t("review.subtitle")} />
      <PageBody>
        <LiveGuard live={Boolean(live)} title={t("review.needRuntime")} message={t("review.needRuntimeMsg")} />
        {live ? (
          <>
            <div className="rf-writing">
              <DataCard
                title={t("review.humanTitle")}
                subtitle={t("review.humanSub")}
                icon="review"
                actions={
                  <select className="rf-select" value={mode} onChange={(event) => { setMode(event.target.value as "pending" | "all"); approvals.reload(); }}>
                    <option value="pending">{t("review.onlyPending")}</option>
                    <option value="all">{t("review.all")}</option>
                  </select>
                }
              >
                {approvals.loading ? (
                  <LoadingState label={t("review.loadingApprovals")} />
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
                          <Input
                            value={notes[item.approvalId] ?? ""}
                            onChange={(event) =>
                              setNotes((previous) => ({ ...previous, [item.approvalId]: event.target.value }))
                            }
                            placeholder={t("review.notePh")}
                          />
                          <Button size="sm" icon="check" onClick={() => void decide(item.approvalId, "approve")} loading={busy === item.approvalId}>{t("review.approve")}</Button>
                          <Button size="sm" variant="danger" icon="close" onClick={() => void decide(item.approvalId, "deny")} loading={busy === item.approvalId}>{t("review.deny")}</Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="check" title={t("review.noPending")} message={t("review.noPendingMsg")} />
                )}
              </DataCard>

              <DataCard title={t("review.researchTitle")} subtitle={t("review.researchSub")} icon="research">
                {research.loading ? (
                  <LoadingState label={t("review.loadingResearch")} />
                ) : research.error ? (
                  <ErrorState message={research.error} onRetry={research.reload} />
                ) : waiting.length ? (
                  <ul className="rf-review-list">
                    {waiting.map((run) => (
                      <li key={run.runId} className="rf-review-item">
                        <div className="rf-review-main">
                          <StatusBadge tone="warn" label={t("review.waiting")} dot />
                          <span className="rf-review-title">{run.runId}</span>
                          <span className="rf-review-meta">{run.reportPath}</span>
                          {run.request ? <p className="rf-review-question">{run.request.question}</p> : null}
                        </div>
                        <div className="rf-review-actions">
                          <Button size="sm" icon="check" onClick={() => void resume(run, "approve")} loading={busy === run.runId}>{t("review.approve")}</Button>
                          <Button size="sm" variant="danger" icon="close" onClick={() => void resume(run, "reject")} loading={busy === run.runId}>{t("review.deny")}</Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="research" title={t("review.noWaiting")} message={t("review.noWaitingMsg")} />
                )}
              </DataCard>
            </div>

            <div className="rf-spacer-md" />
            <SectionTitle title={t("review.decidedTitle")} hint={t("review.decidedHint")} />
            <DataCard title={t("review.history")} icon="clock">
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
                <EmptyState icon="clock" title={t("review.noHistory")} message={t("review.noHistoryMsg")} />
              )}
            </DataCard>
          </>
        ) : null}
      </PageBody>
    </>
  );
}
