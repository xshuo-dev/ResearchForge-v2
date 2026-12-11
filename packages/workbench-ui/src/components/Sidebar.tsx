import { useEffect, useMemo, useRef, useState } from "react";

import type { FileNode, History, RunInfo } from "../lib/types";
import { useT } from "../lib/i18n";
import { useWorkbench } from "./WorkbenchContext";
import { BrandMark, BrandWordmark } from "./Brand";
import { Icon } from "../lib/icons";
import { NAV_GROUPS, type NavItem } from "../lib/nav";
import { formatBytes, stateTone, useRelativeTime, useStateLabel } from "../lib/format";

interface Props {
  activePath: string;
  onNavigate: (path: string) => void;
  runs: RunInfo[];
  history: History;
  selected: string | null;
  root: string;
  storeDir: string;
  runtimeLabel: string;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onSelect: (runId: string) => void;
  onClearHistory: () => void;
}

export default function Sidebar({
  activePath,
  onNavigate,
  runs,
  history,
  selected,
  root,
  storeDir,
  runtimeLabel,
  collapsed,
  onToggleCollapse,
  onSelect,
  onClearHistory,
}: Props) {
  const t = useT();
  const { theme } = useWorkbench();
  const brandVariant = theme === "dark" ? "dark" : "light";
  const stateLabel = useStateLabel();
  const relativeTime = useRelativeTime();
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>(
    Object.fromEntries(NAV_GROUPS.map((group) => [group.id, true])),
  );
  const [runsOpen, setRunsOpen] = useState(true);
  const activeRef = useRef<HTMLButtonElement | null>(null);

  // Keep the active route visible when the sidebar has more items than the viewport.
  useEffect(() => {
    activeRef.current?.scrollIntoView({ block: "nearest" });
  }, [activePath]);

  const historyById = useMemo(() => {
    const map = new Map<string, History["entries"][number]>();
    for (const entry of history.entries) map.set(entry.runId, entry);
    return map;
  }, [history]);

  const ordered = useMemo(() => {
    const historyOrder = history.entries.map((entry) => entry.runId);
    return [...runs].sort((a, b) => {
      const ai = historyOrder.indexOf(a.id);
      const bi = historyOrder.indexOf(b.id);
      if (ai !== -1 && bi !== -1) return ai - bi;
      if (ai !== -1) return -1;
      if (bi !== -1) return 1;
      return b.modified_ms - a.modified_ms;
    });
  }, [runs, history]);

  const toggleGroup = (id: string) =>
    setOpenGroups((prev) => ({ ...prev, [id]: !prev[id] }));

  const renderNavItem = (item: NavItem) => {
    const active = activePath === item.path;
    return (
      <button
        key={item.id}
        ref={active ? activeRef : undefined}
        className={["rf-nav-item", active ? "is-active" : ""].filter(Boolean).join(" ")}
        onClick={() => onNavigate(item.path)}
        title={t(item.descKey)}
        aria-label={t(item.labelKey)}
        aria-current={active ? "page" : undefined}
      >
        <span className="rf-nav-icon"><Icon name={item.icon} size={18} /></span>
        <span className="rf-nav-label">{t(item.labelKey)}</span>
        {item.badge ? <span className={`rf-nav-badge rf-nav-badge--${item.badge}`} /> : null}
      </button>
    );
  };

  return (
    <aside className={["rf-sidebar", collapsed ? "is-collapsed" : ""].filter(Boolean).join(" ")}>
      <div className="rf-brand">
        <BrandMark variant={brandVariant} size={40} className="rf-brand-mark" />
        <div className="rf-brand-text">
          <BrandWordmark variant={brandVariant} size={16} className="rf-brand-wordmark" />
          <span>{t("side.brandTag")}</span>
        </div>
        <button
          type="button"
          className="rf-side-collapse"
          onClick={onToggleCollapse}
          title={collapsed ? t("side.expandSidebar") : t("side.collapseSidebar")}
          aria-label={collapsed ? t("side.expandSidebar") : t("side.collapseSidebar")}
        >
          <Icon name={collapsed ? "chevronRight" : "chevronLeft"} size={16} />
        </button>
      </div>

      <nav className="rf-nav" aria-label={t("side.navAria")}>
        {NAV_GROUPS.map((group) => {
          const open = openGroups[group.id];
          return (
            <div key={group.id} className="rf-nav-group">
              <button
                type="button"
                className="rf-nav-group-head"
                onClick={() => toggleGroup(group.id)}
                aria-expanded={open}
              >
                <span className="rf-nav-group-label">{t(group.labelKey)}</span>
                <span className="rf-nav-group-chevron"><Icon name="chevronDown" size={14} /></span>
              </button>
              <div className={["rf-nav-group-body", open ? "is-open" : ""].filter(Boolean).join(" ")}>
                {group.items.map(renderNavItem)}
              </div>
            </div>
          );
        })}
      </nav>

      <div className="rf-side-section">
        <button type="button" className="rf-side-heading rf-side-heading-button" onClick={() => setRunsOpen((value) => !value)} aria-expanded={runsOpen}>
          <span>{t("side.runs")}</span>
          <span className="rf-counter">{runs.length}</span>
        </button>
        <div className={["rf-run-list", runsOpen ? "is-open" : ""].filter(Boolean).join(" ")}>
          {ordered.length === 0 && <p className="rf-side-empty">{t("side.noRuns")}</p>}
          {ordered.map((run) => {
            const entry = historyById.get(run.id);
            return (
              <button
                key={run.id}
                className={["rf-run-item", selected === run.id ? "is-active" : ""].filter(Boolean).join(" ")}
                onClick={() => onSelect(run.id)}
                title={`${run.workspace}\n${t("side.eventsCount", { n: run.records })}`}
              >
                <span className={`rf-dot rf-dot--${stateTone(run.state)}`} />
                <span className="rf-run-body">
                  <span className="rf-run-name">{run.id}</span>
                  <span className="rf-run-meta">
                    {stateLabel(run.state)} · {t("side.eventsShort", { n: run.records })} · {formatBytes(run.bytes)}
                  </span>
                </span>
                {entry ? <span className="rf-run-count">{entry.openCount}×</span> : null}
              </button>
            );
          })}
        </div>
      </div>

      <div className="rf-side-section rf-side-history">
        <div className="rf-side-heading">
          <span>{t("side.history")}</span>
          <button className="rf-link" onClick={onClearHistory} disabled={history.entries.length === 0}>
            {t("side.clear")}
          </button>
        </div>
        {history.entries.length === 0 ? (
          <p className="rf-side-empty">{t("side.historyEmpty")}</p>
        ) : (
          <ul className="rf-history-list">
            {history.entries.slice(0, 8).map((entry) => (
              <li key={entry.runId}>
                <button className="rf-history-item" onClick={() => onSelect(entry.runId)}>
                  <span className="rf-history-name">{entry.runId}</span>
                  <span className="rf-history-meta">{relativeTime(entry.openedAt)} · {t("side.openCount", { n: entry.openCount })}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="rf-side-foot">
        <div className="rf-side-foot-row">
          <span className="rf-dot rf-dot--live" />
          <span>{runtimeLabel}</span>
        </div>
        <div className="rf-side-foot-row">
          <span>{t("side.workspaceRoot")}</span>
          <code title={root}>{shortPath(root)}</code>
        </div>
        <div className="rf-side-foot-row">
          <span>{t("side.storeDir")}</span>
          <code title={storeDir}>{shortPath(storeDir)}</code>
        </div>
      </div>
    </aside>
  );
}

export function shortPath(path: string): string {
  if (!path) return "—";
  const parts = path.split(/[\\/]/).filter(Boolean);
  if (parts.length <= 2) return path;
  return `…/${parts.slice(-2).join("/")}`;
}

/** Files that matter in a run workspace, ordered for scanning. */
export function artifactSummary(files: FileNode[]): { name: string; bytes: number }[] {
  return files
    .filter((file) => !file.isDir && !file.path.startsWith("."))
    .sort((a, b) => a.path.localeCompare(b.path))
    .map((file) => ({ name: file.path, bytes: file.bytes }));
}
