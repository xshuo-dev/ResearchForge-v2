# ResearchForge Capability Matrix

- **审计日期**：2026-11-27
- **基线**：`ca595a5e34167f423c8aa1b764c03aa54b8dae1a`
- **口径**：只记录可由代码、测试、本机安装包或官方仓库复核的能力；未验证项明确标注。

## 状态图例

| 状态 | 含义 |
|---|---|
| `IMPLEMENTED` | 有真实代码、真实持久化/执行路径，并有测试或运行证据 |
| `PARTIALLY_IMPLEMENTED` | 主路径存在，但缺少关键子能力、抽象或生产验证 |
| `DOCUMENTED_ONLY` | 只有设计/文档，没有可执行实现 |
| `NOT_IMPLEMENTED` | 当前代码中没有该能力 |
| `NOT_VERIFIED` | 代码可能存在，但本次审计未执行真实调用或无法复核 |

## 1. 领域核心

| 能力 | 状态 | 当前实现 | 证据 | 缺口 / 备注 |
|---|---|---|---|---|
| Claim 创建/查询 | `IMPLEMENTED` | `EvidenceGraphService.create_claim/get_claim/list_claims` | `runtime/thesis/evidence_graph.py:275` | 稳定 ID、project_id 隔离 |
| Evidence 创建/查询 | `IMPLEMENTED` | `create_evidence/get_evidence/list_evidence` | `evidence_graph.py:441` | 保留 quote、hash、创建者 |
| Source 创建/查询 | `IMPLEMENTED` | `create_source/get_source/list_sources` | `evidence_graph.py:324` | DOI 验证状态独立存储 |
| Locator 创建/查询 | `IMPLEMENTED` | `create_locator/get_locator/list_locators` | `evidence_graph.py:505` | 页码/章节/段落/表格/图 |
| Claim→Evidence 关系 | `IMPLEMENTED` | `link_claim_evidence`，支持 support/refute/partial/uncertain | `evidence_graph.py:564` | 关系去重与完整性校验 |
| Evidence→Source 关系 | `IMPLEMENTED` | `link_evidence_source` | `evidence_graph.py:583` | 必须有 Source |
| Evidence→Locator 关系 | `IMPLEMENTED` | `link_evidence_locator` | `evidence_graph.py:598` | 允许 locator 缺失时标记 |
| Citation 关系 | `IMPLEMENTED` | `create_citation` | `evidence_graph.py:613` | Claim→Citation |
| Evidence 验证 | `IMPLEMENTED` | `verify_evidence` + `_assert_verifiable` | `evidence_graph.py:637,693` | 禁止模型自声明 verified |
| Claim 完整溯源 | `IMPLEMENTED` | `get_claim_graph/trace_claim_to_source` | `evidence_graph.py:908,987` | 返回 chain、locator、sourceVerified |
| Source→Evidence 查询 | `IMPLEMENTED` | `get_source_evidence` | `evidence_graph.py:965` | 反向查询 |
| 文献检索 | `IMPLEMENTED` | Crossref/OpenAlex/Arxiv provider | `runtime/thesis/literature.py:229,313,394` | 真实 API；网络测试未在本次重跑 |
| 文献真实性核验 | `IMPLEMENTED` | 六类 outcome + 字段比对 | `runtime/thesis/literature_verify.py:37-50,373` | 真实网络调用未在本次重跑 |
| PDF 原生解析 | `IMPLEMENTED` | 逐页文本、章节、印刷页、扫描检测 | `runtime/thesis/pdf_extractor.py:280,329` | 复杂版面/表格有限 |
| PDF OCR | `PARTIAL` | 扫描检测存在，真实 OCR 未完成 | `pdf_extractor.py`；RC6.3 报告 | 无 OCR 依赖；OCR 结果不得冒充原生文本 |
| Claim Verification（规则） | `IMPLEMENTED` | 语义/数值/范围/方向等多维规则 | `runtime/thesis/claim_verifier.py:231` | 不依赖关键词单一匹配 |
| Claim Verification（真实模型） | `NOT_VERIFIED` | `ModelClaimAnalyzer` 调用真实 provider | `claim_verifier.py:429` | 环境凭据/端点不匹配，BLOCKED |
| 多 Agent 学术审稿 | `IMPLEMENTED`（确定性） | 5 角色、DAG、并行、冲突检测、证据引用 | `runtime/thesis/review_engine.py:128` | 真实模型审稿路径 NOT VERIFIED |
| 论文质量评价 | `IMPLEMENTED`（确定性） | 10 维度规则评分、风险、建议 | `runtime/thesis/quality_evaluator.py:94` | 创新性/局限性需人工评估 |
| 研究修订 | `IMPLEMENTED`（确定性） | 审稿意见→动作→版本链→重验证 | `runtime/thesis/paper_reviser.py` | 模型润色路径受限 |
| 端到端科研工作流 | `IMPLEMENTED` | 10 阶段 DAG、恢复、重试、审批 | `runtime/thesis/research_workflow.py:54,94,135` | draft 完整润色依赖模型 |
| 项目管理 | `IMPLEMENTED` | 生命周期、阶段、里程碑、知识库、日志、进度、导入导出、快照 | `runtime/thesis/project_manager.py:90-101,335,417,557,608,763` | 无项目级 RBAC |
| 论文工作区 | `IMPLEMENTED` | 章节、文档、claims/comments、模板、导出 | `runtime/thesis/service.py` | 依赖 `projects` 行 |
| DOCX 生成 | `IMPLEMENTED` | python-docx 真实结构；MD/HTML fallback | `runtime/thesis/docx.py:185,293,306,330` | 模板兼容性需真实样本验证 |
| 发布健康/指标/预检 | `IMPLEMENTED` | manifest/health/metrics/preflight | `runtime/ops/release.py:68-131` | 生产安装/升级未演练 |
| 备份/恢复 | `IMPLEMENTED` | SQLite backup + integrity + sha256 + backup_runs | `store.py:1138,1151`；`release.py:182,235` | 生产级异地备份未实现 |

