# 设置中心升级报告

## 实际改动

- `Settings.tsx` 从多卡片堆叠改为双栏设置中心：
  - 左侧 224px 分类导航：外观 / 工作区 / 运行环境 / 安全与权限 / 存储与数据 / 应用信息。
  - 右侧最大 900px 内容区，按分类切换内容。
- 外观新增三种主题卡片：纯黑、浅色、跟随系统。
  - `Theme` 类型扩展为 `light | dark | system`。
  - 持久化 key 保持 `rf-workbench-theme.v2`。
  - `system` 模式通过 `matchMedia` 解析为 light/dark，不新增额外存储。
- 工作区展示 `boot.root`、`boot.store.dir`、历史存储版本、运行记录数量，支持复制路径。
- 运行环境展示真实 `client.runtimeInfo()` 返回，提供“重新检测”和错误状态。
- 安全与权限读取/切换真实 `shellPolicy()`，并明确“不绕过人工审批”。
- 存储与数据仅展示已存在的 localStorage/sessionStorage 键，不伪造缓存清理/云同步。
- 应用信息来自 bootstrap 真实字段。

## 验证

- web/desktop `tsc --noEmit` 通过。
- `build:web` 通过：`app.css` 177651 bytes。
- Edge 实测 `/settings`：
  - `.rf-settings-shell` display grid / width 1220 / black
  - `.rf-settings-nav` width 224
  - `.rf-settings-content` width 900
  - `.rf-theme-cards` display grid
  - console errors: 0

## 未做

- 未修改 sidecar / API / 数据库 / 事件协议。
- 未修改 shell 审批机制。
- 未添加 Mock 状态。
- 未删除任何现有路由。
