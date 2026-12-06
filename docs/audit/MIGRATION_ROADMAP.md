# 迁移实施路线

> 分阶段迁移计划。每阶段提供：目标、涉及文件、依赖关系、实施步骤、测试方案、验收标准、回滚方案。
> **本次仅交付方案，不执行重构。** 所有未实际验证的项标注 `NOT VERIFIED`。
> 审计日期：2026-11-26。

## 总览

| 阶段 | 名称 | 核心目标 | 风险等级 |
| --- | --- | --- | --- |
| P0 | 现状审计与生态调研 | 完成审计与生态调研（**本次已交付**） | 低 |
| P1 | DSH 集成方式与兼容性 | 锁定 DSH 版本，验证集成可行性 | **高** |
| P2 | 模型接入与基础工具整合 | 多模型接入，基础工具走 DSH | 中高 |
| P3 | Skills、MCP、插件整合 | 扩展体系迁移至 DSH | 中高 |
| P4 | 多 Agent 与工作流整合 | 协调层接 DSH 多智能体/工作流 | 中高 |
| P5 | 科研领域能力接入 | 领域 Agent 挂载 DSH，领域层接口化 | 中 |
| P6 | 独立 UI 与任务执行链路整合 | UI 消费 DSH 事件流 | 中 |
| P7 | 完整论文生成端到端验收 | 论文全流程端到端验收 | 中 |

## P0：现状审计和生态调研（本次已完成）

