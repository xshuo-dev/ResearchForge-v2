# ResearchForge Audit — Executive Summary

- **审计日期**：2026-11-27
- **审计模式**：READ-ONLY
- **基线**：`ca595a5e34167f423c8aa1b764c03aa54b8dae1a`
- **分支**：`fix/thesis-workspace-delivery-rc1`
- **RC1 基线**：`02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（仍为祖先）
- **总体结论**：`PARTIAL`。ResearchForge 已是具备真实数据主权与证据约束的科研内核，但尚未成为 Runtime 可替换的最终形态。

## 1. 一句话结论

**ResearchForge 的“科研数据/证据核心”足够独立；“Agent 执行层”还不够独立。** 当前产品路径是 OpenHands SDK 进程内执行，DSH 完全没有接入；因此 DSH 不可用不会影响当前系统，但“自动 fallback 到 Native Runtime”尚未实现，且没有 `AgentRuntime` 抽象来保证未来可替换。

## 2. 关键事实

- `SCHEMA_VERSION = 22`，迁移 1–22 均存在；每个版本独立事务、支持回滚、幂等、legacy EvidenceLedger 回填。
- Evidence Graph 的 `verified` 由代码强制校验：必须有真实 Source、可靠 Locator/DOI/quote；模型不能自声明 verified。
- 当前执行路径：`AgentRunner` 默认 `OpenHandsRuntimeAdapter`（`agent_runner.py:20,232`），直接 import `openhands.sdk`（`adapter.py:127`）。
- `runtime/harness/runtime_adapter.py` 不存在；`rg` 未发现任何 DSH 运行时 import。DSH 只出现在凭据 fallback 与设计文档。
- DSH 本机安装：`@deepseek-ai/dsh@0.1.5-rc.1`，MIT，239 个嵌套 `@deepseek-ai` 包；ACP 包 `0.1.5-rc.2`；上游源码 `0.2.3-alpha.2`。
- 本次关键测试：149 passed；RC5.1 专项 18/18 passed。
- 全量 unit 当前环境：`297 passed, 5 failed, 1 skipped`（排除 `test_pdf_extractor.py`）；`test_pdf_extractor.py` 因缺 `reportlab` 收集失败；5 个失败因缺 `matplotlib` / `langgraph.checkpoint.sqlite`。这是依赖可复现问题，不是 RC5.1 回归。
- 真实模型路径仍 `BLOCKED`；OCR 仍 `PARTIAL`；生产安装/升级仍 `PARTIAL`。

## 3. 八个必答问题

### Q1：ResearchForge 现有核心是否足够独立？

**`PARTIAL`。**

- **独立的部分**：项目、任务、DAG、证据、文献、论文、质量、修订、发布数据全部在 RF 自己的 SQLite/服务层；DSH 没有任何写权限。
- **不独立的部分**：Agent 执行循环依赖 OpenHands SDK；没有 `AgentRuntime` 接口，`AgentRunner` 直接绑定具体类。若 OpenHands SDK 不可用，当前没有第二条执行路径。
- **结论**：数据主权足够独立；执行层尚未做到“可替换”。

### Q2：DSH 值得复用哪些能力？

**值得复用（全部通过进程级 ACP/SDK，不做 Python import）：**

1. **ACP session 生命周期**：create/resume/prompt/cancel/close、持久 session、permission。
2. **Agent loop**：`dsh-agent-loop` 的 turn/step/tool/durable history。
3. **Session persistence**：JSONL/事件/projection，可作为执行器内部状态。
4. **Token meter**：作为 usage 对账输入。
5. **MCP client**：stdio/Streamable HTTP tools（仅 tools）。
6. **Skills registry**：多源、按需加载。
7. **Sandbox/approval**：进程隔离、Windows ACL、授权。
8. **Subagent/workflow**：远期可选，不与 RC5/RC7 立即替换。

### Q3：哪些 DSH 能力必须隔离？

**必须隔离/不得交出权威：**

1. **凭据**：DSH 只接收运行所需最小凭据；RF 的 secret store/DPAPI 是权威。
2. **模型路由/成本账本**：RF Model Gateway + CostGuard 是权威；DSH token meter 只对账。
3. **Session/知识库**：DSH JSONL 不是产品数据库；RF SQLite 是权威。
4. **Plugin market**：不自动安装/启用；版本绑定与供应链未审。
5. **Workspace/sandbox**：DSH 必须在 RF 项目工作区内运行；不能越界。
6. **任务/验证生命周期**：DSH 的“完成”不等于 RF 的“完成”；RF 校验产物/证据后才落库。
7. **Telemetry/日志**：DSH raw event 不直接暴露给 UI；经 RF 映射/脱敏。

### Q4：哪些开源科研项目真正值得引入？

**优先顺序：**

1. **Docling**（MIT、Python、活跃）：最值得先试点 PDF/版面/表格解析。
2. **GROBID**（Apache、Java、活跃）：适合作为可选 TEI/参考文献/citation context 服务；部署成本较高。
3. **PaperQA2**（Apache、Python、活跃）：`EXTRACT` 其 agentic RAG/矛盾检测设计；不整体替换 Evidence Graph。
4. **Zotero MCP（kujenga，MIT；或 54yyyu，MIT+AGPL）**：可选个人文献库连接器；不作为核心。
5. **OpenAlex / Semantic Scholar / Crossref**：只用 API；Crossref 已集成，OpenAlex 已集成，S2 可选。

**不引入：**

- **AI4Paper / OpenDraft**：未确认官方仓库/许可证/维护状态，`NOT VERIFIED`。
- **Zotero 本体嵌入**：AGPL + 桌面应用，拒绝。
- **OpenAlex 仓库代码**：无 LICENSE、2023 年后不活跃，只使用 API。
- **`s2-folks` 代码**：已声明 2025-01 起不维护。

### Q5：哪些能力应该自主研发？

**必须自研（RF 差异化/数据主权）：**

1. Evidence Graph（Claim/Evidence/Source/Locator/Citation/Verification）。
2. Claim Verification（规则 + 可选模型，禁止自声明）。
3. Citation/Literature Verification（六类 outcome + provenance）。
4. Project Manager（生命周期、阶段、里程碑、知识库、导入导出、快照）。
5. Thesis Workspace / DOCX 模板导出。
6. Quality Gate / Multi-Agent Review 的领域规则。
7. CostGuard / RequestAuditor / 预算账本。
8. Research Workflow 的 10 阶段领域语义。
9. AgentRuntime 契约、Runtime Router、事件映射。

### Q6：是否需要调整现有数据库？

**当前不需要。**

- v22 已覆盖项目、任务、运行、事件、证据、成本、版本、备份。
- DSH 未接入，不需要为它迁移。
- 若未来产品化 DSH，建议只做**增量 v23**：`runs.runtime`、`runtime_session_id`、`runtime_version`、`trace_id`、`checkpoint_ref`，或新增 `runtime_sessions` 表；旧行默认 `openhands`，可回滚。
- `thesis_projects` 与 `projects` 同 ID 但无 FK；建议单独评估孤儿清理/外键，不混入 DSH 迁移。

### Q7：是否需要重构现有 Runtime？

**不需要“重写”，需要“抽接口 + 加适配器”。**

- 不做：把 OpenHands/DSH 的 agent loop 用 Python 重写。
- 要做：新增 `AgentRuntime` 契约，把 OpenHands 包成第一个实现，再加 DSH ACP 实现与 Router。
- 保持：默认仍 OpenHands，直到 contract/fallback/cost/regression 全部通过。
- 不做：把 Evidence Graph/Claim Verifier/Project Manager 迁到 DSH。

### Q8：下一阶段最值得开发的三个方向是什么？

1. **AgentRuntime 契约 + Runtime Router + OpenHands 包装**（P0；消除最大耦合，保持行为不变）。
2. **DSH ACP Adapter + 自动 fallback + 事件/成本对账**（P1；证明执行器可替换，默认仍 OpenHands）。
3. **Docling/Locator 质量提升**（P1；让证据原文、页码、章节更可靠；OCR 单独评估）。

> 不建议把“接更多开源项目”排在上述三项之前。执行层契约和证据定位是当前架构的两个根。

## 4. 验收矩阵

| 审计项 | 结论 | 依据 |
|---|---|---|
| A1 领域数据/Evidence Graph | `PASS` | v12 表族、服务、149 项关键测试 |
| A1 Schema/Migration/Backup | `PASS` | v22、事务/回滚/幂等、backup_runs、测试 |
| A1 Runtime 可替换性 | `FAIL` | 无 `AgentRuntime`，`AgentRunner` 直接依赖 OpenHands |
| A1 测试可复现 | `PARTIAL` | 149 关键测试通过；全量 unit 缺可选依赖 |
| A2 DSH 安装/源码审计 | `PASS` | 本机 0.1.5-rc.1、ACP README、239 包 |
| A2 DSH 运行时集成 | `NOT_VERIFIED` | 未启动真实 ACP 会话；无代码接入 |
| A3 OSS 许可证/活动/接口 | `PARTIAL` | 多数已核对；AI4Paper/OpenDraft 未确认官方仓库 |
| A4 目标架构设计 | `PASS` | 分层、接口、数据/执行/故障流程、边界 |
| A4 DSH down 静态可用性 | `PASS` | 无 DSH import；OpenHands 路径 18/18 + 149 通过 |
| A4 DSH down 自动 fallback | `NOT_VERIFIED` | Router 未实现 |
| A5 决策/路线/风险 | `PASS` | ADR + 分阶段路线 + 验收门 |
| 真实模型验证 | `NOT_VERIFIED` / `BLOCKED` | 凭据/端点不匹配 |
| OCR | `PARTIAL` | 仅扫描检测，真实 OCR 未完成 |
| 生产安装/升级 | `PARTIAL` | RC10 报告；未在干净机演练 |

## 5. 工作区保护声明

- 未修改生产代码。
- 未修改测试代码。
- 未修改数据库/Schema。
- 未安装插件、未升级 DSH、未改变 Runtime 配置。
- 未创建 Commit、未 reset/clean/rebase、未删除文件。
- 原有 21 个已修改跟踪文件与 137 个未跟踪文件全部保留。
- 本次唯一新增：`docs/architecture/audit/` 下 6 份审计文档。

## 6. 交付文件

1. `docs/architecture/audit/RESEARCHFORGE_ARCHITECTURE_AUDIT.md`
2. `docs/architecture/audit/RESEARCHFORGE_CAPABILITY_MATRIX.md`
3. `docs/architecture/audit/RESEARCHFORGE_OPEN_SOURCE_EVALUATION.md`
4. `docs/architecture/audit/RESEARCHFORGE_INTEGRATION_DESIGN.md`
5. `docs/architecture/audit/RESEARCHFORGE_ARCHITECTURE_DECISIONS.md`
6. `docs/architecture/audit/RESEARCHFORGE_AUDIT_EXECUTIVE_SUMMARY.md`

## 7. 建议的人工决策

请在进入任何实施阶段前确认：

1. 是否批准 Phase A：`AgentRuntime` 契约 + OpenHands 包装 + Router 最小版。
2. 是否允许 DSH 作为 feature flag 的可选执行器（不改变默认）。
3. Docling 与 GROBID 的优先级（建议 Docling 先）。
4. 是否将 Zotero 连接器纳入近期范围（涉及 AGPL/隐私）。
5. 是否为可选依赖建立正式 lockfile/CI 镜像。

**报告完成，停止，等待人工审批。不自动进入 RC11 或任何新开发阶段。**

