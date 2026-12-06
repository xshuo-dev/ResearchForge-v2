# ResearchForge Integration Design

- **文档性质**：目标架构设计（Design），不是已实现代码。
- **审计日期**：2026-11-27
- **基线**：`ca595a5e34167f423c8aa1b764c03aa54b8dae1a`
- **核心约束**：ResearchForge 拥有科研项目、任务、DAG、证据、文献、论文版本和成果数据；执行器可替换；DSH 不得成为核心业务依赖。

> 本文中的 `MUST` 表示架构不变量；`SHOULD` 表示推荐；`MAY` 表示可选。未落地的接口均标 `DESIGN ONLY`。

## 1. 设计目标与非目标

### 1.1 目标

1. 领域层（Project/Workflow/Evidence/Literature/Thesis/Quality）不依赖具体执行器。
2. 执行层可同时支持 OpenHands（当前主路径）与 DSH（目标可插拔执行器）。
3. 模型调用经过统一 Model Gateway，凭据、路由、成本、重试有单一权威。
4. MCP/Skills/Plugins 通过统一能力注册与授权层管理。
5. 任何执行器故障都不能丢失项目数据；任务状态以 ResearchForge 持久化为准。
6. DSH 不可用时，当前 OpenHands/Native 路径继续工作。

### 1.2 非目标

- 不在本阶段实现 RC11 或新的产品阶段。
- 不重写已成熟的 Evidence Graph、Claim Verifier、Project Manager。
- 不把 DSH 的 session/plugin/模型配置变成 ResearchForge 的权威数据。
- 不为了接开源项目而重构现有 Runtime。
- 不做不可逆数据库迁移。

## 2. 目标分层架构

```mermaid
flowchart TB
  subgraph UI["Presentation"]
    Web["apps/web + workbench-ui"]
    Desktop["apps/desktop (Tauri)"]
    Contracts["packages/contracts"]
  end

  subgraph Core["ResearchForge Core (Python)"]
    PM["Project Manager\nResearchProjectService"]
    WF["Research Workflow Engine\nResearchWorkflow / DagScheduler"]
    EG["Evidence Graph\nEvidenceGraphService"]
    LM["Literature Manager\nCrossref/OpenAlex/ArXiv"]
    CV["Citation Verifier\nLiteratureVerifier"]
    CVF["Claim Verifier\nClaimVerificationService"]
    TW["Thesis Workspace\nThesisService"]
    QG["Quality Gate\nQualityEvaluator / ReviewEngine"]
    AM["Artifact Manager\nartifacts + workspace"]
  end

  subgraph Execution["Execution Layer"]
    Router["Runtime Router\nhealth + selection + lease"]
    OH["OpenHands Adapter\ncurrent in-process"]
    DSH["DSH ACP Adapter\ntarget out-of-process"]
    Contract["Agent Execution Contract\nTaskSpec/Event/Status/Result"]
  end

  subgraph Model["Model Layer"]
    GW["Model Gateway\nprovider registry + routing"]
    Cost["CostGuard\nbudget + ledger + audit"]
    Retry["Retry / Rate Limit / Timeout"]
  end

  subgraph Tool["Tool Layer"]
    MCP["MCP Registry\nMcpManager"]
    Skill["Skills Adapter\nSkillIndex"]
    Plugin["Plugin Registry\nExtensionRegistry"]
    Perm["Permission Manager\nworkspace + tool grants"]
  end

  subgraph Data["Data Layer"]
    DB["Project Database\nSQLite v22"]
    Lit["Literature Store\nthesis_documents / collection"]
    Ev["Evidence Store\nevidence_* / claim_verifications"]
    Art["Artifact Storage\nfiles + SHA256"]
    Hist["Execution History\ntasks/runs/events/dag_*"]
  end

  Web --> Contracts
  Desktop --> Contracts
  Contracts --> Core
  Core --> Execution
  Core --> Tool
  Execution --> Contract
  Contract --> Router
  Router --> OH
  Router --> DSH
  Execution --> Model
  Model --> GW
  GW --> Cost
  GW --> Retry
  Tool --> MCP
  Tool --> Skill
  Tool --> Plugin
  Tool --> Perm
  Core --> Data
  Execution --> Hist
  DSH -. "events only" .-> Hist
  OH -. "events only" .-> Hist
```

