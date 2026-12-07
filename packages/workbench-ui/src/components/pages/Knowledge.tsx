import { useState } from "react";

import type { Preview, ProjectFile, ProjectInfo } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { useAsync } from "../../lib/useAsync";
import { formatBytes, useRelativeTime } from "../../lib/format";
import { PageBody, PageHeader, LiveGuard, PageGrid } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Select } from "../ui/Form";
import PreviewOverlay from "../PreviewOverlay";

export default function Knowledge() {
  const { live, notify, navigate } = useWorkbench();
  const t = useT();
  const relativeTime = useRelativeTime();
  const [projectId, setProjectId] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewPath, setPreviewPath] = useState("");
  const [previewLoading, setPreviewLoading] = useState(false);

  const projects = useAsync(() => (live ? live.listProjects() : Promise.resolve<ProjectInfo[]>([])), [Boolean(live)]);
  const files = useAsync(
    () => (projectId && live ? live.listProjectFiles(projectId) : Promise.resolve<ProjectFile[]>([])),
    [projectId, Boolean(live)],
  );

  const selected = projects.data?.find((project) => project.id === projectId) ?? null;

  const openFile = async (rel: string) => {
    if (!live || !projectId) return;
    setPreviewPath(rel);
    setPreview(null);
    setPreviewLoading(true);
    try {
      setPreview(await live.readProjectFile(projectId, rel));
    } catch (cause) {
      setPreview(null);
      notify({ tone: "bad", title: t("kn.readFailed"), message: live.errorMessage(cause) });
    } finally {
      setPreviewLoading(false);
    }
  };

  return (
    <>
      <PageHeader icon="knowledge" title={t("kn.title")} subtitle={t("kn.subtitle")} />
      <PageBody>
        <LiveGuard live={Boolean(live)} title={t("kn.needRuntime")} message={t("kn.needRuntimeMsg")} />
        {live ? (
          <div className="rf-writing">
            <DataCard title={t("kn.workspace")} icon="knowledge" subtitle={t("kn.workspaceSub")}>
              <Field label={t("kn.project")} required>
                <Select
                  value={projectId}
                  onChange={(event) => { setProjectId(event.target.value); setPreview(null); }}
                  options={(projects.data ?? []).map((project) => ({ value: project.id, label: project.name }))}
                />
              </Field>
              {selected ? <p className="rf-hint">{t("kn.rootOf")}<code>{selected.root}</code></p> : null}
            </DataCard>

            <DataCard title={t("kn.files")} icon="folder" subtitle={selected ? selected.name : t("kn.noProject")}>
              {!projectId ? (
                <EmptyState icon="folder" title={t("kn.pickProject")} message={t("kn.pickProjectMsg")} />
              ) : files.loading ? (
                <LoadingState label={t("kn.loadingFiles")} />
              ) : files.error ? (
                <ErrorState message={files.error} onRetry={files.reload} />
              ) : files.data && files.data.length ? (
                <ul className="rf-file-list">
                  {files.data.map((file) => (
                    <li key={file.path}>
                      <button className="rf-file-row" onClick={() => void openFile(file.path)}>
                        <span className="rf-file-name">{file.path}</span>
                        <span className="rf-file-bytes">
                          {formatBytes(file.bytes)}
                          {file.modifiedMs ? ` · ${relativeTime(file.modifiedMs)}` : ""}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState icon="folder" title={t("kn.noFiles")} message={t("kn.noFilesMsg")} />
              )}
            </DataCard>

            <PageGrid cols={2}>
              <DataCard title={t("kn.entries")} icon="literature" subtitle={t("kn.entriesSub")}>
                <p className="rf-hint">{t("kn.entriesHint")}</p>
                <ul className="rf-kv-list">
                  <li><span>{t("kn.literature")}</span><Button size="sm" onClick={() => navigate("/literature")}>{t("kn.goLiterature")}</Button></li>
                  <li><span>{t("kn.claims")}</span><Button size="sm" onClick={() => navigate("/evidence")}>{t("kn.goEvidence")}</Button></li>
                  <li><span>{t("kn.annotations")}</span><Button size="sm" onClick={() => navigate("/evidence")}>{t("kn.goEvidence")}</Button></li>
                </ul>
              </DataCard>

              <DataCard title={t("kn.stats")} icon="chart" subtitle={t("kn.statsSub")}>
                {files.data && files.data.length ? (
                  <ul className="rf-kv-list">
                    {[...files.data].sort((a, b) => b.bytes - a.bytes).slice(0, 8).map((file) => (
                      <li key={file.path}>
                        <span>{file.path}</span>
                        <strong>{formatBytes(file.bytes)}</strong>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="chart" title={t("kn.noStats")} message={t("kn.noStatsMsg")} />
                )}
              </DataCard>
            </PageGrid>
          </div>
        ) : null}
      </PageBody>

      {(preview || previewLoading) && (
        <PreviewOverlay
          preview={preview}
          path={previewPath}
          loading={previewLoading}
          onClose={() => { setPreview(null); setPreviewPath(""); }}
        />
      )}
    </>
  );
}
