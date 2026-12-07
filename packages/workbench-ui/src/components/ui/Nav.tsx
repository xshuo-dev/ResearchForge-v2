import { useRef, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";

import { Icon, type IconName } from "../../lib/icons";
import { useT } from "../../lib/i18n";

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
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const focusTab = (index: number) => {
    if (items.length === 0) return;
    const next = (index + items.length) % items.length;
    onChange(items[next].id);
    requestAnimationFrame(() => tabRefs.current[next]?.focus());
  };

  const onKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    const index = items.findIndex((item) => item.id === value);
    if (index < 0) return;
    switch (event.key) {
      case "ArrowRight":
      case "ArrowDown":
        event.preventDefault();
        focusTab(index + 1);
        break;
      case "ArrowLeft":
      case "ArrowUp":
        event.preventDefault();
        focusTab(index - 1);
        break;
      case "Home":
        event.preventDefault();
        focusTab(0);
        break;
      case "End":
        event.preventDefault();
        focusTab(items.length - 1);
        break;
      default:
        break;
    }
  };

  return (
    <div
      className={["rf-tabs", `rf-tabs--${variant}`, className ?? ""].filter(Boolean).join(" ")}
      role="tablist"
      aria-orientation="horizontal"
      onKeyDown={onKeyDown}
    >
      {items.map((item, index) => {
        const active = item.id === value;
        return (
          <button
            key={item.id}
            ref={(el) => { tabRefs.current[index] = el; }}
            type="button"
            role="tab"
            id={`rf-tab-${item.id}`}
            aria-selected={active}
            tabIndex={active ? 0 : -1}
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
  const t = useT();
  return (
    <nav className={["rf-crumbs", className ?? ""].filter(Boolean).join(" ")} aria-label={t("navc.breadcrumb")}>
      {items.map((item, index) => (
        <span key={index} className="rf-crumb">
          {item.icon ? <Icon name={item.icon} size={14} /> : null}
          {item.onClick ? (
            <button type="button" className="rf-crumb-link" onClick={item.onClick}>
              {item.label}
            </button>
          ) : (
            <span aria-current={index === items.length - 1 ? "page" : undefined}>{item.label}</span>
          )}
          {index < items.length - 1 ? <span className="rf-crumb-sep"><Icon name="chevronRight" size={13} /></span> : null}
        </span>
      ))}
    </nav>
  );
}

export default Tabs;
