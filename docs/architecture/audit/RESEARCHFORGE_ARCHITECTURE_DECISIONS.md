# ResearchForge Architecture Decisions

- **文档性质**：架构决策记录（ADR）+ A5 技术决策与路线建议
- **审计日期**：2026-11-27
- **基线**：`ca595a5e34167f423c8aa1b764c03aa54b8dae1a`
- **状态**：本文件是审计产出，不构成已实施变更；所有代码/数据库变更仍需人工批准。

## 1. 决策摘要

| ID | 决策 | 状态 |
|---|---|---|
| ADR-001 | ResearchForge Core 拥有科研领域数据与验证权威，执行器可替换 | ACCEPTED |
| ADR-002 | 先落地 `AgentRuntime` 契约，再接入 DSH | ACCEPTED |
| ADR-003 | DSH 只通过 ACP/SDK 进程边界集成，不做 Python 代码级复用 | ACCEPTED |
| ADR-004 | RF SQLite 是项目/任务/证据的唯一权威；DSH session 不是 | ACCEPTED |
| ADR-005 | Model Gateway + CostGuard 由 RF 保留；DSH token meter 仅对账 | ACCEPTED |
| ADR-006 | DSH 验证通过前，OpenHands 保持默认执行器 | ACCEPTED |
| ADR-007 | 文档解析先 benchmark Docling；GROBID 作为可选服务 | ACCEPTED |
| ADR-008 | 学术数据源优先 API；不 vendor OpenAlex/S2 代码；Zotero 可选 | ACCEPTED |
| ADR-009 | 当前不做数据库迁移；如需要只做增量 v23 | ACCEPTED |
| ADR-010 | 本审计只读，不启动 RC11，不做未授权重构 | ACCEPTED |

## 2. ADR 详情

### ADR-001：Core 拥有领域数据与验证权威

**背景**：RC6.1–RC9 已把 Claim/Evidence/Source/Locator/Verification、项目、论文、质量、修订、发布数据持久化到 RF SQLite。DSH/OpenHands 只是执行器。

**决策**：任何执行器都不得直接写 `projects`、`thesis_*`、`evidence_*`、`claim_verifications` 等核心表。执行器只产生事件/产物；由 RF 服务层校验后落库。

**后果**：

- 执行器可替换而不迁移科研数据。
- 需要事件映射层与输出校验；不能把执行器的“完成”直接当业务完成。
- 测试必须覆盖“执行器失败但数据不丢”。

**替代方案**：让 DSH 的 session/知识库成为权威——拒绝。会导致数据主权/迁移风险。

### ADR-002：先落地 AgentRuntime 契约，再接入 DSH

**背景**：`runtime/harness/runtime_adapter.py` 不存在；`AgentRunner` 直接导入 `OpenHandsRuntimeAdapter`（`agent_runner.py:20,232`）。没有契约就无法安全替换执行器。

**决策**：先新增 `AgentRuntime` 7 方法契约与 `RuntimeRouter`，把 OpenHands 包成第一个实现；DSH 作为第二个实现。契约落地前不写 DSH Adapter。

**后果**：

- 需要一次性小重构（抽接口），但不改业务行为。
- 现有 OpenHands 测试必须保持通过。
- DSH 接入不再侵入 `DagScheduler`/`ResearchWorkflow`。

**验收**：两 adapter 共享 contract test；OpenHands 路径 149 项关键测试 + RC5 18/18 不回归。

### ADR-003：DSH 进程级集成，不做代码级复用

**背景**：DSH 是 Node/TypeScript + Cordis，RF 是 Python。DSH 本机 `0.1.5-rc.1`，嵌套包 `0.1.5-rc.2`，上游 `0.2.3-alpha.2`，developer preview。

**决策**：通过 ACP JSON-RPC stdio（`dsh-acp`）或 SDK stdio 集成；不 import DSH 包、不复制其内部 service、不把 Cordis 插件塞进 Python 进程。

**后果**：

- 需要进程管理、健康检查、stdio framing、超时/取消、日志隔离。
- 可以用 DSH 的 agent loop/session/tool 能力，但受其 ACP 限制（无 delete/fork/replay、MCP tools only）。
- 版本升级通过 adapter 兼容测试控制。

**替代方案**：Python 重写 DSH agent loop——成本高、重复建设；拒绝。

### ADR-004：RF SQLite 是唯一权威

**背景**：DSH 有 JSONL session persistence、projection、query-sqlite；RF 有 v22 项目/任务/证据库。

**决策**：RF `tasks/runs/events/artifacts/evidence_*` 是权威；DSH session 只作执行器内部状态，可选镜像 `runtime_session_id`/`checkpoint_ref` 到 RF。