**边界解释**：

- Core 只依赖 `Agent Execution Contract`，不 import `openhands` 或 DSH 内部包。
- DSH/OpenHands 只能通过事件与结果影响任务状态，不能直接写 Evidence/Project 表。
- Model Gateway 是领域层唯一模型入口；执行器内部的 LLM 调用必须经 RF 的 guard/audit 或把 usage 回传 RF 对账。
- Tool Layer 的授权在 RF 侧仍然有效；不能因为 DSH 有 sandbox 就跳过 RF 的 workspace/tool grant。

## 3. 模块职责

| 模块 | 职责 | 不负责 | 当前落点 |
|---|---|---|---|
| Project Manager | 项目生命周期、阶段、里程碑、知识库、日志、导入导出、快照 | 论文写作、证据核验 | `runtime/thesis/project_manager.py` |
| Research Workflow Engine | 10 阶段科研流水线、依赖、恢复、审批门 | 具体 Agent 执行 | `runtime/thesis/research_workflow.py` |
| Task / DAG Manager | DAG 校验、调度、重试、失败传播、任务状态 | LLM 调用 | `runtime/harness/dag_scheduler.py` |
| Evidence Graph | Claim/Evidence/Source/Locator/Citation/Verification | 文献抓取、PDF 解析 | `runtime/thesis/evidence_graph.py` |
| Literature Manager | 检索、导入、元数据、记录 | 真实性最终裁决 | `runtime/thesis/literature.py` |
| Citation Verifier | DOI/标题/作者/年份/期刊核验、六类 outcome | 论点语义判断 | `runtime/thesis/literature_verify.py` |
| Claim Verifier | 论点-证据语义/数值/范围/方向验证 | 论文修订 | `runtime/thesis/claim_verifier.py` |
| Thesis Workspace | 章节、文档、模板、导出、评论 | 证据图 | `runtime/thesis/service.py` |
| Quality Gate | 质量评分、审稿发现、风险 | 自动改论文 | `runtime/thesis/quality_evaluator.py`、`review_engine.py` |
| Artifact Manager | 产物登记、哈希、路径 | 对象存储 | `store.artifacts` + workspace |
| Runtime Router | 选择执行器、健康检查、熔断、任务租约 | 领域状态 | `DESIGN ONLY` |
| OpenHands Adapter | 当前执行循环、事件映射 | 项目状态权威 | `runtime/adapters/openhands/adapter.py` |
| DSH ACP Adapter | 通过 ACP 驱动 DSH session | 项目状态权威 | `DESIGN ONLY` |
| Model Gateway | provider registry、路由、凭据、成本、重试 | 科研语义 | `runtime/llm_provider.py`（薄实现） |
| Tool Layer | MCP/Skills/Plugin/权限 | 领域结果判定 | `runtime/mcp/`、`runtime/extensions/` |

## 4. 接口契约（目标）

### 4.1 Agent Execution Contract

