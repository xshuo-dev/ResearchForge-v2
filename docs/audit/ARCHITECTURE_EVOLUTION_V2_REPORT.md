# ARCHITECTURE EVOLUTION V2 — 总报告

> 归属：`docs/audit/` · 日期：2026-11-26
> 范围：ResearchForge 从"独立论文生成 Agent"升级为"基于可插拔 Harness 的专业科研 Agent 平台"的**架构审计与方案设计**。
> 定位：**ResearchForge = Research Product + Research Orchestrator + Domain Intelligence + Pluggable Agent Runtime**。

## 1. 本次工作性质

本次交付**只包含架构分析与文档**，**未改动任何业务源码、未修改生产数据库、未安装第三方插件、未切换模型**。
所有代码结论来自**只读复核**，所有未来能力**均未实现、标 `NOT VERIFIED`**。

## 2. 交付物清单

### 2.1 五层目标架构与设计（`docs/architecture/v2/`，12 份）

| # | 文件 | 内容 |
| --- | --- | --- |
| 1 | `ARCHITECTURE_V2.md` | L1–L5 五层目标架构总览 |
| 2 | `COMPONENT_RESPONSIBILITY.md` | 各层组件职责与冲突防护 |
| 3 | `RUNTIME_ADAPTER_DESIGN.md` | `AgentRuntime` 7 方法接口、数据契约、OpenHands→DSH 过渡 |
| 4 | `DURABLE_TASK_ENGINE.md` | 持久化任务引擎、状态映射、checkpoint 续跑 |
| 5 | `RESEARCH_ORCHESTRATOR.md` | Research Coordinator + 领域 Agent、多 Agent 六要素、并发治理 |
| 6 | `MODEL_GATEWAY_DESIGN.md` | 统一模型网关、收敛两条直连、路由/限额/预算/追踪 |
| 7 | `RESEARCH_QUALITY_SYSTEM.md` | 五层质量体系、确定性优先、质量门禁 |
| 8 | `OBSERVABILITY_DESIGN.md` | 三层追踪、必记录字段、成本一致性、敏感信息红线 |
| 9 | `DATA_OWNERSHIP.md` | RF/DSH 数据归属边界、知识库设计 |
| 10 | `SECURITY_ARCHITECTURE.md` | 安全域、要求落点、集成约束、威胁应对 |
| 11 | `IMPLEMENTATION_ROADMAP.md` | P1–P8 分阶段实施（目标/文件/依赖/步骤/测试/验收/回滚） |
| 12 | `ADR_INDEX.md` | 既有 ADR 0001–0008 索引 + V2 拟新增 ADR 0009–0017 |

### 2.2 基线复核

| 文件 | 内容 |
| --- | --- |
| `docs/architecture/ARCHITECTURE_BASELINE_V2.md` | 结合当前代码复核运行时、OpenHands/LiteLLM 使用范围、Agent Loop、任务/会话、工具/Skills/MCP、领域服务、测试 |

### 2.3 依赖的既有审计

本次以既有八份审计为依据并**重新核对代码**（非直接引用）：
`RESEARCHFORGE_ARCHITECTURE_AUDIT.md`、`DSH_ECOSYSTEM_RESEARCH.md`、`PLUGIN_COMPATIBILITY_MATRIX.md`、
`ARCHITECTURE_MAPPING.md`、`TARGET_ARCHITECTURE.md`、`MIGRATION_ROADMAP.md`、`RISK_REGISTER.md`、`FINAL_RECOMMENDATION.md`。

## 3. 实际修改的文件

**本次仅新增文档，未修改任何源码。** 新增文件：

- `docs/architecture/ARCHITECTURE_BASELINE_V2.md`
- `docs/architecture/v2/ARCHITECTURE_V2.md`
- `docs/architecture/v2/COMPONENT_RESPONSIBILITY.md`
- `docs/architecture/v2/RUNTIME_ADAPTER_DESIGN.md`
- `docs/architecture/v2/DURABLE_TASK_ENGINE.md`
- `docs/architecture/v2/RESEARCH_ORCHESTRATOR.md`
- `docs/architecture/v2/MODEL_GATEWAY_DESIGN.md`
- `docs/architecture/v2/RESEARCH_QUALITY_SYSTEM.md`
- `docs/architecture/v2/OBSERVABILITY_DESIGN.md`
- `docs/architecture/v2/DATA_OWNERSHIP.md`
- `docs/architecture/v2/SECURITY_ARCHITECTURE.md`
- `docs/architecture/v2/IMPLEMENTATION_ROADMAP.md`
- `docs/architecture/v2/ADR_INDEX.md`
- `docs/audit/ARCHITECTURE_EVOLUTION_V2_REPORT.md`（本文件）

**源码、数据库、配置、模型设置均未改动。** 仓库中既有的源码修改（`git status` 中 `runtime/`、`apps/`、
`packages/` 等）为**本次任务之前已存在**，非本次所为，未触碰。

## 4. 测试命令与结果

本次为**纯文档交付**，**未执行任何测试命令**。

