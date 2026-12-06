# 插件兼容性矩阵

> 基于 `DSH_ECOSYSTEM_RESEARCH.md` 的实际源码检查。所有结论附源码证据。未实际验证的兼容性标注 `NOT VERIFIED`。
> 分类口径：**A** 可直接复用 / **B** 经少量适配后复用 / **C** 仅参考设计不直接集成 / **D** 不建议采用。
> 审计日期：2026-11-26。

## 1. 矩阵总览

| 项目 | 分类 | 与 ResearchForge 重叠 | 许可证 | DSH 版本要求 | 是否可直接安装 | 二次开发量 | 实际使用价值 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| deepseek-harness（官方） | **A** | Agent Runtime/模型适配/MCP/Skills/会话/多智能体/调度/沙箱 | MIT | 自身即宿主 | ✅ 是（宿主） | 集成为主 | **高**（底层 Harness） |
| dsh-pub | C | 无（插件目录） | MIT | — | — | 无 | 中（选型） |
| awesome-deepseek-harness-2 | C | 无（清单） | 有 LICENSE | — | — | 无 | 中（选型） |
| dsh-plugins | C | 无（中文目录） | CC BY 4.0 | — | — | 无 | 中（选型，需署名） |
| dsh-agent-teams | **B** | 多 Agent 协作 | MIT | 推荐 `0.2.2-rc.5` | ✅ 可安装 | 中（对齐领域角色/版本） | **高** |
| dsh-scholar | **B** | 科研方法论/证据/Claim/实验契约 | BSD-3-Clause | DSH bundle | ✅ 可安装 | 中高（语义适配） | **高**（领域参照） |
| deepseek-aix | **B** | 文献检索 + 完整 Harness | MIT | fork | ⚠️ 可安装但为 fork | 中（仅取文献能力） | 中高 |
| dsh_workflow | **B** | 工作流编排 | 有 LICENSE | **严格 `0.2.2-rc.5`** | ✅ 可安装 | 中（领域阶段对接） | **高** |
| dsh-agent-team-gui | **B** | 多 Agent GUI | 有 LICENSE | 绑定版本 | ✅ 可安装 | 中（领域面板） | 中高 |
| dsh-mcp-apps | C | MCP 应用宿主 | MIT | 绑定版本 | ✅ 可安装 | 低（暂无需求） | 低（未来扩展） |
| dsh-loop | **B** | 循环任务 | MIT | `>=0.2.2-rc.1` | ✅ 可安装 | 低中（领域任务） | 中高 |

## 2. 逐项审查明细

### 2.1 DeepSeek-ai/deepseek-harness — **A 可直接复用**

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 仓库真实存在 | ✅ | `git ls-remote` 返回 master + tag |
| 许可证/商业限制 | ✅ MIT，可商用 | `LICENSE`："MIT License, Copyright (c) 2026 DeepSeek" |
| 最近提交 | ✅ 2026-11-22 | `git log -1` = `4b399c39` |
| Release/版本 | ✅ `0.2.3-alpha.2`，多 tag | `package.json` version；`git tag` |
| 代码完整性 | ✅ 完整 monorepo | `packages/` 约 50 包，`docs/` 完整 |
| 依赖/安全风险 | 中：TS/pnpm/Cordis，Node 版本要求 | `README.md`、`docs/architecture.md` |
| 依赖特定模型 | ❌ 不依赖（多 provider） | `packages/llm/llm-pi-ai`、`llm-deepseek` |
| 支持 DSH 当前版本 | ✅ 自身即宿主 | — |
| 支持插件化安装 | ✅ 原生 | `dsh plugin --profile web add` |
| 是否重复实现 | 与 RF Harness 层高度重叠 | 见 `RESEARCHFORGE_ARCHITECTURE_AUDIT.md` §16 |
| 需要二次开发 | 集成为主（进程级） | 语言栈差异（TS vs Python） |
| 实际使用价值 | **高** | 全量通用基础设施 |

