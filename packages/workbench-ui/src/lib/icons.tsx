/**
 * Inline SVG icon set for the ResearchForge workbench.
 *
 * Every glyph is a 24x24 stroke icon drawn with `currentColor`, so an icon
 * inherits the text colour of its context and stays crisp at 12px and 20px
 * without shipping a icon-font or a second dependency. Navigation and action
 * icons live here; the brand mark is intentionally absent (it is the SVG mark in
 * `components/Brand.tsx`, never an icon glyph).
 */
import type { ReactNode } from "react";

export const ICON_NAMES = [
  "dashboard", "chat", "projects", "thesis", "writing", "literature", "pdf", "evidence",
  "research", "workflow", "review", "knowledge", "skills", "mcp", "market",
  "model", "agent", "runtime", "usage", "settings",
  "search", "plus", "close", "chevronDown", "chevronRight", "chevronLeft",
  "check", "alert", "info", "download", "upload", "refresh", "more", "menu",
  "sun", "moon", "bell", "filter", "edit", "trash", "copy", "file", "folder",
  "lock", "clock", "arrowLeft", "play", "stop", "external", "user", "spark",
  "key", "link", "inbox", "branch", "list", "grid", "book", "shield", "plug",
  "chip", "activity", "chart", "save", "eye", "star", "calendar",
] as const;

export type IconName = (typeof ICON_NAMES)[number];

