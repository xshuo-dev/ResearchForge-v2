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
export { default as Topbar } from "./components/Topbar";
export {
  WorkbenchContext,
  useWorkbench,
  type Theme,
  type ToastInput,
  type WorkbenchContextValue,
} from "./components/WorkbenchContext";

/* ----------------------------------------------------- design-system UI kit */
export {
  Button,
  IconButton,
  type ButtonProps,
  type ButtonVariant,
  type ButtonSize,
  type IconButtonProps,
} from "./components/ui/Button";
export { Field, Input, Select, SearchBar, FileUpload, type SelectOption } from "./components/ui/Form";
export {
  Dialog,
  ConfirmDialog,
  Dropdown,
  Tooltip,
  Toast,
  type DropdownItem,
  type ToastTone,
} from "./components/ui/Overlay";
export { Tabs, Breadcrumb, type TabItem, type Crumb } from "./components/ui/Nav";
export {
  Table,
  DataCard,
  StatusBadge,
  ProgressBar,
  EmptyState,
  LoadingState,
  ErrorState,
  type TableColumn,
  type BadgeTone,
} from "./components/ui/Data";
export { TaskTimeline, AgentStatus, type TimelineStep, type TimelineStepState } from "./components/ui/Flow";

/* -------------------------------------------------------- page building blocks */
export {
  PageHeader,
  PageBody,
  PageGrid,
  StatCard,
  SectionTitle,
  DevStatus,
  LiveGuard,
} from "./components/pages/Page";

/* --------------------------------------------------------------- workbench pages */
export { default as DashboardPage } from "./components/pages/Dashboard";
export { default as ProjectsPage } from "./components/pages/Projects";
export { default as ThesisPage } from "./components/pages/Thesis";
export { default as WritingPage } from "./components/pages/Writing";
export { default as LiteraturePage } from "./components/pages/Literature";
export { default as PdfReaderPage } from "./components/pages/PdfReader";
export { default as EvidencePage } from "./components/pages/Evidence";
export { default as ResearchPage } from "./components/pages/Research";
export { default as WorkflowsPage } from "./components/pages/Workflows";
export { default as ReviewPage } from "./components/pages/Review";
export { default as KnowledgePage } from "./components/pages/Knowledge";
export { default as SkillsPage } from "./components/pages/Skills";
export { default as McpPage } from "./components/pages/Mcp";
export { default as MarketPage } from "./components/pages/Market";
export { default as ModelsPage } from "./components/pages/Models";
export { default as AgentSettingsPage } from "./components/pages/AgentSettings";
export { default as RuntimePage } from "./components/pages/Runtime";
export { default as UsagePage } from "./components/pages/Usage";
export { default as SettingsPage } from "./components/pages/Settings";

/* ----------------------------------------------------------------------- lib */
export { Icon, ICON_NAMES, type IconName, type IconProps } from "./lib/icons";
export { NAV_GROUPS, NAV_ITEMS, findNav, type NavItem, type NavGroup, type NavBadge } from "./lib/nav";
export { useRoute, navigate, readHash, subscribeRoute, splitPath } from "./lib/router";
export { useAsync, type AsyncState, type UseAsyncResult } from "./lib/useAsync";
export * from "./lib/format";
export * from "./lib/i18n";
export type * from "./lib/types";
