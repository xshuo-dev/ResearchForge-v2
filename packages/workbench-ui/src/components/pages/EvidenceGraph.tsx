import { useEffect, useState } from "react";

import type {
  EvidenceClaim,
  EvidenceClaimGraph,
  EvidenceClaimTrace,
  ProjectInfo,
} from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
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
  const t = useT();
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
    { key: "text", label: t("eg.claimCol"), render: (row) => <span>{row.text}</span> },
    { key: "kind", label: t("eg.kindCol"), width: "110px" },
    { key: "confidence", label: t("eg.confidenceCol"), width: "90px", align: "right", render: (row) => Number(row.confidence ?? 0).toFixed(2) },
    { key: "createdAt", label: t("eg.createdCol"), width: "170px" },
  ];

  const node = graph.data;
  const tr = trace.data;

  return (
    <>
      <PageHeader
        icon="evidence"
        title={t("eg.title")}
        subtitle={t("eg.subtitle")}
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
            {t("eg.refresh")}
          </Button>
        }
      />
      <PageBody>
        <LiveGuard
          live={Boolean(live)}
          title={t("eg.needRuntime")}
          message={t("eg.needRuntimeMsg")}
        />

        <DataCard title={t("eg.select")} icon="projects" subtitle={t("eg.selectSub")}>
          <div className="rf-form-grid">
            <Field label={t("eg.project")} required>
              <Select
                value={projectId}
                onChange={(event) => {
                  setProjectId(event.target.value);
                  setClaimId("");
                }}
                options={(projects.data ?? []).map((item) => ({ value: item.id, label: item.name || item.id }))}
              />
            </Field>
            <Field label={t("eg.claim")}>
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

        <SectionTitle title={t("eg.claimsTitle")} hint={claims.data ? t("eg.claimsHint", { n: claims.data.length }) : undefined} />
        <DataCard title={t("eg.claim")} icon="list">
          {claims.loading ? (
            <LoadingState label={t("eg.loadingClaims")} />
          ) : claims.error ? (
            <ErrorState message={claims.error} onRetry={claims.reload} />
          ) : (
            <Table
              columns={claimColumns}
              rows={claims.data ?? []}
              rowKey={(row) => row.claimId}
              onRowClick={(row) => setClaimId(row.claimId)}
              empty={<EmptyState icon="evidence" title={t("eg.noClaims")} message={t("eg.noClaimsMsg")} />}
            />
          )}
        </DataCard>

        <div className="rf-spacer-md" />

        <SectionTitle title={t("eg.traceTitle")} hint={t("eg.traceHint")} />
        {!claimId ? (
          <EmptyState icon="evidence" title={t("eg.pickClaim")} message={t("eg.pickClaimMsg")} />
        ) : graph.loading ? (
          <LoadingState label={t("eg.loadingGraph")} />
        ) : graph.error ? (
          <ErrorState message={graph.error} onRetry={graph.reload} />
        ) : !node ? (
          <EmptyState icon="evidence" title={t("eg.noGraph")} />
        ) : (
          <>
            <PageGrid cols={4}>
              <StatCard label={t("eg.status")} value={node.status} icon="shield" tone={STATUS_TONE[node.status] ?? "mute"} />
              <StatCard label={t("eg.evidenceCount")} value={node.evidence.length} icon="evidence" />
              <StatCard label={t("eg.citationCount")} value={node.citations.length} icon="literature" />
              <StatCard
                label={t("eg.fullyTraced")}
                value={tr ? (tr.fullyTraced ? t("eg.fullyTracedYes") : t("eg.fullyTracedNo")) : "—"}
                icon="link"
                tone={tr?.fullyTraced ? "ok" : "warn"}
              />
            </PageGrid>

            <div className="rf-spacer-sm" />

            <DataCard title={t("eg.claim")} icon="evidence">
              <p>{node.claim.text}</p>
              <div className="rf-card-foot">
                <StatusBadge tone={STATUS_TONE[node.status] ?? "mute"} label={node.status} dot />
                <code>claim_id · {node.claim.claimId}</code>
              </div>
            </DataCard>

            <div className="rf-spacer-sm" />

            {node.evidence.length === 0 ? (
              <EmptyState icon="evidence" title={t("eg.noEvidence")} message={t("eg.noEvidenceMsg")} />
            ) : (
              node.evidence.map((item) => (
                <DataCard
                  key={item.evidenceId}
                  title={t("eg.evidenceOf", { support: item.support })}
                  icon="evidence"
                  subtitle={t("eg.shaPrefix", { sha: (item.quoteSha256 ?? "").slice(0, 16) })}
                >
                  <p>{item.quote}</p>
                  <ul className="rf-kv-list">
                    <li>
                      <span>{t("eg.source")}</span>
                      <strong>
                        {item.sources.length
                          ? item.sources.map((source) => source.title || source.doi || source.sourceId).join("; ")
                          : t("eg.noSource")}
                      </strong>
                    </li>
                    <li>
                      <span>{t("eg.doi")}</span>
                      <code>{item.sources.map((source) => source.doi).filter(Boolean).join(", ") || "—"}</code>
                    </li>
                    <li>
                      <span>{t("eg.locator")}</span>
                      <code>
                        {item.locators.length
                          ? item.locators
                              .map((locator) => `${locator.kind}${locator.page ? ` p.${locator.page}` : ""}${locator.section ? ` §${locator.section}` : ""}`)
                              .join("; ")
                          : t("eg.locatorMissing")}
                      </code>
                    </li>
                  </ul>
                </DataCard>
              ))
            )}

            <div className="rf-spacer-sm" />

            <DataCard title={t("eg.chainTitle")} icon="branch" subtitle={t("eg.chainSub")}>
              {trace.loading ? (
                <LoadingState label={t("eg.loadingChain")} />
              ) : trace.error ? (
                <ErrorState message={trace.error} onRetry={trace.reload} />
              ) : !tr || tr.chains.length === 0 ? (
                <EmptyState icon="branch" title={t("eg.noChains")} message={t("eg.noChainsMsg")} />
              ) : (
                <ul className="rf-kv-list">
                  {tr.chains.map((chain, index) => (
                    <li key={`${chain.evidenceId}-${chain.sourceId}-${index}`}>
                      <span>{chain.title || chain.sourceId}</span>
                      <strong>
                        DOI {chain.doi || "—"} · {chain.sourceVerified ? t("eg.sourceVerified") : t("eg.sourceUnverified")} ·{" "}
                        {chain.locatorPresent ? t("eg.locatorPresent") : t("eg.locatorAbsent")}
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
