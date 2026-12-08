# 浅色主题成为默认（Round 6）

## 用户决定

在候选中选择：**浅色：白底黑字**（`#FAFAFA` 画布 / `#FFFFFF` 卡片 / `#141414` 文字），用于彻底解决「灰暗」的观感。

## 改动

### 1. 默认主题切换

- `THEME_KEY`：`rf-workbench-theme.v2` → **`rf-workbench-theme.v3`**。
  这是有意的迁移：旧版是 dark-first，若沿用 v2，浏览器里已存的 `dark` 会继续生效，用户就看不到这次改动。
- 未存值时默认 `light`；用户仍可在顶栏或设置中心切回深色。

### 2. 浅色主题的侧栏配色

浅色主题原本把侧栏做成 `#111111` 深色 + 浅色文字，与「白底黑字」冲突。改为浅色侧栏：

| Token | 改前 | 改后 |
|---|---|---|
| `--rail-bg` | #111111 | **#F4F4F4** |
| `--rail-bg-deep` | #000000 | **#EDEDED** |
| `--rail-text` | #C4C4C4 | **#5A5A5A** |
| `--rail-text-strong` | #FFFFFF | **#141414** |
| `--rail-text-mute` | #8F8F8F | **#767676** |
| `--rail-hover` | rgba(255,255,255,.08) | **rgba(0,0,0,.04)** |
| `--rail-active-bg` | rgba(255,255,255,.16) | **rgba(0,0,0,.07)** |
| `--rail-active-line` | #FFFFFF | **#141414** |
| `--rail-line` | rgba(255,255,255,.09) | **#E4E4E4** |

### 3. 两个必须一起改的地方

- **侧栏背景**：我之前写了 `.rf-sidebar { background: var(--rf-ink-850) }`，而 `--rf-ink-850` 只在深色根上定义，浅色下会强制变成近黑。已改为 `var(--rail-bg)`。
- **Logo**：`Sidebar` 里品牌组件硬编码 `variant="dark"`（白书页 + 白字），在浅色侧栏上几乎不可见。已改为跟随当前主题：深色用 `dark`，浅色用 `light`。

### 4. 对比度

浅色辅助色 `--text-mute` 从 `#767676` 提到 `#6B6B6B`：11.5px 小字在白底上的对比度由 4.35:1 提升到约 5.2:1（达到 AA）。

## 实测（Edge 1440×900）

| 项 | 值 |
|---|---|
| `documentElement[data-theme]` | `light` |
| 画布 | `rgb(250,250,250)` |
| 侧栏 | `rgb(244,244,244)` |
| 输入框 / 卡片 | `rgb(255,255,255)` |
| 标题 | `#141414` → **17.65:1** |
| 正文 | `#5A5A5A` → **6.61:1** |
| Logo 填充 | `rgb(10,10,10)`（浅底上的深色标识） |
| 控制台错误 | 0 |

## 回归

- web / desktop `tsc --noEmit`：通过
- `build:web` / `build:desktop`：通过
- 视觉 + 对比度守卫：**65 passed / 52 skipped**

## 一处过程错误（已修）

改 `THEME_KEY` 后，`tests/visual/*.spec.ts` 里仍写死 `rf-workbench-theme.v2`，导致测试给页面设置的主题被忽略，深色用例误报 2 个失败。已把三个 spec 的常量同步为 `v3`，重跑通过。

## 证据

`screenshots/light/`（home / projects / settings / models）。