**建议**：作为 ResearchForge 的底层 Harness（Node sidecar），ResearchForge 领域层通过 DSH SDK/事件流对接。**注意 developer preview 的不兼容变更风险，需锁定版本。**

### 2.2 dsh-pub/dsh-pub — **C 仅参考设计**

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 仓库真实存在 | ✅ | `git ls-remote` 多分支 |
| 许可证 | ✅ MIT | `LICENSE` |
| 最近提交 | ✅ 2026-11-18 | `git log -1` |
| 代码完整性 | ✅ | `apps/`（web/server）、`packages/` |
| 依赖/安全 | 中：Cloudflare | `wrangler.jsonc` |
| 重复实现 | 无（插件注册表） | — |
| 二次开发 | 无需 | — |
| 实际价值 | 中（插件发现与选型） | 219 包→170 插件目录 |

**建议**：用于插件选型与发现，不进入运行时。

### 2.3 bpc-oss/awesome-deepseek-harness-2 — **C 仅参考设计**

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 仓库真实存在 | ✅ | `git ls-remote` |
| 许可证 | 有 LICENSE | 仓库文件 |
| 最近提交 | ✅ 2026-08-19 | `git log -1` |
| 代码完整性 | ✅ 清单型 | README + `.stars-snapshot.tsv` |
| 重复实现 | 无 | — |
| 实际价值 | 中（生态选型） | README 100+ 条匹配 |

**建议**：生态选型参考。

### 2.4 HackSing/dsh-plugins — **C 仅参考设计**

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 仓库真实存在 | ✅ | `git ls-remote` |
| 许可证 | ⚠️ CC BY 4.0（署名要求） | `LICENSE`："Attribution 4.0 International" |
| 最近提交 | ✅ 2026-10-16 | `git log -1` |
| 代码完整性 | ✅ 目录型，311 插件 | `data/plugins.json` |
| 重复实现 | 无（目录） | — |
| 实际价值 | 中（中文生态选型） | 7 类 311 插件 |

**建议**：选型参考；**若引用其目录内容需遵守 CC BY 4.0 署名**。

### 2.5 NanmiCoder/dsh-agent-teams — **B 经少量适配后复用**

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 仓库真实存在 | ✅ | `git ls-remote` |
| 许可证 | ✅ MIT | `LICENSE` |
| 最近提交 | ✅ 2026-11-19 | `git log -1` |
| Release/版本 | ✅ v0.1.31 | `compatibility.json`、`release-notes/` |
| 代码完整性 | ✅ 完整插件 | `src/`（scheduler/members/mailbox/…） |
| 依赖/安全 | 中：绑定 DSH 版本 | `compatibility.json` 推荐 `0.2.2-rc.5` |
| 依赖特定模型 | ❌ 不依赖 | 经 DSH LLM seam |
| 支持 DSH 当前版本 | ✅（对齐 `0.2.2-rc.5`） | `compatibility.json` |
| 支持插件化安装 | ✅ | `cordis.patch.yml`、`dsh plugin add` |
| 是否重复实现 | 与 RF DAG 调度部分重叠 | RF `runtime/harness/dag_scheduler.py` |
| 需要二次开发 | 中：对齐领域 Agent 角色 | — |
| 实际使用价值 | **高** | 多智能体协调 |

**建议**：引入为多智能体编排基础，将 ResearchForge 的 10 个学术 Agent 角色映射为 agent-teams 的 member 定义，替换自研 DAG 调度的"协调"部分。

