import { useEffect, useState } from "react";

import type { ThesisClaim, ThesisComment } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { useAsync } from "../../lib/useAsync";
import { setQueryParam, useQueryParam } from "../../lib/router";
import { PageBody, PageHeader, LiveGuard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, SkeletonTable, StatusBadge, Table, type TableColumn } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";

export default function Evidence() {
  const { live, notify, navigate } = useWorkbench();
  const t = useT();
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
      notify({ tone: "ok", title: t("ev.added") });
    } catch (cause) {
      notify({ tone: "bad", title: t("ev.addFailed"), message: live.errorMessage(cause) });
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
      notify({ tone: "bad", title: t("ev.opFailed"), message: live.errorMessage(cause) });
    }
  };

  const claimColumns: TableColumn<ThesisClaim>[] = [
    { key: "text", label: t("ev.claimCol"), render: (row) => row.text },
    { key: "kind", label: t("ev.kindCol"), render: (row) => <StatusBadge tone="accent" label={row.kind} /> },
    {
      key: "status",
      label: t("ev.statusCol"),
      render: (row) => <StatusBadge tone={row.status === "verified" ? "ok" : "warn"} label={row.status} />,
    },
    { key: "sources", label: t("ev.sourcesCol"), align: "right", render: (row) => row.sources.length },
    { key: "experiment", label: t("ev.experimentCol"), render: (row) => row.experiment || "—" },
  ];

  return (
    <>
      <PageHeader icon="evidence" title={t("ev.title")} subtitle={t("ev.subtitle")} />
      <PageBody>
        <LiveGuard live={Boolean(live)} title={t("ev.needRuntime")} message={t("ev.needRuntimeMsg")} />
        {live ? (
          <div className="rf-writing">
            <DataCard title={t("ev.addClaimTitle")} icon="plus" subtitle={t("ev.addClaimSub")}>
              <div className="rf-field-row">
                <Field label={t("ev.project")} required>
                  <Select
                    value={projectId}
                    onChange={(event) => setProjectId(event.target.value)}
                    options={projects.data?.map((project) => ({ value: project.id, label: project.name })) ?? []}
                  />
                </Field>
              </div>
              <Field label={t("ev.claimText")} required>
                <textarea className="rf-textarea" rows={3} value={claimText} onChange={(event) => setClaimText(event.target.value)} placeholder={t("ev.claimTextPh")} />
              </Field>
              <Field label={t("ev.experiment")} hint={t("ev.experimentHint")}>
                <Input value={experiment} onChange={(event) => setExperiment(event.target.value)} placeholder={t("ev.experimentPh")} />
              </Field>
              <div className="rf-form-actions">
                <Button icon="check" variant="primary" onClick={() => void addClaim()} loading={adding} disabled={!projectId || !claimText.trim()}>{t("ev.addClaim")}</Button>
              </div>
            </DataCard>

            <DataCard title={t("ev.claimsTitle")} icon="evidence" subtitle={t("ev.claimsCount", { n: claims.data?.length ?? 0 })}>
              {!projectId ? (
                <EmptyState icon="evidence" title={t("ev.pickProject")} />
              ) : claims.loading ? (
                <SkeletonTable rows={4} columns={5} />
              ) : claims.error ? (
                <ErrorState message={claims.error} onRetry={claims.reload} />
              ) : claims.data && claims.data.length ? (
                <Table columns={claimColumns} rows={claims.data} rowKey={(row) => row.claimId} compact />
              ) : (
                <EmptyState icon="evidence" title={t("ev.noClaims")} />
              )}
            </DataCard>

            <div className="rf-spacer-md" />
            <SectionTitle title={t("ev.commentsTitle")} hint={t("ev.commentsHint")} />
            <DataCard title={t("ev.comments")} icon="review">
              {!projectId ? (
                <EmptyState icon="review" title={t("ev.pickProject")} />
              ) : comments.loading ? (
                <LoadingState label={t("ev.loadingComments")} />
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
                            <Button size="sm" icon="check" onClick={() => void resolve(comment, "addressed")}>{t("ev.address")}</Button>
                            <Button size="sm" icon="close" onClick={() => void resolve(comment, "dismissed")}>{t("ev.dismiss")}</Button>
                          </>
                ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState icon="review" title={t("ev.noComments")} />
              )}
              <div className="rf-card-foot">
                <Button size="sm" icon="branch" onClick={() => navigate(`/evidence-graph?project=${projectId}`)} disabled={!projectId}>
                  {t("ev.evidenceGraph")}
                </Button>
                <Button size="sm" icon="thesis" onClick={() => navigate(`/thesis?project=${projectId}`)} disabled={!projectId}>
                  {t("ev.writeThesis")}
                </Button>
              </div>
            </DataCard>
          </div>
        ) : null}
      </PageBody>
    </>
  );
}
