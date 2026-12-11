import { useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { Icon, type IconName } from "../../lib/icons";
import { formatBytes, stateTone, useRelativeTime, useStateLabel } from "../../lib/format";
import { useT } from "../../lib/i18n";
import { PageBody, PageHeader, PageGrid, StatCard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, Skeleton, StatusBadge, Table, type BadgeTone, type TableColumn } from "../ui/Data";
import { Button } from "../ui/Button";

export default function Dashboard() {
  const { client, live, boot, runs, navigate, notify } = useWorkbench();
  const t = useT();
  const stateLabel = useStateLabel();
  const relativeTime = useRelativeTime();
  const [refreshing, setRefreshing] = useState(false);

  const projects = useAsync(
    () => (live ? live.listProjects() : Promise.resolve([])),
    [Boolean(live)],
  );

  const totalEvents = runs.reduce((sum, run) => sum + run.records, 0);
  const running = runs.filter((run) => run.state === "running").length;
  const failed = runs.filter((run) => run.state === "failed").length;

  const columns: TableColumn<(typeof runs)[number]>[] = [
    {
      key: "id",
      label: t("dashboard.table.run"),
      render: (row) => (
        <button className="rf-link-strong" onClick={() => navigate(`/workflows?run=${row.id}`)}>
          {row.id}
        </button>
      ),
    },
    {
      key: "state",
      label: t("dashboard.table.state"),
      render: (row) => <StatusBadge tone={stateTone(row.state) as BadgeTone} label={stateLabel(row.state)} dot />,
    },
    { key: "records", label: t("dashboard.table.events"), align: "right", render: (row) => row.records },
    { key: "bytes", label: t("dashboard.table.size"), align: "right", render: (row) => formatBytes(row.bytes) },
    { key: "modified", label: t("dashboard.table.updated"), render: (row) => relativeTime(row.modified_ms) },
  ];

  return (
    <>
      <PageHeader
        icon="dashboard"
        title={t("dashboard.title")}
        subtitle={t("dashboard.subtitle")}
        actions={
          <Button icon="refresh" onClick={async () => {
            setRefreshing(true);
            try {
              await client.bootstrap();
              // A silent success is indistinguishable from a dead button: the replay
              // data never changes, so the user needs the timestamp to see it worked.
              notify({
                tone: "ok",
                title: t("dashboard.refresh.done"),
                message: new Date().toLocaleTimeString(),
              });
              await navigate("/dashboard");
            } catch (cause) {
              notify({ tone: "bad", title: t("dashboard.refresh.failed"), message: client.errorMessage(cause) });
            } finally {
              setRefreshing(false);
            }
          }} loading={refreshing}>
            {t("dashboard.refresh.button")}
          </Button>
        }
      />
      <PageBody>
        {projects.error ? (
          <div className="rf-stack-sm">
            <ErrorState message={client.errorMessage(projects.error)} onRetry={projects.reload} />
          </div>
        ) : null}
        <PageGrid cols={4}>
          <StatCard label={t("dashboard.stats.runs")} value={runs.length} hint={`${running} ${t("dashboard.stats.runningSuffix")}`} icon="activity" tone="accent" />
          <StatCard
            label={t("dashboard.stats.executor")}
            value={boot?.app.modeLabel ?? t("dashboard.stats.initializing")}
            hint={boot?.sidecar ? `${t("dashboard.stats.sidecarPrefix")} :${boot.sidecar.port}` : t("dashboard.stats.notConnected")}
            icon="runtime"
            tone={boot?.app.mode === "live" ? "ok" : boot?.app.mode === "failed" ? "bad" : "warn"}
          />
          <StatCard
            label={t("dashboard.stats.projects")}
            value={projects.loading ? <Skeleton variant="pill" /> : projects.data ? projects.data.length : "—"}
            hint={live ? t("dashboard.stats.localProjects") : t("dashboard.stats.noLocalRuntime")}
            icon="projects"
          />
          <StatCard
            label={t("dashboard.stats.totalEvents")}
            value={totalEvents}
            hint={failed ? `${failed} ${t("dashboard.stats.failedSuffix")}` : t("dashboard.stats.allDone")}
            icon="list"
            tone={failed ? "warn" : "ok"}
          />
        </PageGrid>

        <div className="rf-spacer-md" />

        <PageGrid cols={2}>
          <DataCard
            title={t("dashboard.recentRuns.title")}
            subtitle={t("dashboard.recentRuns.subtitle")}
            icon="activity"
            actions={
              <Button size="sm" icon="list" onClick={() => navigate("/workflows")}>
                {t("dashboard.recentRuns.viewAll")}
              </Button>
            }
          >
            {runs.length === 0 ? (
              <EmptyState icon="inbox" title={t("dashboard.recentRuns.empty.title")} message={t("dashboard.recentRuns.empty.message")} action={{ label: t("dashboard.recentRuns.empty.action"), icon: "play", onClick: () => navigate("/workflows") }} />
            ) : (
              <Table columns={columns} rows={runs.slice(0, 8)} rowKey={(row) => row.id} compact />
            )}
          </DataCard>

          <DataCard title={t("dashboard.runtime.title")} subtitle={t("dashboard.runtime.subtitle")} icon="runtime">
            {!boot ? (
              <div className="rf-stack-sm">
                <Skeleton variant="title" />
                <LoadingState label={t("dashboard.runtime.loading")} />
              </div>
            ) : (
              <ul className="rf-kv-list">
                <li><span>{t("dashboard.runtime.mode")}</span><strong>{boot.app.modeLabel}</strong></li>
                <li><span>{t("dashboard.runtime.contract")}</span><code>{boot.contract.schema}</code></li>
                <li><span>{t("dashboard.runtime.python")}</span><code>{boot.app.runtime?.pythonVersion ?? "—"}</code></li>
                <li>
                  <span>{t("dashboard.runtime.sidecar")}</span>
                  <strong>{boot.sidecar ? `${boot.sidecar.endpoint}（${t("dashboard.runtime.pidSuffix")} ${boot.sidecar.pid}）` : t("dashboard.stats.notConnected")}</strong>
                </li>
                <li><span>{t("dashboard.runtime.workspace")}</span><code>{boot.root}</code></li>
              </ul>
            )}
            <div className="rf-card-foot">
              <Button size="sm" icon="runtime" onClick={() => navigate("/runtime")}>
                {t("dashboard.runtime.openButton")}
              </Button>
            </div>
          </DataCard>
        </PageGrid>

        <div className="rf-spacer-md" />

        <SectionTitle title={t("dashboard.shortcuts.title")} hint={t("dashboard.shortcuts.hint")} />
        <div className="rf-quick-grid">
          {[
            { id: "thesis", icon: "thesis", label: t("dashboard.shortcuts.thesis") },
            { id: "writing", icon: "writing", label: t("dashboard.shortcuts.writing") },
            { id: "literature", icon: "literature", label: t("dashboard.shortcuts.literature") },
            { id: "research", icon: "research", label: t("dashboard.shortcuts.research") },
            { id: "review", icon: "review", label: t("dashboard.shortcuts.review") },
            { id: "market", icon: "market", label: t("dashboard.shortcuts.market") },
          ].map((entry) => (
            <button key={entry.id} className="rf-quick-card" onClick={() => navigate(`/${entry.id}`)}>
              <span className="rf-quick-icon"><Icon name={entry.icon as IconName} size={18} /></span>
              <span>{entry.label}</span>
            </button>
          ))}
        </div>
      </PageBody>
    </>
  );
}

