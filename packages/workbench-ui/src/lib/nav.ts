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

/**
 * The 25 workbench surfaces, grouped for the sidebar.
 *
 * Every item maps to a real page. The `badge` marks surfaces that need a live
 * runtime: `live` pages call the host's LiveClient, `dev` pages are exposed
 * against a backend that is not yet wired through the client contract and are
 * labelled as such in the UI rather than faking data.
 *
 * Copy lives in the dictionary (`nav.*`, `navg.*`) so the navigation switches
 * language with the rest of the shell; the rendering sites call `t()` on the keys.
 */
export const NAV_GROUPS: NavGroup[] = [
  {
    id: "workspace",
    labelKey: "navg.workspace",
    items: [
      {
        id: "home",
        labelKey: "nav.home.label",
        shortKey: "nav.home.short",
        icon: "spark",
        path: "/",
        descKey: "nav.home.desc",
      },
      {
        id: "conversation",
        labelKey: "nav.conversation.label",
        shortKey: "nav.conversation.short",
        icon: "chat",
        path: "/conversation",
        descKey: "nav.conversation.desc",
        badge: "live",
      },
      {
        id: "dashboard",
        labelKey: "nav.dashboard.label",
        shortKey: "nav.dashboard.short",
        icon: "dashboard",
        path: "/dashboard",
        descKey: "nav.dashboard.desc",
      },
      {
        id: "projects",
        labelKey: "nav.projects.label",
        shortKey: "nav.projects.short",
        icon: "projects",
        path: "/projects",
        descKey: "nav.projects.desc",
        badge: "live",
      },
    ],
  },
  {
    id: "research",
    labelKey: "navg.research",
    items: [
      {
        id: "workflows",
        labelKey: "nav.workflows.label",
        shortKey: "nav.workflows.short",
        icon: "workflow",
        path: "/workflows",
        descKey: "nav.workflows.desc",
        badge: "live",
      },
      {
        id: "review",
        labelKey: "nav.review.label",
        shortKey: "nav.review.short",
        icon: "review",
        path: "/review",
        descKey: "nav.review.desc",
        badge: "live",
      },
      {
        id: "quality-gate",
        labelKey: "nav.quality-gate.label",
        shortKey: "nav.quality-gate.short",
        icon: "shield",
        path: "/quality-gate",
        descKey: "nav.quality-gate.desc",
        badge: "live",
      },
      {
        id: "collaboration",
        labelKey: "nav.collaboration.label",
        shortKey: "nav.collaboration.short",
        icon: "agent",
        path: "/collaboration",
        descKey: "nav.collaboration.desc",
        badge: "live",
      },
      {
        id: "research-loop",
        labelKey: "nav.research-loop.label",
        shortKey: "nav.research-loop.short",
        icon: "research",
        path: "/research-loop",
        descKey: "nav.research-loop.desc",
        badge: "live",
      },
      {
        id: "knowledge",
        labelKey: "nav.knowledge.label",
        shortKey: "nav.knowledge.short",
        icon: "knowledge",
        path: "/knowledge",
        descKey: "nav.knowledge.desc",
        badge: "live",
      },
      {
        id: "capabilities",
        labelKey: "nav.capabilities.label",
        shortKey: "nav.capabilities.short",
        icon: "shield",
        path: "/capabilities",
        descKey: "nav.capabilities.desc",
        badge: "live",
      },
      {
        id: "pdf",
        labelKey: "nav.pdf.label",
        shortKey: "nav.pdf.short",
        icon: "pdf",
        path: "/pdf",
        descKey: "nav.pdf.desc",
        badge: "live",
      },
      {
        id: "evidence",
        labelKey: "nav.evidence.label",
        shortKey: "nav.evidence.short",
        icon: "evidence",
        path: "/evidence",
        descKey: "nav.evidence.desc",
        badge: "live",
      },
      {
        id: "evidence-graph",
        labelKey: "nav.evidence-graph.label",
        shortKey: "nav.evidence-graph.short",
        icon: "branch",
        path: "/evidence-graph",
        descKey: "nav.evidence-graph.desc",
        badge: "live",
      },
      {
        id: "research",
        labelKey: "nav.research.label",
        shortKey: "nav.research.short",
        icon: "research",
        path: "/research",
        descKey: "nav.research.desc",
        badge: "live",
      },
    ],
  },
  {
    id: "writing",
    labelKey: "navg.writing",
    items: [
      {
        id: "thesis",
        labelKey: "nav.thesis.label",
        shortKey: "nav.thesis.short",
        icon: "thesis",
        path: "/thesis",
        descKey: "nav.thesis.desc",
        badge: "live",
      },
      {
        id: "writing",
        labelKey: "nav.writing.label",
        shortKey: "nav.writing.short",
        icon: "writing",
        path: "/writing",
        descKey: "nav.writing.desc",
        badge: "live",
      },
      {
        id: "literature",
        labelKey: "nav.literature.label",
        shortKey: "nav.literature.short",
        icon: "literature",
        path: "/literature",
        descKey: "nav.literature.desc",
        badge: "live",
      },
    ],
  },
  {
    id: "extend",
    labelKey: "navg.extend",
    items: [
      {
        id: "skills",
        labelKey: "nav.skills.label",
        shortKey: "nav.skills.short",
        icon: "skills",
        path: "/skills",
        descKey: "nav.skills.desc",
        badge: "live",
      },
      {
        id: "mcp",
        labelKey: "nav.mcp.label",
        shortKey: "nav.mcp.short",
        icon: "mcp",
        path: "/mcp",
        descKey: "nav.mcp.desc",
        badge: "dev",
      },
      {
        id: "market",
        labelKey: "nav.market.label",
        shortKey: "nav.market.short",
        icon: "market",
        path: "/market",
        descKey: "nav.market.desc",
        badge: "live",
      },
      {
        id: "models",
        labelKey: "nav.models.label",
        shortKey: "nav.models.short",
        icon: "model",
        path: "/models",
        descKey: "nav.models.desc",
        badge: "dev",
      },
    ],
  },
  {
    id: "system",
    labelKey: "navg.system",
    items: [
      {
        id: "agent",
        labelKey: "nav.agent.label",
        shortKey: "nav.agent.short",
        icon: "agent",
        path: "/agent",
        descKey: "nav.agent.desc",
        badge: "live",
      },
      {
        id: "runtime",
        labelKey: "nav.runtime.label",
        shortKey: "nav.runtime.short",
        icon: "runtime",
        path: "/runtime",
        descKey: "nav.runtime.desc",
        badge: "live",
      },
      {
        id: "usage",
        labelKey: "nav.usage.label",
        shortKey: "nav.usage.short",
        icon: "usage",
        path: "/usage",
        descKey: "nav.usage.desc",
        badge: "dev",
      },
      {
        id: "settings",
        labelKey: "nav.settings.label",
        shortKey: "nav.settings.short",
        icon: "settings",
        path: "/settings",
        descKey: "nav.settings.desc",
      },
    ],
  },
];

export const NAV_ITEMS: Record<string, NavItem> = Object.fromEntries(
  NAV_GROUPS.flatMap((group) => group.items.map((item) => [item.id, item])),
);

/** Find the nav item that owns a route path, or null for unknown paths. */
export function findNav(path: string): NavItem | null {
  const clean = path.startsWith("/") ? path : `/${path}`;
  return Object.values(NAV_ITEMS).find((item) => item.path === clean) ?? null;
}
