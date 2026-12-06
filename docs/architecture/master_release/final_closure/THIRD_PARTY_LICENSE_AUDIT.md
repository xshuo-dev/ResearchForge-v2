# RC21-F3 — 第三方许可证审计

日期：2026-12-01
方法：读取每个已安装发行包的 `METADATA`、`Classifier` 与实际 `LICENSE*/COPYING*/NOTICE*`
文件；对无元数据者逐个查包内文件或上游仓库。**不按包名猜测**。
原始清单：`.work/license_inventory.csv`（232 行，含每个包的证据字段）。

---

## 1. Python 依赖（232 个发行包）

```text
distributions=232
license 文件或元数据可识别：228
初始 UNKNOWN：4 → 全部人工核实
```

### 1.1 四个初始 UNKNOWN 的核实结果

| 包 | 版本 | 证据 | 结论 |
|---|---|---|---|
| `browser-use-sdk` | 3.12.1 | 包 `METADATA` 的 `License-Expression: MIT`；PyPI 项目地址 `github.com/browser-use/sdk` | MIT |
| `lmnr-claude-code-proxy` | 0.2.0 | `License-Expression: LicenseRef-Proprietary`；包内 `LICENSE.md`：`© LMNR AI, Inc. All rights reserved. Use is subject to Laminar's Terms of Service` | **Proprietary（分发阻塞）** |
| `openhands-sdk` | 1.60.1 | 包内无 LICENSE 文件；上游 `https://raw.githubusercontent.com/OpenHands/software-agent-sdk/main/LICENSE` → HTTP 200，1079 bytes，首行 `MIT License` | MIT |
| `openhands-tools` | 1.60.1 | 同上（同一 monorepo） | MIT |

### 1.2 GPL/LGPL 标记的逐个核对

| 包 | 元数据标记 | 实际许可证文本 | 判断 |
|---|---|---|---|
| `func_timeout 4.3.5` | LGPLv2 | LGPL-2.1 | 动态依赖可用；修改源码需开源衍生部分；分发需附许可证与替换方式 |
| `matplotlib 3.11.0` | GPL/LGPL classifier | Matplotlib License（PSF/BSD 风格） | 宽松，可分发 |
| `scipy 1.18.1` | GPL/LGPL classifier | BSD-3-Clause | 宽松，可分发 |

**无 AGPL 依赖。**

### 1.3 关键风险：`lmnr-claude-code-proxy`

依赖链（实测）：

```text
requirements.lock.txt:109  lmnr==0.7.67            (Apache-2.0)
requirements.lock.txt:110  lmnr-claude-code-proxy==0.2.0   (Proprietary)
lmnr 0.7.67 的 requires 中包含 lmnr-claude-code-proxy>=0.1.22
```

事实：

- 代码库中**没有任何** `import lmnr` / `laminar`（`rg` 全仓 0 命中）；
- 它是 `browser-use[eval]` 可选 extra 的传递依赖，不是 ResearchForge 运行时路径；
- 若分发包内嵌 Python venv，则该专有 wheel 会被一并分发。

处置建议（需用户/法务确认）：

1. **首选**：打包脚本从分发 venv 中排除 `lmnr` 与 `lmnr-claude-code-proxy`；
2. 或取得 Laminar 商业授权并在 NOTICES 中声明；
3. 或改为用户首次运行时自行安装（不分发）。

## 2. 前端依赖

- 根 `package.json`：10 个 workspace 共 54 条依赖声明；
- 实际进入浏览器 bundle 的仅 4 个包（见 `apps/desktop/dist/THIRD_PARTY_NOTICES.md`）：

| 包 | 版本 | 许可证 |
|---|---|---|
| react / react-dom / scheduler | 18.3.1 / 18.3.1 / 0.23.2 | MIT |
| @tauri-apps/api | 2.12.4 | Apache-2.0 OR MIT |

构建工具（Rollup、TypeScript、`@tauri-apps/cli` 等）不进入分发 bundle。

## 3. Rust 依赖

`Cargo.lock` 共 **409** 个包；从本地 registry 源码的 `Cargo.toml` 读取 `license` 字段：

| 许可证 | 数量 |
|---|---|
| MIT OR Apache-2.0（及等价写法） | 188 + 30 + 12 + 3 |
| MIT | 98 |
| Unicode-3.0 | 18（ICU4X 系列） |
| Zlib OR Apache-2.0 OR MIT | 17 |
| Unlicense OR MIT | 9 |
| MPL-2.0 | 5（`cssparser`、`cssparser-macros`、`dtoa-short`、`option-ext`、`selectors`） |
| 其他宽松组合 | 剩余 |
| 无 license 字段 | 1 —— 项目自身 `researchforge-desktop`（见 `LICENSE_REVIEW.md`） |

MPL-2.0 为文件级 copyleft：分发时需保留许可证文本与源码获取方式，不要求整体开源。

## 4. 字体、图标、图片

- `packages/workbench-ui/src/assets/brand/*`：ResearchForge 自有品牌资源（logo、图标、favicon）；
- `apps/desktop/src-tauri/icons/*`：由自有品牌资源生成；
- 未发现第三方字体文件（`.ttf/.woff/.otf` 0 个）或带第三方版权头的图片。

## 5. 结论矩阵

| 类别 | 状态 | 说明 |
|---|---|---|
| Python 依赖识别 | PASS | 232/232 有结论，证据可复核 |
| 前端依赖识别 | PASS | bundle 4 包 + 54 条声明 |
| Rust 依赖识别 | PASS | 408/409 有 license，唯一缺失为项目自身 |
| 宽松许可兼容性 | PASS | 无 AGPL |
| LGPL 义务 | PARTIAL | 需在 NOTICES 附文本与替换说明 |
| 专有依赖 | **BLOCKED** | `lmnr-claude-code-proxy` 需排除或授权 |
| 项目自身许可证 | **BLOCKED** | 待负责人决定（`LICENSE_REVIEW.md`） |

本审计不构成法律意见；BLOCKED 项需人工确认后才能进入正式分发。
