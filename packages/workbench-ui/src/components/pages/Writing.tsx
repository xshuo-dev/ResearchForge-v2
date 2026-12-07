import { useEffect, useState } from "react";

import type { ThesisWritingResult, ThesisWorkspace } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { useAsync } from "../../lib/useAsync";
import { setQueryParam, useQueryParam } from "../../lib/router";
import { PageBody, PageHeader, LiveGuard } from "./Page";
import { DataCard, EmptyState, ErrorState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Select } from "../ui/Form";
import { Tabs } from "../ui/Nav";

const MODES = [
  { value: "draft", label: "writing.modeDraft" },
  { value: "rewrite", label: "writing.modeRewrite" },
  { value: "expand", label: "writing.modeExpand" },
  { value: "polish", label: "writing.modePolish" },
];

export default function Writing() {
  const { live, notify, navigate } = useWorkbench();
  const t = useT();
  const seededProject = useQueryParam("project");
  const [projectId, setProjectId] = useState(seededProject);
  const [chapterId, setChapterId] = useState("");
  const [mode, setMode] = useState("draft");
  const [requirement, setRequirement] = useState("");
  const [tab, setTab] = useState("compose");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ThesisWritingResult | null>(null);

  // Keep the URL shareable: selecting a project is reflected in ?project=.
  useEffect(() => setQueryParam("project", projectId), [projectId]);

  const projects = useAsync(() => (live ? live.listProjects() : Promise.resolve([])), [Boolean(live)]);
  const thesis = useAsync(
    () => (projectId && live ? live.loadThesis(projectId) : Promise.resolve<ThesisWorkspace | null>(null)),
    [projectId, Boolean(live)],
  );

  useEffect(() => {
    if (thesis.data?.chapters.length && !chapterId) setChapterId(thesis.data.chapters[0].chapterId);
  }, [thesis.data, chapterId]);

  const chapters = thesis.data?.chapters ?? [];

  const run = async (save: boolean) => {
    if (!live || !projectId || !chapterId || !requirement.trim()) return;
    setBusy(true);
    setResult(null);
    try {
      const output = await live.thesisWriteChapter(projectId, chapterId, {
        requirement: requirement.trim(),
        mode: mode as "draft" | "rewrite" | "expand" | "polish",
        useLiterature: true,
        save,
      });
      setResult(output);
      setTab("result");
      if (save) {
        thesis.reload();
        notify({ tone: "ok", title: t("writing.savedToChapter"), message: `${t("writing.version")} ${output.version ?? "—"}` });
      } else {
        notify({ tone: "info", title: t("writing.generated"), message: `${output.totalTokens} tokens · ${output.elapsedMs}ms` });
      }
    } catch (cause) {
      notify({ tone: "bad", title: t("writing.failed"), message: live.errorMessage(cause) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader icon="writing" title={t("writing.title")} subtitle={t("writing.subtitle")} />
      <PageBody>
        <LiveGuard live={Boolean(live)} title={t("writing.needRuntime")} message={t("writing.needRuntimeMsg")} />
        {live ? (
          <div className="rf-writing">
            <DataCard title={t("writing.configTitle")} icon="writing" subtitle={t("writing.configSub")}>
              <div className="rf-field-row">
                <Field label={t("writing.project")} required>
                  <Select
                    value={projectId}
                    onChange={(event) => {
                      setProjectId(event.target.value);
                      setChapterId("");
                      setResult(null);
                    }}
                    options={(projects.data ?? []).map((project) => ({ value: project.id, label: project.name }))}
                  />
                </Field>
                <Field label={t("writing.chapter")} required>
                  <Select
                    value={chapterId}
                    onChange={(event) => {
                      setChapterId(event.target.value);
                      setResult(null);
                    }}
                    options={chapters.map((chapter) => ({ value: chapter.chapterId, label: chapter.title }))}
                  />
                </Field>
              </div>
              <Field label={t("writing.mode")} required>
                <Select value={mode} onChange={(event) => setMode(event.target.value)} options={MODES.map((m) => ({ value: m.value, label: t(m.label as string) }))} />
              </Field>
              <Field label={t("writing.requirement")} required hint={t("writing.requirementHint")}>
                <textarea
                  className="rf-textarea"
                  rows={4}
                  value={requirement}
                  onChange={(event) => setRequirement(event.target.value)}
                  placeholder={t("writing.requirementPh")}
                />
              </Field>
              <div className="rf-form-actions">
                <Button icon="spark" onClick={() => void run(false)} disabled={busy || !projectId || !chapterId || !requirement.trim()}>{t("writing.preview")}</Button>
                <Button variant="primary" icon="save" onClick={() => void run(true)} disabled={busy || !projectId || !chapterId || !requirement.trim()} loading={busy}>{t("writing.applySave")}</Button>
              </div>
            </DataCard>

            <DataCard
              title={t("writing.outputTitle")}
              icon="eye"
              subtitle={t("writing.outputSub")}
              actions={
                <Tabs
                  items={[
                    { id: "compose", label: t("writing.tabCompose") },
                    { id: "result", label: t("writing.tabResult") },
                  ]}
                  value={tab}
                  onChange={setTab}
                />
              }
            >
              {tab === "compose" ? (
                <>
                  {projects.error && <ErrorState message={projects.error} onRetry={projects.reload} />}
                  {thesis.error && <ErrorState message={thesis.error} onRetry={thesis.reload} />}
                  {projectId && !thesis.loading && chapters.length === 0 ? (
                    <EmptyState
                      icon="thesis"
                      title={t("writing.noChapters")}
                      message={t("writing.noChaptersMsg")}
                      action={<Button icon="thesis" onClick={() => navigate(`/thesis?project=${projectId}`)}>{t("writing.openThesis")}</Button>}
                    />
                  ) : (
                    <p className="rf-hint">{t("writing.composeHint")}</p>
                  )}}
                </>
              ) : !result ? (
                <EmptyState icon="writing" title={t("writing.noOutput")} message={t("writing.noOutputMsg")} />
              ) : (
                <>
                  <div className="rf-result-meta">
                    <StatusBadge tone="info" label={result.mode} dot />
                    <span>{result.provider} · {result.model}</span>
                    <span>{result.totalTokens} tokens</span>
                    {result.saved ? <StatusBadge tone="ok" label={t("writing.saved")} /> : <StatusBadge tone="warn" label={t("writing.unsaved")} />}}
                  </div>
                  <pre className="rf-result-text">{result.text}</pre>
                </>
              )}
            </DataCard>
          </div>
        ) : null}
      </PageBody>
    </>
  );
}



