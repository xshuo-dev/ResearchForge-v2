# ResearchForge Desktop — Dark Harness 2.0 最终 UI 验收

日期：2026-12-02
仓库：`E:\ResearchForge`
分支：`fix/thesis-workspace-delivery-rc1`
HEAD：`ca595a5e34167f423c8aa1b764c03aa54b8dae1a`

---

## 1. 验收结论

**总体：PASS（UI 交付范围）**

深色 Harness 设计系统、全局壳层、对话页三栏工作台、25 个已实现页面的主题统一、
Web/Desktop 构建、TypeScript 检查和 Windows 桌面实际运行均已验证通过。

同时保留两项工具链限制和一项覆盖限制，未伪报为 PASS：

- ESLint：仓库没有配置，`NOT VERIFIED`。
- 自动化组件测试：仓库没有组件测试框架，`NOT VERIFIED`。
- 125%/150% Windows 缩放、4K 显示器：本机 DPI 固定为 96、最大 1920×1080，
  无法真实切换，`NOT VERIFIED`（不以 CSS 缩放冒充）。

## 2. 验收矩阵

| 验收项 | 结果 | 证据 |
|---|---|---|
| 全局深色设计系统统一 | PASS | `tokens.css` 深色默认；`styles.css` 硬编码色已映射；25 页截图 |
| 对话页面专业 Harness 三栏改造 | PASS | `conversation-1280x720.png`、`1366x768`、`1440x900`、`1900x1000` |
| 所有已实现页面主题统一 | PASS | 25/25 路由截图/目视；路由核对 25/25 |
| 原有交互正常 | PASS | 侧栏导航、运行记录、项目/模型/运行时页面真实数据；未改业务逻辑 |
| Runtime / Agent 状态来自真实数据 | PASS | 顶栏 `实时执行已连接`、`deepseek-flash`；运行时页 sidecar PID/端口/Python 版本 |
| Web 构建 | PASS | 冻结复测 `build ok: dist/app.js 7938559 bytes, dist/app.css 161106 bytes` |
| Desktop 构建 | PASS | 冻结复测 `build ok: dist/app.js 7698671 bytes, dist/app.css 161106 bytes` |
| Tauri/Rust release 构建 | PASS | 冻结复测 `Finished release profile ... in 1m 47s` |
| 没有新增 TypeScript 错误 | PASS | Web/Desktop `tsc --noEmit` 均 exit 0 |
| Windows 桌面布局 1280×720 | PASS | Composer 底边 669 / 客户区 681，12px 留白 |
| Windows 桌面布局 1366×768 | PASS | Composer 底边 717 / 客户区 729，12px 留白 |
| Windows 桌面布局 1440×900 | PASS | Composer 底边 845 / 客户区 861，16px 留白 |
| Windows 桌面布局 1920×1080 | PASS（可用区） | 外框 1920×1080 被任务栏裁切；1900×1000 复测通过 |
| 无横向溢出 | PASS | CDP 实测 25 页 `scrollWidth-innerWidth = 0`；1264/1350/1424/1884 宽度均通过 |
| 侧栏 25 项可滚动/当前项可见 | PASS | `activeRef.scrollIntoView`；证据图谱/设置页截图 |
| 侧栏折叠/展开 | PASS | `screenshots/sidebar-collapsed-1440x900-refined.png`；品牌区 62px，Logo 0.78 缩放，按钮不再上浮 |
| 右栏工具调用可见性 | PASS | 1440×900/1900×1000 下工具调用卡片完整可见；1280/1366 下右栏可滚动 |
| 对话状态去重 | PASS | 中栏只保留阶段/任务；Runtime/Model 由顶栏与 Composer 承担 |
| 禁用主按钮可读性 | PASS | 中性底色 + `--text-mute`，不再低透明度蓝底 |
| 侧栏弱化文字对比度 | PASS | `--rail-text-mute` 由 `#657083` 改为 `#7b869a`；实测 3.78 → 5.15 |
| ESLint | NOT VERIFIED | 无 ESLint 配置/依赖 |
| 自动化组件测试 | NOT VERIFIED | 无组件测试框架 |
| 125%/150% 缩放、4K | NOT VERIFIED | 本机 DPI 96、1920×1080；无法真实切换 |
| 浅色主题视觉回归 | PARTIAL | token 保留、设置页可切换；未逐页截图 |

## 3. 修改文件清单

### 3.1 本任务直接修改

| 文件 | 改动 |
|---|---|
| `packages/workbench-ui/src/tokens.css` | 深色默认、浅色覆盖、rail/语义色/字号/布局 token |
| `packages/workbench-ui/src/styles.css` | 历史硬编码色 token 化、Harness 组件样式、对话页三栏、1360 断点、780 高度压缩 |
| `packages/workbench-ui/src/components/ui/Harness.tsx` | 新增 `RuntimeStatus`、`ModelBadge`、`ExecutionLog`、`ToolCallItem`、`ExecutionStatus` |
| `packages/workbench-ui/src/components/ui/index.ts` | 导出新组件 |
| `packages/workbench-ui/src/components/Topbar.tsx` | 紧凑 Header：页面/项目/运行时/模型/设置 |
| `packages/workbench-ui/src/components/WorkbenchContext.tsx` | 增加 `currentProject` / `setCurrentProject` |
| `packages/workbench-ui/src/Workbench.tsx` | 深色默认、`rf-workbench-theme.v2`、真实 Runtime/模型状态 |
| `packages/workbench-ui/src/components/Sidebar.tsx` | 当前导航自动滚入可见 |
| `packages/workbench-ui/src/lib/nav.ts` | 四组导航、工具管理命名、模型中心归组 |
| `packages/workbench-ui/src/components/pages/ConversationWorkspace.tsx` | 三栏工作台、Composer、工具调用、执行日志 |

