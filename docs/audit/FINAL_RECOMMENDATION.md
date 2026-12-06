# 最终推荐结论

> 本文档是 DSH 开源生态复用专项审计的最终结论，回答最终验收的 10 个问题，并给出明确的 **GO / NO-GO** 结论。
> 依据：`RESEARCHFORGE_ARCHITECTURE_AUDIT.md`（现状）、`DSH_ECOSYSTEM_RESEARCH.md`（生态）、`PLUGIN_COMPATIBILITY_MATRIX.md`（兼容性）、`ARCHITECTURE_MAPPING.md`（映射）、`TARGET_ARCHITECTURE.md`（目标架构）、`MIGRATION_ROADMAP.md`（路线）、`RISK_REGISTER.md`（风险）。
> 审计日期：2026-11-26。未实际验证项标注 `NOT VERIFIED`。**本次仅交付审计与方案，未执行任何重构。**

## 0. GO / NO-GO 结论

### **结论：GO（有条件通过）**

**推荐将 ResearchForge 重构为 DSH 上层的科研领域产品**：`ResearchForge = DSH Harness + Research Domain Layer + Research UI`。

**"有条件"的三个前置条件**（未满足前不进入实施）：

1. **P1 可行性探针通过**：Node sidecar + Python 领域层的跨语言集成方式经独立环境验证可行（当前 `NOT VERIFIED`，见风险 R2）。
2. **DSH 版本锁定**：锁定 DSH 版本并建立版本兼容矩阵，适配层隔离不兼容变更（见风险 R1）。
3. **安全策略不降级**：MCP/插件/沙箱安全策略迁移后经安全测试回归通过（见风险 R5）。

**GO 的理由**：

- ResearchForge 约 **10 个通用 Harness 模块与 DSH 高度重复**，继续自研属重复建设；DSH 通用能力更全、维护更活跃。
- ResearchForge 的**科研领域层（ClaimVerifier、证据图谱、文献核验、论文生成、Word 导出、多角色评审）是 DSH 生态无等价的核心价值**，可完整保留、不受 Harness 切换影响。
- 迁移路线全程灰度、可回退，领域层与 UI 保持不变，**论文生成能力有充分保障不回归**。

**不盲目 GO 的原因**：DSH 处于 developer preview，跨语言集成与版本对齐存在实质风险，必须经 P1 探针验证后再推进，避免一次性切换导致核心论文链路中断。

## 1. 最终验收 10 问

### Q1：ResearchForge 目前有多少功能与 DSH 重复？

**约 10 个功能模块与 DSH 重复**，集中在**通用 Harness 基础设施**（占功能域约 60%）：

1. Agent Runtime / 执行循环
2. 模型供应商适配
3. 模型路由
4. Plugin 系统
5. Skills
6. MCP 接入
7. 多 Agent 协作
8. 工作流编排
9. 会话管理与持久化
10. 调度/循环任务、沙箱/审批策略

证据：`RESEARCHFORGE_ARCHITECTURE_AUDIT.md` §16、`ARCHITECTURE_MAPPING.md` §3。

### Q2：哪些功能可以直接使用 DSH？

**通用基础设施可直接复用 DSH**：

- **Agent Runtime** → DSH `core/agent-loop`。
- **模型适配** → DSH `llm-deepseek` + `llm-pi-ai`（多 provider）。
- **Plugin 系统** → DSH plugin-manager/market。
- **MCP** → DSH `mcp-client`/`mcp-manager`。
- **Skills** → DSH `skill/*`。
- **会话持久化** → DSH `core/session`。
- **沙箱/审批** → DSH `sandbox/*`、`guard/*`。
- **调度** → DSH `schedule/*`。

证据：`ARCHITECTURE_MAPPING.md` 的 REPLACE/ADAPT 项。

### Q3：哪些开源插件值得引入？

**值得引入（B 类，适配后复用）**：

- `dsh-agent-teams`（多智能体协调）——活跃，MIT。
- `dsh_workflow`（可恢复工作流编排）——活跃，能力强。
- `dsh-loop`（循环任务）——活跃，适配长周期科研任务。
- `dsh-scholar`（科研方法论/证据/Claim 设计参照）——BSD-3。
- `dsh-agent-team-gui`（多智能体 GUI）——可作 UI 基础。
- `deepseek-aix`（仅抽取其多源文献检索能力，不整体采用 fork）。

