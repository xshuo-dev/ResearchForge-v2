# 全局导航升级报告

## 实际改动

- 保留 `NAV_GROUPS` 的所有分组与路由：workspace / research / writing / extend / system。
- Sidebar 继续支持：
  - 导航分组折叠。
  - 当前路由高亮与自动滚动到可视区域。
  - 侧栏整体折叠/展开。
  - live/dev 状态点。
- 将“运行记录”区域改为可折叠：
  - 新增 `runsOpen` 状态。
  - 标题按钮支持 `aria-expanded`。
  - `.rf-run-list` 仅在展开时显示。
- Topbar 保持真实数据来源：
  - 当前项目来自 `currentProject`。
  - 运行模式来自 `bootstrap.app.mode`。
  - 模型来自 `providerStatus`。
  - 主题切换保持持久化。
- 未新增无意义装饰性按钮。

## 验证

- web/desktop typecheck 通过。
- 三分辨率 × 26 路由截图：78 张，失败 0。
- Edge 实测：所有页面均存在 `.rf-research-shell`，无横向溢出，无控制台错误。

## 未做

- 未改变任何路由路径。
- 未删除任何功能入口。
- 未修改导航数据来源。
