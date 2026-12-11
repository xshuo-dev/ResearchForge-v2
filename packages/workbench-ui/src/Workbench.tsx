import { useCallback, useEffect, useMemo, useState } from "react";
import { lazy, Suspense } from "react";
import type { ComponentType } from "react";

import type {
  Bootstrap,
  History,
  LiveClient,
  ProjectInfo,
  ProviderStatus,
  RunInfo,
  WorkbenchClient,
} from "../../contracts/ts/index";
import {
  WorkbenchContext,
  type Density,
  type Theme,
  type ToastInput,
} from "./components/WorkbenchContext";
import { useRoute } from "./lib/router";
import { findNav } from "./lib/nav";
import { useT } from "./lib/i18n";
import Sidebar from "./components/Sidebar";
import ResearchPageShell from "./components/ResearchPageShell";
import Topbar from "./components/Topbar";
import { Toast } from "./components/ui/Overlay";
import { ErrorBoundary } from "./components/ui/ErrorBoundary";
import { LoadingState } from "./components/ui/Data";
import { CommandPalette, type Command } from "./components/ui";
import type { RuntimeMode } from "./components/ui/Harness";

/**
 * Pages are split per route so a heavy surface (Monaco, Tiptap, pdf.js) is only
 * downloaded when the user opens it. The shell, sidebar and tokens stay in the
 * initial chunk.
 */
const Dashboard = lazy(() => import("./components/pages/Dashboard"));
const ConversationWorkspace = lazy(() => import("./components/pages/ConversationWorkspace"));
const Projects = lazy(() => import("./components/pages/Projects"));
const Thesis = lazy(() => import("./components/pages/Thesis"));
const Writing = lazy(() => import("./components/pages/Writing"));
const Literature = lazy(() => import("./components/pages/Literature"));
const Capabilities = lazy(() => import("./components/pages/Capabilities"));
const PdfReader = lazy(() => import("./components/pages/PdfReader"));
const Evidence = lazy(() => import("./components/pages/Evidence"));
const EvidenceGraph = lazy(() => import("./components/pages/EvidenceGraph"));
const QualityGate = lazy(() => import("./components/pages/QualityGate"));
const Collaboration = lazy(() => import("./components/pages/Collaboration"));
const ResearchLoop = lazy(() => import("./components/pages/ResearchLoop"));
const Research = lazy(() => import("./components/pages/Research"));
const Workflows = lazy(() => import("./components/pages/Workflows"));
const Review = lazy(() => import("./components/pages/Review"));
const Knowledge = lazy(() => import("./components/pages/Knowledge"));
const Skills = lazy(() => import("./components/pages/Skills"));
const Mcp = lazy(() => import("./components/pages/Mcp"));
const Market = lazy(() => import("./components/pages/Market"));
const Models = lazy(() => import("./components/pages/Models"));
const AgentSettings = lazy(() => import("./components/pages/AgentSettings"));
const Runtime = lazy(() => import("./components/pages/Runtime"));
const Usage = lazy(() => import("./components/pages/Usage"));
const Settings = lazy(() => import("./components/pages/Settings"));
const Welcome = lazy(() => import("./components/pages/Welcome"));
const AgentHome = lazy(() => import("./components/pages/AgentHome"));

/** The host may report history either bare or wrapped; never crash the tree. */
function normalizeHistory(value: History | { entries?: History["entries"] } | null | undefined): History {
  if (!value) return { version: 1, entries: [] };
  const entries = Array.isArray((value as History).entries) ? (value as History).entries : [];
  return { version: (value as History).version ?? 1, entries };
}

/** Map a route path to its page component. */
const PAGES: Record<string, ComponentType> = {
  "/": AgentHome,
  "/conversation": ConversationWorkspace,
  "/dashboard": Dashboard,
  "/projects": Projects,
  "/thesis": Thesis,
  "/writing": Writing,
  "/literature": Literature,
  "/capabilities": Capabilities,
  "/pdf": PdfReader,
  "/evidence": Evidence,
  "/evidence-graph": EvidenceGraph,
  "/quality-gate": QualityGate,
  "/collaboration": Collaboration,
  "/research-loop": ResearchLoop,
  "/research": Research,
  "/workflows": Workflows,
  "/review": Review,
  "/knowledge": Knowledge,
  "/skills": Skills,
  "/mcp": Mcp,
  "/market": Market,
  "/models": Models,
  "/agent": AgentSettings,
  "/runtime": Runtime,
  "/usage": Usage,
  "/settings": Settings,
  "/welcome": Welcome,
};