证据：`PLUGIN_COMPATIBILITY_MATRIX.md` §2。

### Q4：哪些插件可以直接安装？

**可直接安装**：

- **`deepseek-harness`（官方 Harness）**——作为宿主，原生支持 `dsh plugin add`。

> 说明：B 类插件"可安装"但**需先适配对齐版本与领域语义**后再启用，不属于"零改动直接装"。C 类（`dsh-pub`、`awesome-*`、`dsh-plugins`、`dsh-mcp-apps`）为目录/参考/未来扩展，不直接安装进运行时。

证据：`PLUGIN_COMPATIBILITY_MATRIX.md` §3。

### Q5：哪些插件需要适配？

**需要适配（B 类）**：

- `dsh-agent-teams`：对齐 DSH 版本（`0.2.2-rc.5`），映射 RF 领域 Agent 角色。
- `dsh_workflow`：严格对齐 `DSH 0.2.2-rc.5` + `Node >=24.9`，对接领域阶段语义。
- `dsh-loop`：对齐 `dsh >=0.2.2-rc.1`，适配科研长周期任务。
- `dsh-scholar`：语义体系适配（Claim/Evidence 仅作设计参照，不替换 RF 自研）。
- `dsh-agent-team-gui`：领域面板适配。
- `deepseek-aix`：仅抽取文献能力，适配进 RF 文献检索。

证据：`PLUGIN_COMPATIBILITY_MATRIX.md` §2、`ARCHITECTURE_MAPPING.md`。

### Q6：哪些模块必须保留自研？

**科研领域核心，必须保留自研，绝不替换**：

1. **ClaimVerifier**（`runtime/thesis/claim_verifier.py`）——双引擎论点核验，核心差异化。
2. **证据图谱 / 证据账本**（`runtime/thesis/evidence.py`、`evidence_graph.py`）。
3. **文献检索与核验**（`runtime/thesis/literature.py`，Crossref/OpenAlex/arXiv + 溯源 + 验证）。
4. **论文生成**（`runtime/thesis/writing.py`）。
5. **学校模板 Word 导出**（`runtime/thesis/docx.py`）。
6. **数字/引用核验与多角色评审**（`runtime/research/verifier.py`、`runtime/thesis/review_engine.py`）。
7. **科研工作流领域阶段语义**（plan/retrieve/experiment/verify/review/write）。

证据：`ARCHITECTURE_MAPPING.md` §2.3。

### Q7：如何保证现有论文生成能力不受影响？

通过**四项保障**确保论文生成零回归：

1. **领域层全程保留自研**：ClaimVerifier、证据图谱、论文生成、Word 导出、评审**不随 Harness 切换而改变**，仅执行入口经 DSH。
2. **领域层接口化**：论文能力经稳定 `ResearchDomainAPI` 暴露，与底层 Harness 解耦，UI 不感知底层变化。
3. **灰度 + 旁路回退**：每个迁移阶段保留原实现为旁路，配置开关切换，论文链路可随时回退。
4. **P7 端到端验收**：迁移后完整跑通"建项目→检索→撰写→核验→评审→导出"，对比迁移前后质量与功能，验收不通过则整体回退 Harness 层（领域层不变）。

证据：`TARGET_ARCHITECTURE.md` §6、`MIGRATION_ROADMAP.md` P5/P7、`RISK_REGISTER.md` R9。

### Q8：如何实现多模型、多 Agent 和科研工作流？

- **多模型**：复用 DSH `llm-pi-ai` 多 provider 路由，按请求选择供应商/模型；保留 RF 每 Agent 模型偏好，经 DSH 路由映射。模型切换经配置开关与用户确认，保留原 provider 旁路。
- **多 Agent**：RF 的 10 个领域 Agent 定义保留，作为 DSH subagent/preset 挂载；协调层接 DSH 多智能体（`dsh-agent-teams`/`subagent`），保留依赖传播与产物校验语义。
- **科研工作流**：领域阶段语义（plan/retrieve/experiment/verify/review/write）保留为领域节点；通用编排接 DSH 工作流层（`dsh_workflow`），获得持久化、可恢复、治理能力。