```python
# runtime/harness/runtime_adapter.py  (DESIGN ONLY)
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping, Protocol, Sequence

@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    project_id: str
    task_type: str                 # literature | planning | writing | review | analysis
    prompt: str
    agent_id: str | None
    model_profile: str | None
    tool_grants: tuple[str, ...]
    sandbox: Mapping[str, Any]
    depends_on: tuple[str, ...]
    workspace: str
    expected_outputs: tuple[str, ...]
    meta: Mapping[str, Any]

@dataclass(frozen=True)
class RuntimeEvent:
    seq: int
    task_id: str
    kind: str                      # started | message | tool | usage | artifact | failed | finished
    payload: Mapping[str, Any]
    created_at: datetime

@dataclass(frozen=True)
class RuntimeStatus:
    task_id: str
    state: str                     # queued | running | waiting_approval | cancelling | completed | failed | cancelled
    runtime_session_id: str
    progress: float
    checkpoint: Mapping[str, Any]
    error: str | None
    updated_at: datetime

@dataclass(frozen=True)
class RuntimeHealth:
    available: bool
    runtime: str                   # openhands | dsh
    version: str
    modules: Mapping[str, bool]    # llm | tools | skills | mcp | session
    detail: str

class AgentRuntime(Protocol):
    def create_task(self, spec: TaskSpec) -> str: ...
    def execute_task(self, task_id: str, *, resume: bool = False) -> RuntimeStatus: ...
    def get_task_status(self, task_id: str) -> RuntimeStatus: ...
    def get_events(self, task_id: str, *, after_seq: int = 0, limit: int = 200) -> list[RuntimeEvent]: ...
    def cancel_task(self, task_id: str, *, reason: str = "") -> RuntimeStatus: ...
    def get_result(self, task_id: str) -> Mapping[str, Any]: ...
    def health_check(self) -> RuntimeHealth: ...
```

**不变量**：

- `create_task` 幂等；同一 `task_id` 不重复创建执行器 session。
- `execute_task` 只返回执行器状态；RF 的 `tasks/runs` 才是权威。
- `get_events(after_seq)` 单调递增；RF 落库时保留 `seq`。
- `cancel_task` 必须收敛；未收敛返回 `cancelling`，不能假装 `cancelled`。
- `get_result` 只返回产物引用和 usage，不返回密钥/隐私明文。
- 执行器不得直接写 `evidence_*`、`projects`、`thesis_*` 表。

### 4.2 Runtime Router

```python
# DESIGN ONLY
class RuntimeRouter:
    def register(self, name: str, runtime: AgentRuntime, *, priority: int) -> None: ...
    def health(self) -> dict[str, RuntimeHealth]: ...
    def select(self, spec: TaskSpec) -> tuple[str, AgentRuntime]: ...
    def execute(self, spec: TaskSpec) -> tuple[str, RuntimeStatus]: ...
    def failover(self, task_id: str, reason: str) -> RuntimeStatus: ...
```

选择规则（目标）：

1. 显式配置 `runtime.adapter = openhands | dsh` 优先。
2. 未显式配置时，按 `priority` 选择健康执行器；当前默认 OpenHands。
3. 健康检查失败/连续 N 次启动失败 → 熔断该执行器，降级到下一健康执行器。
4. 同一 `task_id` 只能有一个执行器租约（lease），防止双写。
5. 降级必须记录 `runtime.failover` 事件与原因，不能静默切换。

### 4.3 Model Gateway

```python
# DESIGN ONLY
class ModelGateway(Protocol):
    def list_providers(self) -> list[dict[str, Any]]: ...
    def resolve(self, *, provider: str | None, model: str, agent_id: str | None) -> Any: ...
    def stream(self, request: Mapping[str, Any], *, task_id: str, trace_id: str) -> Any: ...
    def estimate(self, request: Mapping[str, Any]) -> Any: ...
```

必须保留 RF 的 `CostGuard` / `RequestAuditor` 作为成本与审计权威；DSH `dsh-token-meter` 只能作为执行器侧遥测，最终以 RF 的 ledger 对账。

### 4.4 Document Parser

```python
# DESIGN ONLY
class DocumentParser(Protocol):
    def parse(self, path: str, *, source_id: str) -> Any: ...
    def page_text(self, document: Any, page_number: int) -> str: ...
    def locate(self, document: Any, needle: str) -> list[dict[str, Any]]: ...
```

要求：`page_number` 是物理页；`printed_page_number` 单独字段，未知时 `None`；OCR 必须标记 `extraction_method="ocr"`；解析失败保留 `error_state`。

### 4.5 Literature Source

```python
# DESIGN ONLY
class LiteratureSource(Protocol):
    name: str
    def search(self, query: str, *, limit: int = 10) -> list[Any]: ...
    def lookup_doi(self, doi: str) -> Any | None: ...
```

每个结果必须携带 `provenance`：source、query、retrieved_at、HTTP status、raw payload hash。网络不可达是 `SOURCE_UNAVAILABLE`，不是 `NOT_FOUND`。