- **目标**：全面审计 ResearchForge 架构，调研 DSH 生态，形成映射与建议。
- **涉及文件**：
  - 交付物：`docs/audit/RESEARCHFORGE_ARCHITECTURE_AUDIT.md`、`DSH_ECOSYSTEM_RESEARCH.md`、`PLUGIN_COMPATIBILITY_MATRIX.md`、`ARCHITECTURE_MAPPING.md`、`TARGET_ARCHITECTURE.md`、`MIGRATION_ROADMAP.md`、`RISK_REGISTER.md`、`FINAL_RECOMMENDATION.md`。
  - 外部：DSH 11 仓库克隆于独立临时目录 `%TEMP%\dsh-audit\`（**未污染主项目**）。
- **依赖关系**：无（起点）。
- **实施步骤**：只读源码审计 + 仓库克隆源码检查（已完成）。
- **测试方案**：审计交付物交叉一致性检查（映射表与生态报告、矩阵相互印证）。
- **验收标准**：8 份交付物齐备，结论均有源码证据，未验证项已标注。
- **回滚方案**：无（只读，无改动）。

## P1：确定 DSH 集成方式及兼容性

- **目标**：锁定 DSH 版本，验证 Node sidecar + Python 领域层的集成可行性，明确事件流对接方式。
- **涉及文件**：
  - 新增：`runtime/dsh/adapter.py`（DSH 适配层骨架，类比 `runtime/adapters/openhands/adapter.py`）、`runtime/dsh/compat.md`（版本兼容矩阵）、`scripts/p1_dsh_probe.py`（可行性探针）。
  - 修改：`docs/adr/` 新增 DSH 集成 ADR。
- **依赖关系**：依赖 P0 结论；是 P2–P7 的前置。
- **实施步骤**：
  1. 锁定 DSH 版本（`0.2.3-alpha.2`），核对插件目标版本（`0.2.2-rc.5`）差异。
  2. 搭建独立临时环境，跑通 `npx @deepseek-ai/dsh web` 与 `--dump-config`，验证 Node 运行时可用。
  3. 验证 DSH Python SDK 能力边界（会话事件流读取、工具注册、subagent 调用）。
  4. 编写适配层骨架，定义 `DSHAdapter` 接口与事件映射。
  5. 输出版本兼容矩阵与集成 ADR。
- **测试方案**：可行性探针（独立环境，不触碰主项目）；DSH `--dump-config` 输出核对；Python SDK 冒烟。
- **验收标准**：DSH 可在隔离环境启动；适配层接口可编译/导入；事件映射有探针证据；版本锁定记录完成。
- **回滚方案**：探针均在独立临时环境，删除临时环境即回滚；不改动主项目运行时。
- **风险**：DSH developer preview 不兼容变更、Node/Python 跨语言集成复杂度（见 `RISK_REGISTER.md` R1/R2）。

## P2：模型接入和基础工具整合

- **目标**：多模型供应商经 DSH LLM seam 接入，基础工具（文件、shell、搜索）走 DSH 工具注册。
- **涉及文件**：
  - 修改：`runtime/llm_provider.py`（保留为过渡，新增 DSH 路由接入）、`runtime/harness/agent_config.py`（模型偏好映射）。
  - 新增：`runtime/dsh/llm.py`（DSH 模型路由适配）、`runtime/dsh/tools.py`（基础工具注册）。
  - 保留：`runtime/costguard/`（预算/审计，迁移为 DSH 配置或保留旁路）。
- **依赖关系**：依赖 P1 适配层。
- **实施步骤**：
  1. 通过 DSH `llm-pi-ai`/`llm-deepseek` 配置多供应商路由。
  2. 将现有工具（文件、终端、搜索）映射为 DSH 工具，注册进 DSH tool registry。
  3. 保留 RF 每 Agent 模型偏好，映射为 DSH 模型路由选择。
  4. 灰度切换模型调用至 DSH，保留原 provider 作为回退。
- **测试方案**：多供应商连通性测试（真实模型调用，最小 token）；工具注册/调用测试；模型偏好映射单元测试。
- **验收标准**：多模型供应商可经 DSH 调用成功；基础工具经 DSH 注册可用；原 provider 回退路径可用。
- **回滚方案**：模型调用保留原 provider 旁路，配置开关切换回原路径，无需改业务代码。
- **风险**：模型行为差异、成本变化（见 R3）。

## P3：Skills、MCP 和插件整合

- **目标**：扩展体系迁移至 DSH，内置技能、MCP、插件经 DSH 管理。
- **涉及文件**：
  - 迁移：`runtime/extensions/`（skills 解析器、registry、installer、market）→ DSH skill/plugin 体系。
  - 迁移：`runtime/mcp/` → DSH `mcp/*`。
  - 迁移：内置技能 `runtime/skills/builtin/` → DSH skill 目录。
  - 保留：安全策略（三态授权、schema 哈希、digest allow-list、SSRF）→ 迁移为 DSH 沙箱/审批配置。
- **依赖关系**：依赖 P2（工具注册）。
- **实施步骤**：
  1. 将内置 `literature-review` 技能转为 DSH skill 格式。
  2. MCP 服务器配置迁移为 DSH `mcp-manager` 条目（stdio/HTTP + 凭据）。
  3. 插件三态模型映射到 DSH plugin 状态机；安全策略转为 DSH 配置。
  4. 市场/目录接入 DSH plugin-market（可选）。
- **测试方案**：技能加载/指令惰性读取测试；MCP 服务器启停/工具授权/漂移检测测试；插件 digest allow-list 安全测试。
- **验收标准**：内置技能经 DSH 加载可读；MCP 服务器经 DSH 管理可用；安全策略迁移后语义不降级。
- **回滚方案**：保留原 `runtime/extensions` 与 `runtime/mcp` 实现为旁路，配置切换回退。
- **风险**：skill 格式差异、MCP 凭据迁移、安全策略遗漏（见 R4/R5）。

## P4：多 Agent 与工作流整合

- **目标**：协调层接 DSH 多智能体与工作流，领域 Agent 角色挂载。
- **涉及文件**：
  - 迁移：`runtime/harness/dag_scheduler.py` 的协调逻辑 → DSH 多智能体（`dsh-agent-teams`/`subagent`）。
  - 迁移：`runtime/research/workflow.py` 的通用编排 → DSH 工作流层（`dsh_workflow`）。
  - 保留：`runtime/harness/agent_registry.py`（领域 Agent 定义）、`orchestrator.py`（计划语义）。
  - 新增：`runtime/dsh/agents.py`（领域 Agent → DSH subagent/preset 映射）、`runtime/dsh/workflow.py`。
- **依赖关系**：依赖 P2、P3。
- **实施步骤**：
  1. 将 10 个领域 Agent 定义映射为 DSH subagent/preset。
  2. 多智能体协调经 DSH team/subagent，保留依赖与产物校验语义。
  3. 工作流通用编排接 DSH 工作流层，领域阶段（plan/retrieve/experiment/verify/review/write）保留为领域节点。
  4. 灰度切换 DAG 调度与工作流执行。
- **测试方案**：多智能体 DAG 端到端测试（真实模型）；工作流中断/恢复测试；依赖传播与产物校验测试。
- **验收标准**：多智能体经 DSH 协调正确；工作流可中断/恢复；领域阶段语义不丢失。
- **回滚方案**：保留原 DAG 调度与 LangGraph 工作流为旁路，开关切换。
- **风险**：多智能体协调语义差异、工作流状态迁移（见 R6）。

## P5：科研领域能力接入

- **目标**：领域层接口化，领域 Agent 经 DSH 执行，领域能力服务稳定暴露。
- **涉及文件**：
  - 保留并接口化：`runtime/thesis/*`（claim_verifier、evidence_graph、literature、writing、docx、review_engine、pdf_extractor）。
  - 新增：`runtime/research/domain_api.py`（ResearchDomainAPI）。
  - 挂载：领域 Agent 经 DSH 执行，调用领域服务。
- **依赖关系**：依赖 P4。
- **实施步骤**：
  1. 定义并实现 ResearchDomainAPI（createProject/startWorkflow/verifyClaims/generateManuscript/exportDocument/reviewManuscript/getEvidenceGraph/searchLiterature）。
  2. 领域 Agent 定义经 DSH 执行，内部调用领域服务。
  3. 领域事件与 DSH 会话事件经适配层双向映射。
- **测试方案**：领域服务单元/集成测试（现有 `tests/unit/test_claim_verifier.py`、`test_thesis_*.py` 等回归）；领域 API 契约测试。
- **验收标准**：领域能力经稳定接口可用；领域 Agent 经 DSH 执行成功；论文生成能力与现状一致（无回归）。
- **回滚方案**：领域服务本身保留自研不变，仅执行入口可切换，领域能力不受影响。
- **风险**：领域 Agent 与 DSH 执行模型的提示词/工具适配（见 R7）。

## P6：独立 UI 和任务执行链路整合

- **目标**：UI 消费 DSH 会话事件流，任务执行链路打通。
- **涉及文件**：
  - 修改：`packages/workbench-ui/`（事件流消费改为领域事件 + DSH 事件映射）、`packages/contracts/`（事件契约）。
  - 修改：`apps/desktop/src-tauri/`（sidecar 对接 DSH，保留 RF 侧车或合并）。
- **依赖关系**：依赖 P5。
- **实施步骤**：
  1. UI 事件流改为消费领域事件（由适配层从 DSH 会话事件映射）。
  2. 任务执行链路（创建→执行→进度→日志）经 DSH 会话 + 领域事件。
  3. 多 Agent 协作、进度、日志、证据、质量报告 UI 对接领域 API。
- **测试方案**：UI 端到端测试（真实任务执行事件流）；契约测试；现有 UI 验收测试回归。
- **验收标准**：UI 能实时展示任务进度与日志；证据/质量报告正确渲染；现有 UI 功能无回归。
- **回滚方案**：UI 事件源保留原 RF 事件日志旁路，配置切换。
- **风险**：事件流映射一致性、UI 回归（见 R8）。

## P7：完整论文生成端到端验收

- **目标**：论文全流程端到端验收，确认迁移后论文生成能力不受影响。
- **涉及文件**：
  - 验收：`tests/integration/test_research_e2e.py`、`test_thesis_service.py`、`test_claim_verification_integration.py`、`test_multi_agent_review_integration.py` 等。
  - 交付：端到端验收报告。
- **依赖关系**：依赖 P2–P6 全部完成。
- **实施步骤**：
  1. 端到端跑通：自然语言建项目 → 文献检索 → 计划 → 撰写 → 核验 → 评审 → Word/PDF 导出。
  2. 对比迁移前后论文生成质量与功能，确认无回归。
  3. 生成端到端验收报告，给出 GO/NO-GO。
- **测试方案**：全量集成测试 + 真实模型端到端；论文生成质量对照；安全测试回归。
- **验收标准**：论文全流程端到端成功；ClaimVerifier、证据图谱、Word 导出、评审结果与迁移前一致或更优；无功能回归。
- **回滚方案**：若验收失败，整体回退至迁移前架构（领域层与 UI 不变，仅 Harness 层切回自研），保留领域能力。
- **风险**：端到端链路回归（见 R9）。

## 迁移保障原则

1. **不删除现有业务代码**：所有迁移均为"新增适配层 + 灰度切换 + 保留旁路"，旧实现暂存不删除。
2. **不重写 Agent Runtime**：领域层不重写循环，仅切换执行入口。
3. **不擅自替换模型配置**：模型切换经配置开关与用户确认。
4. **不修改生产数据库**：迁移仅涉及运行层，领域数据结构保持不变。
5. **不执行破坏性迁移**：全程灰度、可回退。
6. **不安装未经审计的第三方插件**：P3 引入插件需先经安全审计。
7. **不修改用户 API Key**：凭据迁移仅改名引用，不迁移明文密钥。
8. **不提交未经批准的重构**：每阶段结束需用户验收确认。
