# DSH 开源生态调研

> 调研方式：**实际克隆 11 个仓库并检查源码**（非仅 README）。克隆位置为独立临时目录 `%TEMP%\dsh-audit\`，未污染 ResearchForge 主项目。
> 调研日期：2026-11-26。所有结论均附源码位置或实际证据；未实际验证的内容标注 `NOT VERIFIED`。

## 0. 调研方法与证据基础

- 仓库存在性：通过 `git ls-remote` 逐一确认 11 个仓库真实存在并可访问（非 404/私有）。
- 源码检查：`git clone --depth 1` 至 `%TEMP%\dsh-audit\`，逐个检查目录结构、`package.json`、README、核心源码。
- 版本/提交：读取各仓库 `HEAD` 提交时间与 DSH 根 `package.json` 版本。
- 许可证：读取各仓库 `LICENSE` 文件原文。

**关键背景**：DeepSeek Harness（DSH）是 **DeepSeek AI 官方开源的 Agent 运行时**，基于 **Cordis** 框架，采用 **"一切皆插件"** 架构，主体为 **Node.js/TypeScript**，同时提供 **Python SDK**（打包 CLI 运行时）。当前根版本 `0.2.3-alpha.2`，处于 developer preview，明确声明**会有不兼容变更**。

证据：`deepseek-harness/README.md`、`deepseek-harness/package.json`、`deepseek-harness/docs/architecture.md`。

## 1. 候选项目逐项调研

### 1.1 DeepSeek-ai/deepseek-harness（官方 Harness）

- **存在性**：✅ 存在。`refs/heads/master` + 大量 tag（`dsh-v0.1.0-rc.7/8` … `dsh-v0.2.3-alpha.2`）。
- **许可证**：MIT，Copyright (c) 2026 DeepSeek。
- **最近提交**：2026-11-22（`4b399c39`，Merge PR #8961，dsh-0.2.3-alpha.2）。**活跃**。
- **版本**：根 `package.json` `version=0.2.3-alpha.2`；developer preview。
- **代码完整性**：✅ 大规模 monorepo，`packages/` 下约 50 个顶层包（core/llm/mcp/skill/workflow/subagent/team/sandbox/schedule/guard/session/storage/web/sdk/…），`docs/` 含完整架构文档（architecture、agent-lifecycle、tool-catalog、capability-seams、persistence-catalog 等）。
- **核心能力（源码证据）**：
  - Agent 循环：`packages/core/agent-loop`（`ctx.agents` 驱动，turn/step/工具执行/持久会话历史）。
  - 模型适配：`packages/llm/` —— `llm-deepseek`（直连 DeepSeek）、`llm-pi-ai`（**多 provider 路由**，OpenAI 兼容网关/自托管，OAuth/交互登录）、`llm-retry`、`token-meter`。
  - MCP：`packages/mcp/` —— `mcp-client`、`mcp-manager`（运行时增删启停、探测、凭据轮换）、`mcp-resources`。
  - Skills：`packages/skill/` —— `skill`（注册表）、`skill-filesystem`、`skill-office`、`tool-skill`。
  - 多智能体：`packages/subagent/`（fork/spawn 进程内、`subagent-dsh-sdk`、`subagent-claude-code`/`codex`、控制工具）、`packages/team/agent-team`（任务板/邮箱）。
  - 工作流：`packages/workflow/`（`workflow`、`tool-workflow`、`workflow-ptc`）。
  - 沙箱/审批：`packages/sandbox/`（local、policy、windows-acl）、`packages/guard/`（timeout-policy、repeat-tool-reminder）。
  - 调度：`packages/schedule/` + `tool-schedule`。
  - 会话：`packages/core/session`（不可变 SessionEvent 日志，JSONL vN）。
  - 文档/Office：`packages/document/office-kit` + `tool-office`（**Office 渲染/转换/重算**，DOC/DOCX/XLS/XLSX/PPT/PPTX → PDF/PNG，依赖独立 `@deepseek-ai/libreoffice-kit`）。
  - 交付：`deliverables`、`attachment`、`present` 工具。
  - 运行时：`packages/{fs,shell,terminal,subprocess,jobs,lsp,browser-use,computer-use}` 等。
- **依赖/安全风险**：TypeScript/pnpm 生态；需 Node.js（`^22.19.0` 或 `>=24.0.0`，部分插件要求 `>=24.9`）+ pnpm。Cordis 框架。MIT 许可商用友好。
- **是否依赖特定模型**：不绑定单一模型——支持多 provider（DeepSeek 直连 + pi-ai 多路由 + OpenAI 兼容）。默认示例用 DeepSeek，但路由可配置。
- **是否支持插件化安装**：✅ 原生支持（`dsh plugin --profile web add <pkg>`，bundle/patch 机制）。
- **分类**：**A（可直接复用，作为底层 Harness）**，但需注意：**DSH 是 Node/TS 运行时，ResearchForge 是 Python 运行时，两者语言栈不同**，集成是**进程级/服务级**而非代码级。

### 1.2 dsh-pub/dsh-pub（Plugin Registry）

- **存在性**：✅ 存在，多分支（`bugfix/optmize-ui`、`codex/*` 等）。
- **许可证**：MIT，Copyright (c) 2026 DSH Pub contributors。
- **最近提交**：2026-11-18。**活跃**。
- **代码完整性**：✅ 含 `apps/`（web Astro 静态注册表、server Cloudflare Worker）、`packages/`、`research/`、`evals/`、`submissions/`、`migrations/`。
- **定位**：DSH 插件生态的**双语、源码背书的注册表**，同步官方源码（219 source packages → 170 loadable plugins → Astro 页面），并提供提交/审核/安装计数流水线（Turnstile → Worker/D1 → GitHub App → PR）。
- **依赖/风险**：Cloudflare 部署；本身是目录/分发基础设施，非运行时插件。
- **分类**：**C（参考设计，不直接集成）**——用于插件发现与选型，不进入运行时。

### 1.3 bpc-oss/awesome-deepseek-harness-2（Awesome 列表）

- **存在性**：✅ 存在，多分支自动化扫描。
- **许可证**：有 `LICENSE` 文件。
- **最近提交**：2026-08-19（`Auto-add 38 DSH plugins`）。**中等活跃**（自动化批量）。
- **代码完整性**：纯清单仓库（README + `.stars-snapshot.tsv`），无运行时代码。
- **定位**：awesome 列表，收录 DSH 生态项目（README 中 100+ 条匹配）。
- **分类**：**C（参考设计，不直接集成）**——选型参考。

### 1.4 HackSing/dsh-plugins（中文插件目录）

- **存在性**：✅ 存在，自动化目录分支。
- **许可证**：**CC BY 4.0（Attribution 4.0 International）**——注意：CC 许可针对内容，商用/分发需署名，**非代码级 MIT**。
- **最近提交**：2026-10-16（`chore: refresh dsh-plugin catalog`）。**中等活跃**。
- **代码完整性**：✅ 目录型仓库，`data/plugins.json` 含 **311 个插件**，分 7 类（interaction 86 / development 44 / integrations 44 / tools 61 / automation 29 / content 23 / knowledge 24），中英双语。
- **定位**：独立维护的双语插件目录，含提交表单、月度快照、CHANGELOG。
- **依赖/风险**：CC BY 4.0；内容为目录数据，非可执行代码。
- **分类**：**C（参考设计，不直接集成）**——选型参考，注意许可署名要求。

### 1.5 NanmiCoder/dsh-agent-teams（多 Agent）

- **存在性**：✅ 存在，多分支（`claude/host-compat-0.1.28`、`codex/*` 等）。
- **许可证**：MIT，Copyright (c) 2026 程序员阿江(Relakkes)。
- **最近提交**：2026-11-19（`Merge codex/release-v0.1.31`）。**活跃**。
- **版本/兼容性**：npm `@nanmicoder/dsh-agent-teams`；`compatibility.json` 明确声明推荐 Host `0.2.2-rc.5`，支持 `0.2.2-rc.x`、`0.2.1-rc.x`、`0.2.0-rc.x` 等（部分 legacy 仅 ubuntu）。
- **代码完整性**：✅ 完整插件源码 `src/`（scheduler、members、mailbox、lineage、snapshot、quality-gates、tool-policies、workspace-audit + 客户端 ActivityPanel/AgentTeamsCard/TeamChatEntry 等），含 `cordis.patch.yml`、`compatibility.json`、`release-notes/`。
- **能力**：把一个 DSH session 变成"captain"，组建**持久子智能体**、按依赖拆分任务、通过直接消息协调（agent_teams_* 工具）。
- **依赖/风险**：依赖 DSH 特定版本（`0.2.2-rc.5` 推荐）；Node 生态。
- **分类**：**B（经少量适配后复用）**——多智能体编排可直接引入，但需对齐 DSH 版本与 ResearchForge 领域 Agent 角色。

### 1.6 lzszq/dsh-scholar（科研工作台）

- **存在性**：✅ 存在（`main`、`dev`）。
- **许可证**：**BSD 3-Clause**。
- **最近提交**：2026-09-10（`Merge dev: restore research workflow reliability and review context`）。**较活跃**。
- **版本**：`@dsh-scholar/research-plugin` `0.1.0`，BSD-3-Clause，DSH 插件（`dsh.bundle.patch`）。
- **代码完整性**：✅ 完整科研插件。`packages/`（research-kernel、research-schemas、research-client、analysis-engine、scholar-connectors、dsh-research-ui）+ `plugins/research-core` + `skills/`（domain-data-science、domain-machine-learning、research-core、venue-templates）+ `src/{client,plugin,shared}` + `migrations/` + `cordis.patch.yml`。
- **核心能力（源码证据）**：
  - **证据优先的科研方法论**：`EvidenceItem`/`Claim` Zod 模式（`research-schemas/src/evidence.ts`），Claim 状态 append-only（proposed/supported/contradicted/inconclusive/retracted）。
  - **实验契约**：`ExperimentContract`（预注册、批准后冻结）、`RunManifest`（runner 签名）、`CodeSnapshot`（`experiment.ts`）。
  - **方法论/保证**：`methodology-coordinator`、`assurance`（纯方法论保证验证器）、`research-methodology`、`reproduction`（复现对比）。
  - **运行器**：`runner-profile`、`runner-target-registry`、`pty-*`（本地/Docker/远程 SSH、GPU 声明）。
  - **写作与评审**：`writing-methodology`、`writing-review`、`tex-facade`、`tex-workspace`、`tex-diagnostics`。
  - **知识**：`knowledge-registry`、`native-knowledge-packs`。
  - **阶段化研究工作流**：Scope/Idea/Contract/Evidence/Direction/Release 的 Gate 决策。
- **依赖/风险**：BSD-3 商用友好；绑定 DSH 版本；面向计算研究（ML/数据科学/生物信息），**明确不适用于临床/人体/湿实验**。
- **是否依赖特定模型**：不绑定，通过 DSH LLM seam。
- **是否支持插件化安装**：✅ 是 DSH bundle 插件。
- **分类**：**B（经少量适配后复用）**——其 Claim/Evidence/实验契约/方法论保证的**设计**高度契合 ResearchForge，但语义体系不同，需适配；是 ResearchForge 领域层的重要设计参照。

### 1.7 PHoenixs57/deepseek-aix（学术文献研究）

- **存在性**：✅ 存在（`main`、`beta`）。
- **许可证**：MIT，Copyright (c) 2026 DeepSeek。
- **最近提交**：2026-08-19（`fix(mcp): MCP 启动路径改为基于 cwd 自动检测`）。**较久**。
- **代码完整性**：✅ **是 DeepSeek Harness 的 fork**（README 明确："Built as a fork of DeepSeek Harness"），保留全部 Agent 基础设施，`packages/` 含官方几乎全部包**外加 `literature` 包**（`literature-attachments`、`literature-favorites`）及 `code-runtime`、`e2b`、`hooks`、`literature`。
- **能力**：多源文献检索（**PubMed、Europe PMC、bioRxiv/medRxiv、Crossref、OpenAlex、Semantic Scholar、arXiv**，经内置 MCP 服务）、跨轮去重、论文卡片、全文检索、收藏夹（服务端持久化）、皮肤中心。
- **依赖/风险**：作为 fork 与官方 DSH **版本漂移风险高**（2026-08 后未更新，官方已至 0.2.3-alpha.2）；包含完整 Harness 副本，体积大。
- **分类**：**B（经少量适配后复用）**——其文献检索 MCP 服务与收藏夹设计值得抽取复用，但**不建议整体采用 fork**（维护成本与版本漂移），仅复用文献能力或参考其设计。

### 1.8 icetomoyo/dsh_workflow（工作流编排）

- **存在性**：✅ 存在（`main`）。
- **许可证**：有 `LICENSE` 文件。
- **最近提交**：2026-11-22（`fix: adapt workflow plugin to DSH 0.2.2-rc.5`）。**活跃**。
- **版本/兼容性**：`@dsh-external/workflow` `0.1.6`；要求 **Node.js `>=24.9`** 且 **DSH `0.2.2-rc.5`**（`compatibility.json` 固定）。
- **代码完整性**：✅ 完整插件，`lib/`（index/capsule/catalog/runtime/store）+ `src/` + `examples/` + `tests/` + `cordis.patch.yml` + `compatibility.json` + docs（KODAX_PARITY、CONFIGURATION、SECURITY）。
- **能力**：把 DSH 一次性多智能体执行变成**可复用、受治理、可观测、可恢复的持久工作流层**——命名工作流、持久运行图/事件/产物/成本、快照重跑与 effect-cache 恢复、manifest/预检/令牌预留/并发与 agent 上限、能力 VM/JSON 边界/确定性守卫/审批分级。
- **依赖/风险**：强绑定 DSH `0.2.2-rc.5` + Node `>=24.9`；自述实现 KodaX 能力模型。
- **分类**：**B（经少量适配后复用）**——可复用为科研工作流的通用编排层，需适配领域阶段语义并与 ResearchForge 保留的领域校验对接。

### 1.9 toolclub/dsh-agent-team-gui（多 Agent GUI）

- **存在性**：✅ 存在，多分支（含 dependabot）。
- **许可证**：有 `LICENSE` 文件。
- **最近提交**：2026-10-08（`ci: isolate DSH installation to avoid duplicate native types`）。**中等活跃**。
- **版本**：`dsh-agent-team-gui` `1.3.0`，MIT。
- **代码完整性**：✅ 完整插件，`src/` + `scripts/` + `examples/` + `tests/` + `cordis.patch.yml` + `PLAN.md` + `SECURITY.md` + `CHANGELOG.md`。
- **能力**：多智能体团队的**图形化界面**（团队状态、活动面板等）。
- **依赖/风险**：绑定 DSH 版本；UI 型插件。
- **分类**：**B（经少量适配后复用）**——多 Agent 可视化界面，可复用为 ResearchForge 科研多智能体 UI 的基础，需适配领域面板。

### 1.10 sugarforever/dsh-mcp-apps（MCP 应用）

- **存在性**：✅ 存在（`main`）。
- **许可证**：MIT。
- **最近提交**：2026-08-15（`Add installable DSH bundle`）。**较久**。
- **版本**：`@sugarforever/dsh-mcp-apps` `0.1.2`。
- **代码完整性**：✅ 完整插件，`src/`（config/connection/protocol/rpc/tools + client/bridge、McpAppToolView）+ `cordis.patch.yml` + tests。
- **能力**：让 DSH 成为 **MCP Apps 宿主**——Host 端连接 MCP Server、注册模型可见工具、管理网络/stdio 流量；Web Client 端把带 `_meta.ui.resourceUri` 的工具渲染为沙箱化交互应用。支持 MCP Apps 扩展协商、`text/html;profile=mcp-app`、stdio + Streamable HTTP、结构化内容、CSP/iframe 权限策略。
- **依赖/风险**：绑定 DSH 版本；MCP Apps 属较新扩展，生态成熟度待观察。
- **分类**：**C（仅参考设计，不直接集成）**——MCP Apps 宿主能力，ResearchForge 当前无交互式 MCP App 需求，暂不集成，保留为未来扩展选项。

### 1.11 vlln/dsh-loop（循环任务）

- **存在性**：✅ 存在（`main`）。
- **许可证**：MIT。
- **最近提交**：2026-11-11（`chore(engines): 声明 dsh >=0.2.2-rc.1 / node >=24.9`）。**活跃**。
- **版本**：`@vlln/dsh-loop` `0.4.4`；tag `v0.4.4`。
- **代码完整性**：✅ 完整插件，`src/index.mjs`（22KB）+ `src/client/index.tsx`（42KB）+ `lib/` + `cordis.patch.yml`。
- **能力**：**定时循环任务**——`/loop` 命令 + `loop` 工具（模型可每轮自调整）+ 聊天页活动状态栏，支持单会话多循环并发（对齐 Claude Code `/loop` 语义），i18n。
- **依赖/风险**：要求 `dsh >=0.2.2-rc.1`、Node `>=24.9`。
- **分类**：**B（经少量适配后复用）**——可复用为科研长周期任务（文献监控、实验重试、论文润色循环）的调度能力，需适配 DSH 版本与领域任务。

## 2. 生态总览表

| 项目 | 许可证 | 最近提交 | 版本 | 代码完整性 | 活跃度 | 分类 |
| --- | --- | --- | --- | --- | --- | --- |
| deepseek-harness | MIT | 2026-11-22 | 0.2.3-alpha.2 | ✅ 完整 | 高 | A |
| dsh-pub | MIT | 2026-11-18 | — | ✅ 完整 | 高 | C |
| awesome-deepseek-harness-2 | 有 LICENSE | 2026-08-19 | — | ✅ 清单 | 中 | C |
| dsh-plugins | CC BY 4.0 | 2026-10-16 | — | ✅ 目录 | 中 | C |
| dsh-agent-teams | MIT | 2026-11-19 | v0.1.31 | ✅ 完整 | 高 | B |
| dsh-scholar | BSD-3-Clause | 2026-09-10 | 0.1.0 | ✅ 完整 | 较高 | B |
| deepseek-aix | MIT | 2026-08-19 | fork | ✅ 完整 | 中 | B |
| dsh_workflow | 有 LICENSE | 2026-11-22 | 0.1.6 | ✅ 完整 | 高 | B |
| dsh-agent-team-gui | 有 LICENSE | 2026-10-08 | 1.3.0 | ✅ 完整 | 中 | B |
| dsh-mcp-apps | MIT | 2026-08-15 | 0.1.2 | ✅ 完整 | 中 | C |
| dsh-loop | MIT | 2026-11-11 | 0.4.4 | ✅ 完整 | 高 | B |

## 3. 关键发现与风险

1. **DSH 是 Node/TS 运行时**，ResearchForge 是 **Python 运行时**。二者无法代码级合并，集成必须是**进程级/服务级**（如 DSH 作为 sidecar，ResearchForge 领域层通过其 SDK/事件流对接）。**这是最大的架构约束**。
2. **DSH 处于 developer preview，明确有不兼容变更**。多个插件强绑定 `0.2.2-rc.5`（dsh_workflow、dsh-agent-teams、dsh-loop）。**版本对齐是集成的前置条件**。
3. **DSH 通用 Harness 能力远超 ResearchForge 当前适配层**：多 provider 路由（pi-ai）、MCP 远程管理、Office 渲染、可恢复工作流、多智能体团队、调度循环、沙箱策略。
4. **DSH 无科研领域核心能力**：无等价 ClaimVerifier、无学校模板 Word 生成、无 Crossref/OpenAlex/arXiv 的文献核验体系。**科研领域层必须保留自研**。
5. **`dsh-scholar` 是最直接的领域参照**：其 Claim/Evidence/实验契约/方法论保证体系与 ResearchForge 的 ClaimVerifier/证据图谱理念一致，但实现语言与语义体系不同，**只宜参考设计、按需适配，不宜直接替换**。
6. **`deepseek-aix` 是官方 Harness fork**，含完整文献检索 MCP。整体采用会导致版本漂移与重复维护；**仅抽取其文献检索能力或参考设计**。
7. **许可证整体商用友好**（MIT/BSD-3），唯一需注意 `dsh-plugins` 为 **CC BY 4.0**（内容署名要求）。

> 所有插件兼容性、复用方式、分类的细化见 `PLUGIN_COMPATIBILITY_MATRIX.md`；功能映射见 `ARCHITECTURE_MAPPING.md`。
