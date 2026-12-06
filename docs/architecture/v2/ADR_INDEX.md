# ADR INDEX — 架构决策记录索引

> 归属：`docs/architecture/v2/` · 审计日期：2026-11-26
> 用途：统一索引 ResearchForge 既有 ADR 与 V2 架构演进拟新增 ADR，避免决策散落与重复。

## 1. 既有 ADR（已接受，生效中）

| 编号 | 标题 | 状态 | 与 V2 的关系 |
| --- | --- | --- | --- |
| 0001 | Runtime and shell composition for ResearchForge | Accepted（provisional，shell 决策在 P0-C 复议） | **V2 基线**：Runtime 可替换原则的既有依据 |
| 0002 | Monorepo layout and the local sidecar | accepted (P0-C, v6) | **V2 基线**：sidecar + monorepo 结构 |
| 0003 | Proprietary transitive dependency (`lmnr-claude-code-proxy`) | Accepted (P0D-05/06) | **约束项**：V2 集成不得引入未审计专有依赖 |
| 0004 | Skills, MCP servers and plugins are three separate extension kinds | accepted | **V2 基线**：Skills / MCP / 插件三类扩展边界 |
| 0005 | MCP: stdio first, grants bound to a schema hash | accepted (P2-08…P2-14) | **部分被 0006 取代**：保留"schema hash 授权"部分 |
| 0006 | Streamable HTTP MCP transport with OAuth client credentials | accepted (P2-12)，**取代 0005 的"仅 stdio"部分** | **V2 基线**：MCP 双传输 + 密钥托管 + SSRF 网关 |
| 0007 | Which layer owns the loop: LangGraph or OpenHands | accepted · P4-01 | **V2 关联**：执行循环归属，V2 需明确 Runtime 边界 |
| 0008 | Cloud control plane: 2 vCPU / 2 GiB, single process, loopback-first | accepted (P5-01) | **V2 基线**：云端部署与 loopback 优先 |

**冲突与继承说明**：

- **ADR 0005 与 0006**：0006 明确**取代 0005 的"仅 stdio"半部分**，保留 stdio + 新增 http 传输，
  且**授权机制（schema hash）不变**。引用 MCP 传输策略时**以 0006 为准**，0005 保留授权部分。
- V2 所有设计**不得违背**上述已接受 ADR；如需变更，须新增 ADR 显式 supersede。

## 2. V2 拟新增 ADR（设计态，待评审，**未生效**）

以下为 V2 架构演进**建议新增**的 ADR，**均为拟议状态，未批准、未实施，标 `NOT VERIFIED`**。

| 编号（拟） | 标题 | 拟议决策 | 依据文档 |
| --- | --- | --- | --- |
| 0009 | AgentRuntime 作为 RF 与 Runtime 的唯一耦合点 | 领域代码仅依赖 `AgentRuntime` 7 方法接口；Runtime 可替换（首选 DSH，过渡保留 OpenHands） | `RUNTIME_ADAPTER_DESIGN.md` |
| 0010 | 默认 Runtime 保持 OpenHands，DSH 需 P1 探测通过方可启用 | DSHAdapter 在 P1 集成探测通过前**不标 production-ready**、不默认启用 | `IMPLEMENTATION_ROADMAP.md`（P1） |
| 0011 | 持久化任务状态权威在 RF，Runtime 状态为缓存视图 | 任务状态以 Durable Task Engine 为准；DSH 执行态不作为权威 | `DURABLE_TASK_ENGINE.md` |
| 0012 | 模型调用统一经 Model Gateway，禁止新增直连 | 收敛 `writing.py`/`orchestrator.py` 两条 LiteLLM 直连；单一配置源，杜绝 RF/DSH 模型配置冲突 | `MODEL_GATEWAY_DESIGN.md` |
| 0013 | 科研质量确定性优先，禁止纯模型主观评分 | 可计算维度确定性计算；`REQUIRES_ASSESSMENT` 维度显式标注，不自动填充 | `RESEARCH_QUALITY_SYSTEM.md` |
| 0014 | ClaimVerifier 等领域能力保持确定性工具，不升级为 Agent | 论点核验/DOI/PDF/Word 作为工具，由 Agent 调用，不引入 Agent 非确定性 | `RESEARCH_ORCHESTRATOR.md` §6 |
| 0015 | 数据归属：RF 拥有科研业务数据，DSH 拥有运行时状态 | RF 直写业务库；DSH 仅回传结构化结果；RF 只存必要 ID 映射 | `DATA_OWNERSHIP.md` |
| 0016 | 多 Agent 默认并发 2–3，受模型配额与预算约束 | 并发闸门上限可配置，防重试风暴击穿配额 | `RESEARCH_ORCHESTRATOR.md` §5 |
| 0017 | 第三方插件仅引入经审计且许可允许者 | 未经审计插件不安装；`extensions` 登记 + 哈希 + 许可核查 | `SECURITY_ARCHITECTURE.md`、`PLUGIN_COMPATIBILITY_MATRIX.md` |

## 3. ADR 使用规范

1. **新增 ADR**：任何影响 Runtime 选型、数据归属、模型入口、安全边界的决策，须先立 ADR 再实现。
2. **Supersede 明确**：新 ADR 取代旧 ADR 时，须注明被取代的编号与具体部分（如 0006 之于 0005）。
3. **状态流转**：`Proposed → Accepted → (Superseded)`；**Proposed 阶段不得作为实施依据**。
4. **与代码一致**：ADR 决策须与实际实现一致；实现变更须回填或更新 ADR。

> 本索引中 V2 拟新增 ADR **均未批准**，当前仅作设计记录，标 `NOT VERIFIED`。
