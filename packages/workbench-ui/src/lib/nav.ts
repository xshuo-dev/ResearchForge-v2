import type { IconName } from "./icons";

export type NavBadge = "live" | "dev";

export interface NavItem {
  id: string;
  /** i18n key for the visible label (`nav.<id>.label`). */
  labelKey: string;
  /** i18n key for the collapsed label (`nav.<id>.short`). */
  shortKey: string;
  icon: IconName;
  path: string;
  /** i18n key for the tooltip / page subtitle (`nav.<id>.desc`). */
  descKey: string;
  badge?: NavBadge;
}

export interface NavGroup {
  id: string;
  /** i18n key for the group heading (`navg.<id>`). */
  labelKey: string;
  items: NavItem[];
}

const item = (
  id: string,
  icon: IconName,
  path: string,
  badge?: NavBadge,
): NavItem => ({
  id,
  labelKey: `nav.${id}.label`,
  shortKey: `nav.${id}.short`,
  icon,
  path,
  descKey: `nav.${id}.desc`,
  badge,
});

/**
 * The 15 primary surfaces, grouped by the task the operator is doing.
 *
 * The grouping is task-first, not module-first: a hub such as `/research` owns the
 * run console, the closed-loop runner and the workflow list as tabs, because all
 * three answer "what is my research doing right now". The surfaces that moved into
 * a hub keep their own route (see `LEGACY_ROUTES` in Workbench), so old deep links
 * and `?run=` links still land on the right tab instead of 404-ing.
 *
 * The `badge` marks surfaces that need a live runtime: `live` pages call the host's
 * LiveClient, `dev` pages are exposed against a backend that is not yet wired
 * through the client contract and are labelled as such rather than faking data.
 */
export const NAV_GROUPS: NavGroup[] = [
  {
    id: "today",
    labelKey: "navg.today",
    items: [
      item("home", "spark", "/"),
      item("conversation", "chat", "/conversation", "live"),
      item("dashboard", "dashboard", "/dashboard"),
      item("projects", "projects", "/projects", "live"),
    ],
  },
  {
    id: "research",
    labelKey: "navg.research",
    items: [
      item("research", "research", "/research", "live"),
      item("review", "review", "/review", "live"),
      item("evidence", "evidence", "/evidence", "live"),
      item("pdf", "pdf", "/pdf", "live"),
    ],
  },
  {
    id: "writing",
    labelKey: "navg.writing",
    items: [
      item("thesis", "thesis", "/thesis", "live"),
      item("literature", "literature", "/literature", "live"),
    ],
  },
  {
    id: "integrations",
    labelKey: "navg.integrations",
    items: [
      item("market", "market", "/market", "live"),
      item("models", "model", "/models", "dev"),
    ],
  },
  {
    id: "system",
    labelKey: "navg.system",
    items: [
      item("agent", "agent", "/agent", "live"),
      item("runtime", "runtime", "/runtime", "live"),
      item("settings", "settings", "/settings"),
    ],
  },
];

export const NAV_ITEMS: Record<string, NavItem> = Object.fromEntries(
  NAV_GROUPS.flatMap((group) => group.items.map((entry) => [entry.id, entry])),
);

/** Find the nav item that owns a route path, or null for unknown paths. */
export function findNav(path: string): NavItem | null {
  const clean = path.startsWith("/") ? path : `/${path}`;
  return Object.values(NAV_ITEMS).find((entry) => entry.path === clean) ?? null;
}
