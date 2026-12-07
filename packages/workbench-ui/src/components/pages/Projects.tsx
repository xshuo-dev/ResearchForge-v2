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
import { useT } from "../../lib/i18n";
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
  const t = useT();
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
      notify({ tone: "ok", title: t("proj.created"), message: project.name });
    } catch (cause) {
      notify({ tone: "bad", title: t("proj.createFailed"), message: live.errorMessage(cause) });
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
      notify({ tone: "ok", title: t("proj.updated"), message: updated.name });
    } catch (cause) {
      notify({ tone: "bad", title: t("proj.updateFailed"), message: live.errorMessage(cause) });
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
      notify({ tone: "ok", title: t("proj.cloned"), message: created.name });
    } catch (cause) {
      notify({ tone: "bad", title: t("proj.cloneFailed"), message: live.errorMessage(cause) });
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
      notify({ tone: "ok", title: t("proj.memoryRecorded"), message: t(memoryKindKey[memoryKind] ?? memoryKind) });
    } catch (cause) {
      notify({ tone: "bad", title: t("proj.recordFailed"), message: live.errorMessage(cause) });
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
      notify({ tone: "ok", title: t("proj.riskRecorded"), message: riskSeverity });
    } catch (cause) {
      notify({ tone: "bad", title: t("proj.recordFailed"), message: live.errorMessage(cause) });
    }
  };

  const setRiskStatus = async (risk: ProjectRisk, status: string) => {
    if (!live || !selectedId) return;
    try {
      await live.setProjectRiskStatus(selectedId, risk.riskId, status);
      risks.reload();
      notify({ tone: "ok", title: t("proj.riskStatusUpdated"), message: `${risk.title} → ${status}` });
    } catch (cause) {
      notify({ tone: "bad", title: t("proj.updateFailed"), message: live.errorMessage(cause) });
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
      notify({ tone: "bad", title: t("proj.readFileFailed"), message: live.errorMessage(cause) });
      setPreview(null);
    } finally {
      setPreviewLoading(false);
    }
  };

  const memoryKindKey: Record<string, string> = {
    goal: "proj.memGoal",
    completed_research: "proj.memCompleted",
    user_preference: "proj.memPreference",
    hypothesis: "proj.memHypothesis",
    confirmed_conclusion: "proj.memConfirmed",
    open_question: "proj.memOpen",
    decision: "proj.memDecision",
    limitation: "proj.memLimitation",
  };

  return (
    <>
      <PageHeader
        icon="projects"
        title={t("proj.title")}
        subtitle={t("proj.subtitle")}
        actions={
          <Button icon="plus" onClick={() => setNewOpen(true)} disabled={!live}>
            {t("proj.newProject")}
          </Button>
        }
      />
      <PageBody>
        <LiveGuard live={Boolean(live)} title={t("proj.needRuntime")} message={t("proj.needRuntimeMsg")} />
        {live ? (
          <PageGrid cols={2}>
            <DataCard
              title={t("proj.listTitle")}
              icon="projects"
              subtitle={t("proj.listCount", { n: projects.data?.length ?? 0 })}
              actions={
                <SearchBar
                  value={search}
                  onChange={onSearchChange}
                  placeholder={t("proj.searchPh")}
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
                        {project.archived ? <StatusBadge tone="warn" label={t("proj.archived")} /> : null}
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState icon="projects" title={t("proj.noMatch")} message={t("proj.noMatchMsg")} action={<Button icon="plus" onClick={() => setNewOpen(true)}>{t("proj.newProject")}</Button>} />
              )}
            </DataCard>

            <DataCard
              title={selected ? t("proj.workspaceOf", { name: selected.name }) : t("proj.workspace")}
              icon="folder"
              subtitle={selected?.status ?? t("proj.selectToView")}
              actions={
                selected ? (
                  <div className="rf-row-actions">
                    <IconButton icon="edit" title={t("proj.editProject")} onClick={() => void openEdit()} />
                    <IconButton icon="copy" title={t("proj.cloneProject")} onClick={() => setCloneOpen(true)} />
                    <IconButton icon="refresh" title={t("proj.refresh")} onClick={reloadAll} />
                  </div>
                ) : null
              }
            >
              {!selectedId ? (
                <EmptyState icon="folder" title={t("proj.selectProject")} message={t("proj.selectProjectMsg")} />
              ) : (
                <PageGrid cols={1}>
                  <section className="rf-section">
                    <h4 className="rf-section-title">{t("proj.infoSection")}</h4>
                    {context.loading ? (
                      <LoadingState label={t("proj.loadingInfo")} />
                    ) : context.error ? (
                      <ErrorState message={context.error} onRetry={context.reload} />
                    ) : (
                      <div className="rf-meta-grid">
                        <span className="rf-meta"><b>{t("proj.topic")}</b>{selected?.topic || "—"}</span>
                        <span className="rf-meta"><b>{t("proj.discipline")}</b>{selected?.discipline || "—"}</span>
                        <span className="rf-meta"><b>{t("proj.scope")}</b>{String(context.data?.scope || "—")}</span>
                        <span className="rf-meta"><b>{t("proj.method")}</b>{String(context.data?.method || "—")}</span>
                        <span className="rf-meta"><b>{t("proj.questions")}</b>{(context.data?.researchQuestions as string[] | undefined)?.join("；") || "—"}</span>
                        <span className="rf-meta"><b>{t("proj.goals")}</b>{(context.data?.goals as string[] | undefined)?.join("；") || "—"}</span>
                        <span className="rf-meta"><b>{t("proj.members")}</b>{(selected?.members ?? []).join("、") || "—"}</span>
                      </div>
                    )}
                  </section>

                  <section className="rf-section">
                    <h4 className="rf-section-title">{t("proj.memorySection", { n: memories.data?.length ?? 0 })}</h4>
                    <div className="rf-inline-form">
                      <Select
                        value={memoryKind}
                        onChange={(event) => setMemoryKind(event.target.value)}
                        options={MEMORY_KINDS.map((kind) => ({ value: kind, label: t(memoryKindKey[kind] ?? kind) }))}
                      />
                      <Input
                        value={memoryBody}
                        onChange={(event) => setMemoryBody(event.target.value)}
                        placeholder={t("proj.memoryPh")}
                      />
                      <Button icon="plus" onClick={() => void addMemory()} disabled={!memoryBody.trim()}>{t("proj.record")}</Button>
                    </div>
                    {memories.loading ? (
                      <LoadingState label={t("proj.loadingMemories")} />
                    ) : memories.error ? (
                      <ErrorState message={memories.error} onRetry={memories.reload} />
                    ) : memories.data && memories.data.length ? (
                      <ul className="rf-memory-list">
                        {memories.data.map((memory) => (
                          <li key={memory.memoryId}>
                            <StatusBadge tone="accent" label={t(memoryKindKey[memory.kind] ?? memory.kind)} />
                            <span className="rf-memory-body">{memory.body}</span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <EmptyState icon="book" title={t("proj.noMemories")} message={t("proj.noMemoriesMsg")} />
                    )}
                  </section>

                  <section className="rf-section">
                    <h4 className="rf-section-title">{t("proj.riskSection", { n: risks.data?.length ?? 0 })}</h4>
                    <div className="rf-inline-form">
                      <Input
                        value={riskTitle}
                        onChange={(event) => setRiskTitle(event.target.value)}
                        placeholder={t("proj.riskPh")}
                      />
                      <Select
                        value={riskSeverity}
                        onChange={(event) => setRiskSeverity(event.target.value)}
                        options={RISK_SEVERITIES.map((level) => ({ value: level, label: level }))}
                      />
                      <Button icon="plus" onClick={() => void addRisk()} disabled={!riskTitle.trim()}>{t("proj.record")}</Button>
                    </div>
                    {risks.loading ? (
                      <LoadingState label={t("proj.loadingRisks")} />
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
                              <Button size="sm" onClick={() => void setRiskStatus(risk, "mitigated")}>{t("proj.mitigate")}</Button>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <EmptyState icon="alert" title={t("proj.noRisks")} message={t("proj.noRisksMsg")} />
                    )}
                  </section>

                  <section className="rf-section">
                    <h4 className="rf-section-title">{t("proj.budgetSection")}</h4>
                    {budget.loading ? (
                      <LoadingState label={t("proj.loadingBudget")} />
                    ) : budget.error ? (
                      <ErrorState message={budget.error} onRetry={budget.reload} />
                    ) : budget.data ? (
                      <div className="rf-meta-grid">
                        <span className="rf-meta"><b>{t("proj.tasks")}</b>{budget.data.tasks}</span>
                        <span className="rf-meta"><b>{t("proj.calls")}</b>{budget.data.calls}</span>
                        <span className="rf-meta"><b>Token</b>{budget.data.tokens}</span>
                        <span className="rf-meta"><b>{t("proj.cost")}</b>{(budget.data?.costCny ?? 0).toFixed(4)}</span>
                        <span className="rf-meta"><b>{t("proj.ledger")}</b>{budget.data.ledgerEntries}</span>
                      </div>
                    ) : null}
                  </section>

                  <LiteratureLibrary projectId={selectedId} onMutated={reloadAll} />

                  <section className="rf-section">
                    <h4 className="rf-section-title">{t("proj.filesSection")}</h4>
                    {files.loading ? (
                      <LoadingState label={t("proj.loadingFiles")} />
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
                      <EmptyState icon="folder" title={t("proj.noFiles")} message={t("proj.noFilesMsg")} />
                    )}
                  </section>
                </PageGrid>
              )}
              {selectedId ? (
                <div className="rf-card-foot">
                  <Button size="sm" icon="literature" onClick={() => navigate(`/literature?project=${selectedId}`)}>
                    {t("proj.litSearch")}
                  </Button>
                  <Button size="sm" icon="evidence" onClick={() => navigate(`/evidence?project=${selectedId}`)}>
                    {t("proj.registerEvidence")}
                  </Button>
                  <Button size="sm" icon="thesis" onClick={() => navigate(`/thesis?project=${selectedId}`)}>
                    {t("proj.thesisWorkbench")}
                  </Button>
                  <Button size="sm" icon="writing" onClick={() => navigate(`/writing?project=${selectedId}`)}>
                    {t("proj.writing")}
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
        title={t("proj.newProject")}
        subtitle={t("proj.newProjectSub")}
        footer={
          <>
            <Button variant="ghost" onClick={() => setNewOpen(false)}>{t("proj.cancel")}</Button>
            <Button variant="primary" icon="check" onClick={() => void create()} loading={creating} disabled={!canCreate}>{t("proj.create")}</Button>
          </>
        }
      >
        <Field label={t("proj.projectName")} required hint={t("proj.projectNameHint")}>
          <Input value={name} onChange={(event) => setName(event.target.value)} placeholder={t("proj.projectNamePh")} autoFocus />
        </Field>
      </Dialog>

      <Dialog
        open={editOpen}
        onClose={() => setEditOpen(false)}
        title={t("proj.editProject")}
        subtitle={t("proj.editProjectSub")}
        footer={
          <>
            <Button variant="ghost" onClick={() => setEditOpen(false)}>{t("proj.cancel")}</Button>
            <Button variant="primary" icon="check" onClick={() => void saveEdit()} loading={saving} disabled={!canSaveEdit}>{t("proj.save")}</Button>
          </>
        }
      >
        <Field label={t("proj.projectName")}>
          <Input value={editName} onChange={(e) => setEditName(e.target.value)} />
        </Field>
        <Field label={t("proj.topic")}>
          <Input value={editTopic} onChange={(e) => setEditTopic(e.target.value)} />
        </Field>
        <Field label={t("proj.discipline")}>
          <Input value={editDiscipline} onChange={(e) => setEditDiscipline(e.target.value)} />
        </Field>
      </Dialog>

      <Dialog
        open={cloneOpen}
        onClose={() => setCloneOpen(false)}
        title={t("proj.cloneProject")}
        subtitle={t("proj.cloneProjectSub")}
        footer={
          <>
            <Button variant="ghost" onClick={() => setCloneOpen(false)}>{t("proj.cancel")}</Button>
            <Button variant="primary" icon="copy" onClick={() => void clone()} loading={cloning} disabled={!canClone}>{t("proj.clone")}</Button>
          </>
        }
      >
        <Field label={t("proj.cloneName")} hint={t("proj.cloneNameHint")}>
          <Input value={cloneName} onChange={(event) => setCloneName(event.target.value)} placeholder={`${selected?.name ?? ""}${t("proj.cloneSuffix")}`} autoFocus />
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