证据：`TARGET_ARCHITECTURE.md` §3–§4、`ARCHITECTURE_MAPPING.md`。

### Q9：是否应该将 ResearchForge 改为 DSH 上层科研产品？

**应该。** 理由：

1. **停止重复开发**：ResearchForge 约 60% 功能为通用 Harness 基础设施，与 DSH 重复，改为 DSH 上层可立即停止这部分重复投入。
2. **聚焦核心价值**：改后开发重心转向专业论文科研 Agent，正是项目的核心目标。
3. **领域能力不受损**：科研领域层是 DSH 生态无等价的能力，保留自研后价值不受底层切换影响。
4. **生态红利**：可直接利用 DSH 活跃维护的通用能力（多模型、MCP、多智能体、工作流、调度、沙箱）与插件生态。

**前提是满足三个前置条件**（P1 探针通过、版本锁定、安全不降级），见 §0。

### Q10：最终推荐的技术架构是什么？

**`ResearchForge = DSH Harness + Research Domain Layer + Research UI`**，三层解耦：

- **底层（DSH Harness，REUSE）**：Agent Runtime、Model Adapter、Tool Registry、Skills、MCP、Session、Sandbox、Scheduler、Workflow、Subagent —— 全部复用 DSH，锁定版本，进程级集成。
- **科研领域层（Research Domain Layer，KEEP/ADAPT）**：Literature Agent、Research Planning Agent、Academic Writing Agent、Citation Verification Agent、ClaimVerifier、Experiment Analysis Agent、Academic Review Agent、Document Generation Agent + 证据图谱/文献核验/论文生成/Word 导出 —— 保留自研，接口化，经 `DSH Adapter` 调用底层。
- **产品层（Research UI，KEEP + ADAPT）**：独立科研项目管理界面、自然语言建项目、多模型选择、多 Agent 协作、论文全流程工作流、进度/日志、证据/质量报告、Word/PDF 导出 —— 保留自研，消费领域事件流。

**关键边界**：ResearchForge 与 DSH **仅通过单一 `DSH Adapter` 耦合**，领域层不反向依赖 DSH 内部 API，DSH 升级只影响适配层。事件经 `rf.task.event.v1` 领域契约与 DSH 会话事件双向映射，UI 只消费领域事件。

证据：`TARGET_ARCHITECTURE.md`。

## 2. 行动建议（下一步）

1. **立即**：确认 GO 结论与三个前置条件，批准进入 P1。
2. **P1**：在独立临时环境做 DSH 集成可行性探针（版本锁定 + Node sidecar + Python SDK 事件流），产出兼容矩阵与集成 ADR。**探针通过前不进入 P2。**
3. **P1 后**：若探针通过，按 `MIGRATION_ROADMAP.md` P2→P7 灰度推进，每阶段验收确认。
4. **全程**：遵守迁移保障原则（不删业务代码、不重写 Runtime、不擅自换模型、不装未审计插件、不破坏性迁移）。

## 3. 交付物清单

1. `docs/audit/RESEARCHFORGE_ARCHITECTURE_AUDIT.md` — 现状架构审计
2. `docs/audit/DSH_ECOSYSTEM_RESEARCH.md` — DSH 生态调研
3. `docs/audit/PLUGIN_COMPATIBILITY_MATRIX.md` — 插件兼容性矩阵
4. `docs/audit/ARCHITECTURE_MAPPING.md` — 架构功能映射
5. `docs/audit/TARGET_ARCHITECTURE.md` — 目标架构设计
6. `docs/audit/MIGRATION_ROADMAP.md` — 迁移实施路线
7. `docs/audit/RISK_REGISTER.md` — 风险登记册
8. `docs/audit/FINAL_RECOMMENDATION.md` — 最终推荐结论（本文档）

> **声明**：本次任务属架构审计与技术方案设计，**未删除任何业务代码、未重写 Agent Runtime、未替换模型配置、未修改数据库、未执行破坏性迁移、未安装第三方插件、未修改 API Key、未提交任何架构重构**。所有未实际验证的内容均已标注 `NOT VERIFIED`。
