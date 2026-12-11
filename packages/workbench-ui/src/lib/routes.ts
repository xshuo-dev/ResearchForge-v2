/**
 * Surfaces that now live inside a hub keep their own URL, so a bookmark, an old
 * link in the docs or a `?run=` hand-off still lands somewhere real. The entry
 * names the hub that owns it and the tab to open; `nav` resolves to the hub, so
 * the sidebar still highlights the right group.
 *
 * This lives outside Workbench so the accessibility and layout specs can walk the
 * legacy paths too — folding a page into a hub must not quietly drop its coverage.
 */
export const LEGACY_ROUTES: Record<string, { path: string; tab?: string }> = {
  "/workflows": { path: "/research", tab: "workflows" },
  "/research-loop": { path: "/research", tab: "loop" },
  "/quality-gate": { path: "/review", tab: "gate" },
  "/collaboration": { path: "/review", tab: "collaboration" },
  "/evidence-graph": { path: "/evidence", tab: "graph" },
  "/knowledge": { path: "/evidence", tab: "knowledge" },
  "/skills": { path: "/market", tab: "skills" },
  "/mcp": { path: "/market", tab: "mcp" },
  "/usage": { path: "/runtime", tab: "usage" },
  "/capabilities": { path: "/runtime", tab: "capabilities" },
  "/writing": { path: "/thesis", tab: "writing" },
};

export const LEGACY_PATHS: string[] = Object.keys(LEGACY_ROUTES);