**后果**：

- 不会出现“DSH 里有会话、RF 里没任务”的 split-brain。
- 需要事件同步与对账；DSH session 丢失时可从 RF 任务状态判断中断。
- 不允许把 DSH 的 query-sqlite 作为产品查询入口。

### ADR-005：Model Gateway/CostGuard 由 RF 保留

**背景**：RF 已有 `CostGuard`（预算、ledger、audit、reserve/settle/release）与 `RequestAuditor`；DSH 有 `dsh-llm`/`dsh-llm-pi-ai`/`dsh-token-meter`。

**决策**：RF 继续拥有凭据、模型选择策略、预算与成本账本；DSH 的 provider/模型能力可在执行层使用，但 usage 必须回传 RF 对账。不得让 DSH 的 token meter 成为唯一成本记录。

**后果**：

- 需要统一 usage schema（provider/model/input/output/cost/request_id）。
- 需要处理 DSH 内部重试导致的重复计量。
- 不能在 DSH 配置里硬编码 RF 的长期凭据。

### ADR-006：DSH 验证通过前 OpenHands 默认

**背景**：当前产品路径是 OpenHands；DSH 未接入。RC6.4/6.5 真实模型路径已 BLOCKED。

**决策**：DSH 只作为 feature flag 的可选执行器；只有 contract、ACP smoke、fallback、cost reconciliation、regression 全部通过后，才讨论默认切换。

**后果**：

- 短期不改变用户路径。
- 需要双 Runtime 并存与租约机制。
- 不允许“为了 DSH 而 DSH”降低现有可靠性。

### ADR-007：Docling 优先，GROBID 可选

**背景**：RF 现有 `pdf_extractor.py` 已能逐页/章节/印刷页/扫描检测；OCR 与复杂版面是缺口。Docling 是 Python/MIT/活跃；GROBID 是 Java/Apache/活跃，强在 TEI/参考文献/坐标。

**决策**：先做 Docling 与现有解析器的 A/B benchmark（页文本、章节、表格、坐标、性能、依赖）；只有质量/成本优于现有才替换或并行。GROBID 作为可选服务，不默认引入。

**后果**：

- 不立即重写现有 PDF 解析。
- 需要 Locator 映射与真实 PDF 样本集。
- GROBID 的 JVM/Docker 运维成本不被低估。

### ADR-008：学术数据源优先 API

**背景**：OpenAlex 代码仓库无 LICENSE 且 2023 年后不活跃；S2 `s2-folks` 已停止维护；Crossref 文档仓库已 deprecated。

**决策**：Crossref/OpenAlex/Semantic Scholar 作为 HTTP API 使用；不 vendor 仓库代码；保留 provenance；Zotero 作为可选连接器，不作为核心库。

**后果**：

- 需要 rate limit/retry/cache/terms 合规。
- 网络失败必须映射 `SOURCE_UNAVAILABLE`，不能当 `NOT_FOUND`。
- 不引入 AGPL 代码到核心分发。

### ADR-009：当前不做数据库迁移

**背景**：v22 已覆盖当前核心；DSH 尚未接入。

**决策**：本阶段不新增 Schema。若未来产品化 DSH，采用增量 v23（`runs.runtime`/`runtime_session_id`/`trace_id`/`checkpoint_ref` 或新表），纯增量、可回滚、旧行默认 `openhands`。

**后果**：

- 现在没有迁移风险。
- 未来迁移仍需备份、兼容测试、回滚演练。
- `thesis_projects` 软链接/孤儿问题单独评估，不混入 DSH 迁移。

### ADR-010：只读审计与人工审批门

**背景**：本次是 Architecture & Ecosystem Audit，不是开发阶段。

**决策**：只写 `docs/architecture/audit/` 下 6 份文档；不改代码/测试/DB/Schema；不安装/升级；不 commit；不启动 RC11。

**后果**：所有建议需人工批准后才能进入实施阶段。

## 3. A5 技术决策表

> 成本为工程估算（人日），不是承诺；实际以排期为准。优先级 P0 = 最高。

