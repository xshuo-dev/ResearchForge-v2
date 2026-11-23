import { useState } from "react";

import type { ProjectFile, ProjectInfo, Preview } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { formatBytes } from "../../lib/format";
import { PageBody, PageHeader, PageGrid, LiveGuard } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input } from "../ui/Form";
import { Dialog } from "../ui/Overlay";
import PreviewOverlay from "../PreviewOverlay";

export default function Projects() {
  const { live, notify } = useWorkbench();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [newOpen, setNewOpen] = useState(false);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewPath, setPreviewPath] = useState("");
  const [previewLoading, setPreviewLoading] = useState(false);

  const projects = useAsync(() => (live ? live.listProjects() : Promise.resolve<ProjectInfo[]>([])), [Boolean(live)]);
  const files = useAsync(
    () => (selectedId && live ? live.listProjectFiles(selectedId) : Promise.resolve<ProjectFile[]>([])),
    [selectedId, Boolean(live)],
  );

  const selected = projects.data?.find((project) => project.id === selectedId) ?? null;

  const create = async () => {
    if (!live || !name.trim()) return;
    setCreating(true);
    try {
      const project = await live.createProject(name.trim());
      setName("");
      setNewOpen(false);
      setSelectedId(project.id);
      projects.reload();
      notify({ tone: "ok", title: "项目已创建", message: project.name });
    } catch (cause) {
      notify({ tone: "bad", title: "创建失败", message: live.errorMessage(cause) });
    } finally {
      setCreating(false);
    }
  };

  const openFile = async (rel: string) => {
    if (!live || !selectedId) return;
    setPreviewPath(rel);
    setPreviewLoading(true);
    try {
      const result = await live.readProjectFile(selectedId, rel);
      setPreview(result);
    } catch (cause) {
      notify({ tone: "bad", title: "无法读取文件", message: live.errorMessage(cause) });
      setPreview(null);
    } finally {
      setPreviewLoading(false);
    }
  };

  return (
    <>
      <PageHeader
        icon="projects"
        title="项目"
        subtitle="论文项目与工作区文件，全部经本地运行时读写"
        actions={
          <Button icon="plus" onClick={() => setNewOpen(true)} disabled={!live}>
            新建项目
          </Button>
        }
      />
      <PageBody>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="项目与文件的读写依赖本机侧车进程，当前宿主没有可用的运行时。" />
        {live ? (
          <PageGrid cols={2}>
            <DataCard title="项目列表" icon="projects" subtitle={`${projects.data?.length ?? 0} 个项目`}>
              {projects.loading ? (
                <LoadingState label="读取项目…" />
              ) : projects.error ? (
                <ErrorState message={projects.error} onRetry={projects.reload} />
              ) : projects.data && projects.data.length ? (
                <ul className="rf-project-list">
                  {projects.data.map((project) => (
                    <li key={project.id}>
                      <button
                        className={["rf-project-item", selectedId === project.id ? "is-active" : ""].filter(Boolean).join(" ")}
                        onClick={() => setSelectedId(project.id)}
                      >
                        <span className="rf-project-name">{project.name}</span>
                        <span className="rf-project-meta">{project.root}</span>
                        {project.archived ? <StatusBadge tone="warn" label="已归档" /> : null}
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState icon="projects" title="还没有项目" message="新建一个项目以开始论文工作。" action={<Button icon="plus" onClick={() => setNewOpen(true)}>新建项目</Button>} />
              )}
            </DataCard>

            <DataCard title={selected ? `文件 · ${selected.name}` : "文件"} icon="folder" subtitle="工作区根目录">
              {!selectedId ? (
                <EmptyState icon="folder" title="选择一个项目" message="从左侧选择项目以浏览其文件。" />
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
                        <span className="rf-file-bytes">{formatBytes(file.bytes)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState icon="folder" title="空目录" message="该项目还没有文件。" />
              )}
            </DataCard>
          </PageGrid>
        ) : null}
      </PageBody>

      <Dialog
        open={newOpen}
        onClose={() => setNewOpen(false)}
        title="新建项目"
        subtitle="项目会在本机工作区中创建"
        footer={
          <>
            <Button variant="ghost" onClick={() => setNewOpen(false)}>取消</Button>
            <Button variant="primary" icon="check" onClick={() => void create()} loading={creating}>创建</Button>
          </>
        }
      >
        <Field label="项目名称" required hint="将作为论文工作台的工作区名称。">
          <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="例如：硕士论文·知识图谱" autoFocus />
        </Field>
      </Dialog>

      {(preview || previewLoading) && (
        <PreviewOverlay
          preview={preview}
          path={previewPath}
          loading={previewLoading}
          onClose={() => {
            setPreview(null);
            setPreviewPath("");
          }}
        />
      )}
    </>
  );
}
