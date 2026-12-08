# UI/UX 2.0 全局设计系统

## 设计原则

- 纯黑暗色背景：`#000000`，不使用深灰做大面积背景。
- 层级通过边框、文字明度、间距建立，不靠彩色。
- 状态允许灰度明度差异，但整体保持黑白灰单色。
- 组件必须支持 light/dark 两套主题。
- 不使用假数据、不使用装饰性渐变、不使用无意义动画。

## 色彩

当前以 `packages/workbench-ui/src/tokens.css` 为唯一色彩来源。

Dark：

- Background / Panel / Sidebar：`#000000`
- Border：`#222222` / `#3a3a3a`
- Text：`#f2f2f2` / `#a6a6a6` / `#7d7d7d`
- Accent：`#ededed` / `#ffffff`

Light：

- Background：`#fafafa`
- Panel：`#ffffff`
- Border：`#e2e2e2` / `#c9c9c9`
- Text：`#141414` / `#5a5a5a` / `#767676`
- Accent：`#1a1a1a` / `#000000`

## 间距

统一 4px 基础单位：4 / 8 / 12 / 16 / 24 / 32。

- 图标与文字：8px
- 卡片内部：16px
- 模块之间：24px
- 页面级留白：28–32px

## 圆角

- 小控件：6px
- 输入框：8px
- 普通卡片：10px
- 大面板：12px

## 字体

- 页面标题：28–32px / 560
- 模块标题：13–15px / 560
- 正文：13.5px / 1.6
- 辅助说明：10.5–11.5px
- 路径、协议、代码：等宽字体

## 组件规范

现有基础组件位于 `components/ui/`：

- Button / IconButton
- Input / Select / Field
- DataCard / StatusBadge / EmptyState / LoadingState / ErrorState
- Tabs / Breadcrumb / Dialog / Toast
- CommandPalette / Flow / Timeline

新增组件应优先扩展这些基础组件，不在页面内部创建独立视觉语言。

## 状态反馈

所有异步状态必须区分：

- loading
- empty
- success
- error
- disabled
- unknown / not configured

状态文案来自真实 client 返回值或明确的未配置状态，不伪造运行正常。