| 项 | 结果 |
| --- | --- |
| 测试命令 | **未执行**（本次无代码改动，按任务规则不运行测试） |
| 测试结果 | **NOT VERIFIED** |
| 现有测试基线 | 仓库现有 `tests/` 用例与 `pytest.ini`（`testpaths=tests`，含 `realnetwork` 标记）——**本次未运行，标 `NOT VERIFIED`** |

**各设计文档中列出的测试方案均为"待实施"，未运行，一律标 `NOT VERIFIED`。**

## 5. 关键基线结论（只读复核）

| 结论 | 证据 |
| --- | --- |
| OpenHands SDK 仅在 `runtime/adapters/openhands/adapter.py:127` 引入，由 `GuardedLLM` 包裹 | 源码只读 |
| LiteLLM 存在**两条直连**：`runtime/thesis/writing.py:105-109`、`runtime/harness/orchestrator.py:120-124` | 源码只读 |
| 模型供应商解析 env 优先，`~/.dsh/.credentials.yaml` 兜底，密钥脱敏 | `runtime/llm_provider.py` |
| 任务状态机 `TaskState` + `ALLOWED` 迁移 + `IllegalTransition` 已存在 | `runtime/supervisor/state.py` |
| 领域能力（ClaimVerifier/证据图/文献核验/评审/质量评价/Word/PDF）**已存在且确定性为主** | `runtime/thesis/*.py` |
| `QualityEvaluator` 十维**确定性、无模型调用**，新颖性/局限性标 `REQUIRES_ASSESSMENT` | `runtime/thesis/quality_evaluator.py` |
| MCP 授权绑定 schema hash，`McpManager.call` 每次重校验 | `docs/adr/0005`、`docs/adr/0006` |
| Sidecar 鉴权 `X-RF-Token` + `hmac.compare_digest` | `runtime/sidecar/server.py:1325-1326` |

> DSH 侧版本、许可证、插件兼容性等**沿用既有审计结论**，本次**未重新联网核验**，标 `NOT VERIFIED`。

## 6. 最终验收：12 项回答

每项给出**实际证据**或 **NOT VERIFIED**。**架构层面已设计；落地能力未实现，标 `NOT VERIFIED`。**

**1. DSH 是否可以稳定承担通用 Agent Runtime？**
**NOT VERIFIED（设计可行，未落地验证）。** 设计上经 `AgentRuntime` 接口承载，`DSHRuntimeAdapter` 为首选实现。
但 DSH 真实承担生产任务需 **P1 集成探针 + 版本锁定 + 双运行时隔离验证通过**后方可确认。**P1 未执行。**

**2. Python 与 Node 如何隔离？**
**已设计（未实现，`NOT VERIFIED`）。** Python 负责 L4 科研领域服务与 L3 编排治理；Node.js/TS 负责 L2 DSH Runtime。
两者经 **`AgentRuntime` 接口 + sidecar loopback 协议**通信，**不共享内部结构**。落点见 `RUNTIME_ADAPTER_DESIGN.md`。

**3. 两个运行时如何避免职责冲突？**
**已设计（未实现，`NOT VERIFIED`）。** 职责切分：**DSH 决定 Agent 如何执行；RF 决定任务是什么、何时执行、是否放行**。
状态权威在 RF 的 Durable Task Engine，DSH 执行态仅作参考；数据归属见 `DATA_OWNERSHIP.md`。

**4. ResearchForge 如何保持 Runtime 可替换？**
**已设计（未实现，`NOT VERIFIED`）。** 领域代码**仅依赖 `AgentRuntime` 7 方法接口**，不 import Runtime 内部；
OpenHands / DSH 为可替换实现，配置切换，默认仍 OpenHands。见 `RUNTIME_ADAPTER_DESIGN.md`。

**5. 科研任务如何中断和恢复？**
**已设计（未实现，`NOT VERIFIED`）。** 复用并强化现有 `TaskState` 状态机；`checkpoint` + `runtime_session_id` +
`resume=True` 支撑断点续跑；启动巡检识别非终态任务；取消收敛失败单列 `FAILED_CANCELLATION`，**不记成功**。
见 `DURABLE_TASK_ENGINE.md`。

**6. 多 Agent 如何避免重复执行？**
**已设计（未实现，`NOT VERIFIED`）。** 复用 `DagScheduler`：每节点独立 task/run/事件、依赖未满足不调度、
失败按 retry policy 重试、下游级联取消；`create_task` 幂等、事件按 `(task_id, run_id, seq)` 幂等。
见 `RESEARCH_ORCHESTRATOR.md`、`DURABLE_TASK_ENGINE.md`。

**7. 模型调用如何真实追踪？**
**已设计（未实现，`NOT VERIFIED`）。** 统一模型网关生成 `request_id`，`trace_id` 贯通
**RF 请求日志 / DSH 执行日志 / 供应商实际调用**三层，`llm_call_log` 为汇聚点。见 `OBSERVABILITY_DESIGN.md`。

