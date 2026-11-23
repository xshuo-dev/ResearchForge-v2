import { useState } from "react";

import type { Preview, ProjectFile, ProjectInfo } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { formatBytes, relativeTime } from "../../lib/format";
import { PageBody, PageHeader, LiveGuard, PageGrid } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Select } from "../ui/Form";
import PreviewOverlay from "../PreviewOverlay";

export default function Knowledge() {
  const { live, notify, navigate } = useWorkbench();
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
      notify({ tone: "bad", title: "无法读取文件", message: live.errorMessage(cause) });
    } finally {
      setPreviewLoading(false);
    }
  };

  return (
    <>
      <PageHeader icon="knowledge" title="知识库" subtitle="项目工作区文件与文献知识沉淀" />
      <PageBody>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="知识库读写依赖本机侧车进程，当前宿主没有可用运行时。" />
        {live ? (
          <div className="rf-writing">
            <DataCard title="工作区" icon="knowledge" subtitle="选择项目以浏览其文件">
              <Field label="项目" required>
                <Select
                  value={projectId}
                  onChange={(event) => { setProjectId(event.target.value); setPreview(null); }}
                  options={(projects.data ?? []).map((project) => ({ value: project.id, label: project.name }))}
                />
              </Field>
              {selected ? <p className="rf-hint">项目根目录：<code>{selected.root}</code></p> : null}
            </DataCard>

            <DataCard title="文件" icon="folder" subtitle={selected ? selected.name : "尚未选择项目"}>
              {!projectId ? (
                <EmptyState icon="folder" title="选择一个项目" message="从工作区下拉中选择项目以浏览文件。" />
              ) : files.loading ? (
                <LoadingState label="读取文件…" />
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
                <EmptyState icon="folder" title="空目录" message="该项目还没有文件。" />
              )}
            </DataCard>

            <PageGrid cols={2}>
              <DataCard title="文献沉淀" icon="literature" subtitle="项目中的参考文献与主张">
                <p className="rf-hint">文献检索与主张管理在“文献”和“证据”页面完成，这里汇总项目内的知识沉淀。</p>
                <ul className="rf-kv-list">
                  <li><span>文献来源</span><strong>{selected ? "见文献页" : "—"}</strong></li>
                  <li><span>事实主张</span><strong>见证据页</strong></li>
                  <li><span>人工批注</span><strong>见证据页</strong></li>
                </ul>
                <div className="rf-card-foot">
                  <Button size="sm" icon="literature" onClick={() => navigate("/literature")}>前往文献</Button>
                </div>
              </DataCard>

              <DataCard title="文件统计" icon="chart" subtitle="按体积排序">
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
                  <EmptyState icon="chart" title="暂无统计" message="选择项目后显示文件体积分布。" />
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