| 能力 | 当前状态 | 目标状态 | 复用方案 | 成本 | 风险 | 优先级 | 前置条件 | 验收标准 |
|---|---|---|---|---|---|---|---|---|
| AgentRuntime 契约 | `DOCUMENTED_ONLY` | 两 adapter 共享接口 | 自研接口 + OpenHands 包装 | 5–8 人日 | 接口抽象不足导致二次改 | P0 | 不改业务行为 | contract tests 两实现通过 |
| Runtime Router / fallback | `NOT_IMPLEMENTED` | 健康选择 + 熔断 + 租约 | 自研 | 5–8 人日 | 双写/脑裂 | P0 | 契约先落地 | DSH down 任务仍完成 |
| DSH ACP Adapter | `DOCUMENTED_ONLY` | 真实 ACP 会话 | `dsh-acp` 进程级 | 8–12 人日 | 版本漂移、事件映射 | P1 | 契约 + Router | smoke/e2e/cancel/resume 通过 |
| Model Gateway | `PARTIAL` | provider registry + routing | 保留 RF + 参考 DSH | 8–12 人日 | 成本/凭据重复 | P1 | usage schema | 多 provider + 成本对账 |
| 成本对账 | `PARTIAL` | DSH token ↔ RF ledger | RF CostGuard 权威 | 3–5 人日 | 重试重复计量 | P1 | DSH adapter | 差异可解释/阈值内 |
| Docling 解析 | `NOT_IMPLEMENTED`（未接） | 可选高质量 PDF 后端 | `docling` Python | 5–10 人日 | 模型/坐标/性能 | P1 | 真实 PDF 样本 | 页/章节/表格 benchmark |
| GROBID 服务 | `NOT_IMPLEMENTED` | 可选 TEI/参考文献服务 | Docker/REST | 5–8 人日 | JVM/运维 | P2 | Docling 评估 | header/ref/citation 质量 |
| 文献源扩展 | `IMPLEMENTED`（Crossref/OpenAlex） | + Semantic Scholar | API | 3–5 人日 | rate limit/条款 | P2 | provenance schema | 六类 outcome 不回归 |
| Zotero 连接器 | `NOT_IMPLEMENTED` | 可选个人库 | `kujenga/zotero-mcp` 或 API | 3–5 人日 | AGPL/隐私 | P2 | 用户明确需求 | 只读搜索/导入 |
| 项目级 RBAC | `NOT_IMPLEMENTED` | 用户/角色/租户边界 | 自研 | 5–8 人日 | 数据隔离回归 | P2 | 产品需求确认 | 越权测试通过 |
| `thesis_projects` FK/孤儿 | `PARTIAL` | 数据完整性约束 | 增量迁移 | 2–4 人日 | 旧库孤儿 | P2 | 备份/审计 | 旧库兼容 + 回滚 |
| 依赖可复现 | `PARTIAL` | 锁定可选依赖 | requirements/lock | 1–2 人日 | 环境差异 | P0 | 不装插件 | 全量 unit 可复现 |
| 可观测性 | `PARTIAL` | trace_id + runtime health | RF events + DSH telemetry | 3–5 人日 | 事件膨胀 | P2 | Router | 端到端 trace |
| OCR | `PARTIAL` | 可选 OCR 后端 | OCR 引擎/服务 | 5–10 人日 | 质量/成本 | P2 | 扫描样本 | OCR 标记/页码映射 |
| 生产安装/升级 | `PARTIAL` | 可重复安装/升级 | 打包/签名 | 5–10 人日 | 平台差异 | P2 | 发布流程 | 干净机演练 |

## 4. 分阶段建设路线

### Phase A（P0，1–2 周）：契约与可复现基线

**目标**：不改变用户行为，先消除最大架构耦合与测试不可复现。

交付：

1. `runtime/harness/runtime_adapter.py`：`AgentRuntime` + dataclasses（DESIGN → code）。
2. `OpenHandsRuntimeAdapter` 包装为 `AgentRuntime` 实现；`AgentRunner` 通过接口调用。
3. `RuntimeRouter` 最小版（只注册 OpenHands + health）。
4. 锁定/声明可选依赖（`reportlab`、`matplotlib`、`langgraph`），不安装。
5. 全量 unit 可复现（在干净环境）。

退出标准：

- 149 项关键测试 + RC5 18/18 通过；
- OpenHands 行为不变；
- 没有 DSH 代码也能运行；
- `runtime_adapter.py` contract tests 通过。

### Phase B（P1，2–4 周）：DSH ACP PoC + fallback

**目标**：证明 DSH 可替换，不改变默认。

交付：

1. `DSHRuntimeAdapter`（ACP stdio）：create/resume/prompt/cancel/close。
2. 事件映射 `session/update` → `rf.task.event.v1`。
3. Router 健康检查/熔断/租约；DSH down → OpenHands。
4. usage/token 对账。
5. 真实 ACP smoke 与 kill-dsh 测试。

退出标准：

- DSH 不可用时任务仍完成，事件有 `runtime.failover`；
- 同一 task 无双写；
- 成本差异可解释；
- 默认仍 OpenHands。

### Phase C（P1，2–3 周）：文档解析与 Locator 质量