### 2.6 lzszq/dsh-scholar — **B 经少量适配后复用**

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 仓库真实存在 | ✅ | `git ls-remote` |
| 许可证 | ✅ BSD-3-Clause | `LICENSE` |
| 最近提交 | ✅ 2026-09-10 | `git log -1` |
| 版本 | ✅ `@dsh-scholar/research-plugin` `0.1.0` | `package.json` |
| 代码完整性 | ✅ 完整科研插件 | `packages/`、`plugins/`、`skills/`、`src/` |
| 依赖/安全 | 中：绑定 DSH；面向计算研究 | README 声明不适用于临床/人体/湿实验 |
| 依赖特定模型 | ❌ 不依赖 | DSH LLM seam |
| 支持插件化安装 | ✅ | `dsh.bundle.patch`、`cordis.patch.yml` |
| 是否重复实现 | 与 RF 证据/Claim 理念重叠，实现不同 | `research-schemas/src/evidence.ts` |
| 需要二次开发 | 中高：语义体系适配 | Claim/Evidence 语义差异 |
| 实际使用价值 | **高**（领域设计参照） | 证据优先方法论 |

**建议**：**作为 ResearchForge 领域层的强设计参照**，可引入其证据/Claim 模式与实验契约思想，但**不直接替换** RF 自研的 ClaimVerifier（RF 已实现且更贴合论文场景）。重点参考：`EvidenceItem`/`Claim` 模式、`ExperimentContract` 冻结、`assurance` 纯验证器。

### 2.7 PHoenixs57/deepseek-aix — **B 经少量适配后复用**

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 仓库真实存在 | ✅ | `git ls-remote` |
| 许可证 | ✅ MIT | `LICENSE` |
| 最近提交 | ✅ 2026-08-19（较久） | `git log -1` |
| 代码完整性 | ✅ 完整（官方 Harness fork） | README 明示 fork；`packages/literature/` |
| 依赖/安全 | **高：版本漂移**（fork 未跟进官方） | 官方已至 `0.2.3-alpha.2` |
| 依赖特定模型 | ❌ 不依赖 | — |
| 支持插件化安装 | ⚠️ 整体是 fork，非独立插件 | — |
| 是否重复实现 | 与 RF 文献检索重叠 | `packages/literature/` |
| 需要二次开发 | 中：仅抽取文献能力 | — |
| 实际使用价值 | 中高（文献检索） | 多源文献 MCP |

**建议**：**不建议整体采用 fork**（版本漂移与重复维护）。仅**抽取其多源文献检索 MCP 的设计**，或参考其文献卡片/收藏夹实现，复用进 ResearchForge 文献能力。

### 2.8 icetomoyo/dsh_workflow — **B 经少量适配后复用**

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 仓库真实存在 | ✅ | `git ls-remote` |
| 许可证 | 有 LICENSE | 仓库文件 |
| 最近提交 | ✅ 2026-11-22 | `git log -1` |
| 版本 | ✅ `0.1.6` | `package.json` |
| 代码完整性 | ✅ 完整插件 | `lib/`、`src/`、`examples/`、`tests/` |
| 依赖/安全 | 中：**严格 `DSH 0.2.2-rc.5` + Node `>=24.9`** | `README.md`、`compatibility.json` |
| 依赖特定模型 | ❌ 不依赖 | — |
| 支持插件化安装 | ✅ | `cordis.patch.yml`、`dsh plugin add` |
| 是否重复实现 | 与 RF LangGraph 工作流部分重叠 | RF `runtime/research/workflow.py` |
| 需要二次开发 | 中：对接领域阶段语义 | — |
| 实际使用价值 | **高** | 可恢复工作流层 |

**建议**：可复用为科研工作流的**通用编排层**（持久化、可恢复、治理），与 RF 保留的领域阶段（plan/retrieve/experiment/verify/review/write）语义对接。**需严格对齐 DSH 版本。**

### 2.9 toolclub/dsh-agent-team-gui — **B 经少量适配后复用**

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 仓库真实存在 | ✅ | `git ls-remote` |
| 许可证 | 有 LICENSE | 仓库文件 |
| 最近提交 | ✅ 2026-10-08 | `git log -1` |
| 版本 | ✅ `1.3.0` | `package.json` |
| 代码完整性 | ✅ 完整插件 | `src/`、`scripts/`、`examples/` |
| 依赖/安全 | 中：绑定 DSH 版本 | `cordis.patch.yml` |
| 依赖特定模型 | ❌ 不依赖 | — |
| 支持插件化安装 | ✅ | `cordis.patch.yml` |
| 是否重复实现 | 与 RF 多智能体 UI 部分重叠 | RF `packages/workbench-ui` |
| 需要二次开发 | 中：领域面板适配 | — |
| 实际使用价值 | 中高 | 多智能体可视化 |

