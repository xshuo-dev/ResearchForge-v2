# UI/UX 2.0 全局设计系统

## 设计原则

- 纯黑暗色背景：`#000000`，不使用深灰做大面积背景。
- 层级通过边框、文字明度、间距建立，不靠彩色。
- 界面主体是灰阶；**只有四个语义信号带色相**：`--ok`（青绿）、`--warn`（琥珀）、`--bad`（珊红）、`--info`（蓝）。信号同时保留明度层级与 `StatusBadge` 图形冗余，颜色从不是唯一线索。
- 信号色保持低饱和度，只用于状态，不用于装饰。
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

### 语义信号色

| 信号 | Dark | Light | 对 `--bg` | 徽章文字对底色 |
|---|---|---|---:|---:|
| `--ok` | `#58b892` | `#17795a` | 8.19 / 5.13 | 6.08 / 4.69 |
| `--warn` | `#d9a441` | `#8a5a00` | 8.80 / 5.68 | 6.47 / 5.16 |
| `--bad` | `#f2705f` | `#b02a20` | 6.84 / 6.29 | 5.18 / 5.69 |
| `--info` | `#77a8e6` | `#1f5aa8` | 8.04 / 6.52 | 5.97 / 5.94 |

数值为 dark / light 两组。`-soft` 与 `-line` 为同一色相的 9–15% 透明度变体，
`-glow` 保留同色相的弱光晕。对比度由 `tests/visual/theme-contrast.spec.ts` 守卫（下限 3:1），
`status signals stay distinguishable hues, not greys` 额外断言四色不得回退为灰阶。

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
