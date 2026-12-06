# 项目许可证审查（LICENSE Review）

日期：2026-12-01
结论：**BLOCKED — 需项目负责人书面决定**；本轮**未创建** `LICENSE` 文件

---

## 1. 调查结果（只读证据）

| 检查项 | 结果 |
|---|---|
| 根目录 `LICENSE` / `LICENSE.md` / `COPYING` | **不存在** |
| 源码 SPDX 头（`SPDX-License-Identifier`） | 未发现 |
| 根 `package.json` `license` 字段 | 缺失（`private: true`） |
| `apps/*/package.json` `license` 字段 | 缺失 |
| `Cargo.toml` `license` / `license-file` | 缺失 |
| README 许可证章节 | 无 |
| 版权持有人 | 仅有 `authors = ["ResearchForge"]` 与包名，无法确定法律主体 |
| Git 历史中的许可证变更 | 未发现（基线为私有开发仓库） |

命令（节选）：

```powershell
Test-Path CHANGELOG.md   # False
Test-Path LICENSE        # False
rg -n -i 'SPDX-License-Identifier|copyright' README.md docs packages runtime apps
```

## 2. 为什么不能自动选择

任务书明确要求：未知项目许可证时不得擅自选择 MIT / Apache / GPL。许可证决定会同时影响：

1. 源码分发与修改权；
2. 桌面安装包的再分发条款；
3. 与 LGPL 依赖（`func_timeout`）和专有依赖（`lmnr-claude-code-proxy`）的兼容性；
4. 未来商业授权与专利条款。

以上均需权利人决策，不能由工程实现推断。

## 3. 可选方案与影响

| 方案 | 对第三方依赖的影响 | 对商业化的影响 |
|---|---|---|
| 专有（All rights reserved） | 只需在分发物中保留第三方许可证声明；LGPL 依赖需允许替换/动态链接 | 保留全部商业权利；需 EULA |
| MIT | 与现有宽松依赖兼容；LGPL 依赖仍按 LGPL 处理 | 允许他人商用与闭源再分发 |
| Apache-2.0 | 增加专利授权与 NOTICE 义务；与 MIT/BSD 依赖兼容 | 商用友好，需保留 NOTICE |
| AGPL-3.0 | 与当前“桌面 + 本地服务”架构冲突风险高（网络交互条款） | 商业闭源分发基本不可行 |

## 4. 与依赖审计的联动

- `func_timeout`（LGPL-2.1）：若分发二进制，需保留许可证文本并提供替换方式；
- `lmnr-claude-code-proxy`（Proprietary）：**不得**在未获授权时分发；建议从分发 venv 排除；
- 其余 228 个 Python 包、4 个前端 bundle 包、Rust 依赖均为宽松许可（详见
  `THIRD_PARTY_LICENSE_AUDIT.md`）。

## 5. 放行所需输入

项目负责人需提供：

1. 选择的许可证（或“专有”决定）；
2. 版权持有人全称与年份；
3. 是否允许再分发打包的 Python venv（决定 `lmnr-claude-code-proxy` 处置）。

收到后可在 1 个工作日内生成 `LICENSE` 与 `THIRD_PARTY_NOTICES` 终稿；本文件不代替法律意见。
