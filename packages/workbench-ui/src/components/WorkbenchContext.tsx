import { createContext, useContext, type ReactNode } from "react";

import type {
  Bootstrap,
  History,
  LiveClient,
  ProjectInfo,
  RunInfo,
  WorkbenchClient,
} from "../../../contracts/ts/index";

export type Theme = "light" | "dark" | "system";

/** Layout density: comfortable is the default, compact tightens vertical rhythm. */
export type Density = "comfortable" | "compact";

export interface ToastInput {
  tone?: "ok" | "warn" | "bad" | "info";
  title: string;
  message?: ReactNode;
}

/** Everything a page needs to reach real data without prop-drilling. */
export interface WorkbenchContextValue {
  client: WorkbenchClient;
  live: LiveClient | null;
  boot: Bootstrap | null;
  runs: RunInfo[];
  history: History;
  /** Project the user is currently working in; null until a page selects one. */
  currentProject: ProjectInfo | null;
  setCurrentProject: (project: ProjectInfo | null) => void;
  theme: Theme;
  setTheme: (theme: Theme) => void;
  toggleTheme: () => void;
  density: Density;
  setDensity: (density: Density) => void;
  navigate: (path: string) => void;
  notify: (toast: ToastInput) => void;
  refresh: () => void;
}

export const WorkbenchContext = createContext<WorkbenchContextValue | null>(null);

/** Access the shell context; throws if used outside the workbench shell. */
export function useWorkbench(): WorkbenchContextValue {
  const value = useContext(WorkbenchContext);
  if (!value) throw new Error("useWorkbench must be used inside <Workbench>");
  return value;
}
