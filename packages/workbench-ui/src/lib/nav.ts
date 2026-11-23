import type { IconName } from "./icons";

export type NavBadge = "live" | "dev";

export interface NavItem {
  id: string;
  label: string;
  short: string;
  icon: IconName;
  path: string;
  desc: string;
  badge?: NavBadge;
}

export interface NavGroup {
  id: string;
  label: string;
  items: NavItem[];
}

/**
 * The 19 workbench surfaces, grouped for the sidebar.
 *
 * Every item maps to a real page. The `badge` marks surfaces that need a live
 * runtime: `live` pages call the host's LiveClient, `dev` pages are exposed
 * against a backend that is not yet wired through the client contract and are
 * labelled as such in the UI rather than faking data.
 */
export const NAV_GROUPS: NavGroup[] = [
  {
    id: "workspace",
    label: "工作台",
    items: [
      {
        id: "dashboard",
        label: "总览",
        short: "总览",
        icon: "dashboard",
        path: "/dashboard",
        desc: "运行、项目与运行时的状态总览",
      },
      {
        id: "projects",
        label: "项目",
        short: "项目",
        icon: "projects",
        path: "/projects",
        desc: "管理论文项目与工作区文件",
        badge: "live",
      },
    ],
  },
  {
    id: "research",
    label: "科研与写作",
    items: [
      {
        id: "thesis",
        label: "论文工作台",
        short: "论文",
        icon: "thesis",
        path: "/thesis",
        desc: "章节、模板、编号与 Word 导出",
        badge: "live",
      },
      {
        id: "writing",
        label: "AI 写作",
        short: "写作",
        icon: "writing",
        path: "/writing",
        desc: "AI 起草、改写与润色章节",
        badge: "live",
      },
      {
        id: "literature",
        label: "文献",
        short: "文献",
        icon: "literature",
        path: "/literature",
        desc: "检索、核验与管理参考文献",
        badge: "live",
      },
      {
        id: "pdf",
        label: "PDF 阅读",
        short: "PDF",
        icon: "pdf",
        path: "/pdf",
        desc: "解析项目 PDF 并抽取锚点",
        badge: "live",
      },
      {
        id: "evidence",
        label: "证据",
        short: "证据",
        icon: "evidence",
        path: "/evidence",
        desc: "主张、引文与人工批注",
        badge: "live",
      },
      {
        id: "research",
        label: "科研任务",
        short: "科研",
        icon: "research",
        path: "/research",
        desc: "阶段化科研运行与人工审核点",
        badge: "live",
      },
    ],
  },
  {
    id: "flow",
    label: "协作与流程",
    items: [
      {
        id: "workflows",
        label: "执行工作流",
        short: "工作流",
        icon: "workflow",
        path: "/workflows",
        desc: "启动本机任务与智能体运行",
        badge: "live",
      },
      {
        id: "review",
        label: "审核",
        short: "审核",
        icon: "review",
        path: "/review",
        desc: "待决的人工审批与科研审核",
        badge: "live",
      },
      {
        id: "knowledge",
        label: "知识库",
        short: "知识库",
        icon: "knowledge",
        path: "/knowledge",
        desc: "项目文件与文献知识沉淀",
        badge: "live",
      },
    ],
  },
  {
    id: "extend",
    label: "扩展与集成",
    items: [
      {
        id: "skills",
        label: "技能",
        short: "技能",
        icon: "skills",
        path: "/skills",
        desc: "已安装技能与启用状态",
        badge: "live",
      },
      {
        id: "mcp",
        label: "MCP 集成",
        short: "MCP",
        icon: "mcp",
        path: "/mcp",
        desc: "外部 MCP 服务器状态与工具",
        badge: "dev",
      },
      {
        id: "market",
        label: "扩展中心",
        short: "市场",
        icon: "market",
        path: "/market",
        desc: "已签名的扩展目录与安装",
        badge: "live",
      },
    ],
  },
  {
    id: "system",
    label: "系统",
    items: [
      {
        id: "models",
        label: "模型中心",
        short: "模型",
        icon: "model",
        path: "/models",
        desc: "模型与提供方配置",
        badge: "dev",
      },
      {
        id: "agent",
        label: "智能体设置",
        short: "智能体",
        icon: "agent",
        path: "/agent",
        desc: "智能体画像与审批策略",
        badge: "live",
      },
      {
        id: "runtime",
        label: "运行时",
        short: "运行时",
        icon: "runtime",
        path: "/runtime",
        desc: "侧车进程、解释器与诊断",
        badge: "live",
      },
      {
        id: "usage",
        label: "用量与计费",
        short: "用量",
        icon: "usage",
        path: "/usage",
        desc: "运行时用量与本地诊断",
        badge: "dev",
      },
      {
        id: "settings",
        label: "设置",
        short: "设置",
        icon: "settings",
        path: "/settings",
        desc: "外观、工作区与应用信息",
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
