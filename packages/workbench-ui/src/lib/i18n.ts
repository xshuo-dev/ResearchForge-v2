/**
 * Minimal i18n layer for the workbench UI.
 *
 * The product ships zh-CN only today; this module exists so user-facing copy can
 * move out of component source one string at a time (see Settings.tsx for the
 * first migration) without waiting for a full translation pipeline. Adding a
 * second language later means: add a dictionary, teach `useT` which locale is
 * active, and keep the keys stable.
 *
 * Keys are flat dotted paths (`settings.title`, `settings.appearance.subtitle`)
 * so a partial migration never collides with another page's namespace.
 */

export type Locale = "zh-CN";

export const DEFAULT_LOCALE: Locale = "zh-CN";

const DICTIONARY: Record<string, Record<Locale, string>> = {
  "settings.title": { "zh-CN": "设置" },
  "settings.subtitle": { "zh-CN": "外观、工作区与应用信息" },
  "settings.appearance.title": { "zh-CN": "外观" },
  "settings.appearance.subtitle": { "zh-CN": "界面主题切换" },
  "settings.appearance.toggle.light": { "zh-CN": "浅色" },
  "settings.appearance.toggle.dark": { "zh-CN": "深色" },
  "settings.appearance.toggle.label": { "zh-CN": "切换为{theme}" },
  "settings.appearance.theme.badge.light": { "zh-CN": "浅色主题" },
  "settings.appearance.theme.badge.dark": { "zh-CN": "深色主题" },
  "settings.appearance.hint": {
    "zh-CN": "主题会保存在本地，下次启动时自动恢复。所有页面均按所选主题自动适配。",
  },
  "settings.app.title": { "zh-CN": "应用信息" },
  "settings.app.subtitle": { "zh-CN": "契约与运行时概览" },
  "settings.app.loading": { "zh-CN": "正在读取应用信息…" },
  "settings.app.mode": { "zh-CN": "模式" },
  "settings.app.contract": { "zh-CN": "契约" },
  "settings.app.version": { "zh-CN": "版本" },
  "settings.app.python": { "zh-CN": "Python" },
  "settings.app.sidecar": { "zh-CN": "侧车" },
  "settings.app.sidecar.offline": { "zh-CN": "未连接" },
  "settings.workspace.title": { "zh-CN": "工作区" },
  "settings.workspace.hint": { "zh-CN": "本地运行与文件存储位置" },
  "settings.workspace.root.title": { "zh-CN": "工作区根" },
  "settings.workspace.root.subtitle": { "zh-CN": "运行与项目的根目录" },
  "settings.workspace.root.path": { "zh-CN": "工作区根" },
  "settings.workspace.root.history": { "zh-CN": "历史存储" },
  "settings.workspace.root.status": { "zh-CN": "历史状态" },
  "settings.workspace.root.status.degraded": { "zh-CN": "降级" },
  "settings.workspace.root.status.ok": { "zh-CN": "正常" },
  "settings.workspace.root.runs": { "zh-CN": "运行记录" },
  "settings.workspace.runs.suffix": { "zh-CN": "条" },
  "settings.workspace.empty": { "zh-CN": "请选择工作区" },
  "settings.shortcuts.title": { "zh-CN": "快捷入口" },
  "settings.shortcuts.subtitle": { "zh-CN": "直达常用工作面" },
  "settings.shortcuts.dashboard": { "zh-CN": "总览" },
  "settings.shortcuts.thesis": { "zh-CN": "论文" },
  "settings.shortcuts.review": { "zh-CN": "审核" },
  "settings.shortcuts.runtime": { "zh-CN": "运行时" },
  "settings.shortcuts.market": { "zh-CN": "扩展" },
  "settings.shortcuts.agent": { "zh-CN": "智能体" },
  "settings.shortcuts.hint": { "zh-CN": "提示：侧栏可折叠，使用顶部搜索与主题切换快速操作。" },
  "dashboard.title": { "zh-CN": "总览" },
  "dashboard.subtitle": { "zh-CN": "ResearchForge 运行状态、项目与运行时的全局视图" },
  "dashboard.table.run": { "zh-CN": "运行" },
  "dashboard.table.state": { "zh-CN": "状态" },
  "dashboard.table.events": { "zh-CN": "事件" },
  "dashboard.table.size": { "zh-CN": "体积" },
  "dashboard.table.updated": { "zh-CN": "更新" },
  "dashboard.refresh.button": { "zh-CN": "刷新" },
  "dashboard.refresh.failed": { "zh-CN": "刷新失败" },
  "dashboard.stats.runs": { "zh-CN": "运行记录" },
  "dashboard.stats.runningSuffix": { "zh-CN": "个进行中" },
  "dashboard.stats.executor": { "zh-CN": "执行器" },
  "dashboard.stats.sidecarPrefix": { "zh-CN": "侧车端口" },
  "dashboard.stats.notConnected": { "zh-CN": "未连接" },
  "dashboard.stats.projects": { "zh-CN": "项目" },
  "dashboard.stats.localProjects": { "zh-CN": "本机项目" },
  "dashboard.stats.noLocalRuntime": { "zh-CN": "该宿主无本地运行时" },
  "dashboard.stats.totalEvents": { "zh-CN": "事件总数" },
  "dashboard.stats.failedSuffix": { "zh-CN": "个失败运行" },
  "dashboard.stats.allDone": { "zh-CN": "全部完成" },
  "dashboard.recentRuns.title": { "zh-CN": "最近运行" },
  "dashboard.recentRuns.subtitle": { "zh-CN": "按本地历史顺序排列" },
  "dashboard.recentRuns.viewAll": { "zh-CN": "查看全部" },
  "dashboard.recentRuns.empty.title": { "zh-CN": "暂无运行记录" },
  "dashboard.recentRuns.empty.message": { "zh-CN": "在“执行工作流”中启动一次真实任务。" },
  "dashboard.runtime.title": { "zh-CN": "运行时" },
  "dashboard.runtime.subtitle": { "zh-CN": "侧车进程与解释器诊断" },
  "dashboard.runtime.loading": { "zh-CN": "正在读取运行时…" },
  "dashboard.runtime.mode": { "zh-CN": "模式" },
  "dashboard.runtime.contract": { "zh-CN": "契约" },
  "dashboard.runtime.python": { "zh-CN": "Python" },
  "dashboard.runtime.sidecar": { "zh-CN": "侧车" },
  "dashboard.runtime.pidSuffix": { "zh-CN": "PID" },
  "dashboard.runtime.workspace": { "zh-CN": "工作区" },
  "dashboard.runtime.openButton": { "zh-CN": "打开运行时" },
  "dashboard.shortcuts.title": { "zh-CN": "快捷入口" },
  "dashboard.shortcuts.hint": { "zh-CN": "直达常用工作面" },
  "dashboard.shortcuts.thesis": { "zh-CN": "论文工作台" },
  "dashboard.shortcuts.writing": { "zh-CN": "AI 写作" },
  "dashboard.shortcuts.literature": { "zh-CN": "文献" },
  "dashboard.shortcuts.research": { "zh-CN": "科研任务" },
  "dashboard.shortcuts.review": { "zh-CN": "审核" },
  "dashboard.shortcuts.market": { "zh-CN": "扩展中心" },
};

