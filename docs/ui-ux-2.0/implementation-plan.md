# UI/UX 2.0 实施计划

基线：`d2cee39`，tag `ui-ux-2.0-baseline`。

## 已完成

- Phase 0：审计现有页面、路由、导航、设置页、主题、localStorage、数据来源与风险，见 `audit-report.md`。
- 升级前核心页面截图：见 `screenshots/before/`。
- 全局设计系统原则：见 `design-system.md`。

## 待执行与当前批次范围

用户要求“全面升级”，但为遵守“禁止一次性重写整个项目/每个阶段独立验收”的约束，本批次先完成：

1. Phase 1：设置中心重构（双栏，真实状态）。
2. Phase 3 基础：统一 Design System token 与设置中心组件规范。
3. Phase 5 局部：设置页实际运行、截图、typecheck、build、视觉测试。

后续批次：

- Phase 2：导航与顶栏再细化（当前已有 NAV_GROUPS 分组与折叠）。
- Phase 4：逐页升级科研页面（工作台已按 SciSpace 架构升级，其余页面需逐页验收）。
- Phase 5：全量回归与最终验收报告。

## 风险控制

- 不修改 API/client 契约。
- 不修改 sidecar、数据库、事件协议。
- 不修改 shell 权限语义。
- 保留现有路由与所有功能入口。
- 所有状态来自真实 client，不 mock。
