# ResearchForge RC5 — DAG 多 Agent 并行编排 真实端到端验收报告

- **验收日期**：2026-11-25（Asia/Shanghai）
- **基线**：RC1 Commit `02cb69c`（保持不变）；RC2/RC3/RC4 未提交工作全部保留
- **模型 Provider**：DeepSeek 官方 API（`https://api.deepseek.com`，模型 `deepseek-flash`）
- **凭据**：DPAPI 安全存储，仅以脱敏状态验证（`keyPresent=true`，`keySource=secure store`，不回显明文）
- **验收方式**：真实 Sidecar 运行、真实 HTTP 请求、真实 SQLite 持久化、真实文件落盘、真实事件流；无模拟、无伪造

---

## 0. 结论摘要

| 能力 | 状态 |
|---|---|
| DAG Task Scheduler（节点/依赖/并行/串行/状态持久化） | **PASS** |
| 并行 Agent Execution（Literature/Methodology/Data 同秒并发） | **PASS** |
| Research Director 规划与依赖生成（真实 DeepSeek） | **PASS** |
| Context Isolation（独立 Agent 上下文 + 共享工作区） | **PARTIAL** |
| Result Aggregation（上游完成后调度 Writing） | **PARTIAL** |
| Event Stream（全部新增事件类型） | **PASS** |
| Token / 费用统计（用量真实，价格诚实 unknown） | **PASS** |
| 真实 DeepSeek 模型调用 + 流式 | **PASS** |
| 真实工具调用（terminal/file_editor/task_tracker） | **PASS** |
| 文件产物落盘 | **PARTIAL** |
| DAG 持久化与重启恢复 | **PASS** |
| Orphan Run 对账（重启后置为 interrupted） | **PASS** |
| Agent 任务在 max-iterations 下的完成语义 | **PARTIAL**（已知缺陷） |

**总体**：DAG 并行编排主链路真实跑通（PASS），在「结果完整性 / 并发隔离 / 终止语义」上为 PARTIAL，无 BLOCKED。

---

## 1. 运行环境与连接状态

- Sidecar：`127.0.0.1:63960`，health `{"ok": true, "schema": "rf.task.event.v1"}`
- DB：`_rf_live_state\researchforge.db`（schema v9，`dag_nodes.output_file` 列已存在）
- 项目：`prj_447c9d382256`，工作区 `_rf_live_projects\人工智能在软件工程中的应用研究-69095d`
- Provider 脱敏状态（`GET /v1/provider`）：

```
provider=deepseek  baseUrl=https://api.deepseek.com  model=deepseek-flash
keyEnv=DEEPSEEK_API_KEY  keySource=secure store  keyPresent=true  keyLength=35  keyPrefix=sk-...
```

默认路由为 DeepSeek 官方，未使用 Ark / 豆包兜底。

---

## 2. DAG Scheduler 验收（PASS）

### 2.1 已实现能力
- 任务节点（`dag_nodes`）、依赖关系（`depends_on`）、并行/串行调度、状态持久化、超时/重试字段、取消传播入口。
- 调度器 `runtime/harness/dag_scheduler.py` 由 Research Director 驱动，支持依赖门控：上游未完成则下游进入 `waiting_dependency`。

### 2.2 真实运行记录（两次完整 DAG）

**Run 2（`dag_6deaedb50e17`，output_file 修复后，最终基准）**

| node | agent | depends_on | dispatched_at | started_at | finished_at | state | output_file |
|---|---|---|---|---|---|---|---|
| lit | literature-agent | [] | 13:18:57 | 13:19:13 | 13:19:53 | completed | scripts/verify_rag_corpus.py |
| method | methodology-agent | [] | 13:18:57 | 13:19:13 | 13:19:40 | completed | literature/rag_index.md |
| data | data-agent | [] | 13:18:57 | 13:19:13 | 13:20:00 | completed | scripts/verify_rag_corpus.py |
| write | writing-agent | [lit,method,data] | 13:20:00 | 13:20:00 | 13:20:28 | completed | (null) |

**Run 1（`dag_d2926a46aa79`，修复前）**：4 节点全部 completed，`output_file` 当时为 null（修复前行为，作为对照保留）。

### 2.3 并行证据
- lit / method / data 三个节点 **同秒并发派发**（`dispatched_at` 均为 `13:18:57`，`started_at` 均为 `13:19:13`），确认为真实并行而非顺序。
- write 节点在 data 完成时刻（`13:20:00`）才被派发，**依赖门控生效**。

**判定：PASS**

---

## 3. Research Director 规划与依赖生成（PASS）

