import type { ReactNode } from "react";

import { Icon, type IconName } from "../../lib/icons";

export interface TabItem {
  id: string;
  label: ReactNode;
  icon?: IconName;
  count?: number;
  badge?: "dot";
}

export interface TabsProps {
  items: TabItem[];
  value: string;
  onChange: (id: string) => void;
  variant?: "line" | "pill";
  className?: string;
}

/** Segmented tab control used inside pages and panels. */
export function Tabs({ items, value, onChange, variant = "line", className }: TabsProps) {
  return (
    <div className={["rf-tabs", `rf-tabs--${variant}`, className ?? ""].filter(Boolean).join(" ")} role="tablist">
      {items.map((item) => {
        const active = item.id === value;
        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={active}
            className={["rf-tab", active ? "is-active" : ""].filter(Boolean).join(" ")}
            onClick={() => onChange(item.id)}
          >
            {item.icon ? <Icon name={item.icon} size={15} /> : null}
            <span>{item.label}</span>
            {item.count != null ? <span className="rf-tab-count">{item.count}</span> : null}
            {item.badge === "dot" ? <span className="rf-tab-dot" /> : null}
          </button>
        );
      })}
    </div>
  );
}

export interface Crumb {
  label: ReactNode;
  icon?: IconName;
  onClick?: () => void;
}

export interface BreadcrumbProps {
  items: Crumb[];
  className?: string;
}

/** Context trail, optionally clickable for the segments that have a handler. */
export function Breadcrumb({ items, className }: BreadcrumbProps) {
  return (
    <nav className={["rf-crumbs", className ?? ""].filter(Boolean).join(" ")} aria-label="面包屑">
      {items.map((item, index) => (
        <span key={index} className="rf-crumb">
          {item.icon ? <Icon name={item.icon} size={14} /> : null}
          {item.onClick ? (
            <button type="button" className="rf-crumb-link" onClick={item.onClick}>
              {item.label}
            </button>
          ) : (
            <span>{item.label}</span>
          )}
          {index < items.length - 1 ? <span className="rf-crumb-sep"><Icon name="chevronRight" size={13} /></span> : null}
        </span>
      ))}
    </nav>
  );
}

export default Tabs;
