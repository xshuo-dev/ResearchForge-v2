import type { ReactNode } from "react";

import { Breadcrumb, type Crumb } from "./ui/Nav";
import { SearchBar } from "./ui/Form";
import { IconButton } from "./ui/Button";
import { Tooltip } from "./ui/Overlay";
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
  status?: ReactNode;
  right?: ReactNode;
  theme: Theme;
  onToggleTheme: () => void;
  notifications?: number;
}

/** Global top bar: page context, global search, status and theme control. */
export default function Topbar({
  title,
  subtitle,
  crumbs,
  search,
  status,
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

      <div className="rf-topbar-right">
        {status ? <div className="rf-topbar-status">{status}</div> : null}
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
