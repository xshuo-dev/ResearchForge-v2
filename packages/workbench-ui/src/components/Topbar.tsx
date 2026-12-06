import type { ReactNode } from "react";

import { Breadcrumb, type Crumb } from "./ui/Nav";
import { SearchBar } from "./ui/Form";
import { IconButton } from "./ui/Button";
import { Tooltip } from "./ui/Overlay";
import { ModelBadge, RuntimeStatus, type RuntimeMode } from "./ui/Harness";
import { Icon } from "../lib/icons";
import type { Theme } from "./WorkbenchContext";

export interface TopbarSearch {
  value: string;
  onChange: (value: string) => void;
  onSearch?: (value: string) => void;
  placeholder?: string;
}

interface Props {
  title: string;
  subtitle?: ReactNode;
  crumbs?: Crumb[];
  search?: TopbarSearch;
  /** Currently open research project, read from real project data. */
  project?: { name: string; path?: string } | null;
  /** Real runtime state from the host bootstrap. */
  runtime?: { mode: RuntimeMode; label: string; detail?: string } | null;
  /** Real provider/model routing from the provider gateway. */
  model?: { model: string; provider?: string } | null;
  onOpenSettings?: () => void;
  right?: ReactNode;
  theme: Theme;
  onToggleTheme: () => void;
  notifications?: number;
}

/** Compact workspace header: page context, project, runtime, model and actions. */
export default function Topbar({
  title,
  subtitle,
  crumbs,
  search,
  project,
  runtime,
  model,
  onOpenSettings,
  right,
  theme,
  onToggleTheme,
  notifications = 0,
}: Props) {
  return (
    <header className="rf-topbar">
      <div className="rf-topbar-left">
        {crumbs && crumbs.length ? <Breadcrumb items={crumbs} /> : null}
        <div className="rf-page-title">
          <h1>{title}</h1>
          {subtitle ? <p>{subtitle}</p> : null}
        </div>
      </div>

      <div className="rf-topbar-meta">
        <span
          className={["rf-topbar-project", project ? "" : "is-empty"].filter(Boolean).join(" ")}
          title={project?.path ?? "尚未选择科研项目"}
        >
          <Icon name="projects" size={13} />
          <strong>{project?.name ?? "未选择项目"}</strong>
        </span>
        {runtime ? (
          <RuntimeStatus mode={runtime.mode} label={runtime.label} detail={runtime.detail} compact />
        ) : null}
        {model ? <ModelBadge model={model.model} provider={model.provider} compact /> : null}
      </div>

      <div className="rf-topbar-right">
        {search ? (
          <SearchBar
            value={search.value}
            onChange={search.onChange}
            onSearch={search.onSearch}
            placeholder={search.placeholder}
            className="rf-topbar-search"
          />
        ) : null}
        {right}
        {onOpenSettings ? (
          <Tooltip content="系统设置">
            <IconButton icon="settings" variant="ghost" title="系统设置" onClick={onOpenSettings} />
          </Tooltip>
        ) : null}
        <Tooltip content={theme === "dark" ? "切换到浅色" : "切换到深色"}>
          <IconButton icon={theme === "dark" ? "sun" : "moon"} variant="ghost" onClick={onToggleTheme} title="切换主题" />
        </Tooltip>
        <Tooltip content="通知">
          <span className="rf-topbar-bell">
            <IconButton icon="bell" variant="ghost" title="通知" />
            {notifications > 0 ? <span className="rf-topbar-badge">{notifications}</span> : null}
          </span>
        </Tooltip>
      </div>
    </header>
  );
}