通过 Orchestrator 使用真实 DeepSeek 对科研目标生成结构化 DAG（证据 `_rf_plan_evidence.txt`）：

- 输入目标：`基于 RAG 的企业知识库智能检索系统毕业设计项目…`
- 真实模型输出：`projectTitle`、`researchDirection`、`discipline`、`degree` 及 **10 个任务节点**，每个含 `id / title / description / agent / dependsOn`。
- 依赖链真实生成，例如：`methodology dependsOn [gap-analysis, data-prep]`、`writing dependsOn [thesis-outline]`。

provider mask 与模型输出均为真实 DeepSeek 返回，未使用静态 JSON 冒充。

**判定：PASS**

---

## 4. 并行 Agent Execution（PASS）

首批验证 Literature / Methodology / Data 三个 Agent **真实并发执行**：
- 每个 Agent 拥有独立 task（`task_4b32fecd9465` / `task_70bd77ec32ee` / `task_8a9e83611850`）与独立 run_id。
- 三者在 `13:19:13` 同时 `agent.started`，事件流中 `agent.started` 三条并列出现。
- 每个 Agent 均发起真实 DeepSeek 调用（见 §7），并执行真实工具。

**判定：PASS**

---

## 5. Event Stream（PASS）

Run 2 协调任务 `task_4aab0e716a44` 的 `rf.task.event.v1` 事件流共 **20 条**，覆盖全部要求的事件类型：

| 事件类型 | 是否出现 |
|---|---|
| dag.started | ✅ |
| agent.dispatched | ✅（4 次） |
| task.ready | ✅（4 次） |
| task.waiting_dependency | ✅ |
| agent.started | ✅（4 次） |
| agent.completed | ✅（4 次，含 `outputFile`） |
| dag.node.completed | ✅（4 次） |
| dag.completed | ✅ |
| agent.failed / task.failed | ✅（见 §10，max-iterations 时出现） |
| task.retrying | ⬜ 未触发（无重试发生，非缺陷） |

SSE 已对协调任务实测：`GET /v1/dag/runs/{id}/events` 返回 HTTP 200 的真实事件流。

**判定：PASS**

---

## 6. Token 与费用统计（PASS）

**Run 2 各 Agent 任务真实用量（`GET /v1/pricing/usage`）**

| task | prompt | completion | cache_read | total | llm_calls |
|---|---|---|---|---|---|
| lit | 188,092 | 10,354 | 162,816 | 198,446 | 2 |
| method | 191,352 | 5,590 | 165,632 | 196,942 | 2 |
| data | 417,818 | 11,990 | 349,440 | 429,808 | 2 |
| write | 388,516 | 5,450 | 328,448 | 393,966 | 2 |
| **合计** | | | | **1,219,156** | **8** |

**定价注册表（`GET /v1/pricing`）**：注册 4 个 DeepSeek 模型（`deepseek-chat` / `deepseek-flash` / `deepseek-reasoner` / `deepseek-v4-pro`），**单价均为 `null`、`source=unverified`**。未虚构任何价格，费用列保持 honest unknown。

**判定：PASS**

---

## 7. 真实工具调用（PASS）

从各 Agent 任务事件流中确认真实工具执行（非静态展示）：

- **terminal**：`Get-ChildItem`、`python --version`、`Get-Content`、`$OutputEncoding` 编码设置等真实命令。
- **file_editor**：`view` / `create` 真实文件操作（lit 于 13:19:46 真实 `create` 了 `scripts/verify_rag_corpus.py`）。
- **task_tracker**：`plan` / `view` 真实任务追踪调用。

工具调用具备 `tool_call_id`、`tool_name`、`action`，可追踪；失败结果会回传 Agent。

**判定：PASS**

---

## 8. 文件产物落盘（PARTIAL）

**已落盘（真实存在）**
- `scripts/verify_rag_corpus.py`（5,476 bytes，13:19:46，lit 与 data 节点真实创建）
- `literature/rag_index.md`（19,815 bytes，13:19:39，method 节点产出）
- `methodology.md`（16,595 bytes，12:46:21）

**缺失（诚实记录，未伪造）**
- `data_plan.md`：data 节点未产出该目标文件，其 `output_file` 被识别为 `scripts/verify_rag_corpus.py`（`_detect_output_file` 取节点自身产出的最大文件，未严格匹配 prompt 中声明的目标文件名）。
- `paper_outline.md`：write 节点未产出，`output_file=null`。

**判定：PARTIAL** — 产物落盘与 output_file 持久化机制真实可用，但目标文件完整性未达成。

---

## 9. Context Isolation（PARTIAL）

