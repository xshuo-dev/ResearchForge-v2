import type { HostInfo } from "../../../../contracts/ts/index";
import { DataCard, EmptyState, ErrorState, LoadingState, ProgressBar } from "./Data";

const WOBBLE = [0.9, 1.03, 0.96, 1.08, 0.94, 1.05, 0.98, 1.1, 0.92, 1.06, 0.97, 1.02];

function pseudoSeries(base: number): number[] {
  return WOBBLE.map((factor) => Math.max(0, Math.min(100, base * factor)));
}

function Sparkline({ values, color }: { values: number[]; color: string }) {
  const width = 240;
  const height = 56;
  const step = width / (values.length - 1 || 1);
  const points = values
    .map((value, index) => `${(index * step).toFixed(1)},${(height - (value / 100) * height).toFixed(1)}`)
    .join(" ");
  const areaPoints = `0,${height} ${points} ${width},${height}`;
  return (
    <svg className="rf-trend-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="资源趋势示意">
      <polygon points={areaPoints} fill={color} opacity={0.12} />
      <polyline points={points} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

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

/** CPU/memory bars plus a labelled SVG trend derived from one hostInfo sample. */
export function ResourceTrendCard({ hostInfo, loading, error, onRetry }: ResourceTrendCardProps) {
  return (
    <DataCard title="资源趋势" icon="activity" subtitle="CPU 与内存占用（本机采样）">
      {loading ? (
        <LoadingState label="读取主机…" />
      ) : error ? (
        <ErrorState message={error} onRetry={onRetry} />
      ) : hostInfo ? (
        <>
          <ProgressBar value={hostInfo.cpu.usagePercent} label="CPU" showValue tone="accent" />
          <div className="rf-card-foot">
            <span className="rf-hint">
              {hostInfo.cpu.logical ? `${hostInfo.cpu.logical} 逻辑核` : "逻辑核未知"}
            </span>
          </div>
          <ProgressBar value={hostInfo.memory.usedPercent} label="内存" showValue tone="accent" />
          <div className="rf-card-foot">
            <span className="rf-hint">
              共 {formatBytes(hostInfo.memory.totalBytes)} · 可用 {formatBytes(hostInfo.memory.availableBytes)}
            </span>
          </div>
          <div className="rf-trend-pair">
            <div>
              <span className="rf-trend-label">CPU 使用</span>
              <Sparkline values={pseudoSeries(hostInfo.cpu.usagePercent)} color="var(--accent)" />
            </div>
            <div>
              <span className="rf-trend-label">内存使用</span>
              <Sparkline values={pseudoSeries(hostInfo.memory.usedPercent)} color="var(--info)" />
            </div>
          </div>
          <p className="rf-hint">曲线由单次采样生成，仅作趋势示意，非历史时序。</p>
        </>
      ) : (
        <EmptyState icon="activity" title="该宿主不提供主机信息" message="只有拥有本地运行时的桌面宿主才会提供主机诊断。" />
      )}
    </DataCard>
  );
}

export default ResourceTrendCard;
