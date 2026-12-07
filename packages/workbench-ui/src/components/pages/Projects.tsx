import { useRef, useState } from "react";

import type {
  ProjectBudget,
  ProjectFile,
  ProjectInfo,
  ProjectMemory,
  ProjectRisk,
  Preview,
} from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { formatBytes } from "../../lib/format";
import { PageBody, PageHeader, PageGrid, LiveGuard } from "./Page";
import {
  DataCard,
  EmptyState,
  ErrorState,
  LoadingState,
  Skeleton,
  StatusBadge,
} from "../ui/Data";
import { Button, IconButton } from "../ui/Button";
import { Field, Input, Select, SearchBar } from "../ui/Form";
import { Dialog } from "../ui/Overlay";
import PreviewOverlay from "../PreviewOverlay";
import LiteratureLibrary from "./LiteratureLibrary";

const MEMORY_KINDS = [
  "goal",
  "completed_research",
  "user_preference",
  "hypothesis",
  "confirmed_conclusion",
  "open_question",
  "decision",
  "limitation",
];

const RISK_SEVERITIES = ["low", "medium", "high", "critical"];

export default function Projects() {
  const { live, notify, navigate } = useWorkbench();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [newOpen, setNewOpen] = useState(false);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [search, setSearch] = useState("");
  const [searchDebounced, setSearchDebounced] = useState("");
  const [editOpen, setEditOpen] = useState(false);
  // Edit dialog holds its own draft fields; the read-only project row is
  // only the starting point (previously the dialog was readOnly end-to-end,
  // so saving could never change anything).
  const [editName, setEditName] = useState("");
  const [editTopic, setEditTopic] = useState("");
  const [editDiscipline, setEditDiscipline] = useState("");
  const searchTimer = useRef<number | undefined>(undefined);
  const [cloneOpen, setCloneOpen] = useState(false);
  const [cloneName, setCloneName] = useState("");
  const [cloning, setCloning] = useState(false);
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewPath, setPreviewPath] = useState("");
  const [previewLoading, setPreviewLoading] = useState(false);
  const [memoryKind, setMemoryKind] = useState("hypothesis");
  const [memoryBody, setMemoryBody] = useState("");
  const [riskTitle, setRiskTitle] = useState("");
  const [riskSeverity, setRiskSeverity] = useState("medium");

  const projects = useAsync(
    () => (live ? live.searchProjects(searchDebounced) : Promise.resolve<ProjectInfo[]>([])),
    [Boolean(live), searchDebounced],
  );
  const files = useAsync(
    () => (selectedId && live ? live.listProjectFiles(selectedId) : Promise.resolve<ProjectFile[]>([])),
    [selectedId, Boolean(live)],
  );
  const context = useAsync(
    () => (selectedId && live ? live.projectContext(selectedId) : Promise.resolve<Record<string, unknown>>({})),
    [selectedId, Boolean(live)],
  );
  const memories = useAsync(
    () => (selectedId && live ? live.listProjectMemory(selectedId) : Promise.resolve<ProjectMemory[]>([])),
    [selectedId, Boolean(live)],
  );
  const risks = useAsync(
    () => (selectedId && live ? live.listProjectRisks(selectedId) : Promise.resolve<ProjectRisk[]>([])),
    [selectedId, Boolean(live)],
  );
  const budget = useAsync(
    () => (selectedId && live ? live.projectBudget(selectedId) : Promise.resolve<ProjectBudget>(
      { day: "", tasks: 0, calls: 0, tokens: 0, costCny: 0, ledgerEntries: 0 },
    )),
    [selectedId, Boolean(live)],
  );

  const selected = projects.data?.find((project) => project.id === selectedId) ?? null;

  const reloadAll = () => {
    projects.reload();
    files.reload();
    context.reload();
    memories.reload();
    risks.reload();
    budget.reload();
  };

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

  const onSearchChange = (value: string) => {
    setSearch(value);
    window.clearTimeout(searchTimer.current);
    searchTimer.current = window.setTimeout(() => setSearchDebounced(value), 250);
  };

  const openEdit = () => {
    if (!selected) return;
    setEditName(selected.name);
    setEditTopic(selected.topic ?? "");
    setEditDiscipline(selected.discipline ?? "");
    setEditOpen(true);
  };

  const saveEdit = async () => {
    if (!live || !selectedId) return;
    setSaving(true);
    try {
      const updated = await live.updateProject(selectedId, {
        name: (editName.trim() || (selected?.name ?? "")),
        topic: editTopic,
        description: selected?.description ?? "",
        discipline: editDiscipline,
      });
      setEditOpen(false);
      projects.reload();
      notify({ tone: "ok", title: "项目已更新", message: updated.name });
    } catch (cause) {
      notify({ tone: "bad", title: "更新失败", message: live.errorMessage(cause) });
    } finally {
      setSaving(false);
    }
  };

  const canCreate = Boolean(live) && name.trim().length > 0;
  const canSaveEdit = Boolean(live) && Boolean(selectedId);
  const canClone = Boolean(live) && Boolean(selectedId);

  const clone = async () => {
    if (!live || !selectedId) return;
    setCloning(true);
    try {
      const created = await live.cloneProject(selectedId, cloneName.trim());
      setCloneName("");
      setCloneOpen(false);
      projects.reload();
      setSelectedId(created.id);
      notify({ tone: "ok", title: "项目已克隆", message: created.name });
    } catch (cause) {
      notify({ tone: "bad", title: "克隆失败", message: live.errorMessage(cause) });
    } finally {
      setCloning(false);
    }
  };

  const addMemory = async () => {
    if (!live || !selectedId || !memoryBody.trim()) return;
    try {
      await live.addProjectMemory(selectedId, { kind: memoryKind, body: memoryBody.trim() });
      setMemoryBody("");
      memories.reload();
      context.reload();
      notify({ tone: "ok", title: "已记录项目记忆", message: MEMORY_KINDS[MEMORY_KINDS.indexOf(memoryKind)] ?? memoryKind });
    } catch (cause) {
      notify({ tone: "bad", title: "记录失败", message: live.errorMessage(cause) });
    }
  };

  const addRisk = async () => {
    if (!live || !selectedId || !riskTitle.trim()) return;
    try {
      await live.addProjectRisk(selectedId, {
        title: riskTitle.trim(),
        severity: riskSeverity,
      });
      setRiskTitle("");
      risks.reload();
      notify({ tone: "ok", title: "已记录风险", message: riskSeverity });
    } catch (cause) {
      notify({ tone: "bad", title: "记录失败", message: live.errorMessage(cause) });
    }
  };

  const setRiskStatus = async (risk: ProjectRisk, status: string) => {
    if (!live || !selectedId) return;
    try {
      await live.setProjectRiskStatus(selectedId, risk.riskId, status);
      risks.reload();
      notify({ tone: "ok", title: "风险状态已更新", message: `${risk.title} → ${status}` });
    } catch (cause) {
      notify({ tone: "bad", title: "更新失败", message: live.errorMessage(cause) });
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

  const memoryKindLabel: Record<string, string> = {
    goal: "研究目标",
    completed_research: "已完成研究",
    user_preference: "用户偏好",
    hypothesis: "研究假设",
    confirmed_conclusion: "已确认结论",
    open_question: "待解问题",
    decision: "历史决策",
    limitation: "研究限制",
  };

  return (
    <>
      <PageHeader
        icon="projects"
        title="项目"
        subtitle="科研项目、研究计划、长期记忆与工作区文件，全部经本地运行时读写"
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
            <DataCard
              title="项目列表"
              icon="projects"
              subtitle={`${projects.data?.length ?? 0} 个项目`}
              actions={
                <SearchBar
                  value={search}
                  onChange={onSearchChange}
                  placeholder="搜索项目名称 / 主题 / 标签…"
                />
              }
            >
              {projects.loading ? (
                <div className="rf-skeleton-stack" aria-hidden="true">
                  {Array.from({ length: 5 }).map((_, index) => (
                    <Skeleton key={index} variant="row" height={54} />
                  ))}
                </div>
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
                        <span className="rf-project-meta">{project.topic || project.discipline || project.root}</span>
                        {project.tags && project.tags.length ? (
                          <span className="rf-tag-row">{project.tags.map((tag) => <span className="rf-tag" key={tag}>{tag}</span>)}</span>
                        ) : null}
                        {project.archived ? <StatusBadge tone="warn" label="已归档" /> : null}
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState icon="projects" title="没有匹配的项目" message="调整搜索条件，或新建一个项目。" action={<Button icon="plus" onClick={() => setNewOpen(true)}>新建项目</Button>} />
              )}
            </DataCard>

            <DataCard
              title={selected ? `工作区 · ${selected.name}` : "工作区"}
              icon="folder"
              subtitle={selected?.status ?? "选择一个项目查看"}
              actions={
                selected ? (
                  <div className="rf-row-actions">
                    <IconButton icon="edit" title="编辑项目" onClick={() => void openEdit()} />
                    <IconButton icon="copy" title="克隆项目" onClick={() => setCloneOpen(true)} />
                    <IconButton icon="refresh" title="刷新" onClick={reloadAll} />
                  </div>
                ) : null
              }
            >
              {!selectedId ? (
                <EmptyState icon="folder" title="请选择项目" message="从左侧选择项目以浏览其研究信息与文件。" />
              ) : (
                <PageGrid cols={1}>
                  <section className="rf-section">
                    <h4 className="rf-section-title">研究信息</h4>
                    {context.loading ? (
                      <LoadingState label="读取研究信息…" />
                    ) : context.error ? (
                      <ErrorState message={context.error} onRetry={context.reload} />
                    ) : (
                      <div className="rf-meta-grid">
                        <span className="rf-meta"><b>研究方向</b>{selected?.topic || "—"}</span>
                        <span className="rf-meta"><b>学科领域</b>{selected?.discipline || "—"}</span>
                        <span className="rf-meta"><b>研究范围</b>{String(context.data?.scope || "—")}</span>
                        <span className="rf-meta"><b>研究方法</b>{String(context.data?.method || "—")}</span>
                        <span className="rf-meta"><b>研究问题</b>{(context.data?.researchQuestions as string[] | undefined)?.join("；") || "—"}</span>
                        <span className="rf-meta"><b>研究目标</b>{(context.data?.goals as string[] | undefined)?.join("；") || "—"}</span>
                        <span className="rf-meta"><b>成员</b>{(selected?.members ?? []).join("、") || "—"}</span>
                      </div>
                    )}
                  </section>

                  <section className="rf-section">
                    <h4 className="rf-section-title">项目记忆（{memories.data?.length ?? 0}）</h4>
                    <div className="rf-inline-form">
                      <Select
                        value={memoryKind}
                        onChange={(event) => setMemoryKind(event.target.value)}
                        options={MEMORY_KINDS.map((kind) => ({ value: kind, label: memoryKindLabel[kind] ?? kind }))}
                      />
                      <Input
                        value={memoryBody}
                        onChange={(event) => setMemoryBody(event.target.value)}
                        placeholder="记录项目长期记忆…"
                      />
                      <Button icon="plus" onClick={() => void addMemory()} disabled={!memoryBody.trim()}>记录</Button>
                    </div>
                    {memories.loading ? (
                      <LoadingState label="读取记忆…" />
                    ) : memories.error ? (
                      <ErrorState message={memories.error} onRetry={memories.reload} />
                    ) : memories.data && memories.data.length ? (
                      <ul className="rf-memory-list">
                        {memories.data.map((memory) => (
                          <li key={memory.memoryId}>
                            <StatusBadge tone="accent" label={memoryKindLabel[memory.kind] ?? memory.kind} />
                            <span className="rf-memory-body">{memory.body}</span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <EmptyState icon="book" title="暂无记忆" message="记录研究假设、结论或待解问题。" />
                    )}
                  </section>

                  <section className="rf-section">
                    <h4 className="rf-section-title">风险（{risks.data?.length ?? 0}）</h4>
                    <div className="rf-inline-form">
                      <Input
                        value={riskTitle}
                        onChange={(event) => setRiskTitle(event.target.value)}
                        placeholder="记录项目风险…"
                      />
                      <Select
                        value={riskSeverity}
                        onChange={(event) => setRiskSeverity(event.target.value)}
                        options={RISK_SEVERITIES.map((level) => ({ value: level, label: level }))}
                      />
                      <Button icon="plus" onClick={() => void addRisk()} disabled={!riskTitle.trim()}>记录</Button>
                    </div>
                    {risks.loading ? (
                      <LoadingState label="读取风险…" />
                    ) : risks.error ? (
                      <ErrorState message={risks.error} onRetry={risks.reload} />
                    ) : risks.data && risks.data.length ? (
                      <ul className="rf-risk-list">
                        {risks.data.map((risk) => (
                          <li key={risk.riskId}>
                            <span className="rf-risk-title">{risk.title}</span>
                            <StatusBadge tone={risk.severity === "high" || risk.severity === "critical" ? "bad" : "warn"} label={risk.severity} />
                            <StatusBadge tone="mute" label={risk.status} />
                            {risk.status === "open" ? (
                              <Button size="sm" onClick={() => void setRiskStatus(risk, "mitigated")}>缓解</Button>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <EmptyState icon="alert" title="暂无风险" message="记录可能影响项目进展的风险。" />
                    )}
                  </section>

                  <section className="rf-section">
                    <h4 className="rf-section-title">预算与成本</h4>
                    {budget.loading ? (
                      <LoadingState label="读取预算…" />
                    ) : budget.error ? (
                      <ErrorState message={budget.error} onRetry={budget.reload} />
                    ) : budget.data ? (
                      <div className="rf-meta-grid">
                        <span className="rf-meta"><b>任务</b>{budget.data.tasks}</span>
                        <span className="rf-meta"><b>模型调用</b>{budget.data.calls}</span>
                        <span className="rf-meta"><b>Token</b>{budget.data.tokens}</span>
                        <span className="rf-meta"><b>成本（元）</b>{(budget.data?.costCny ?? 0).toFixed(4)}</span>
                        <span className="rf-meta"><b>账本条目</b>{budget.data.ledgerEntries}</span>
                      </div>
                    ) : null}
                  </section>

                  <LiteratureLibrary projectId={selectedId} onMutated={reloadAll} />

                  <section className="rf-section">
                    <h4 className="rf-section-title">工作区文件</h4>
                    {files.loading ? (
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
                      <EmptyState icon="folder" title="暂无文件" message="该项目还没有文件。" />
                    )}
                  </section>
                </PageGrid>
              )}
              {selectedId ? (
                <div className="rf-card-foot">
                  <Button size="sm" icon="literature" onClick={() => navigate(`/literature?project=${selectedId}`)}>
                    文献检索
                  </Button>
                  <Button size="sm" icon="evidence" onClick={() => navigate(`/evidence?project=${selectedId}`)}>
                    登记证据
                  </Button>
                  <Button size="sm" icon="thesis" onClick={() => navigate(`/thesis?project=${selectedId}`)}>
                    论文工作台
                  </Button>
                  <Button size="sm" icon="writing" onClick={() => navigate(`/writing?project=${selectedId}`)}>
                    AI 写作
                  </Button>
                </div>
              ) : null}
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
            <Button variant="primary" icon="check" onClick={() => void create()} loading={creating} disabled={!canCreate}>创建</Button>
          </>
        }
      >
        <Field label="项目名称" required hint="将作为论文工作台的工作区名称。">
          <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="例如：硕士论文·智慧农业" autoFocus />
        </Field>
      </Dialog>

      <Dialog
        open={editOpen}
        onClose={() => setEditOpen(false)}
        title="编辑项目"
        subtitle="修改项目的研究方向与元数据"
        footer={
          <>
            <Button variant="ghost" onClick={() => setEditOpen(false)}>取消</Button>
            <Button variant="primary" icon="check" onClick={() => void saveEdit()} loading={saving} disabled={!canSaveEdit}>保存</Button>
          </>
        }
      >
        <Field label="项目名称">
          <Input value={editName} onChange={(e) => setEditName(e.target.value)} />
        </Field>
        <Field label="研究方向">
          <Input value={editTopic} onChange={(e) => setEditTopic(e.target.value)} />
        </Field>
        <Field label="学科领域">
          <Input value={editDiscipline} onChange={(e) => setEditDiscipline(e.target.value)} />
        </Field>
      </Dialog>

      <Dialog
        open={cloneOpen}
        onClose={() => setCloneOpen(false)}
        title="克隆项目"
        subtitle="复制项目的研究计划、记忆、风险与文献收藏到新项目"
        footer={
          <>
            <Button variant="ghost" onClick={() => setCloneOpen(false)}>取消</Button>
            <Button variant="primary" icon="copy" onClick={() => void clone()} loading={cloning} disabled={!canClone}>克隆</Button>
          </>
        }
      >
        <Field label="新项目名称" hint="留空将自动生成副本名称。">
          <Input value={cloneName} onChange={(event) => setCloneName(event.target.value)} placeholder={`${selected?.name ?? ""}（副本）`} autoFocus />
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