**8. 如何控制 Token 成本？**
**已设计（未实现，`NOT VERIFIED`）。** 复用 `GuardedLLM` 预估/核算 + `budget_ledger`/`budget_state` + `model_pricing`，
网关调用前后预检/记账，估算与实际偏差超阈告警，**不伪造 token/成本**。见 `MODEL_GATEWAY_DESIGN.md`。

**9. 如何保证文献和引用真实？**
**部分有既有证据，未验证。** 现有 `literature_verify.py`（DOI/文献核验）、`evidence_graph.py`、`claim_verifier.py`
已实现**确定性、证据绑定**的核验，质量体系五层门禁**复用**这些能力。**本次未运行验证，标 `NOT VERIFIED`。**

**10. 如何保护现有科研业务能力？**
**原则已确立，未回归验证。** 全程**不删除科研代码、不切换模型、不改写 Agent 链、不关闭沙箱**；
复用为主、接线为辅；每阶段附回滚。**现有能力实际回归需 P8 端到端测试，当前 `NOT VERIFIED`。**

**11. 如何实现一个安装包、一个产品界面？**
**已设计（未实现，`NOT VERIFIED`）。** 用户仅使用 ResearchForge 桌面/Web 界面，**不直接操作 DSH Desktop/CLI**；
复用现有 `apps/desktop`、`apps/web`、`packages/workbench-ui` 基座扩展 L5 产品能力。见 `ARCHITECTURE_V2.md`、`IMPLEMENTATION_ROADMAP.md`（P7）。

**12. 未来如何扩展成通用科研 Agent 平台？**
**已设计（未实现，`NOT VERIFIED`）。** 分层 + 可插拔：`AgentRuntime` 可替换、领域 Agent 可注册（`AgentRegistry`）、
Skills/MCP/插件三类扩展（ADR0004）、领域层能力可增。见 `ARCHITECTURE_V2.md`、`COMPONENT_RESPONSIBILITY.md`。

## 7. 未验证项汇总

| 类别 | 状态 |
| --- | --- |
| `AgentRuntime` 接口与双实现 | 设计完成，**未编码、未测试，`NOT VERIFIED`** |
| `DSHRuntimeAdapter` 生产可用性 | **未验证**，须 P1 通过后才可标记 production-ready |
| Durable Task Engine 迁移与恢复 | 设计完成，**未实施，`NOT VERIFIED`** |
| Model Gateway 收敛与成本控制 | 设计完成，**未实施，`NOT VERIFIED`** |
| 五层质量门禁 | 引擎复用既有，门禁编排**未实施，`NOT VERIFIED`** |
| 多 Agent 编排与并发闸门 | 设计完成，**未实施，`NOT VERIFIED`** |
| 知识库向量检索 / 权限隔离 | 设计完成，**未实施，`NOT VERIFIED`** |
| 端到端 / 性能 / 安全验收 | **未执行，`NOT VERIFIED`** |
| DSH 版本、插件兼容性、许可证 | **沿用既有审计，本次未重新核验，`NOT VERIFIED`** |
| 测试覆盖率 | **未统计，`NOT VERIFIED`** |

## 8. 风险（摘要）

完整清单见 `docs/audit/RISK_REGISTER.md` 与各设计文档 §风险。核心风险：

- **DSH 落地未验证**：`DSHAdapter` 生产可用性依赖 P1，未通过不得默认启用。
- **迁移期回归**：模型网关收敛、任务引擎扩展可能影响现有论文生成，需回归测试 + 回滚。
- **数据/安全边界**：RF↔DSH 数据归属与安全不得因集成降级，须严格守住。
- **质量不可伪造**：确定性优先，`REQUIRES_ASSESSMENT` 不得自动填充，禁止纯模型主观评分。

## 9. 总体结论

**VERDICT：PARTIAL（部分通过）。**

- **通过（PASS）**：架构基线复核完成；L1–L5 五层目标架构与全部 12 份设计文档**交付完整**；
  12 项验收问题**均有设计层面的明确答案**；既有能力复用路径清晰，无重复建设，无破坏性改动。
- **未通过（NOT VERIFIED）**：本次**为纯文档交付，未实施任何代码、未运行任何测试、未验证 DSH 真实落地**。
  所有设计能力**均未实现**，验收问题中涉及**实际运行能力**的部分一律 `NOT VERIFIED`。

**判定说明**：任务书要求"先建立可靠的架构和集成基础，再逐步开发产品能力"。本阶段**架构与集成基础的设计已完整交付**，
但**基础的实际落地与验证（P1 起）尚未开始**，因此**不能判定为 PASS**；
在设计完整性上满足要求，在落地验证上不足，故为 **PARTIAL**。

**下一步**：按 `IMPLEMENTATION_ROADMAP.md` 从 **P1（DSH 集成探针 + 版本锁定 + 双运行时隔离）** 开始，
**先验证再实现**；P1 通过前，**不得将 DSHAdapter 标记为生产可用**，**不得默认切换 Runtime**。

> **本报告所有未实际验证的内容均已标注 `NOT VERIFIED`。本次未擅自开始大规模重构。**