## 5. 数据流：Claim → Evidence → Source → Locator

```mermaid
flowchart LR
  C["Claim\nclaim_id, text, project_id"] -->|supported_by\nsupport/refute/partial/uncertain| E["Evidence\nevidence_id, exact_text, hash"]
  E -->|extracted_from| S["Source\nsource_id, title, DOI, authors, year"]
  E -->|located_at| L["Locator\npage, printed_page, section, paragraph, table/figure"]
  C -->|cites| CIT["Citation\ncitation_id"]
  V["Verification\nverification_id, status, method"] -->|verifies| C
  V -->|verifies| E
  S --> DOI["DOI / URL"]
  L --> P["Page / Section / Paragraph"]
  DOI --> REG["Crossref / OpenAlex / S2"]
  REG --> PROV["Provenance\nretrieved_at, status, raw hash"]
```

**权威规则**：

- `Claim.support` 不能由模型自声明；必须来自 Evidence 关系 + 规则/人工验证。
- `Evidence.quote` / `exact_text` 与 hash 绑定；`normalized_text` 只用于匹配，不能替代原文。
- `Source.doi_verification` 与 `Evidence` 的验证状态分离；DOI 未核验不能产生 `verified`。
- `Locator` 缺失必须显式记录，不能把物理页冒充印刷页。
- `Verification` 是 append-only；新结论不覆盖旧记录。

## 6. 执行流程

```mermaid
sequenceDiagram
  participant UI as UI/API
  participant API as Sidecar
  participant Core as Project/DAG/Workflow
  participant Router as Runtime Router
  participant RT as OpenHands / DSH
  participant DB as SQLite Store
  participant Bus as Event Stream

  UI->>API: POST /v1/agents (prompt, projectId, expected outputs)
  API->>Core: validate project + create task/run
  Core->>DB: INSERT tasks/runs (queued)
  Core->>Router: TaskSpec
  Router->>Router: health_check + select runtime
  Router->>RT: create_task + execute_task
  RT-->>Router: events (started/message/tool/usage/artifact/finished)
  Router->>DB: append events (seq, trace_id)
  DB-->>Bus: stream /v1/stream
  RT-->>Router: result + usage
  Router->>DB: finalize run/task + artifacts
  Core->>DB: verify expected outputs + write scope
  Core-->>API: status/result
  API-->>UI: final state
```

当前实现与目标的差异：

- 当前 `AgentRunner.start` 直接创建 `OpenHandsRuntimeAdapter`（`agent_runner.py:351`），没有 Router。
- 当前事件已经持久化到 `events`，但没有统一的 `runtime_session_id`/`trace_id` 字段。
- 当前 DAG 节点通过 `AgentRunner` 执行；Router 接入后应保持 `DagScheduler` 接口不变。

## 7. 故障恢复流程

```mermaid
flowchart TD
  A["Task queued"] --> B{"Runtime health OK?"}
  B -- "yes" --> C["Execute on selected runtime"]
  B -- "no" --> D["Select next healthy runtime"]
  D --> E{"Any runtime?"}
  E -- "no" --> F["Fail task: RuntimeUnavailable"]
  E -- "yes" --> C
  C --> G{"Turn success?"}
  G -- "yes" --> H["Verify outputs + finalize"]
  G -- "no" --> I{"Retry budget left?"}
  I -- "yes" --> C
  I -- "no" --> J["Fail task; propagate DAG dependency"]
  H --> K["Persist artifacts/events/usage"]
  J --> L["Persist failure detail; release lease"]
  F --> L
```

恢复层级：

1. **Turn 级**：执行器内部重试（OpenHands `num_retries` / DSH `llm-retry`）。
2. **Task 级**：`AgentRunner`/`DagScheduler` 重试，受 `max_attempts`/预算约束。
3. **进程级**：`kill_tree`/DSH `session/cancel` 收敛，防止孤儿。
4. **Sidecar 崩溃**：`DagScheduler.reconcile_orphaned_runs` 标记中断；未来可从 RF checkpoint 恢复。
5. **数据库损坏**：`PRAGMA quick_check` 拒绝启动；`ReleaseService.restore(run_id)` 从已校验备份恢复。