// v2: the harness ships dark-first, so a stored preference from the old
// light-first build must not silently keep the light theme on first run.
const THEME_KEY = "rf-workbench-theme.v3";
const DENSITY_KEY = "rf-workbench-density.v1";

/** Map the host bootstrap mode onto the harness runtime indicator. */
function runtimeMode(mode: Bootstrap["app"]["mode"] | undefined): RuntimeMode {
  switch (mode) {
    case "live":
      return "live";
    case "replay":
      return "degraded";
    case "failed":
      return "offline";
    default:
      return "checking";
  }
}

export interface WorkbenchProps {
  client: WorkbenchClient;
  /** Present only in hosts that really own a local runtime. */
  live?: LiveClient;
}

export default function Workbench({ client: api, live }: WorkbenchProps) {
  const t = useT();
  const [boot, setBoot] = useState<Bootstrap | null>(null);
  const [runs, setRuns] = useState<RunInfo[]>([]);
  const [history, setHistory] = useState<History>({ version: 1, entries: [] });
  const [selected, setSelected] = useState<string | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastInput | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const [currentProject, setCurrentProject] = useState<ProjectInfo | null>(null);
  const [provider, setProvider] = useState<ProviderStatus | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);

  const [route, navigate] = useRoute();
  const path = route.split("?")[0];
  // The root route is the Agent-first workbench, not the dashboard: opening the
  // app should put the cursor in a research-goal box, not in a status board.
  const activePath = path === "" ? "/" : path;

  const [theme, setTheme] = useState<Theme>(() => {
    if (typeof window === "undefined") return "light";
    const stored = window.localStorage.getItem(THEME_KEY);
    return stored === "light" || stored === "dark" || stored === "system" ? stored : "light";
  });

  const toggleTheme = useCallback(() => {
    setTheme((current) => (current === "dark" ? "light" : "dark"));
  }, []);

  const [density, setDensity] = useState<Density>(() => {
    if (typeof window === "undefined") return "comfortable";
    return window.localStorage.getItem(DENSITY_KEY) === "compact" ? "compact" : "comfortable";
  });

  // Density is a document-level attribute so every page reacts without a prop trail.
  useEffect(() => {
    document.documentElement.setAttribute("data-density", density);
    try {
      window.localStorage.setItem(DENSITY_KEY, density);
    } catch {
      /* storage may be unavailable; the in-memory density still applies */
    }
  }, [density]);

  // Apply and persist the theme on the document root so tokens.css can react.
  useEffect(() => {
    const resolved = theme === "system"
      ? (window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark")
      : theme;
    document.documentElement.setAttribute("data-theme", resolved);
    try {
      window.localStorage.setItem(THEME_KEY, theme);
    } catch {
      /* storage may be unavailable; the in-memory theme still applies */
    }
  }, [theme]);

  const refresh = useCallback(async () => {
    try {
      const payload = await api.bootstrap();
      setBoot(payload);
      setRuns(payload.runs);
      setHistory(normalizeHistory(payload.history));
    } catch (failure) {
      setFatal(api.errorMessage(failure));
    }
  }, [api]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Real provider/model routing for the header; a missing key is not an error here.
  useEffect(() => {
    let cancelled = false;
    if (!api.getProviderStatus) return undefined;
    api
      .getProviderStatus()
      .then((status) => {
        if (!cancelled) setProvider(status);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [api]);

  // The root route is the Agent-first home; no redirect. A bare/empty route is
  // normalised by readHash() to "/" already, so nothing else is needed here.

  const notify = useCallback((next: ToastInput) => {
    setToast(next);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 6000);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const handleSelect = useCallback(
    (runId: string) => {
      setSelected(runId);
      navigate("/workflows");
      const run = runs.find((item) => item.id === runId);
      if (!run) return;
      void api
        .recordOpen(runId, run.workspace || runId, run.records, run.state === "completed" ? "completed" : run.state)
        .then((next) => setHistory(normalizeHistory(next)))
        .catch(() => undefined);
    },
    [api, navigate, runs],
  );

  // Global ⌘K / Ctrl+K command palette; Escape is handled inside the panel.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const handleClearHistory = useCallback(async () => {
    try {
      const next = await api.clearHistory();
      setHistory(normalizeHistory(next));
      notify({ tone: "info", title: t("wb.historyCleared"), message: t("wb.historyClearedMsg") });
    } catch (cause) {
      notify({ tone: "bad", title: t("wb.clearFailed"), message: api.errorMessage(cause) });
    }
  }, [api, notify]);

  const nav = useMemo(() => findNav(activePath), [activePath]);
  const Page = useMemo(() => PAGES[activePath] ?? Dashboard, [activePath]);

  // First-run onboarding: a fresh install with no runs and no history sees
  // the three-step welcome instead of an empty dashboard. The root route is the
  // Agent-first workbench and always renders it.
  const showWelcome =
    !fatal &&
    Boolean(boot) &&
    runs.length === 0 &&
    history.entries.length === 0 &&
    (activePath === "/dashboard" || activePath === "/conversation");

  const contextValue = useMemo(
    () => ({
      client: api,
      live: live ?? null,
      boot,
      runs,
      history,
      currentProject,
      setCurrentProject,
      theme,
      setTheme,
      toggleTheme,
      density,
      setDensity,
      navigate,
      notify,
      refresh,
    }),
    [
      api,
      live,
      boot,
      runs,
      history,
      currentProject,
      theme,
      toggleTheme,
      density,
      navigate,
      notify,
      refresh,
    ],
  );

  const quickCommands: Command[] = useMemo(
    () => [
      {
        id: "theme",
        label: theme === "dark" ? t("wb.toLight") : t("wb.toDark"),
        hint: t("wb.look"),
        icon: theme === "dark" ? "sun" : "moon",
        group: t("wb.actions"),
        run: () => {
          setTheme((current) => (current === "dark" ? "light" : "dark"));
        },
      },
      {
        id: "refresh",
        label: t("wb.refresh"),
        hint: t("wb.refreshHint"),
        icon: "refresh",
        group: t("wb.actions"),
        run: () => {
          void refresh();
          notify({ tone: "info", title: t("wb.refreshing") });
        },
      },
      {
        id: "settings",
        label: t("wb.openSettings"),
        hint: t("wb.settingsHint"),
        icon: "settings",
        group: t("wb.actions"),
        run: () => navigate("/settings"),
      },
    ],
    [theme, navigate, refresh, notify],
  );

  if (fatal) {
    return (
      <div className="rf-fatal">
        <h1>{t("wb.fatalTitle")}</h1>
        <pre>{fatal}</pre>
        <p>{t("wb.fatalHint")}</p>
      </div>
    );
  }

  return (
    <WorkbenchContext.Provider value={contextValue}>
      <div className="rf-app-shell" data-theme={theme}>
        {/* First tab stop. preventDefault keeps the hash router from treating
            "#rf-main" as a route. */}
        <a
          className="rf-skip-link"
          href="#rf-main"
          onClick={(event) => {
            event.preventDefault();
            document.getElementById("rf-main")?.focus();
          }}
        >
          {t("a11y.skipToContent")}
        </a>
        <Sidebar
          activePath={activePath}
          onNavigate={navigate}
          runs={runs}
          history={history}
          selected={selected}
          root={boot?.root ?? ""}
          storeDir={boot?.store.dir ?? ""}
          runtimeLabel={boot?.app.modeLabel ?? t("dashboard.stats.initializing")}
          collapsed={collapsed}
          onToggleCollapse={() => setCollapsed((value) => !value)}
          onSelect={handleSelect}
          onClearHistory={() => void handleClearHistory()}
        />

        <div className="rf-main">
          <Topbar
            title={nav ? t(nav.labelKey) : "ResearchForge"}
            subtitle={nav ? t(nav.descKey) : undefined}
            theme={theme}
            onToggleTheme={toggleTheme}
            project={currentProject ? { name: currentProject.name, path: currentProject.root } : null}
            runtime={
              boot
                ? {
                    mode: runtimeMode(boot.app.mode),
                    label: boot.app.modeLabel,
                    detail: boot.sidecar ? `sidecar :${boot.sidecar.port}` : boot.sidecarError ?? undefined,
                  }
                : { mode: "checking", label: t("wb.initializing") }
            }
            model={
              provider
                ? { model: provider.model || provider.provider, provider: provider.provider }
                : null
            }
            onOpenSettings={() => navigate("/settings")}
          />
          <main className="rf-page-scroll" id="rf-main" tabIndex={-1}>
            <ErrorBoundary resetKey={activePath}>
              <Suspense fallback={<LoadingState label={t("wb.pageLoading")} />}>
                {showWelcome ? (
                  <Welcome />
                ) : (
                  <ResearchPageShell path={activePath}>
                    <Page />
                  </ResearchPageShell>
                )}
              </Suspense>
            </ErrorBoundary>
          </main>
        </div>

        {toast ? <Toast tone={toast.tone} title={toast.title} message={toast.message} onClose={() => setToast(null)} /> : null}

        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          commands={quickCommands}
          onNavigate={(path) => navigate(path)}
        />
      </div>
    </WorkbenchContext.Provider>
  );
}
