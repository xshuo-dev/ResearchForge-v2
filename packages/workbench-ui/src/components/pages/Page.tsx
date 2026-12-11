import type { ReactNode } from "react";

import { useT } from "../../lib/i18n";
import { Icon, type IconName } from "../../lib/icons";
import { Button } from "../ui/Button";
import { useWorkbench } from "../WorkbenchContext";
import type { BadgeTone } from "../ui/Data";

export interface PageHeaderProps {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  icon?: IconName;
}

/** Consistent page header with title, subtitle and action row. */
export function PageHeader({ title, subtitle, actions, icon }: PageHeaderProps) {
  return (
    <header className="rf-page-header">
      <div className="rf-page-header-main">
        {icon ? <span className="rf-page-header-icon"><Icon name={icon} size={20} /></span> : null}
        <div>
          <h2>{title}</h2>
          {subtitle ? <p>{subtitle}</p> : null}
        </div>
      </div>
      {actions ? <div className="rf-page-header-actions">{actions}</div> : null}
    </header>
  );
}

export interface PageBodyProps {
  children: ReactNode;
  className?: string;
  padded?: boolean;
}

/** Page content area, scrollable and scoped for absolute panels. */
export function PageBody({ children, className, padded = true }: PageBodyProps) {
  return (
    <div className={["rf-page-body", padded ? "is-padded" : "is-flush", className ?? ""].filter(Boolean).join(" ")}>
      {children}
    </div>
  );
}

export interface PageGridProps {
  children: ReactNode;
  cols?: number | string;
  className?: string;
}

/** Responsive grid for cards and columns. */
export function PageGrid({ children, cols = 2, className }: PageGridProps) {
  return <div className={["rf-page-grid", `rf-page-grid--${cols}`, className ?? ""].filter(Boolean).join(" ")}>{children}</div>;
}

export interface StatCardProps {
  label: ReactNode;
  value: ReactNode;
  hint?: ReactNode;
  icon?: IconName;
  tone?: BadgeTone;
  className?: string;
}

/** Compact KPI card used on the dashboard and summaries. */
export function StatCard({ label, value, hint, icon, tone = "mute", className }: StatCardProps) {
  return (
    <div className={["rf-stat", `rf-stat--${tone}`, className ?? ""].filter(Boolean).join(" ")}>
      <div className="rf-stat-top">
        <span className="rf-stat-label">{label}</span>
        {icon ? <span className="rf-stat-icon"><Icon name={icon} size={16} /></span> : null}
      </div>
      <div className="rf-stat-value">{value}</div>
      {hint ? <div className="rf-stat-hint">{hint}</div> : null}
    </div>
  );
}

export interface SectionTitleProps {
  title: ReactNode;
  hint?: ReactNode;
  right?: ReactNode;
}

export function SectionTitle({ title, hint, right }: SectionTitleProps) {
  return (
    <div className="rf-section-title">
      <div>
        <h3>{title}</h3>
        {hint ? <p>{hint}</p> : null}
      </div>
      {right}
    </div>
  );
}

export interface DevStatusProps {
  title: ReactNode;
  message: ReactNode;
  hint?: ReactNode;
  icon?: IconName;
}

/**
 * Explicit, honest placeholder for a surface whose backend is not yet wired
 * through the client contract. It never imitates working data.
 */
export function DevStatus({ title, message, hint, icon = "chip" }: DevStatusProps) {
  return (
    <div className="rf-dev-status">
      <span className="rf-dev-status-icon"><Icon name={icon} size={20} /></span>
      <div>
        <strong>{title}</strong>
        <p>{message}</p>
        {hint ? <p className="rf-dev-status-hint">{hint}</p> : null}
      </div>
    </div>
  );
}

/** Guard wrapper: shows a clear "no live runtime" state when a page needs one. */
export function LiveGuard({ children, live, title, message }: { children?: ReactNode; live: boolean; title: string; message: string }) {
  const { navigate } = useWorkbench();
  const t = useT();
  if (live) return <>{children}</>;
  return (
    <div className="rf-live-guard">
      <div className="rf-live-guard-head">
        <span className="rf-dev-status-icon"><Icon name="alert" size={20} /></span>
        <div className="rf-live-guard-body">
          <strong>{title}</strong>
          <p>{message}</p>
        </div>
      </div>
      <div className="rf-live-guard-preview">
        <p className="rf-live-guard-preview-title">{t("page.liveGuard.previewTitle")}</p>
        <ol className="rf-live-guard-steps">
          {["page.liveGuard.step1", "page.liveGuard.step2", "page.liveGuard.step3"].map((key, index) => (
            <li key={key}>
              <span className="rf-live-guard-index">{index + 1}</span>
              <span>{t(key)}</span>
            </li>
          ))}
        </ol>
      </div>
      <div className="rf-live-guard-foot">
        <div className="rf-live-guard-actions">
          <Button size="sm" icon="activity" onClick={() => navigate("/runtime")}>{t("page.liveGuard.runtime")}</Button>
          <Button size="sm" variant="ghost" icon="settings" onClick={() => navigate("/settings")}>{t("page.liveGuard.settings")}</Button>
        </div>
        <p className="rf-live-guard-hint">{t("page.liveGuard.hint")}</p>
      </div>
    </div>
  );
}
