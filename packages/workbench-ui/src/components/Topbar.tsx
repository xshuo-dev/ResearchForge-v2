import type { ReactNode } from "react";

import { Breadcrumb, type Crumb } from "./ui/Nav";
import { SearchBar } from "./ui/Form";
import { IconButton } from "./ui/Button";
import { Tooltip } from "./ui/Overlay";
import { ModelBadge, RuntimeStatus, type RuntimeMode } from "./ui/Harness";
import { Icon } from "../lib/icons";
import { useT } from "../lib/i18n";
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
}: Props) {
  const t = useT();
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
          title={project?.path ?? t("top.noProjectTitle")}
        >
          <Icon name="projects" size={13} />
          <strong>{project?.name ?? t("top.noProject")}</strong>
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
          <Tooltip content={t("top.openSettings")}>
            <IconButton icon="settings" variant="ghost" title={t("top.openSettings")} onClick={onOpenSettings} />
          </Tooltip>
        ) : null}
        <Tooltip content={theme === "dark" ? t("top.toLight") : t("top.toDark")}>
          <IconButton icon={theme === "dark" ? "sun" : "moon"} variant="ghost" onClick={onToggleTheme} title={t("top.toggleTheme")} />
        </Tooltip>
      </div>
    </header>
  );
}
