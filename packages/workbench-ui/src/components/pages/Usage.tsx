import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { formatBytes, formatTime } from "../../lib/format";
import type { HostInfo, RuntimeInfo } from "../../../../contracts/ts/index";
import { PageBody, PageHeader, PageGrid, StatCard, DevStatus, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, ProgressBar } from "../ui/Data";

export default function Usage() {
  const { live, client } = useWorkbench();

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

  return (
    <>
      <PageHeader icon="usage" title="用量与计费" subtitle="运行时用量、本地诊断与主机资源" />
      <PageBody>
        <PageGrid cols={4}>
          <StatCard label="运行时" value={info?.status ?? "—"} hint={info?.processId ? `PID ${info.processId}` : "未连接"} icon="runtime" tone={info?.status === "live" ? "ok" : "warn"} />
          <StatCard label="主机" value={hostInfo?.os.hostname ?? "—"} hint={hostInfo?.os.platform ?? "未读取"} icon="chip" />
          <StatCard label="内存占用" value={hostInfo ? `${Math.round(hostInfo.memory.usedPercent)}%` : "—"} hint={hostInfo ? formatBytes(hostInfo.memory.totalBytes - hostInfo.memory.availableBytes) : undefined} icon="activity" tone="accent" />
          <StatCard label="CPU 使用" value={hostInfo ? `${Math.round(hostInfo.cpu.usagePercent)}%` : "—"} hint={hostInfo?.cpu.logical ? `${hostInfo.cpu.logical} 逻辑核` : undefined} icon="chart" />
        </PageGrid>

        <div className="rf-spacer-md" />

        <DevStatus
          icon="usage"
          title="云端用量与计费尚未接入"
          message="当前仅展示本机运行时与主机资源的只读诊断。云端账单、配额与计费明细将在接入云控制台契约后提供。"
          hint="此处不显示任何预估或占位金额，避免误导。"
        />

        <div className="rf-spacer-md" />

        <SectionTitle title="主机资源" hint="本机 CPU、内存与磁盘" />
        <PageGrid cols={2}>
          <DataCard title="内存" icon="activity" subtitle="物理内存使用">
            {host.loading ? (
              <LoadingState label="读取主机…" />
            ) : host.error ? (
              <ErrorState message={host.error} onRetry={host.reload} />
            ) : hostInfo ? (
              <>
                <ProgressBar value={hostInfo.memory.usedPercent} label="已用" showValue tone="accent" />
                <div className="rf-card-foot">
                  <span className="rf-hint">共 {formatBytes(hostInfo.memory.totalBytes)} · 可用 {formatBytes(hostInfo.memory.availableBytes)}</span>
                </div>
              </>
            ) : (
              <EmptyState icon="activity" title="该宿主不提供主机信息" message="只有拥有本地运行时的桌面宿主才会提供主机诊断。" />
            )}
          </DataCard>

          <DataCard title="磁盘与运行时" icon="folder" subtitle="工作区磁盘与解释器">
            {info ? (
              <ul className="rf-kv-list">
                <li><span>运行时</span><strong>{info.status}</strong></li>
                <li><span>解释器</span><code>{info.runtime?.pythonPath ?? "—"}</code></li>
                <li><span>工作区根</span><code>{info.workspaceRoot}</code></li>
                <li><span>采集时间</span><strong>{formatTime(info.capturedAtUnix * 1000)}</strong></li>
                {hostInfo?.disk ? (
                  <li>
                    <span>磁盘 {hostInfo.disk.root}</span>
                    <strong>{formatBytes(hostInfo.disk.freeBytes)} 可用</strong>
                  </li>
                ) : null}
              </ul>
            ) : (
              <EmptyState icon="folder" title="未连接运行时" message="连接本机运行时后显示磁盘与解释器信息。" />
            )}
          </DataCard>
        </PageGrid>
      </PageBody>
    </>
  );
}
