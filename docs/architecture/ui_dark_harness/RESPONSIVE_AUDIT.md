# ResearchForge Desktop — 响应式与 Windows 窗口审计

日期：2026-12-02
环境：Windows 桌面，Tauri 2 + WebView2，125% 显示缩放不作为本次结论前提；
本次实测截图均为 100% 截图坐标。

---

## 1. 实测尺寸

| 目标分辨率 | 窗口外框 | 实际客户区 | 结果 | 截图 |
|---|---|---|---|---|
| 1280×720 | 1280×720 | 1264×681 | PASS | `screenshots/conversation-1280x720-refined.png` |
| 1366×768 | 1366×768 | 1350×729 | PASS | `screenshots/conversation-1366x768-refined.png` |
| 1440×900 | 1440×900 | 1424×861 | PASS | `screenshots/conversation-1440x900-refined.png` |
| 1920×1080（外框） | 1920×1080 | 1904×1041 | 受 OS 工作区限制，底部被屏幕裁切 | `.work/ui-72-conv-1920x1080.png` |
| 1900×1000（1920 级可用区） | 1900×1000 | 1884×961 | PASS | `screenshots/conversation-1900x1000-refined.png` |

说明：测试机屏幕为 1920×1080，Windows 任务栏占用底部工作区。外框
1920×1080 的窗口无法完整落在可用工作区内，截图底部会被 OS 裁切；这不是
CSS 溢出。用 1900×1000 复测，Composer 完整可见，底部保留约 23px 间距。

## 2. 1280×720 关键修复

初测发现：在 1280 外框下，三栏仍按 `280px / 1fr / 320px` 分配，中栏只有
344px，Composer 输入区被压到约 180px，占位文字换行 3 行并被裁切。

修复：在 `styles.css` 增加 `@media (max-width: 1360px)`：

```css
.rf-conv-layout {
  grid-template-columns: 220px minmax(0, 1fr) 260px;
  gap: 12px;
  padding: 12px 14px;
}
```

修复后 1280 外框下中栏约 484px，Composer 输入区约 320px，占位文字 2 行，
发送按钮完整可见。

## 3. 垂直布局实测

对话页使用：

- `.rf-conv-page { height: calc(100vh - var(--topbar-h)); overflow: hidden; }`
- `.rf-conv-layout { grid-template-rows: minmax(0, 1fr); }`
- `.rf-conv-center { display:flex; flex-direction:column; min-height:0; }`
- `.rf-conv-messages { flex:1 1 auto; min-height:0; overflow-y:auto; }`
- `.rf-conv-composer { flex:0 0 auto; }`

通过截图像素采样确认 Composer 底边位置：

| 客户区高度 | Composer 底边 | 底部留白 | 结论 |
|---|---|---|---|
| 681（1280×720） | 669 | 12px | 完整可见 |
| 729（1366×768） | 717 | 12px | 完整可见 |
| 861（1440×900） | 845 | 16px | 完整可见 |
| 961（1900×1000） | 945 | 16px | 完整可见 |

采样方法：在 Composer 中线 `x=700` 向下扫描像素，边框色 `rgb(56,67,90)`
所在行即 Composer 底边，其后为页面背景 `rgb(6,7,10)`。

## 4. 横向溢出检查

- 25 个页面均使用 `.rf-page-scroll { overflow-x: hidden; }`，页面主体不产生横向滚动条。
- CDP 在 1264 / 1350 / 1424 / 1884 客户区宽度逐页执行
  `document.documentElement.scrollWidth - innerWidth`，25 页结果均为 `0`。
- 表格页使用 `Table` 组件内部滚动，不撑破页面。
- 侧栏长路径使用 `.rf-side-foot-row code` 截断，不再把侧栏撑宽。
- 对话页三栏在 1280/1366/1440/1900 下均未出现横向滚动条。

## 5. 侧栏与右侧面板

- 侧栏 `rf-nav` 独立滚动；`activeRef.scrollIntoView({ block: "nearest" })`
  保证 25 项导航中当前路由始终可见。
- 折叠态实测：侧栏收至 64px，品牌区最小高度 62px，Logo 以 0.78 缩放保留，
  折叠按钮保持在右边界，不再上浮到标题栏；展开/折叠均可用。
- 侧栏底部「运行记录 / 工作区根 / 历史存储」在 720p 下完整可见；
  `@media (max-height: 780px)` 隐藏「本地历史」区块，避免文本被底栏裁切。
- 对话页右侧面板 `overflow-y: auto` 并保留稳定滚动条；1440×900 与 1900×1000
  下「工具调用」卡片完整可见，1280×720 / 1366×768 下需要滚动查看，
  属于预期行为，不挤压主工作区。

## 6. 1920×1080 结论

- 1920 级宽度下，`.rf-page-body` 使用 `--content-max: 1440px` 并居中，
  页面不会被拉成超宽阅读行。
- 外框 1920×1080 在测试机上被任务栏裁切；这是环境限制，不是布局缺陷。
- 1900×1000 外框下对话页、总览页均完整可见，无横向溢出。

## 7. 未覆盖项

- Windows 125% / 150% 缩放：本机 `DPI_X=96 / DPI_Y=96`，无法真实切换系统缩放；
  未以 CSS `zoom`/`transform` 冒充，标记 `NOT VERIFIED`。
- 4K（3840×2160）：本机显示器最大模式为 `1920×1080@60`，无法真实测试，
  标记 `NOT VERIFIED`。CSS 使用 `--content-max` 和流式布局，但不据此推定 PASS。
- 未做触摸屏/手写笔交互测试。

## 8. UI 2.0 冻结复测（2026-12-02）

在 100% 缩放下重新执行多尺寸检查，结果与 3.1/3.2 节一致：

| 外框 | 客户区 | Composer 底边 | 底部留白 | 横向溢出 |
|---|---|---|---|---|
| 1280×720 | 1264×681 | 669 | 12px | 0 |
| 1366×768 | 1350×729 | 717 | 12px | 0 |
| 1440×900 | 1424×861 | 845 | 16px | 0 |
| 1900×1000 | 1884×961 | 945 | 16px | 0 |

补充实测：

- 25/25 页面 `document.documentElement.scrollWidth - innerWidth = 0`；
- 侧栏折叠 248 → 64 → 248，导航 `overflow-y: auto`，`scrollHeight 980 / clientHeight 631`；
- 长文本 textarea `clientHeight 63 / scrollHeight 2611`，可滚动到底部；
- 模型中心 `.rf-page-scroll` `clientHeight 909 / scrollHeight 1105`，页面可滚动；
- 侧栏弱化文字对比度由 3.78 提升到 5.15（`--rail-text-mute: #7b869a`）。

高 DPI/4K 仍为 `NOT VERIFIED`，不因本轮 100% 复测而升级。
