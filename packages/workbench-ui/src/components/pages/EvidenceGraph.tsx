import { useEffect, useState } from "react";

import type {
  EvidenceClaim,
  EvidenceClaimGraph,
  EvidenceClaimTrace,
  ProjectInfo,
} from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { setQueryParam, useQueryParam } from "../../lib/router";
import { PageBody, PageHeader, PageGrid, StatCard, SectionTitle, LiveGuard } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge, Table, type TableColumn } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Select } from "../ui/Form";

const STATUS_TONE: Record<string, "ok" | "warn" | "bad" | "mute" | "info"> = {
  verified: "ok",
  partially_verified: "warn",
  unverified: "mute",
  contradicted: "bad",
  unverifiable: "info",
};

export default function EvidenceGraph() {
  const { live } = useWorkbench();
  const seededProject = useQueryParam("project");
  const [projectId, setProjectId] = useState(seededProject);
  const [claimId, setClaimId] = useState("");

  // Keep the URL shareable: selecting a project is reflected in ?project=.
  useEffect(() => setQueryParam("project", projectId), [projectId]);

  const projects = useAsync(
    () => (live ? live.searchProjects("") : Promise.resolve<ProjectInfo[]>([])),
    [Boolean(live)],
  );

  const claims = useAsync(
    () => (projectId && live ? live.evidenceClaims(projectId) : Promise.resolve<EvidenceClaim[]>([])),
    [projectId, Boolean(live)],
  );

  const graph = useAsync(
    () =>
      projectId && claimId && live
        ? live.evidenceClaimGraph(projectId, claimId)
        : Promise.resolve<EvidenceClaimGraph | null>(null),
    [projectId, claimId, Boolean(live)],
  );

  const trace = useAsync(
    () =>
      projectId && claimId && live
        ? live.evidenceClaimTrace(projectId, claimId)
        : Promise.resolve<EvidenceClaimTrace | null>(null),
    [projectId, claimId, Boolean(live)],
  );

  const claimColumns: TableColumn<EvidenceClaim>[] = [
    { key: "text", label: "论点", render: (row) => <span>{row.text}</span> },
    { key: "kind", label: "类型", width: "110px" },
    { key: "confidence", label: "置信度", width: "90px", align: "right", render: (row) => Number(row.confidence ?? 0).toFixed(2) },
    { key: "createdAt", label: "创建时间", width: "170px" },
  ];

  const node = graph.data;
  const tr = trace.data;

  return (
    <>
      <PageHeader
        icon="evidence"
        title="证据图谱"
        subtitle="论点 → 证据 → 原始文献 → DOI/URL → 页码"
        actions={
          <Button
            size="sm"
            icon="refresh"
            onClick={() => {
              claims.reload();
              graph.reload();
              trace.reload();
            }}
          >
            刷新
          </Button>
        }
      />
      <PageBody>
        <LiveGuard
          live={Boolean(live)}
          title="需要本地运行时"
          message="证据图谱由本机侧车持久化，当前宿主没有可用运行时。"
        />

        <DataCard title="选择项目与论点" icon="projects" subtitle="图谱数据直接来自 SQLite evidence_* 表">
          <div className="rf-form-grid">
            <Field label="科研项目" required>
              <Select
                value={projectId}
                onChange={(event) => {
                  setProjectId(event.target.value);
                  setClaimId("");
                }}
                options={(projects.data ?? []).map((item) => ({ value: item.id, label: item.name || item.id }))}
              />
            </Field>
            <Field label="论点">
              <Select
                value={claimId}
                onChange={(event) => setClaimId(event.target.value)}
                options={(claims.data ?? []).map((item) => ({ value: item.claimId, label: item.text.slice(0, 48) }))}
              />
            </Field>
          </div>
          {projects.error ? <p className="rf-form-error">{projects.error}</p> : null}
          {claims.error ? <p className="rf-form-error">{claims.error}</p> : null}
        </DataCard>

        <div className="rf-spacer-md" />

        <SectionTitle title="论点列表" hint={claims.data ? `${claims.data.length} 条` : undefined} />
        <DataCard title="论点" icon="list">
          {claims.loading ? (
            <LoadingState label="读取论点…" />
          ) : claims.error ? (
            <ErrorState message={claims.error} onRetry={claims.reload} />
          ) : (
            <Table
              columns={claimColumns}
              rows={claims.data ?? []}
              rowKey={(row) => row.claimId}
              onRowClick={(row) => setClaimId(row.claimId)}
              empty={<EmptyState icon="evidence" title="暂无论点" message="先在证据页或论文工作台添加论点。" />}
            />
          )}
        </DataCard>

        <div className="rf-spacer-md" />

        <SectionTitle title="溯源结果" hint="只有来源 DOI 已核验且存在定位信息才算完全可追溯" />
        {!claimId ? (
          <EmptyState icon="evidence" title="请选择论点" message="选择一条论点查看其证据图谱与溯源链。" />
        ) : graph.loading ? (
          <LoadingState label="构建证据图谱…" />
        ) : graph.error ? (
          <ErrorState message={graph.error} onRetry={graph.reload} />
        ) : !node ? (
          <EmptyState icon="evidence" title="暂无图谱数据" />
        ) : (
          <>
            <PageGrid cols={4}>
              <StatCard label="验证状态" value={node.status} icon="shield" tone={STATUS_TONE[node.status] ?? "mute"} />
              <StatCard label="证据片段" value={node.evidence.length} icon="evidence" />
              <StatCard label="引用来源" value={node.citations.length} icon="literature" />
              <StatCard
                label="完全可追溯"
                value={tr ? (tr.fullyTraced ? "是" : "否") : "—"}
                icon="link"
                tone={tr?.fullyTraced ? "ok" : "warn"}
              />
            </PageGrid>

            <div className="rf-spacer-sm" />

            <DataCard title="论点" icon="evidence">
              <p>{node.claim.text}</p>
              <div className="rf-card-foot">
                <StatusBadge tone={STATUS_TONE[node.status] ?? "mute"} label={node.status} dot />
                <code>claim_id · {node.claim.claimId}</code>
              </div>
            </DataCard>

            <div className="rf-spacer-sm" />

            {node.evidence.length === 0 ? (
              <EmptyState icon="evidence" title="该论点暂无证据" message="证据关系必须由服务层显式建立，不能由模型自行声明。" />
            ) : (
              node.evidence.map((item) => (
                <DataCard
                  key={item.evidenceId}
                  title={`证据 · ${item.support}`}
                  icon="evidence"
                  subtitle={`sha256 ${(item.quoteSha256 ?? "").slice(0, 16)}…`}
                >
                  <p>{item.quote}</p>
                  <ul className="rf-kv-list">
                    <li>
                      <span>来源</span>
                      <strong>
                        {item.sources.length
                          ? item.sources.map((source) => source.title || source.doi || source.sourceId).join("; ")
                          : "无原始来源"}
                      </strong>
                    </li>
                    <li>
                      <span>DOI</span>
                      <code>{item.sources.map((source) => source.doi).filter(Boolean).join(", ") || "—"}</code>
                    </li>
                    <li>
                      <span>定位</span>
                      <code>
                        {item.locators.length
                          ? item.locators
                              .map((locator) => `${locator.kind}${locator.page ? ` p.${locator.page}` : ""}${locator.section ? ` §${locator.section}` : ""}`)
                              .join("; ")
                          : "locator 缺失"}
                      </code>
                    </li>
                  </ul>
                </DataCard>
              ))
            )}

            <div className="rf-spacer-sm" />

            <DataCard title="溯源链" icon="branch" subtitle="Claim → Evidence → Source → Locator">
              {trace.loading ? (
                <LoadingState label="读取溯源链…" />
              ) : trace.error ? (
                <ErrorState message={trace.error} onRetry={trace.reload} />
              ) : !tr || tr.chains.length === 0 ? (
                <EmptyState icon="branch" title="暂无可追溯链" message="证据尚未关联到任何原始来源。" />
              ) : (
                <ul className="rf-kv-list">
                  {tr.chains.map((chain, index) => (
                    <li key={`${chain.evidenceId}-${chain.sourceId}-${index}`}>
                      <span>{chain.title || chain.sourceId}</span>
                      <strong>
                        DOI {chain.doi || "—"} · {chain.sourceVerified ? "来源已核验" : "来源未核验"} ·{" "}
                        {chain.locatorPresent ? "定位存在" : "定位缺失"}
                      </strong>
                    </li>
                  ))}
                </ul>
              )}
            </DataCard>
          </>
        )}
      </PageBody>
    </>
  );
}
