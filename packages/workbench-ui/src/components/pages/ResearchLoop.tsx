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
import { useT, tStatic } from "../../lib/i18n";

const STEP_TONE: Record<string, "ok" | "warn" | "bad" | "mute" | "info"> = {
  completed: "ok",
  running: "info",
  blocked: "warn",
  failed: "bad",
  pending: "mute",
  skipped: "mute",
};

/** Escape a string for LaTeX body text (ctex/UTF-8 friendly). */
function texEscape(value: string): string {
  return value
    .replace(/\\/g, "\\textbackslash{}")
    .replace(/[{}]/g, (ch) => `\\${ch}`)
    .replace(/[$_&%#]/g, (ch) => `\\${ch}`);
}

/** Escape a string for a BibTeX field value. */
function bibtexEscape(value: string): string {
  return value.replace(/["{}]/g, (ch) => `\\${ch}`);
}

/** Build a minimal compilable LaTeX article from a finished loop run. */
function latexFromRun(run: ResearchLoopRun, steps: ResearchLoopStep[]): string {
  const title = run.topic.trim() || run.paperRef.trim() || "Research Report";
  const done = steps.filter((step) => step.state === "completed");
  const body = done.length
    ? done
        .map(
          (step) =>
            `\\section{${texEscape(step.name)}}\n\nTODO: ${texEscape(tStatic("loop.texPlaceholder", { name: step.name }))}\n`,
        )
        .join("\n")
    : "\\section{Results}\n\nNo completed steps yet.\n";
  return [
    "\\documentclass[12pt]{article}",
    "\\usepackage[UTF8]{ctex}",
    "\\usepackage{graphicx}",
    `\\title{${texEscape(title)}}`,
    "\\author{ResearchForge}",
    "\\date{\\today}",
    "\\begin{document}",
    "\\maketitle",
    "\\begin{abstract}",
    texEscape(
      tStatic("loop.texAbstract", { id: run.runId, done: run.completedSteps, total: run.stepCount, state: run.state }),
    ),
    "\\end{abstract}",
    body,
    "\\end{document}",
  ].join("\n");
}

/** Build a BibTeX entry from a loop run's paper reference / topic. */
function bibtexFromRun(run: ResearchLoopRun): string {
  const key =
    (run.paperRef || run.topic || "researchforge")
      .replace(/[^A-Za-z0-9]/g, "")
      .toLowerCase() || "researchforge";
  const title = run.topic.trim() || run.paperRef.trim() || "Untitled Research Report";
  return [
    `@article{${key},`,
    `  title     = {${bibtexEscape(title)}},`,
    "  author    = {ResearchForge},",
    "  journal   = {ResearchForge Research Loop},",
    `  year      = {${new Date().getFullYear()}},`,
    `  note      = {Run ${run.runId}},`,
    "}",
  ].join("\n");
}

export default function ResearchLoop() {
  const { live, notify } = useWorkbench();
  const t = useT();
  const [projectId, setProjectId] = useState("");
  const [topic, setTopic] = useState("");
  const [paperRef, setPaperRef] = useState("");
  const [format, setFormat] = useState<"docx" | "pdf">("docx");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ResearchLoopResult | null>(null);
  const [latexOut, setLatexOut] = useState<string | null>(null);
  const [bibtexOut, setBibtexOut] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);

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
        title: t("loop.loopDone", { state: next.run.state }),
        message: t("loop.stepsDone", { done: next.run.completedSteps, total: next.run.stepCount }),
      });
    } catch (cause) {
      notify({ tone: "bad", title: t("loop.executionFailed"), message: live.errorMessage(cause) });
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
      notify({ tone: "ok", title: t("loop.resumed"), message: t("loop.stepsDone", { done: next.run.completedSteps, total: next.run.stepCount }) });
    } catch (cause) {
      notify({ tone: "bad", title: t("loop.resumeFailed"), message: live.errorMessage(cause) });
    } finally {
      setBusy(false);
    }
  };

  const copyExport = async (kind: "latex" | "bibtex") => {
    const text = kind === "latex" ? latexOut : bibtexOut;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(kind);
      window.setTimeout(() => setCopied(null), 1600);
    } catch {
      notify({ tone: "warn", title: t("loop.copyFailed"), message: t("loop.copyFailedMsg") });
    }
  };

  const stepColumns: TableColumn<ResearchLoopStep>[] = [
    { key: "ordinal", label: "#", width: "56px", align: "right" },
    { key: "name", label: t("loop.step") },
    {
      key: "state",
      label: t("loop.state"),
      width: "110px",
      render: (row) => <StatusBadge tone={STEP_TONE[row.state] ?? "mute"} label={row.state} dot />,
    },
    {
      key: "detail",
      label: t("loop.detail"),
      render: (row) => {
        const entries = Object.entries(row.detail ?? {});
        if (!entries.length) return "—";
        return entries
          .slice(0, 3)
          .map(([key, value]) => `${key}=${typeof value === "object" ? JSON.stringify(value) : String(value)}`)
          .join(" · ");
      },
    },
    { key: "error", label: t("loop.error"), render: (row) => row.error || "—" },
  ];

  const runColumns: TableColumn<ResearchLoopRun>[] = [
    {
      key: "state",
      label: t("loop.stateCol"),
      width: "120px",
      render: (row) => <StatusBadge tone={STEP_TONE[row.state] ?? "mute"} label={row.state} dot />,
    },
    { key: "topic", label: t("loop.topic"), render: (row) => row.topic || "—" },
    {
      key: "progress",
      label: t("loop.progress"),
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
      label: t("loop.blockedFailed"),
      width: "110px",
      align: "right",
      render: (row) => `${row.blockedSteps}/${row.failedSteps}`,
    },
    { key: "createdAt", label: t("loop.time"), width: "180px" },
  ];

  const active = result ?? null;

  return (
    <>
      <PageHeader
        icon="research"
        title={t("loop.title")}
        subtitle={t("loop.subtitle")}
        actions={
          <Button size="sm" icon="play" variant="primary" disabled={!projectId || busy} loading={busy} onClick={() => void start()}>
            {busy ? t("loop.running") : t("loop.startLoop")}
          </Button>
        }
      />
      <PageBody>
        <LiveGuard
          live={Boolean(live)}
          title={t("loop.needLocalRuntime")}
          message={t("loop.needLocalRuntimeMsg")}
        />

        <DataCard title={t("loop.params")} icon="settings" subtitle={t("loop.paramsSub")}>
          <div className="rf-form-grid">
            <Field label={t("loop.project")} required>
              <Select
                value={projectId}
                onChange={(event) => {
                  setProjectId(event.target.value);
                  setResult(null);
                }}
                options={(projects.data ?? []).map((item) => ({ value: item.id, label: item.name || item.id }))}
              />
            </Field>
            <Field label={t("loop.topic")}>
              <Input value={topic} onChange={(event) => setTopic(event.target.value)} placeholder={t("loop.topicPlaceholder")} />
            </Field>
            <Field label={t("loop.paperRef")}>
              <Input value={paperRef} onChange={(event) => setPaperRef(event.target.value)} placeholder="paper-..." />
            </Field>
            <Field label={t("loop.exportFormat")}>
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

        <SectionTitle title={t("loop.currentRun")} />
        {busy ? (
          <LoadingState label={t("loop.executingLoop")} />
        ) : !active ? (
          <EmptyState icon="research" title={t("loop.noRunTitle")} message={t("loop.noRunMsg")} />
        ) : (
          <>
            <PageGrid cols={4}>
              <StatCard label={t("loop.runState")} value={active.run.state} icon="research" tone={STEP_TONE[active.run.state] ?? "mute"} />
              <StatCard label={t("loop.completedSteps")} value={`${active.run.completedSteps}/${active.run.stepCount}`} icon="check" />
              <StatCard label={t("loop.blockedSteps")} value={active.run.blockedSteps} icon="alert" tone={active.run.blockedSteps ? "warn" : "ok"} />
              <StatCard label={t("loop.failedSteps")} value={active.run.failedSteps} icon="alert" tone={active.run.failedSteps ? "bad" : "ok"} />
            </PageGrid>

            <div className="rf-spacer-sm" />

            <DataCard
              title={t("loop.stepDetail")}
              icon="workflow"
              subtitle={t("loop.run", { id: active.run.runId })}
              actions={
                active.run.blockedSteps || active.run.failedSteps ? (
                  <Button size="sm" icon="refresh" disabled={busy} onClick={() => void resume(active.run.runId)}>
                    {t("loop.resume")}
                  </Button>
                ) : null
              }
            >
              <Table
                columns={stepColumns}
                rows={[...active.steps].sort((a, b) => a.ordinal - b.ordinal)}
                rowKey={(row) => row.stepId}
                empty={<EmptyState icon="inbox" title={t("loop.noSteps")} />}
              />
            </DataCard>

            <div className="rf-spacer-md" />

            <DataCard
              title={t("loop.academicExport")}
              icon="save"
              subtitle={t("loop.exportSub")}
            >
              <div className="rf-export-actions">
                <Button
                  size="sm"
                  icon="save"
                  variant="primary"
                  onClick={() => setLatexOut(latexFromRun(active.run, active.steps))}
                >
                  {t("loop.genLatex")}
                </Button>
                <Button
                  size="sm"
                  icon="book"
                  onClick={() => setBibtexOut(bibtexFromRun(active.run))}
                >
                  {t("loop.genBibtex")}
                </Button>
                {latexOut ? (
                  <Button size="sm" icon="copy" onClick={() => void copyExport("latex")}>
                    {copied === "latex" ? t("loop.copied") : t("loop.copyLatex")}
                  </Button>
                ) : null}
                {bibtexOut ? (
                  <Button size="sm" icon="copy" onClick={() => void copyExport("bibtex")}>
                    {copied === "bibtex" ? t("loop.copied") : t("loop.copyBibtex")}
                  </Button>
                ) : null}
              </div>
              {latexOut ? (
                <pre className="rf-export-pre">{latexOut}</pre>
              ) : null}
              {bibtexOut ? (
                <pre className="rf-export-pre rf-export-pre--bib">{bibtexOut}</pre>
              ) : null}
              {!latexOut && !bibtexOut ? (
                <EmptyState
                  icon="save"
                  title={t("loop.noExportTitle")}
                  message={t("loop.noExportMsg")}
                />
              ) : null}
            </DataCard>
          </>
        )}

        <div className="rf-spacer-md" />

        <SectionTitle title={t("loop.historyRuns")} hint={runs.data ? t("loop.historyRunsHint", { count: runs.data.length }) : undefined} />

        <DataCard title={t("loop.historyTitle")} icon="list">
          {runs.loading ? (
            <LoadingState label={t("loop.readingHistory")} />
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
                    notify({ tone: "bad", title: t("loop.readRunFailed"), message: live.errorMessage(cause) }),
                  );
              }}
              empty={<EmptyState icon="inbox" title={t("loop.noHistory")} />}
            />
          )}
        </DataCard>
      </PageBody>
    </>
  );
}