**建议**：复用为多智能体协作的 GUI 基础，适配 ResearchForge 科研面板（文献、证据、进度）。

### 2.10 sugarforever/dsh-mcp-apps — **C 仅参考设计**

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 仓库真实存在 | ✅ | `git ls-remote` |
| 许可证 | ✅ MIT | `package.json` |
| 最近提交 | ✅ 2026-08-15（较久） | `git log -1` |
| 版本 | ✅ `0.1.2` | `package.json` |
| 代码完整性 | ✅ 完整插件 | `src/`、`cordis.patch.yml` |
| 依赖/安全 | 中：MCP Apps 生态较新 | README |
| 依赖特定模型 | ❌ 不依赖 | — |
| 支持插件化安装 | ✅ | `cordis.patch.yml` |
| 是否重复实现 | 无（RF 无 MCP App 宿主） | — |
| 需要二次开发 | 低 | — |
| 实际使用价值 | 低（当前无需求） | MCP Apps 宿主 |

**建议**：当前无交互式 MCP App 需求，保留为未来扩展选项，不集成。

### 2.11 vlln/dsh-loop — **B 经少量适配后复用**

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 仓库真实存在 | ✅ | `git ls-remote` |
| 许可证 | ✅ MIT | `package.json` |
| 最近提交 | ✅ 2026-11-11 | `git log -1` |
| 版本 | ✅ `0.4.4` | `package.json`、tag |
| 代码完整性 | ✅ 完整插件 | `src/index.mjs`、`src/client/index.tsx` |
| 依赖/安全 | 中：`dsh >=0.2.2-rc.1`、`node >=24.9` | README、`package.json` engines |
| 依赖特定模型 | ❌ 不依赖 | — |
| 支持插件化安装 | ✅ | `cordis.patch.yml` |
| 是否重复实现 | 无（RF 无循环任务） | — |
| 需要二次开发 | 低中：领域任务适配 | — |
| 实际使用价值 | 中高 | 长周期科研任务 |

**建议**：复用为科研长周期任务（文献监控、实验重试、论文润色循环）的调度能力，适配 DSH 版本。

## 3. 可直接安装 vs 需要适配 vs 保留自研

**可直接安装（A 类）**：

- `deepseek-harness` —— 作为宿主 Harness（进程级集成，非代码级）。

**可安装但需适配（B 类）**：

- `dsh-agent-teams`、`dsh-scholar`、`deepseek-aix`（仅取文献能力）、`dsh_workflow`、`dsh-agent-team-gui`、`dsh-loop`。

**仅参考设计（C 类，不直接集成）**：

- `dsh-pub`、`awesome-deepseek-harness-2`、`dsh-plugins`（CC BY 4.0）、`dsh-mcp-apps`。

**不建议采用（D 类）**：

- 无。**注意**：`deepseek-aix` 若**整体作为 fork 采用**则因版本漂移风险应归 D；本矩阵按"仅抽取文献能力"判为 B。

**必须保留自研（非插件，领域核心）**：

- ClaimVerifier、证据图谱、文献检索与核验、论文生成、学校模板 Word 导出、数字/引用核验与多角色评审（详见 `ARCHITECTURE_MAPPING.md`）。

> 所有"支持 DSH 当前版本"的结论，均指**插件声明的目标版本**（多为 `0.2.2-rc.5`）与 DSH 当前 `0.2.3-alpha.2` 的对齐情况；实际安装需在锁定版本下验证，见 `MIGRATION_ROADMAP.md`。未做真实安装验证的部分标注 `NOT VERIFIED`。
