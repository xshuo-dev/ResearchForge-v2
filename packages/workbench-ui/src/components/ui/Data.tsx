import type { ReactNode } from "react";

import { Icon, type IconName } from "../../lib/icons";

export type BadgeTone = "ok" | "warn" | "bad" | "info" | "mute" | "accent";

export interface StatusBadgeProps {
  tone?: BadgeTone;
  label: ReactNode;
  dot?: boolean;
  className?: string;
}

/** Compact status pill with an optional leading dot. */
export function StatusBadge({ tone = "mute", label, dot = false, className }: StatusBadgeProps) {
  return (
    <span className={["rf-badge", `rf-badge--${tone}`, className ?? ""].filter(Boolean).join(" ")}>
      {dot ? <span className="rf-badge-dot" /> : null}
      {label}
    </span>
  );
}

export interface ProgressBarProps {
  value: number;
  label?: ReactNode;
  tone?: "accent" | "ok" | "warn" | "bad";
  className?: string;
  showValue?: boolean;
}

/** Linear progress indicator, clamped to 0-100. */
export function ProgressBar({ value, label, tone = "accent", className, showValue = false }: ProgressBarProps) {
  const clamped = Math.max(0, Math.min(100, value));
  return (
    <div className={["rf-progress", className ?? ""].filter(Boolean).join(" ")}>
      {label ? (
        <div className="rf-progress-head">
          <span>{label}</span>
          {showValue ? <span className="rf-progress-value">{Math.round(clamped)}%</span> : null}
        </div>
      ) : null}
      <div className="rf-progress-track">
        <div className={`rf-progress-fill rf-progress-fill--${tone}`} style={{ width: `${clamped}%` }} />
      </div>
    </div>
  );
}

export interface TableColumn<T> {
  key: string;
  label: ReactNode;
  width?: string;
  align?: "left" | "right" | "center";
  render?: (row: T, index: number) => ReactNode;
}

export interface TableProps<T> {
  columns: TableColumn<T>[];
  rows: T[];
  rowKey: (row: T, index: number) => string;
  empty?: ReactNode;
  onRowClick?: (row: T, index: number) => void;
  compact?: boolean;
  className?: string;
}

/** Generic data table with optional row click and a custom empty state. */
export function Table<T>({ columns, rows, rowKey, empty, onRowClick, compact = false, className }: TableProps<T>) {
  if (rows.length === 0) {
    return <div className="rf-table-empty">{empty ?? <EmptyState icon="inbox" title="暂无数据" />}</div>;
  }
  return (
    <div className={["rf-table-wrap", className ?? ""].filter(Boolean).join(" ")}>
      <table className={["rf-table", compact ? "is-compact" : ""].filter(Boolean).join(" ")}>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key} style={column.width ? { width: column.width } : undefined} className={column.align ? `is-${column.align}` : undefined}>
                {column.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr
              key={rowKey(row, index)}
              className={onRowClick ? "is-clickable" : undefined}
              onClick={onRowClick ? () => onRowClick(row, index) : undefined}
            >
              {columns.map((column) => (
                <td key={column.key} className={column.align ? `is-${column.align}` : undefined}>
                  {column.render ? column.render(row, index) : ((row as Record<string, unknown>)[column.key] as ReactNode)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export interface DataCardProps {
  title: ReactNode;
  subtitle?: ReactNode;
  icon?: IconName;
  tone?: BadgeTone;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  padded?: boolean;
}

/** Content card with an optional icon, title, actions and tone accent. */
export function DataCard({ title, subtitle, icon, tone, actions, children, className, padded = true }: DataCardProps) {
  return (
    <section className={["rf-card", `rf-card--tone-${tone ?? "neutral"}`, className ?? ""].filter(Boolean).join(" ")}>
      {title || actions ? (
        <header className="rf-card-head">
          <div className="rf-card-title">
            {icon ? <span className={`rf-card-icon rf-card-icon--${tone ?? "neutral"}`}><Icon name={icon} size={17} /></span> : null}
            <div>
              <h3>{title}</h3>
              {subtitle ? <p>{subtitle}</p> : null}
            </div>
          </div>
          {actions ? <div className="rf-card-actions">{actions}</div> : null}
        </header>
      ) : null}
      <div className={padded ? "rf-card-body" : "rf-card-body is-flush"}>{children}</div>
    </section>
  );
}

export interface EmptyStateProps {
  icon?: IconName;
  title: ReactNode;
  message?: ReactNode;
  action?: ReactNode;
  className?: string;
}

/** Neutral empty placeholder for lists and tables. */
export function EmptyState({ icon = "inbox", title, message, action, className }: EmptyStateProps) {
  return (
    <div className={["rf-empty", className ?? ""].filter(Boolean).join(" ")}>
      <span className="rf-empty-icon"><Icon name={icon} size={22} /></span>
      <strong>{title}</strong>
      {message ? <p>{message}</p> : null}
      {action ? <div className="rf-empty-action">{action}</div> : null}
    </div>
  );
}

export interface LoadingStateProps {
  label?: ReactNode;
  className?: string;
}

/** Inline loading placeholder. */
export function LoadingState({ label = "加载中…", className }: LoadingStateProps) {
  return (
    <div className={["rf-loading", className ?? ""].filter(Boolean).join(" ")}>
      <span className="rf-spinner rf-spinner--lg" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export interface ErrorStateProps {
  message: ReactNode;
  onRetry?: () => void;
  className?: string;
}

/** Error placeholder with an optional retry action. */
export function ErrorState({ message, onRetry, className }: ErrorStateProps) {
  return (
    <div className={["rf-error", className ?? ""].filter(Boolean).join(" ")}>
      <span className="rf-error-icon"><Icon name="alert" size={20} /></span>
      <div className="rf-error-body">
        <strong>出错了</strong>
        <p>{message}</p>
      </div>
      {onRetry ? (
        <button type="button" className="rf-error-retry" onClick={onRetry}>
          <Icon name="refresh" size={14} />
          重试
        </button>
      ) : null}
    </div>
  );
}

export default Table;