## 8. DSH 不可用时能否继续使用 Native Runtime？

### 8.1 当前事实（静态验证）

**能，但原因是 DSH 根本没有接入，而不是有一个自动 fallback。**

证据：

- `runtime/harness/agent_runner.py:20` 只导入 `runtime.adapters.openhands.adapter`；`:232` 默认 `adapter_factory=OpenHandsRuntimeAdapter`。
- `rg` 在 `runtime/`、`tests/` 中未发现 `import dsh`、`from dsh`、`@deepseek-ai`。
- `runtime/harness/runtime_adapter.py` 不存在（`Test-Path` 为 `False`）。
- `python -m pytest tests/unit/test_rc5_harness_reliability.py -q` → 18/18 通过，不依赖 DSH。
- 149 项关键集成/单元测试通过，不依赖 DSH。

因此：**DSH 进程不可用不会阻塞当前产品路径**。但当前“Native”指的是 **OpenHands SDK 进程内执行**，不是 ResearchForge 完全自研的 Agent Loop；如果 OpenHands SDK 本身不可用，当前没有第二条执行路径。

### 8.2 目标 fallback 设计（DESIGN ONLY）

```mermaid
flowchart LR
  H["Health probe\n每 N 秒 / 启动时"] --> D{"DSH ACP healthy?"}
  D -- "yes" --> A["DSH ACP adapter\nout-of-process"]
  D -- "no" --> N["OpenHands adapter\nin-process"]
  A --> E["RF events + store"]
  N --> E
  E --> S["Task state authoritative\nin RF SQLite"]
```

验收场景：

1. 正常：DSH 健康，任务在 DSH 执行，事件落 RF。
2. DSH 不可用：Router 选择 OpenHands，任务仍完成，记录 `runtime.failover`。
3. DSH 执行中崩溃：租约释放，任务标记 `interrupted`，可按策略重派；不能双写。
4. DSH 恢复：新任务可回到 DSH；旧任务不自动重放，需显式 resume。
5. 两执行器同时可用：按配置/优先级选择，禁止同一 task 双执行。

### 8.3 需要补的证明

- 真实启动 DSH ACP、创建 session、prompt、cancel、resume 的端到端测试（当前 `NOT VERIFIED`）。
- DSH 进程 kill 后 Router 的自动降级测试。
- 事件映射 golden test（DSH `session/update` → `rf.task.event.v1`）。
- token/成本对账测试（DSH token meter vs RF CostGuard）。

## 9. 外部依赖边界

| 外部依赖 | 交互方式 | RF 保留的权威 | 失败处理 |
|---|---|---|---|
| OpenHands SDK | 进程内 Python import | task/run/event/evidence 数据 | 启动失败 → `AgentError`；无 fallback（当前） |
| DSH | ACP JSON-RPC stdio（目标） | 同上 | 健康失败 → Router 降级；session 丢失 → 重新 create |
| DeepSeek/其他模型 | HTTP via Model Gateway | 凭据、预算、审计、模型选择 | 401/429/5xx → 重试/降级/失败；不伪造结果 |
| Crossref/OpenAlex/S2 | HTTPS API | provenance、verification 状态 | 超时/限流 → `SOURCE_UNAVAILABLE` |
| Docling/GROBID | Python 库/本地服务 | page/locator/evidence | 解析失败 → 记录错误；不生成假页码 |
| Zotero | 本地/Web API（可选） | RF Source/Evidence | 不可用 → 可选连接器降级，不影响核心 |
| MCP servers | stdio/HTTP | tool grant/schema hash | 崩溃 → tool unavailable；不自动授权 |

## 10. 数据所有权与安全

