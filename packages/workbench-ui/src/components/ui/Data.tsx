import type { ReactNode } from "react";

import { Icon, type IconName } from "../../lib/icons";
import { useT, tStatic } from "../../lib/i18n";
import { Button } from "./Button";

export type BadgeTone = "ok" | "warn" | "bad" | "info" | "mute" | "accent";

export interface StatusBadgeProps {
  tone?: BadgeTone;
  label: ReactNode;
  dot?: boolean;
  className?: string;
}

/** One glyph per tone. Colour is a trend cue, never the only cue: the glyph and the
 *  label still describe the state when the hue is unavailable (print, greyscale
 *  display, colour-vision deficiency). Every tone must differ in shape too, so a
 *  glance can tell success from failure. */
const TONE_ICON: Record<BadgeTone, IconName> = {
  ok: "check",
  warn: "alert",
  bad: "close",
  info: "info",
  mute: "clock",
  accent: "spark",
};

/** Compact status pill with an optional leading glyph. */
export function StatusBadge({ tone = "mute", label, dot = false, className }: StatusBadgeProps) {
  return (
    <span className={["rf-badge", `rf-badge--${tone}`, className ?? ""].filter(Boolean).join(" ")}>
      {dot ? <Icon name={TONE_ICON[tone]} size={11} className="rf-badge-mark" aria-hidden /> : null}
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
      <div
        className="rf-progress-track"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(clamped)}
        aria-label={typeof label === "string" ? label : undefined}
      >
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
  /** Accessible name for the table; exposed via a visually hidden caption. */
  ariaLabel?: string;
}

/** Generic data table with optional row click and a custom empty state. */
export function Table<T>({ columns, rows, rowKey, empty, onRowClick, compact = false, className, ariaLabel }: TableProps<T>) {
  const t = useT();
  if (rows.length === 0) {
    return <div className="rf-table-empty">{empty ?? <EmptyState icon="inbox" title={t("data.tableEmpty")} />}</div>;
  }
  return (
    <div className={["rf-table-wrap", className ?? ""].filter(Boolean).join(" ")}>
      <table className={["rf-table", compact ? "is-compact" : ""].filter(Boolean).join(" ")}>
        {ariaLabel ? <caption className="sr-only">{ariaLabel}</caption> : null}
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key} scope="col" style={column.width ? { width: column.width } : undefined} className={column.align ? `is-${column.align}` : undefined}>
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
              tabIndex={onRowClick ? 0 : undefined}
              onClick={onRowClick ? () => onRowClick(row, index) : undefined}
              onKeyDown={
                onRowClick
                  ? (event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        onRowClick(row, index);
                      }
                    }
                  : undefined
              }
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
              <h2>{title}</h2>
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

export interface EmptyStateAction {
  label: string;
  icon?: IconName;
  onClick: () => void;
}

export interface EmptyStateProps {
  icon?: IconName;
  title: ReactNode;
  message?: ReactNode;
  /** Inline node, or a declarative action rendered as a "试试这个" button. */
  action?: ReactNode | EmptyStateAction;
  className?: string;
}

/** Neutral empty placeholder for lists and tables. */
/** Normalize the action union: a declarative EmptyStateAction renders as the
 *  "试试这个" CTA; any other ReactNode renders as-is. */
function normalizeAction(action: ReactNode | EmptyStateAction): ReactNode {
  if (action && typeof action === "object" && "onClick" in action && "label" in action) {
    const objectAction = action as EmptyStateAction;
    return (
      <>
        <span className="rf-empty-action-hint">{tStatic("data.tryThis")}</span>
        <Button icon={objectAction.icon} onClick={objectAction.onClick}>{objectAction.label}</Button>
      </>
    );
  }
  return action;
}

export function EmptyState({ icon = "inbox", title, message, action, className }: EmptyStateProps) {
  const actionObject = action && typeof action === "object" && "onClick" in (action as EmptyStateAction)
    ? (action as EmptyStateAction)
    : null;
  const t = useT();
  return (
    <div className={["rf-empty", className ?? ""].filter(Boolean).join(" ")}>
      <span className="rf-empty-icon"><Icon name={icon} size={22} /></span>
      <strong>{title}</strong>
      {message ? <p>{message}</p> : null}
      {actionObject ? (
        <div className="rf-empty-action">
          <span className="rf-empty-action-hint">{t("data.tryThis")}</span>
          <Button icon={actionObject.icon} onClick={actionObject.onClick}>{actionObject.label}</Button>
        </div>
      ) : action ? (
        <div className="rf-empty-action">{normalizeAction(action)}</div>
      ) : null}
    </div>
  );
}

export interface LoadingStateProps {
  label?: ReactNode;
  className?: string;
}

/** Inline loading placeholder. */
export function LoadingState({ label = "data.loading", className }: LoadingStateProps) {
  return (
    <div className={["rf-loading", className ?? ""].filter(Boolean).join(" ")} role="status" aria-live="polite">
      <span className="rf-spinner rf-spinner--lg" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export interface SkeletonProps {
  variant?: "text" | "title" | "pill" | "circle" | "block" | "row";
  width?: string | number;
  height?: string | number;
  className?: string;
}

/**
 * Content-shaped placeholder for surfaces that are still loading. It mirrors the
 * final layout instead of showing a spinner, which keeps the page from jumping
 * when data arrives.
 */
export function Skeleton({ variant = "text", width, height, className }: SkeletonProps) {
  return (
    <span
      className={["rf-skeleton", `rf-skeleton--${variant}`, className ?? ""].filter(Boolean).join(" ")}
      style={{ width, height }}
      aria-hidden="true"
    />
  );
}

export interface SkeletonTextProps {
  lines?: number;
  className?: string;
}

/** Stack of text lines with slightly varied widths for a natural rhythm. */
export function SkeletonText({ lines = 3, className }: SkeletonTextProps) {
  const widths = ["100%", "92%", "78%", "86%", "64%"];
  return (
    <span className={["rf-skeleton-stack", className ?? ""].filter(Boolean).join(" ")} aria-hidden="true">
      {Array.from({ length: lines }).map((_, index) => (
        <Skeleton key={index} variant="text" width={widths[index % widths.length]} />
      ))}
    </span>
  );
}

export interface SkeletonTableProps {
  rows?: number;
  columns?: number;
  className?: string;
}

/** Tabular placeholder matching the column count of the table it stands in for. */
export function SkeletonTable({ rows = 5, columns = 4, className }: SkeletonTableProps) {
  return (
    <div className={["rf-skeleton-stack", className ?? ""].filter(Boolean).join(" ")} aria-hidden="true">
      <Skeleton variant="row" height={26} />
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} style={{ display: "grid", gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`, gap: 12 }}>
          <Skeleton variant="row" height={30} />
        </div>
      ))}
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
  const t = useT();
  return (
    <div className={["rf-error", className ?? ""].filter(Boolean).join(" ")} role="alert">
      <span className="rf-error-icon"><Icon name="alert" size={20} /></span>
      <div className="rf-error-body">
        <strong>{t("data.errorTitle")}</strong>
        <p>{message}</p>
      </div>
      {onRetry ? (
        <button type="button" className="rf-error-retry" onClick={onRetry}>
          <Icon name="refresh" size={14} />
          {t("data.retry")}
        </button>
      ) : null}
    </div>
  );
}

export default Table;