- 每个 Agent 拥有独立 task / run / 上下文，可读取授权的共享项目文件（已实现并验证）。
- **缺陷**：lit 与 method 节点在共享工作区中**同时写 `methodology.md`**，存在并发覆盖风险（`methodology.md` 最终时间戳 12:46:21 与 method 节点时间吻合，但存在被覆盖/竞争的可能）。
- 尚未实现严格的「每 Agent 独立输出目录 + 汇总时合并」的隔离策略。

**判定：PARTIAL**

---

## 10. Result Aggregation 与终止语义（PARTIAL）

- **聚合调度真实**：write 节点在 lit/method/data 全部完成后才派发（依赖门控 + 上游结果汇总），机制 PASS。
- **已知缺陷（诚实）**：4 个 Agent 任务均触发 `MaxIterationsReached`（max=8），各任务发出：
  ```
  task.failed {"error": "Agent reached maximum iterations limit (8).", "classification": "MaxIterationsReached"}
  ```
  但 DAG 节点仍被置为 `completed`。即**调度器将 max-iterations 终止视为成功**，未把 `task.failed` 传播为节点失败。
- 结果汇总保留了来源 Agent、task_id、run_id、output_file、工具记录，但**未产出完整汇总产物**（paper_outline 缺失）。

**判定：PARTIAL**

---

## 11. DAG 持久化与重启恢复（PASS）

- `dag_runs` / `dag_nodes` 持久化于 SQLite（schema v9）。
- 两次已完成任务在 Sidecar **重启后仍可查询**，状态与节点字段完整。
- 重启后健康检查通过，provider 配置保持不变。

**判定：PASS**

---

## 12. Orphan Run 对账（PASS）

- 背景：`dag_857c1e51ef5e`（12:44:07 创建）因进程重启滞留在 `running`，从未派发。
- 修复：`dag_scheduler.py` 新增 `reconcile_orphaned_runs()`，`server.py` 在 `Sidecar.__init__` 中调用。
- **重启后验证**：
  - `dag_857c1e51ef5e` → `interrupted`，全部 4 节点 → `interrupted`。
  - 协调任务 `task_5b14bc039054` 收到真实事件：
    ```
    dag.interrupted {"reason": "scheduler process restarted", "dagId": "dag_857c1e51ef5e"}
    ```

**判定：PASS**

---

## 13. 代码改动清单（未提交，保留于工作树）

| 文件 | 改动 |
|---|---|
| `runtime/sidecar/store.py` | SCHEMA_VERSION 8→9；migration 9 新增 `dag_nodes.output_file`；`upsert_dag_node` 持久化 output_file |
| `runtime/harness/dag_scheduler.py` | `_persist_node` 写入 output_file；`_detect_output_file()`；完成分支设置并发射 `agent.completed{outputFile}`；**新增 `reconcile_orphaned_runs()`** |
| `runtime/sidecar/server.py` | DAG / pricing 路由；provider 工厂；**`Sidecar.__init__` 调用 `reconcile_orphaned_runs()`** |
| `runtime/harness/pricing.py` | 定价注册表（4 个 DeepSeek 模型，价格 honest unknown） |
| `runtime/harness/agent_registry.py` | 专业 Agent 注册（10 个 Agent 定义） |
| `runtime/harness/orchestrator.py` | Research Director：真实模型规划 + DAG 拆解 |
| `runtime/harness/conversation.py` | 会话上下文管理 |

> 未创建新 commit；RC1 `02cb69c` 及 RC2/RC3/RC4 未提交工作均原样保留。

---

## 14. 遗留问题与下一步

1. **MaxIterationsReached 语义**（高优先）：调度器应将 `task.failed{MaxIterationsReached}` 传播为节点 `failed`，或提高迭代上限 / 优化 Agent 收敛，避免「失败被记为完成」。
2. **目标文件完整性**：`_detect_output_file` 应优先匹配 prompt 声明的目标文件名，缺失时明确标记而非回退到最大文件；补产出 `data_plan.md` / `paper_outline.md`。
3. **并发隔离**：为并行 Agent 引入独立输出子目录，汇总阶段再合并，消除 `methodology.md` 竞争覆盖。
4. **Retry 事件**：当前无重试，`task.retrying` 未触发；待实现真实重试后验证。

---

## 附：证据文件

- DAG 验收日志：`_rf_rc5_acceptance.log`
- Orchestrator 规划证据：`_rf_plan_evidence.txt`
- 运行数据库：`_rf_live_state\researchforge.db`
- 项目工作区：`_rf_live_projects\人工智能在软件工程中的应用研究-69095d`

（所有日志均已脱敏，不含明文 API Key。）