## 2. 执行层

| 能力 | 状态 | 当前实现 | 证据 | 缺口 / 备注 |
|---|---|---|---|---|
| Agent 执行循环 | `IMPLEMENTED`（OpenHands） | OpenHands SDK `LLM` + `LocalConversation` | `runtime/adapters/openhands/adapter.py:127,171` | 不是 RF 自研循环 |
| Agent Runner | `IMPLEMENTED` | 启动/审批/拒绝/取消/关闭/看门狗 | `runtime/harness/agent_runner.py:266,749,759,866` | 直接依赖具体 adapter |
| 任务/运行/事件持久化 | `IMPLEMENTED` | `tasks/runs/events` + StoreRecorder | `agent_runner.py:38-96`；`store.py` | 事件流可回放 |
| 输出完整性校验 | `IMPLEMENTED` | 期望文件、SHA/大小、写范围检查 | `agent_runner.py:519` | 拒绝“最大文件”兜底 |
| 进程树终止 | `IMPLEMENTED` | `kill_tree` + 存活确认 | `runtime/harness/executor.py:75` | Windows 进程树 |
| DAG 校验/调度 | `IMPLEMENTED` | 依赖、环检测、并行 dispatch | `runtime/harness/dag_scheduler.py:79,143` | 线程级并发 |
| DAG 重试/失败传播 | `IMPLEMENTED` | max_attempts、backoff、依赖失败 | `dag_scheduler.py:645,557` | 真实 provider e2e NOT VERIFIED |
| DAG 崩溃恢复 | `PARTIAL` | `reconcile_orphaned_runs` 标记中断 | `dag_scheduler.py:186` | 不能从 checkpoint 继续未完成 turn |
| `AgentRuntime` 接口 | `DOCUMENTED_ONLY` | 7 方法设计稿 | `docs/architecture/v2/RUNTIME_ADAPTER_DESIGN.md`；`runtime/harness/runtime_adapter.py` 不存在 | 未落地 |
| OpenHands Adapter | `IMPLEMENTED` | 具体类 + 事件映射 | `runtime/adapters/openhands/adapter.py`、`events.py` | 与业务耦合 |
| DSH Adapter | `DOCUMENTED_ONLY` | 设计中的 `DSHRuntimeAdapter` | `RUNTIME_ADAPTER_DESIGN.md`；`rg` 无 DSH import | 未实现 |
| Runtime Router / 自动 fallback | `NOT_IMPLEMENTED` | 无健康探测/熔断/选择器 | 无对应文件 | 当前 DSH 不影响主路径，但无自动切换 |
| 执行沙箱 | `PARTIAL` | 工作区写范围、命令策略、审批 | `runtime/harness/policy.py`、`workspace_policy.py` | 无 OS 级强隔离 |

## 3. 模型层

