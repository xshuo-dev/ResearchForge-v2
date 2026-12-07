import { useState } from "react";

import type { ProjectInfo, ThesisQualityGateRun } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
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
  const t = useT();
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
      notify({ tone: "bad", title: t("qg.invalidParam"), message: t("qg.invalidScore") });
      return;
    }
    if (Number.isFinite(score) && (score < 0 || score > 100)) {
      notify({ tone: "bad", title: t("qg.invalidParam"), message: t("qg.invalidRange") });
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
        title: t("qg.gateResult", { verdict: result.gate.verdict }),
        message: result.gate.reasons.map((reason) => reason.code).join(", ") || t("qg.noReasons"),
      });
    } catch (cause) {
      notify({ tone: "bad", title: t("qg.gateFailed"), message: live.errorMessage(cause) });
    } finally {
      setRunning(false);
    }
  };

  const runColumns: TableColumn<ThesisQualityGateRun>[] = [
    {
      key: "verdict",
      label: t("qg.verdictCol"),
      width: "140px",
      render: (row) => <StatusBadge tone={VERDICT_TONE[row.verdict] ?? "mute"} label={row.verdict} dot />,
    },
    { key: "paperRef", label: t("qg.paperCol"), render: (row) => row.paperRef || "—" },
    {
      key: "reasons",
      label: t("qg.reasonCol"),
      render: (row) => row.reasons.map((reason) => reason.code).join(", ") || "—",
    },
    { key: "createdAt", label: t("qg.timeCol"), width: "180px" },
  ];

  const active = lastRun ?? (runs.data && runs.data.length ? runs.data[0] : null);

  return (
    <>
      <PageHeader
        icon="shield"
        title={t("qg.title")}
        subtitle={t("qg.subtitle")}
        actions={
          <Button size="sm" icon="play" variant="primary" disabled={!projectId || running} loading={running} onClick={() => void runGate()}>
            {running ? t("qg.running") : t("qg.runGate")}
          </Button>
        }
      />
      <PageBody>
        <LiveGuard
          live={Boolean(live)}
          title={t("qg.needRuntime")}
          message={t("qg.needRuntimeMsg")}
        />

        <DataCard title={t("qg.paramsTitle")} icon="settings" subtitle={t("qg.paramsSub")}>
          <div className="rf-form-grid">
            <Field label={t("qg.project")} required>
              <Select
                value={projectId}
                onChange={(event) => {
                  setProjectId(event.target.value);
                  setLastRun(null);
                }}
                options={(projects.data ?? []).map((item) => ({ value: item.id, label: item.name || item.id }))}
              />
            </Field>
            <Field label={t("qg.paperRef")} hint={t("qg.paperRefHint")}>
              <Input value={paperRef} onChange={(event) => setPaperRef(event.target.value)} placeholder="paper-..." />
            </Field>
            <Field label={t("qg.minScore")} hint={t("qg.minScoreHint")}>
              <Input value={minScore} onChange={(event) => setMinScore(event.target.value)} placeholder={t("qg.minScorePh")} />
            </Field>
            <Field label={t("qg.requireVerified")}>
              <Select
                value={requireVerified}
                onChange={(event) => setRequireVerified(event.target.value)}
                options={[
                  { value: "true", label: t("qg.yes") },
                  { value: "false", label: t("qg.no") },
                ]}
              />
            </Field>
          </div>
          {projects.error ? <p className="rf-form-error">{projects.error}</p> : null}
        </DataCard>

        <div className="rf-spacer-md" />

        <SectionTitle title={t("qg.lastResult")} />
        {running ? (
          <LoadingState label={t("qg.runningGate")} />
        ) : !active ? (
          <EmptyState icon="shield" title={t("qg.noRecord")} message={t("qg.noRecordMsg")} />
        ) : (
          <>
            <PageGrid cols={4}>
              <StatCard label={t("qg.verdict")} value={active.verdict} icon="shield" tone={VERDICT_TONE[active.verdict] ?? "mute"} />
              <StatCard label={t("qg.blocking")} value={active.reasons.length} icon="alert" tone={active.reasons.length ? "warn" : "ok"} />
              <StatCard label={t("qg.citationStats")} value={Object.keys(active.citationSummary ?? {}).length} icon="literature" />
              <StatCard label={t("qg.rework")} value={active.rework?.length ?? 0} icon="refresh" />
            </PageGrid>

            <div className="rf-spacer-sm" />

            <DataCard title={t("qg.noBlocking")} icon="alert" subtitle={t("qg.runOf", { id: active.runId })}>
              {active.reasons.length === 0 ? (
                <EmptyState icon="check" title={t("qg.noBlocking")} message={t("qg.noBlockingMsg")} />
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

        <SectionTitle title={t("qg.history")} hint={runs.data ? t("qg.historyHint", { n: runs.data.length }) : undefined} />
        <DataCard title={t("qg.historyTitle")} icon="list">
          {runs.loading ? (
            <LoadingState label={t("qg.loadingHistory")} />
          ) : runs.error ? (
            <ErrorState message={runs.error} onRetry={runs.reload} />
          ) : (
            <Table
              columns={runColumns}
              rows={runs.data ?? []}
              rowKey={(row) => row.runId}
              onRowClick={(row) => setLastRun(row)}
              empty={<EmptyState icon="inbox" title={t("qg.noHistory")} />}
            />
          )}
        </DataCard>
      </PageBody>
    </>
  );
}