/** Interpolate `{name}` placeholders in a dictionary value. */
export function formatMessage(template: string, vars: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in vars ? String(vars[name]) : match,
  );
}

/** Translate a key for the active locale; falls back to the key itself. */
export function translate(locale: Locale, key: string, vars?: Record<string, string | number>): string {
  const entry = DICTIONARY[key];
  if (!entry) return key;
  const value = entry[locale] ?? entry[DEFAULT_LOCALE] ?? key;
  return vars ? formatMessage(value, vars) : value;
}

/** Read the active locale from localStorage, tolerating a stale or absent value. */
export function readLocale(): Locale {
  if (typeof window === "undefined") return DEFAULT_LOCALE;
  try {
    const stored = window.localStorage.getItem("rf-workbench-locale");
    if (stored === "zh-CN") return "zh-CN";
  } catch {
    /* private-mode storage can throw; the default locale is fine */
  }
  return DEFAULT_LOCALE;
}

/**
 * React hook returning a `t` lookup bound to the active locale. The locale is
 * read once per mount; switching languages is a reload until a settings
 * entry for it exists, which keeps the hook dependency-free.
 */
export function useT(): (key: string, vars?: Record<string, string | number>) => string {
  const locale = readLocale();
  return (key, vars) => translate(locale, key, vars);
}
