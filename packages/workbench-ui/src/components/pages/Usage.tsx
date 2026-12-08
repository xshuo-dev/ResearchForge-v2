import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { useT } from "../../lib/i18n";
import { formatBytes, formatTime } from "../../lib/format";
import type { HostInfo, RuntimeInfo } from "../../../../contracts/ts/index";
import { PageBody, PageHeader, PageGrid, StatCard, DevStatus, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, ProgressBar } from "../ui/Data";
import { ResourceTrendCard } from "../ui/ResourceTrend";

export default function Usage() {
  const { live, client } = useWorkbench();
  const t = useT();

  const runtime = useAsync(
    () => (live?.runtimeInfo ? live.runtimeInfo() : client.runtimeInfo ? client.runtimeInfo() : Promise.resolve<RuntimeInfo | null>(null)),
    [Boolean(live?.runtimeInfo), Boolean(client.runtimeInfo)],
  );
  const host = useAsync(
    () => (live ? live.hostInfo() : Promise.resolve<HostInfo | null>(null)),
    [Boolean(live)],
  );

  const info = runtime.data ?? null;
  const hostInfo = host.data ?? null;
  // Without a sidecar/host there is nothing to chart; show one clear notice
  // instead of three separate empty cards.
  const noRuntime = !hostInfo && !info;

  return (
    <>
      <PageHeader icon="usage" title={t("usage.title")} subtitle={t("usage.subtitle")} />
      <PageBody>
        <PageGrid cols={4}>
          <StatCard label={t("usage.runtime")} value={info?.status ?? "—"} hint={info?.processId ? `PID ${info.processId}` : t("usage.notConnected")} icon="runtime" tone={info?.status === "live" ? "ok" : "warn"} />
          <StatCard label={t("usage.host")} value={hostInfo?.os.hostname ?? "—"} hint={hostInfo?.os.platform ?? t("usage.notRead")} icon="chip" />
          <StatCard label={t("usage.memory")} value={hostInfo ? `${Math.round(hostInfo.memory.usedPercent)}%` : "—"} hint={hostInfo ? formatBytes(hostInfo.memory.totalBytes - hostInfo.memory.availableBytes) : undefined} icon="activity" tone="accent" />
          <StatCard label={t("usage.cpu")} value={hostInfo ? `${Math.round(hostInfo.cpu.usagePercent)}%` : "—"} hint={hostInfo?.cpu.logical ? `${hostInfo.cpu.logical} ${t("usage.cpuLogical")}` : undefined} icon="chart" />
        </PageGrid>

        <div className="rf-spacer-md" />

        <DevStatus
          icon="usage"
          title={t("usage.cloud.title")}
          message={t("usage.cloud.message")}
          hint={t("usage.cloud.hint")}
        />

        <div className="rf-spacer-md" />

        <SectionTitle title={t("usage.hostResources")} hint={t("usage.hostResourcesHint")} />
        {noRuntime ? null : (
          <PageGrid cols={2}>

            <DataCard title={t("usage.memoryCard")} icon="activity" subtitle={t("usage.memoryCardSub")}>
              {host.loading ? (
                <LoadingState label={t("usage.readingHost")} />
              ) : host.error ? (
                <ErrorState message={host.error} onRetry={host.reload} />
              ) : hostInfo ? (
                <>
                  <ProgressBar value={hostInfo.memory.usedPercent} label={t("usage.memoryUsed")} showValue tone="accent" />
                  <div className="rf-card-foot">
                    <span className="rf-hint">{t("usage.memoryTotal")} {formatBytes(hostInfo.memory.totalBytes)} · {t("usage.memoryAvail")} {formatBytes(hostInfo.memory.availableBytes)}</span>
                  </div>
                </>
              ) : (
                <EmptyState icon="activity" title={t("usage.hostEmptyTitle")} message={t("usage.hostEmptyMessage")} />
              )}
            </DataCard>

            <DataCard title={t("usage.diskRuntime")} icon="folder" subtitle={t("usage.diskRuntimeSub")}>
              {info ? (
                <ul className="rf-kv-list">
                  <li><span>{t("usage.runtimeCard")}</span><strong>{info.status}</strong></li>
                  <li><span>{t("usage.interpreter")}</span><code>{info.runtime?.pythonPath ?? "—"}</code></li>
                  <li><span>{t("usage.workspaceRoot")}</span><code>{info.workspaceRoot}</code></li>
                  <li><span>{t("usage.capturedAt")}</span><strong>{formatTime(info.capturedAtUnix * 1000)}</strong></li>
                  {hostInfo?.disk ? (
                    <li>
                      <span>{t("usage.disk")} {hostInfo.disk.root}</span>
                      <strong>{formatBytes(hostInfo.disk.freeBytes)} {t("usage.diskFree")}</strong>
                    </li>
                  ) : null}
                </ul>
              ) : (
                <EmptyState icon="folder" title={t("usage.notConnectedRuntime")} message={t("usage.notConnectedMsg")} />
              )}
            </DataCard>
          </PageGrid>
        )}

        <div className="rf-spacer-md" />

        {noRuntime ? null : <ResourceTrendCard hostInfo={hostInfo} loading={host.loading} error={host.error} onRetry={host.reload} />}
      </PageBody>
    </>
  );
}