**目标**：提升证据原文/页码/章节的可信度。

交付：

1. Docling A/B benchmark（真实 PDF 样本）。
2. 可选 `DoclingParser`，映射 page/printed page/section/paragraph。
3. OCR 决策（接入或保持 PARTIAL）。
4. GROBID 可选服务评估（仅当参考文献/citation context 是瓶颈）。

退出标准：

- 证据可回到真实 PDF 页；
- 印刷页未知时 `None`；
- OCR 标记 `extraction_method="ocr"`；
- 不回归现有解析测试。

### Phase D（P2）：Model Gateway 与文献源

**目标**：多 provider、可对账、可扩展文献核验。

交付：

1. Provider registry + 路由 + fallback；
2. Semantic Scholar API（可选）；
3. Zotero 连接器（可选，MIT 优先）；
4. provenance/usage schema 统一。

退出标准：

- 单 provider 失败可降级；
- 成本/审计完整；
- 网络失败不误判 NOT_FOUND；
- Zotero 不可用不影响核心。

### Phase E（P2）：项目权限与生产化

**目标**：从单机工作台走向可管理产品。

交付：

1. 项目级 RBAC/租户边界；
2. `thesis_projects` FK/孤儿修复；
3. trace_id/health/OTEL 可选；
4. 干净机安装/升级演练。

退出标准：

- 越权测试通过；
- 旧库迁移/回滚通过；
- 生产安装演练有真实记录。

## 5. 风险登记

| 风险 | 概率 | 影响 | 缓解 |
|---|---|---|---|
| DSH developer preview 破坏兼容 | 高 | 中 | 版本锁定 + contract tests + feature flag |
| OpenHands SDK 升级破坏执行 | 中 | 高 | 接口隔离 + 回归测试 + 版本锁定 |
| 双 Runtime 双写/脑裂 | 中 | 高 | task lease + 单一权威 + 禁止并行执行同 task |
| DSH session 与 RF 状态不一致 | 高 | 中 | RF 权威 + 事件对账 + 中断标记 |
| 模型成本重复计量 | 中 | 中 | usage schema + 对账 + 预算上限 |
| Docling 模型/坐标不稳定 | 中 | 中 | A/B benchmark + 回退现有解析器 |
| Zotero AGPL/隐私 | 中 | 中 | 可选连接器 + 不嵌入 + 法务审核 |
| OpenAlex/S2 API 限流/条款 | 高 | 低-中 | 缓存/重试/退避 + 多源 |
| 项目权限缺失导致越权 | 中 | 高 | RBAC 前不宣称多租户 |
| 可选依赖缺失导致测试不可复现 | 高 | 中 | lockfile + CI 环境镜像 |
| 真实模型路径 BLOCKED | 高 | 高 | 先修凭据/端点，再做模型验证；不得伪报 |

## 6. 不建议做的事

1. 不要为了接 DSH 重写 Evidence Graph / Claim Verifier / Project Manager。
2. 不要把 DSH session/JSONL 作为产品数据库。
3. 不要直接把 DSH 插件市场装进生产；版本绑定与供应链未审。
4. 不要用 PaperQA2 替换 RF 的证据模型；最多作为可选 QA 工具。
5. 不要 vendor OpenAlex 无 LICENSE 代码。
6. 不要把 Zotero 当权威文献库；RF 必须保留 Source/Verification。
7. 不要在未通过 contract/fallback/cost 测试前把 DSH 设为默认。
8. 不要用“测试通过”掩盖真实模型 BLOCKED 或 OCR PARTIAL。
9. 不要在没有备份/回滚演练的情况下做 DB 迁移。
10. 不要在本审计后自动进入 RC11；等待人工批准。

## 7. 人工决策点

需要项目负责人确认：

1. 是否批准 Phase A（契约抽取）进入实施。
2. 是否允许引入 DSH 作为可选执行器（feature flag），还是先只做 OpenHands 契约。
3. 文档解析优先级：Docling 先行，还是 GROBID 先行。
4. 是否把 Zotero 连接器列入近期范围（涉及 AGPL/隐私）。
5. 项目级 RBAC 的产品边界（单用户/多用户/团队）。
6. 是否为可选依赖建立正式 lockfile/CI 镜像。

## 8. 结论

最值得先做的不是“接更多开源项目”，而是：

1. **AgentRuntime 契约 + Router**（消除最大耦合）；
2. **DSH ACP 适配 + fallback 证明**（验证可替换性）；
3. **文档解析/Locator 质量**（证据链的根基）。

Model Gateway、文献源扩展、Zotero、RBAC 都有价值，但应排在这三项之后，避免同时扩大变更面。

