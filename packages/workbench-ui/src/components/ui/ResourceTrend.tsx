import type { HostInfo } from "../../../../contracts/ts/index";
import { useT } from "../../lib/i18n";
import { DataCard, EmptyState, ErrorState, LoadingState, ProgressBar } from "./Data";

function formatBytes(bytes: number): string {
  if (bytes >= 1 << 30) return `${(bytes / (1 << 30)).toFixed(1)} GB`;
  if (bytes >= 1 << 20) return `${(bytes / (1 << 20)).toFixed(1)} MB`;
  if (bytes >= 1 << 10) return `${(bytes / (1 << 10)).toFixed(1)} KB`;
  return `${bytes} B`;
}

export interface ResourceTrendCardProps {
  hostInfo: HostInfo | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

/**
 * Real host resources from one sample.
 *
 * The card used to draw a sparkline wobbled around a single value, which read as
 * a time series that never existed. It now shows the sample itself: a bar and a
 * plain number for CPU and memory, labelled as one reading.
 */
export function ResourceTrendCard({ hostInfo, loading, error, onRetry }: ResourceTrendCardProps) {
  const t = useT();
  return (
    <DataCard title={t("rtd.title")} icon="activity" subtitle={t("rtd.subtitle")}>
      {loading ? (
        <LoadingState label={t("rtd.loading")} />
      ) : error ? (
        <ErrorState message={error} onRetry={onRetry} />
      ) : hostInfo ? (
        <>
          <ProgressBar value={hostInfo.cpu.usagePercent} label={t("rtd.cpu")} showValue tone="accent" />
          <div className="rf-card-foot">
            <span className="rf-hint">
              {hostInfo.cpu.logical
                ? t("rtd.logicalCores", { n: hostInfo.cpu.logical })
                : t("rtd.logicalUnknown")}
            </span>
          </div>
          <ProgressBar value={hostInfo.memory.usedPercent} label={t("rtd.memory")} showValue tone="accent" />
          <div className="rf-card-foot">
            <span className="rf-hint">
              {t("rtd.memoryDetail", {
                total: formatBytes(hostInfo.memory.totalBytes),
                available: formatBytes(hostInfo.memory.availableBytes),
              })}
            </span>
          </div>
          <div className="rf-trend-pair">
            <div className="rf-stat">
              <div className="rf-stat-top">
                <span className="rf-stat-label">{t("rtd.cpuSample")}</span>
              </div>
              <div className="rf-stat-value">{Math.round(hostInfo.cpu.usagePercent)}%</div>
              <span className="rf-stat-hint">{t("rtd.sampleNote")}</span>
            </div>
            <div className="rf-stat">
              <div className="rf-stat-top">
                <span className="rf-stat-label">{t("rtd.memSample")}</span>
              </div>
              <div className="rf-stat-value">{Math.round(hostInfo.memory.usedPercent)}%</div>
              <span className="rf-stat-hint">{t("rtd.sampleNote")}</span>
            </div>
          </div>
        </>
      ) : (
        <EmptyState icon="activity" title={t("rtd.emptyTitle")} message={t("rtd.emptyMsg")} />
      )}
    </DataCard>
  );
}

export default ResourceTrendCard;