| 能力 | 状态 | 当前实现 | 证据 | 缺口 / 备注 |
|---|---|---|---|---|
| Provider 解析 | `IMPLEMENTED`（单 provider） | env + `ProviderConfig` | `runtime/llm_provider.py:67` | 只解析一个 base_url/model/key |
| Model Gateway | `PARTIAL` | 薄适配 + LiteLLM/OpenHands LLM | `llm_provider.py`；`adapter.py:127` | 无统一 gateway 抽象 |
| Provider Registry | `NOT_IMPLEMENTED` | 无多 provider 注册表 | — | DSH 有，但未接入 |
| 多模型路由 | `PARTIAL` | 每 Agent model 字符串 + base_url | `agent_config.py`；`agent_runner.py:330` | 无按请求路由/fallback |
| Token/成本核算 | `IMPLEMENTED` | CostGuard reserve/settle/release、ledger、budget_state | `runtime/costguard/budget.py:97,261,352,385` | 只覆盖经过 guard 的调用 |
| 定价表 | `IMPLEMENTED` | `model_pricing` + PricingRegistry | `runtime/harness/pricing.py`；`store.py:323` | 价格需人工维护 |
| 请求审计 | `IMPLEMENTED` | `RequestAuditor` + `llm_call_log` | `runtime/costguard/audit.py:23`；`store.py:383` | 不含密钥明文 |
| 重试 | `PARTIAL` | OpenHands `num_retries=2`；DAG 节点重试 | `adapter.py:136`；`dag_scheduler.py:645` | 无统一指数退避/熔断 |
| 限流 | `PARTIAL` | 预算/并发上限；无 provider 级 rate limiter | `costguard/budget.py` | 429 处理依赖底层 |
| 模型健康检查 | `PARTIAL` | provider 路由/配置检查 | `server.py` provider routes | 无跨 provider 主动探测 |

## 4. 工具层

| 能力 | 状态 | 当前实现 | 证据 | 缺口 / 备注 |
|---|---|---|---|---|
| MCP 客户端 | `IMPLEMENTED` | stdio + Streamable HTTP；handshake/tool list/call | `runtime/mcp/manager.py:176-420` | 真实集成测试存在 |
| MCP 授权 | `IMPLEMENTED` | tool schema hash 授权、漂移检测 | `runtime/mcp/manager.py:393,406` | 变更 schema 需重新授权 |
| MCP SSRF 防护 | `IMPLEMENTED` | outbound URL 校验 | `runtime/mcp/manager.py:137`；`outbound.py:49` | 仅 HTTP 出站 |
| Skills | `IMPLEMENTED` | SKILL.md 解析、索引、按需加载、脚本审批 | `runtime/extensions/skills.py:286`；`registry.py:222,258` | 脚本仍走命令策略 |
| Plugin Registry | `IMPLEMENTED` | 三态扩展 + digest allow-list + 默认禁用 | `runtime/extensions/model.py`、`plugins.py` | 无市场级签名链 |
| Extension Installer | `IMPLEMENTED` | builtin/market 安装、hash、状态 | `runtime/extensions/installer.py`、`registry.py` | 远程市场信任需加强 |
| 权限管理 | `PARTIAL` | 工作区、命令、MCP schema、审批 | `harness/policy.py`、`extensions` | 无角色/租户/RBAC |
| DSH Skills 复用 | `NOT_IMPLEMENTED` | 未接入 `dsh-skill` | — | 设计上可进程级适配 |
| DSH MCP 复用 | `NOT_IMPLEMENTED` | 未接入 `dsh-mcp-client` | — | 设计上可进程级适配 |

## 5. 数据层