const P: Record<IconName, ReactNode> = {
  dashboard: (
    <>
      <rect x="3" y="3" width="7.5" height="7.5" rx="1.5" />
      <rect x="13.5" y="3" width="7.5" height="7.5" rx="1.5" />
      <rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.5" />
      <rect x="3" y="13.5" width="7.5" height="7.5" rx="1.5" />
    </>
  ),
  chat: (
    <>
      <path d="M4 5.5h16a1.5 1.5 0 0 1 1.5 1.5v7a1.5 1.5 0 0 1-1.5 1.5H9.5L5 20.5z" />
      <path d="M8 9.5h8M8 12.5h5" />
    </>
  ),
  projects: <path d="M3 7.2A2.2 2.2 0 0 1 5.2 5h3.6l2 2.2h8A2.2 2.2 0 0 1 21 9.4v7.4A2.2 2.2 0 0 1 18.8 19H5.2A2.2 2.2 0 0 1 3 16.8z" />,
  thesis: (
    <>
      <path d="M5 4.5A2.5 2.5 0 0 1 7.5 2H20v14H7.5A2.5 2.5 0 0 0 5 18.5z" />
      <path d="M5 18.5A2.5 2.5 0 0 1 7.5 16H20" />
    </>
  ),
  writing: <path d="M14.2 4.6l5.2 5.2M4 20l1.2-4.6L15.6 5a2.1 2.1 0 0 1 3 3L8.2 18.8z" />,
  literature: (
    <>
      <path d="M12 3l9 5-9 5-9-5z" />
      <path d="M3 13l9 5 9-5" />
    </>
  ),
  pdf: (
    <>
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
      <path d="M14 3v5h5" />
      <path d="M8.5 13h7M8.5 16h7M8.5 10h2" />
    </>
  ),
  evidence: (
    <>
      <path d="M12 3l7 2.6v5.8c0 4.4-3 7.3-7 8.6-4-1.3-7-4.2-7-8.6V5.6z" />
      <path d="M9 12l2.2 2.2L15.5 9.8" />
    </>
  ),
  research: <path d="M9.5 3h5M10.5 3v5.4l-5 8.6a2 2 0 0 0 1.8 3h9.4a2 2 0 0 0 1.8-3l-5-8.6V3" />,
  workflow: (
    <>
      <circle cx="6" cy="6" r="2.6" />
      <circle cx="18" cy="9" r="2.6" />
      <path d="M6 8.6V15a3 3 0 0 0 3 3h3" />
      <path d="M8.6 6H15a3 3 0 0 1 3 3" />
    </>
  ),
  review: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M8.4 12.4l2.4 2.4 4.8-5.2" />
    </>
  ),
  knowledge: (
    <>
      <path d="M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3z" />
      <path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6" />
      <path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" />
    </>
  ),
  skills: (
    <>
      <rect x="3.5" y="3.5" width="6.5" height="6.5" rx="1.4" />
      <rect x="14" y="3.5" width="6.5" height="6.5" rx="1.4" />
      <rect x="3.5" y="14" width="6.5" height="6.5" rx="1.4" />
      <rect x="14" y="14" width="6.5" height="6.5" rx="1.4" />
    </>
  ),
  mcp: (
    <>
      <path d="M9 2.5v5M15 2.5v5" />
      <path d="M6 7.5h12v3.2a6 6 0 0 1-12 0z" />
      <path d="M12 16.7V21" />
    </>
  ),
  market: (
    <>
      <path d="M4.5 8h15l-1.2 11.2A2 2 0 0 1 16.3 21H7.7a2 2 0 0 1-2-1.8z" />
      <path d="M9 8V6.2a3 3 0 0 1 6 0V8" />
    </>
  ),
  model: (
    <>
      <rect x="7" y="7" width="10" height="10" rx="1.6" />
      <path d="M10 3.5v3.5M14 3.5v3.5M10 17.5v3.5M14 17.5v3.5M3.5 10h3.5M3.5 14h3.5M17.5 10h3.5M17.5 14h3.5" />
    </>
  ),
  agent: (
    <>
      <path d="M4 7h8M16 7h4M4 12h3M11 12h9M4 17h7M15 17h5" />
      <circle cx="14" cy="7" r="2.2" />
      <circle cx="9" cy="12" r="2.2" />
      <circle cx="13" cy="17" r="2.2" />
    </>
  ),
  runtime: <path d="M3 12h4.2l2-6.4 4.4 13.2 2.1-8.8h5.1" />,
  usage: (
    <>
      <path d="M3.5 20.5h17" />
      <path d="M7 20.5V11M12 20.5V4.5M17 20.5v-6" />
    </>
  ),
  settings: (
    <>
      <circle cx="12" cy="12" r="3.2" />
      <path d="M12 3v2.4M12 18.6V21M3 12h2.4M18.6 12H21M5.6 5.6l1.7 1.7M16.7 16.7l1.7 1.7M18.4 5.6l-1.7 1.7M7.3 16.7l-1.7 1.7" />
    </>
  ),
  search: (
    <>
      <circle cx="11" cy="11" r="6.5" />
      <path d="M16 16l4.5 4.5" />
    </>
  ),
  plus: <path d="M12 5v14M5 12h14" />,
  close: <path d="M6 6l12 12M18 6L6 18" />,
  chevronDown: <path d="M6 9.5l6 6 6-6" />,
  chevronRight: <path d="M9.5 6l6 6-6 6" />,
  chevronLeft: <path d="M14.5 6l-6 6 6 6" />,
  check: <path d="M5 12.6l4.6 4.6L19 7.4" />,
  alert: (
    <>
      <path d="M12 3.4l9 16.2H3z" />
      <path d="M12 9.5v4.6M12 17.2h.01" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5.5M12 7.8h.01" />
    </>
  ),
  download: <path d="M12 3.5v11.5M7.5 10.5l4.5 4.5 4.5-4.5M4.5 20h15" />,
  upload: <path d="M12 20.5V9M7.5 13.5L12 9l4.5 4.5M4.5 4h15" />,
  refresh: <path d="M20 11.5a8 8 0 1 0-2.4 5.7M20 5.2v6.3h-6.3" />,
  more: (
    <>
      <circle cx="6" cy="12" r="1.3" />
      <circle cx="12" cy="12" r="1.3" />
      <circle cx="18" cy="12" r="1.3" />
    </>
  ),
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  sun: (
    <>
      <circle cx="12" cy="12" r="4.2" />
      <path d="M12 2.5v2.2M12 19.3v2.2M4.2 4.2l1.6 1.6M18.2 18.2l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.2 19.8l1.6-1.6M18.2 5.8l1.6-1.6" />
    </>
  ),
  moon: <path d="M20.5 13.8A8.4 8.4 0 1 1 10.2 3.6a6.8 6.8 0 0 0 10.3 10.2z" />,
  bell: (
    <>
      <path d="M6.5 9.5a5.5 5.5 0 1 1 11 0c0 4.2 2 5.5 2 5.5h-15s2-1.3 2-5.5z" />
      <path d="M10 19a2.1 2.1 0 0 0 4 0" />
    </>
  ),
  filter: <path d="M3.5 5.5h17l-6.5 7.6V19l-4-2.2v-3.7z" />,
  edit: (
    <>
      <path d="M4 20h4.2L18.4 9.8a2.1 2.1 0 0 0 0-3l-1.4-1.4a2.1 2.1 0 0 0-3 0L4 15.8z" />
      <path d="M13.6 6.4l4 4" />
    </>
  ),
  trash: (
    <>
      <path d="M4 7h16M9.5 7V5.2a1.2 1.2 0 0 1 1.2-1.2h2.6a1.2 1.2 0 0 1 1.2 1.2V7" />
      <path d="M6.5 7l.9 12.1a1.2 1.2 0 0 0 1.2 1.1h6.8a1.2 1.2 0 0 0 1.2-1.1L17.5 7" />
    </>
  ),
  copy: (
    <>
      <rect x="9" y="9" width="11" height="11" rx="2" />
      <path d="M15 6.5V5.5a2 2 0 0 0-2-2H5.5a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h1" />
    </>
  ),
  file: (
    <>
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
      <path d="M14 3v5h5" />
    </>
  ),
  folder: <path d="M3 7.2A2.2 2.2 0 0 1 5.2 5h3.6l2 2.2h8A2.2 2.2 0 0 1 21 9.4v7.4A2.2 2.2 0 0 1 18.8 19H5.2A2.2 2.2 0 0 1 3 16.8z" />,
  lock: (
    <>
      <rect x="5.5" y="10.5" width="13" height="9.5" rx="2" />
      <path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7.5V12l3.2 2" />
    </>
  ),
  arrowLeft: <path d="M15 5l-7 7 7 7M8 12h11" />,
  play: <path d="M8.5 5.5l10 6.5-10 6.5z" />,
  stop: <rect x="6" y="6" width="12" height="12" rx="2" />,
  external: <path d="M14 4h6v6M20 4l-8.5 8.5M18.5 14.5V19a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 19V7A1.5 1.5 0 0 1 5 5.5h4.5" />,
  user: (
    <>
      <circle cx="12" cy="8.5" r="3.8" />
      <path d="M4.8 20a7.2 7.2 0 0 1 14.4 0" />
    </>
  ),
  spark: (
    <>
      <path d="M12 3.2l1.7 4.6 4.6 1.7-4.6 1.7L12 15.8l-1.7-4.6L5.7 9.5l4.6-1.7z" />
      <path d="M18.5 15.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z" />
    </>
  ),
  key: (
    <>
      <circle cx="8" cy="8" r="4" />
      <path d="M11 11l8 8M16 16l2-2M14 14l2.5-2.5" />
    </>
  ),
  link: (
    <>
      <path d="M10.2 13.8a4 4 0 0 0 5.7.3l2.8-2.8a4 4 0 0 0-5.7-5.7l-1.4 1.4" />
      <path d="M13.8 10.2a4 4 0 0 0-5.7-.3l-2.8 2.8a4 4 0 0 0 5.7 5.7l1.4-1.4" />
    </>
  ),
  inbox: (
    <>
      <path d="M3.5 13h4.6l1.4 2.8h5l1.4-2.8h4.6" />
      <path d="M5.6 5.5h12.8l2.1 7.5v5a2 2 0 0 1-2 2H3.5a2 2 0 0 1-2-2v-5z" />
    </>
  ),
  branch: (
    <>
      <circle cx="6" cy="6" r="2.4" />
      <circle cx="6" cy="18" r="2.4" />
      <circle cx="18" cy="8" r="2.4" />
      <path d="M6 8.4v7.2M8.4 6.6c0-2.8 2-4.2 4.8-4.2M8.4 17.4c0 2.8 2 4.2 4.8 4.2" />
    </>
  ),
  list: <path d="M8 6h13M8 12h13M8 18h13M3.6 6h.01M3.6 12h.01M3.6 18h.01" />,
  grid: (
    <>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.4" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.4" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.4" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.4" />
    </>
  ),
  book: (
    <>
      <path d="M5 4.5A2.5 2.5 0 0 1 7.5 2H20v14H7.5A2.5 2.5 0 0 0 5 18.5z" />
      <path d="M5 18.5A2.5 2.5 0 0 1 7.5 16H20" />
    </>
  ),
  shield: (
    <>
      <path d="M12 3l7 2.6v5.8c0 4.4-3 7.3-7 8.6-4-1.3-7-4.2-7-8.6V5.6z" />
    </>
  ),
  plug: (
    <>
      <path d="M9 2.5v5M15 2.5v5" />
      <path d="M6 7.5h12v3.2a6 6 0 0 1-12 0z" />
      <path d="M12 16.7V21" />
    </>
  ),
  chip: (
    <>
      <rect x="7" y="7" width="10" height="10" rx="1.6" />
      <path d="M10 3.5v3.5M14 3.5v3.5M10 17.5v3.5M14 17.5v3.5M3.5 10h3.5M3.5 14h3.5M17.5 10h3.5M17.5 14h3.5" />
    </>
  ),
  activity: <path d="M3 12h4.2l2-6.4 4.4 13.2 2.1-8.8h5.1" />,
  chart: (
    <>
      <path d="M3.5 20.5h17" />
      <path d="M7 20.5V11M12 20.5V4.5M17 20.5v-6" />
    </>
  ),
  save: <path d="M5 3.5h11L20 7.5v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2z" />,
  eye: (
    <>
      <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  star: <path d="M12 3.6l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8L3.5 9.8l5.9-.9z" />,
  calendar: (
    <>
      <rect x="3.5" y="5" width="17" height="15" rx="2" />
      <path d="M3.5 9.5h17M8 3.5v3M16 3.5v3" />
    </>
  ),
};

export interface IconProps {
  name: IconName;
  size?: number;
  className?: string;
  strokeWidth?: number;
}

export function Icon({ name, size = 16, className, strokeWidth = 1.7 }: IconProps) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {P[name]}
    </svg>
  );
}

export default Icon;