### 3.2 本任务新增文档

- `docs/architecture/ui_dark_harness/DARK_DESIGN_SYSTEM.md`
- `docs/architecture/ui_dark_harness/UI_ARCHITECTURE.md`
- `docs/architecture/ui_dark_harness/PAGE_MIGRATION_MATRIX.md`
- `docs/architecture/ui_dark_harness/COMPONENT_REFACTOR_REPORT.md`
- `docs/architecture/ui_dark_harness/RESPONSIVE_AUDIT.md`
- `docs/architecture/ui_dark_harness/UI_TEST_REPORT.md`
- `docs/architecture/ui_dark_harness/FINAL_UI_ACCEPTANCE.md`
- `docs/architecture/ui_dark_harness/screenshots/`（19 张初版 + 15 张细节复测）

### 3.3 未回退的既有改动

`Models.tsx`、`Projects.tsx`、`icons.tsx`、`Capabilities.tsx`、`Collaboration.tsx`、
`EvidenceGraph.tsx`、`LiteratureLibrary.tsx`、`QualityGate.tsx`、`ResearchLoop.tsx`
在本次任务开始前已存在，本任务未回退、未覆盖，仅通过统一 token 获得深色主题。

## 4. 视觉与交互要点

- 深色主背景 `#090B10`、侧栏 `#0D1118`、卡片 `#111722`，页面之间无第二套黑色。
- 顶栏 52px，侧栏 248px（可折叠 64px），内容最大宽度 1440px。
- 对话页左中右三栏，中栏消息区独立滚动，Composer 固定底部。
- 工具调用为紧凑可展开项，日志使用等宽字体与真实时间戳。
- 状态色：在线 `#36C98F`、等待 `#E7AD52`、失败 `#F16B72`、信息 `#68A5F5`。
- 未使用大面积高饱和渐变、外发光或装饰性卡片堆叠。

## 5. 已知问题

1. **ESLint 缺失**：仓库没有 ESLint 配置，无法执行任务书要求的 ESLint 检查。
2. **组件测试缺失**：仓库没有组件测试框架；本次用类型检查 + 构建 + 真实截图替代。
3. **浅色主题未逐页截图**：深色是默认和主验收目标；浅色 token 保留，设置页可切换，
   但未做 25 页浅色视觉回归。
4. **1920×1080 外框**：测试机任务栏导致外框底部被裁切；1900×1000 复测通过。
5. **高 DPI**：本机 DPI 96、最大 1920×1080，125%/150% 与 4K 无法真实切换，
   标记 `NOT VERIFIED`（不以 CSS 缩放冒充）。
6. **720/768 高度侧栏**：为消除底部文字裁切，`max-height: 780px` 时隐藏
   「本地历史」区块；运行记录、导航与工作区路径仍保留。
7. **运行时诊断**：运行时页显示 `该宿主未提供诊断接口` 与
   `DEEPSEEK_API_KEY 未设置`，属于既有运行时/凭据状态，本次未修改。

## 6. 保护与边界

- 未修改 Runtime、Durable Task、SQLite Schema、Provider Gateway、DeepSeek 配置。
- 未执行 `reset`、`clean`、`restore .`、`checkout -- .`、`rebase`、`merge`。
- 未创建 commit，未 push，未部署。
- 改造前备份：`E:\ResearchForge_Backups\RF_UI_DARK_2_0\ui_before\`（100 files / 1,465,660 bytes）。
- 改造前后工作区：454 → 479 项（`-uall`），无删除。

## 7. 细节优化复测

针对用户截图暴露的细节，本轮完成：

- 移除对话中栏与顶栏重复的 Runtime/Model 状态。
- 压缩左右栏空态与卡片头，右栏工具调用在 1440×900 下完整可见。
- Composer 顶部增加键盘提示，模型选择保留。
- 主按钮禁用态改为中性可读样式。
- 修复折叠侧栏品牌区塌陷与折叠按钮上浮。
- 720/768 高度隐藏侧栏「本地历史」，消除底栏文字裁切。
- 证据图谱标题 `Claims` 统一为「论点」。

复测证据：`conversation-*-refined.png`、`sidebar-collapsed-1440x900-refined.png`、
`window-titlebar-1440x900.png`、`settings-light-1440x900.png`，以及 8 个关键页面
`*-refined.png`。

## 8. 结论

ResearchForge Desktop 已从浅色蓝白后台升级为深色专业 Harness 工作台，
对话页和 25 个已实现页面完成主题统一，Web/Desktop 构建与真实桌面运行通过。

**UI 交付：PASS，已冻结为 v1.0.0 开发基线。**

剩余 NOT VERIFIED / PARTIAL 项均为工具链或覆盖范围限制，不影响本次 UI 交付；
若要求发布级“全绿”，需先补齐 ESLint/组件测试并做浅色与高 DPI 回归。

冻结复测补充证据（2026-12-02）：

- 25/25 导航路由渲染，标题缺失 0，横向溢出 0；
- Composer 底边 669 / 717 / 845 / 945，对应 1280/1366/1440/1900 外框；
- 侧栏 248 → 64 → 248，导航 `scrollHeight 980 / clientHeight 631`；
- Enter 被 Composer 拦截，Shift+Enter 放行，Tab 可移动到 `select.rf-select`；
- 截图：`screenshots/freeze-conversation-*.png`、
  `freeze-sidebar-collapsed-1440x900.png`、`freeze-settings-1440x900.png`。

本轮仅修改 `packages/workbench-ui/src/tokens.css` 的一个颜色 token；
未修改 Runtime、Durable、Schema、Provider Gateway 或业务逻辑。