1. **RF SQLite 是唯一项目/任务/证据权威**；DSH session JSONL、OpenHands conversation 只作执行器内部状态。
2. **凭据**：RF secret store/DPAPI 或环境变量；DSH 只接收运行所需的最小凭据；不得写入日志/事件。
3. **工作区**：每个项目在 `projects.root` 下；每个 Agent 使用私有子目录；DSH workspace 必须指向该目录。
4. **插件**：默认禁用；digest allow-list；不在审计/启动时自动安装。
5. **MCP**：RF 的 tool grant + schema hash 仍生效；DSH MCP 配置不能绕过 RF 授权。
6. **DSH 隔离**：独立 `DSH_HOME`/session 目录；不得读写 RF 数据库；退出时 flush/close。
7. **失败透明**：执行器错误、超时、限流、取消都要落事件；不得把失败包装成“完成”。

## 11. 数据库迁移立场

**当前不需要为 DSH 接入做数据库迁移。** v22 已能保存项目、任务、运行、事件、证据、成本、版本、备份。

如果未来产品化 DSH Adapter，建议只做**增量 v23**（先设计、后实施）：

```sql
-- 示意，不是本次执行
ALTER TABLE runs ADD COLUMN runtime TEXT NOT NULL DEFAULT 'openhands';
ALTER TABLE runs ADD COLUMN runtime_session_id TEXT NOT NULL DEFAULT '';
ALTER TABLE runs ADD COLUMN runtime_version TEXT NOT NULL DEFAULT '';
ALTER TABLE runs ADD COLUMN trace_id TEXT NOT NULL DEFAULT '';
ALTER TABLE runs ADD COLUMN checkpoint_ref TEXT NOT NULL DEFAULT '';
```

或者新增 `runtime_sessions` 表，避免污染 `runs`。无论哪种，都必须：

- 纯增量、可回滚；
- 旧行默认 `openhands`；
- 不把 DSH session 文件内容塞进核心表；
- 迁移前备份；
- 用真实旧库做兼容测试。

另建议单独评估 `thesis_projects.project_id` 到 `projects.project_id` 的外键/孤儿清理；这属于数据完整性修复，不应和 DSH 接入混在一起。

## 12. 可观测性

- **统一事件**：`rf.task.event.v1`；必须包含 `task_id`、`run_id`、`seq`、`at`、`type`、`payload`、`source`、`trace_id`。
- **执行器映射**：OpenHands/DSH 的 raw event 只作为 `raw_event_type/raw_event_id`，不直接暴露给 UI。
- **成本**：每次模型调用记录 provider/model/tokens/cost/request_id；DSH token meter 作为对账输入。
- **健康**：`RuntimeHealth` 暴露 runtime/version/modules/detail；sidecar `/v1/health` 汇总。
- **审计**：`audit` 表记录项目/任务/扩展/发布操作；不记录密钥。

## 13. 集成测试计划

| 测试 | 目标 | 通过标准 |
|---|---|---|
| Runtime contract | 两 adapter 共享 7 方法 | 同一用例集通过 |
| DSH ACP smoke | 真实 session/new/prompt/cancel/resume | 事件、usage、close 全部可见 |
| DSH down fallback | kill DSH 后任务仍完成 | Router 选择 OpenHands，记录 failover |
| Lease/双写 | 同一 task 不能双执行 | 第二个执行器被拒绝 |
| Event mapping | DSH update → RF event | golden payload 一致 |
| Cost reconciliation | DSH token vs RF ledger | 差异在阈值内或标记 |
| DB migration | v22 → v23（如实施） | 旧数据可读、新字段可写、回滚成功 |
| Regression | 现有 OpenHands 路径 | 149 项关键测试 + RC5 18/18 不回归 |

## 14. 结论

目标架构不是“把 ResearchForge 搬到 DSH”，而是**把执行器变成可替换的进程边界**：

- Core 继续拥有科研数据与验证权威；
- OpenHands 保持当前可用路径；
- DSH 通过 ACP 作为可选执行器接入；
- Model Gateway、CostGuard、Tool Layer 继续由 RF 控制；
- 数据库只做必要的增量扩展，不做权威迁移。

当前实现距离该目标的主要差距是 `AgentRuntime` 契约、Runtime Router、DSH ACP Adapter 和真实 ACP 测试；这些应作为下一阶段的第一优先级。