| 能力 | 状态 | 当前实现 | 证据 | 缺口 / 备注 |
|---|---|---|---|---|
| 项目数据库 | `IMPLEMENTED` | SQLite v22 | `store.py:64` | 单机 WAL |
| 文献存储 | `IMPLEMENTED` | `thesis_documents`、`project_collection_items`、`evidence_sources` | `store.py:230,907` | 无 Zotero 同步 |
| 证据存储 | `IMPLEMENTED` | v12 表族 | `store.py:446-536` | 关系完整 |
| 产物存储 | `IMPLEMENTED` | `artifacts` + 工作区文件 + SHA256 | `store.py:150` | 无对象存储 |
| 执行历史 | `IMPLEMENTED` | `tasks/runs/events/dag_*` | `store.py:115,126,140,296` | 运行态部分在内存 |
| 迁移 | `IMPLEMENTED` | 1–22，事务/回滚/幂等 | `store.py:86,1086` | 需补依赖可复现 |
| Legacy EvidenceLedger | `IMPLEMENTED` | v12 回填 + 标记 | `evidence_graph.py:1027` | 无法映射的保留原记录 |
| 备份/恢复 | `IMPLEMENTED` | `backup_runs` + integrity + sha256 | `store.py:967,1138,1151` | 异地/加密备份未实现 |
| 项目↔论文元数据完整性 | `PARTIAL` | 同 ID，但无 FK | `projects` v2；`thesis_projects` v5 | 需后续迁移补 FK/清理孤儿 |
| 多租户/权限边界 | `NOT_IMPLEMENTED` | 仅 project_id + 路径隔离 | `projectfs.py` | RC9 范围外 |

## 6. DSH 能力映射

| DSH 能力 | 本机证据 | RF 处理建议 | 原因 |
|---|---|---|---|
| ACP session 生命周期 | `dsh-acp` README | `ADAPT`（进程级） | 标准 JSON-RPC，可替换执行器 |
| Agent loop | `dsh-agent-loop` | `ADAPT` | 可执行，但 RF 保留任务/状态权威 |
| LLM routing | `dsh-llm`、`dsh-llm-pi-ai` | `ADAPT` | 多 provider 有价值；RF 保留凭据/成本 |
| Token meter | `dsh-token-meter` | `EXTRACT`/`ADAPT` | 作为遥测，不替代 CostGuard |
| Session persistence | `dsh-session*` | `EXTRACT` 设计 | RF SQLite 仍是权威 |
| MCP client | `dsh-mcp-client` | `ADAPT`（可选） | RF 已有 MCP 层，先保留 |
| Skills | `dsh-skill` | `ADAPT`（可选） | RF 已有 SKILL.md/授权 |
| Sandbox/approval | `dsh-sandbox*`、`dsh-authorization` | `ADAPT`（执行层） | RF 缺 OS 级隔离 |
| Subagent/workflow | `dsh-subagent*`、`dsh-workflow` | `INVESTIGATE` | 与 RC5/RC7 重叠，先不替换 |
| Plugin market | DSH CLI + 生态 | `REJECT`（当前） | 版本绑定强，安全边界未审 |

## 7. 测试覆盖矩阵

| 领域 | 测试文件 | 本次结果 | 覆盖判断 |
|---|---|---|---|
| Evidence Graph | `tests/unit/test_evidence_graph.py`、`tests/integration/test_evidence_graph_integration.py` | 通过（含在 149 项中） | 实体、关系、迁移、验证约束 |
| 项目管理 | `tests/unit/test_project_manager.py`、`tests/integration/test_project_management_integration.py`、`test_project_isolation_integration.py` | 通过（含在 149 项中） | 生命周期、隔离、导入导出、快照 |
| RC5.1 可靠性 | `tests/unit/test_rc5_harness_reliability.py` | 18/18 通过 | 失败传播、完整性、上下文隔离、DAG 恢复 |
| Release/Backup | `tests/unit/test_release_ops.py`、`tests/integration/test_release_ops_routes.py` | 通过（含在 149 项中） | 备份/恢复/路由 |
| 全量 unit | `tests/unit`（排除 `test_pdf_extractor.py`） | 297 passed / 5 failed / 1 skipped | 失败为可选依赖缺失 |
| PDF extractor | `tests/unit/test_pdf_extractor.py` | 收集失败：缺 `reportlab` | 环境依赖缺口 |
| 真实 provider e2e | `tests/integration/test_rc5_dag_reliability_e2e.py` | 未执行 | `NOT VERIFIED` |
| 真实 ACP/DSH | — | 未执行 | `NOT VERIFIED` |

## 8. 结论

- **强项**：领域模型、证据真实性约束、SQLite 迁移、项目/论文/质量/修订/发布数据主权。
- **最大架构债**：`AgentRunner` 直接绑定 OpenHands，`AgentRuntime` 契约未落地；DSH 仅设计，未接入。
- **最大运行债**：可选 Python 依赖不可复现，全量 unit 不能在当前环境完整通过。
- **最大产品债**：项目级权限/多租户未实现；真实模型路径 BLOCKED。

下一步优先级见 `RESEARCHFORGE_ARCHITECTURE_DECISIONS.md`。

