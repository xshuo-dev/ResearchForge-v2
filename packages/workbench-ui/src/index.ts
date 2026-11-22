/**
 * Shared workbench UI package.
 *
 * Everything here is presentation only: no filesystem access, no Tauri import, no
 * network. Data arrives through the `WorkbenchClient` passed by the host app
 * (`apps/desktop` today, `apps/web` later), which is what keeps this layer reusable
 * and keeps "where did this data come from" answerable.
 */
export { default as Workbench } from "./Workbench";
export { default as CloudConsole } from "./cloud/CloudConsole";
export type {
  CloudApi,
  CloudBudget,
  CloudDevice,
  CloudOrder,
  CloudOverview,
  CloudPlan,
  CloudTransition,
  CloudWorkspace,
} from "./cloud/CloudConsole";
export { default as Conversation } from "./components/Conversation";
export { default as Inspector } from "./components/Inspector";
export { default as LivePanel } from "./components/LivePanel";
export { default as MarketPanel } from "./components/MarketPanel";
export { default as Markdown, highlightPython } from "./components/Markdown";
export { default as PreviewOverlay } from "./components/PreviewOverlay";
export { default as RawLog } from "./components/RawLog";
export { default as RunView } from "./components/RunView";
export { default as RuntimePanel } from "./components/RuntimePanel";
export { default as Sidebar, artifactSummary, shortPath } from "./components/Sidebar";
export { BrandLogo, BrandMark, BrandWordmark, type BrandVariant } from "./components/Brand";
export { default as Timeline } from "./components/Timeline";
export { default as ToolCalls } from "./components/ToolCalls";
export * from "./lib/format";
export type * from "./lib/types";
