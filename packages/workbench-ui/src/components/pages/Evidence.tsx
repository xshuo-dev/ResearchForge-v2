import { useEffect, useState } from "react";

import type { ThesisClaim, ThesisComment } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { setQueryParam, useQueryParam } from "../../lib/router";
import { PageBody, PageHeader, LiveGuard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, SkeletonTable, StatusBadge, Table, type TableColumn } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";

export default function Evidence() {
  const { live, notify, navigate } = useWorkbench();
  const seededProject = useQueryParam("project");
  const [projectId, setProjectId] = useState(seededProject);
  const [claimText, setClaimText] = useState("");
  const [experiment, setExperiment] = useState("");
  const [adding, setAdding] = useState(false);

  // Keep the URL shareable: selecting a project is reflected in ?project=.
  useEffect(() => setQueryParam("project", projectId), [projectId]);

  const claims = useAsync(
    () => (projectId && live ? live.thesisClaims(projectId) : Promise.resolve<ThesisClaim[]>([])),
    [projectId, Boolean(live)],
  );
  const comments = useAsync(
    () => (projectId && live ? live.thesisComments(projectId) : Promise.resolve<ThesisComment[]>([])),
    [projectId, Boolean(live)],
  );

  // Hook must run unconditionally at the top level; the previous inline call
  // inside the JSX conditional violated the rules of hooks.
  const projects = useAsync(() => (live ? live.listProjects() : Promise.resolve([])), [Boolean(live)]);

  const addClaim = async () => {
    if (!live || !projectId || !claimText.trim()) return;
    setAdding(true);
    try {
      await live.thesisAddClaim(projectId, { text: claimText.trim(), experiment: experiment.trim() || undefined });
      setClaimText("");
      setExperiment("");
      claims.reload();
      notify({ tone: "ok", title: "主张已添加" });
    } catch (cause) {
      notify({ tone: "bad", title: "添加失败", message: live.errorMessage(cause) });
    } finally {
      setAdding(false);
    }
  };

  const resolve = async (comment: ThesisComment, state: "addressed" | "dismissed") => {
    if (!live || !projectId) return;
    try {
      await live.thesisResolveComment(projectId, comment.commentId, state);
      comments.reload();
    } catch (cause) {
      notify({ tone: "bad", title: "操作失败", message: live.errorMessage(cause) });
    }
  };

  const claimColumns: TableColumn<ThesisClaim>[] = [
    { key: "text", label: "主张", render: (row) => row.text },
    { key: "kind", label: "类型", render: (row) => <StatusBadge tone="accent" label={row.kind} /> },
    {
      key: "status",
      label: "状态",
      render: (row) => <StatusBadge tone={row.status === "verified" ? "ok" : "warn"} label={row.status} />,
    },
    { key: "sources", label: "引文", align: "right", render: (row) => row.sources.length },
    { key: "experiment", label: "实验", render: (row) => row.experiment || "—" },
  ];

  return (
    <>
      <PageHeader icon="evidence" title="证据" subtitle="主张、引文来源与人工批注，支撑论文可核查性" />
      <PageBody>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="证据库读写依赖本机侧车进程，当前宿主没有可用运行时。" />
        {live ? (
          <div className="rf-writing">
            <DataCard title="新增主张" icon="plus" subtitle="为论文主张记录来源与实验依据">
              <div className="rf-field-row">
                <Field label="项目" required>
                  <Select
                    value={projectId}
                    onChange={(event) => setProjectId(event.target.value)}
                    options={projects.data?.map((project) => ({ value: project.id, label: project.name })) ?? []}
                  />
                </Field>
              </div>
              <Field label="主张内容" required>
                <textarea className="rf-textarea" rows={3} value={claimText} onChange={(event) => setClaimText(event.target.value)} placeholder="例如：知识图谱可显著提升文献检索的召回率。" />
              </Field>
              <Field label="实验 / 依据" hint="可选，记录支撑该主张的实验或数据来源。">
                <Input value={experiment} onChange={(event) => setExperiment(event.target.value)} placeholder="例如：实验 A（n=120）" />
              </Field>
              <div className="rf-form-actions">
                <Button icon="check" variant="primary" onClick={() => void addClaim()} loading={adding} disabled={!projectId || !claimText.trim()}>添加主张</Button>
              </div>
            </DataCard>

            <DataCard title="主张列表" icon="evidence" subtitle={`${claims.data?.length ?? 0} 条`}>
              {!projectId ? (
                <EmptyState icon="evidence" title="请选择项目" />
              ) : claims.loading ? (
                <SkeletonTable rows={4} columns={5} />
              ) : claims.error ? (
                <ErrorState message={claims.error} onRetry={claims.reload} />
              ) : claims.data && claims.data.length ? (
                <Table columns={claimColumns} rows={claims.data} rowKey={(row) => row.claimId} compact />
              ) : (
                <EmptyState icon="evidence" title="暂无主张" />
              )}
            </DataCard>

            <div className="rf-spacer-md" />
            <SectionTitle title="人工批注" hint="审阅者针对章节锚点的批注" />
            <DataCard title="批注" icon="review">
              {!projectId ? (
                <EmptyState icon="review" title="请选择项目" />
              ) : comments.loading ? (
                <LoadingState label="读取批注…" />
              ) : comments.error ? (
                <ErrorState message={comments.error} onRetry={comments.reload} />
              ) : comments.data && comments.data.length ? (
                <ul className="rf-comment-list">
                  {comments.data.map((comment) => (
                    <li key={comment.commentId} className="rf-comment-item">
                      <div className="rf-comment-main">
                        <strong>{comment.chapter} · {comment.anchor}</strong>
                        <p>{comment.body}</p>
                        <span className="rf-comment-meta">{comment.author} · {comment.createdAt}</span>
                      </div>
                      <div className="rf-comment-side">
                        <StatusBadge tone={comment.state === "addressed" ? "ok" : "mute"} label={comment.state} />
                        {comment.state !== "addressed" ? (
                          <>
                            <Button size="sm" icon="check" onClick={() => void resolve(comment, "addressed")}>处理</Button>
                            <Button size="sm" icon="close" onClick={() => void resolve(comment, "dismissed")}>忽略</Button>
                          </>
                ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState icon="review" title="暂无批注" />
              )}
              <div className="rf-card-foot">
                <Button size="sm" icon="branch" onClick={() => navigate(`/evidence-graph?project=${projectId}`)} disabled={!projectId}>
                  查看证据图谱
                </Button>
                <Button size="sm" icon="thesis" onClick={() => navigate(`/thesis?project=${projectId}`)} disabled={!projectId}>
                  去写论文
                </Button>
              </div>
            </DataCard>
          </div>
        ) : null}
      </PageBody>
    </>
  );
}
