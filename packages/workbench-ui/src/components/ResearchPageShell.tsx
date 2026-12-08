import type { ReactNode } from "react";

import { Icon } from "../lib/icons";
import { useT } from "../lib/i18n";
import { findNav } from "../lib/nav";

type Badge = "live" | "dev";

interface Props {
  path: string;
  children: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
}

const groupKeyForPath = (p: string): string => {
  if (p === "/" || p === "/conversation" || p === "/dashboard" || p === "/projects") return "navg.workspace";
  if (["/thesis", "/writing", "/literature"].includes(p)) return "navg.writing";
  if (["/skills", "/mcp", "/market", "/models"].includes(p)) return "navg.extend";
  if (["/agent", "/runtime", "/usage", "/settings"].includes(p)) return "navg.system";
  return "navg.research";
};

function badgeLabel(badge: Badge | undefined) {
  if (!badge) return null;
  return badge === "live" ? "LIVE" : "DEV";
}

/** Universal chrome for every research surface: context, source and status. */
export default function ResearchPageShell({ path, children, subtitle, actions }: Props) {
  const t = useT();
  const nav = findNav(path);
  const title = nav ? t(nav.labelKey) : "ResearchForge";
  const description = subtitle ?? (nav ? t(nav.descKey) : undefined);
  const groupLabel = t(groupKeyForPath(path));

  return (
    <div className="rf-research-shell" data-route={path}>
      <header className="rf-research-head">
        <div className="rf-research-head-main">
          <span className="rf-research-icon"><Icon name={nav?.icon ?? "research"} size={18} /></span>
          <div>
            <div className="rf-research-eyebrow">{groupLabel || "RESEARCHFORGE"}</div>
            <h2>{title}</h2>
            {description ? <p>{description}</p> : null}
          </div>
        </div>
        <div className="rf-research-head-actions">
          {nav?.badge ? <span className={`rf-surface-badge is-${nav.badge}`}>{badgeLabel(nav.badge)}</span> : null}
          {actions}
        </div>
      </header>
      <div className="rf-research-body">{children}</div>
    </div>
  );
}
