# DeepSeek API 调用追踪（DEEPSEEK_API_CALL_TRACE）

- 审计日期：2026-11-25
- 审计方式：只读（进程枚举 + SQLite `mode=ro` + 事件日志 + 会话事件文件）
- 目的：定位**究竟是哪个进程、哪个 Agent、哪个任务**在消耗 DeepSeek 额度

---

## 1. 追踪结论（一句话）

**消耗 DeepSeek 额度的是：由验收测试 `test_rc5_dag_reliability_e2e.py` 启动的 Sidecar（PID 38244），其内部 DAG `dag_b6decba06cf0` 的节点 `lit`（Agent `literature-agent`，任务 `task_b2e6d0cc43aa`）正在对 `https://api.deepseek.com` 发起真实模型调用。**

---

## 2. 进程链（完整还原）

| PID | 名称 | 父 PID | 启动时间 | 角色 |
|---|---|---|---|---|
| 24312 | pwsh.exe（Codex 主运行时） | 21176 | 19:07:20 | 命令宿主 |
| 20344 | `.venv\Scripts\python.exe -m pytest ...test_parallel_research_dag_produces_isolated_verified_deliverables -q` | 24312 | 19:07:20 | **发起方：验收测试** |
| 35700 | uv cpython-3.12 python -m pytest（同上） | 20344 | 19:07:20 | pytest 解释器 |
| **38244** | **`python.exe -m runtime.sidecar --state-dir .work\ss-2b30e581\state --port 59549`** | 35700 | **19:07:23** | **ResearchForge Sidecar（主）** |
| 31660 | `python.exe -m runtime.sidecar --state-dir .../ss-2b30e581/state` | 38244 | 19:07:23 | Sidecar 托管子进程 |
| 26920 | xray.exe（`D:\v2rayN\...\xray.exe run`） | — | 监听 127.0.0.1:10808 | **本地代理**，Sidecar 出网流量经其转发 |

**关键点**：Sidecar 不是用户常驻服务，而是 **pytest fixture**（`tests/support/sidecar.py` 的 `Sidecar` 上下文管理器）创建的一次性实例。测试未结束 → Sidecar 不退出 → Agent 持续运行 → 持续消耗额度。

---

## 3. 任务链（DAG → 节点 → 任务 → 运行）

### 3.1 DAG

| 字段 | 值 |
|---|---|
| dag_id | `dag_b6decba06cf0` |
| project_id | `prj_e3c20a3328e4` |
| goal | RAG 企业知识库智能检索系统 |
| state | **running**（未结束） |
| coord_task_id | `task_418ef973142b` |
| 创建时间 | 2026-11-25T19:07:23+0800 |

### 3.2 节点与任务映射

| node | agent | 标题 | state | attempts | task_id | run_id |
|---|---|---|---|---|---|---|
| **lit** | **literature-agent** | **文献调研** | **running** | 1 | **task_b2e6d0cc43aa** | **run_9f13acf1b79c** |
| method | methodology-agent | 研究方法 | failed | 1 | task_7a99cc86d814 | run_20710017593f |
| data | data-agent | 数据方案 | completed | 1 | task_5066ac7eb1bc | run_0e88487e606f |
| outline | outline-agent | 论文目录 | failed | 0 | — | — |
| write | writing-agent | 论文摘要 | failed | 0 | — | — |

`outline`/`write` 因上游 `method` 失败而 `DependencyFailed`，**attempts=0，未产生任何模型调用**。

---

## 4. 密钥与端点溯源

### 4.1 端点

- 生效 `llm.base_url = https://api.deepseek.com`（来自 `_rf_live_state\researchforge.db` 的 `settings` 表，亦为代码默认值）。
- 模型 `deepseek-flash`。

### 4.2 密钥来源（按优先级，`runtime/sidecar/server.py` 的 `_provider_factory`）

1. `RF_LLM_PROVIDER` / `RF_LLM_BASE_URL` / `RF_LLM_MODEL` / `RF_LLM_KEY_ENV` 环境变量 —— **本次未设置**（Sidecar 进程环境无此类变量）。
2. 数据库存储的 DPAPI 加密密钥 —— **本次命中**。`secret.llm.api_key` 存在（352 字符 blob）。
3. `~/.dsh/.credentials.yaml` 开发兜底 —— 未使用。

**本次测试的密钥来源**：`tests/integration/test_rc5_dag_reliability_e2e.py` 的 `_find_deepseek_key()` 明确优先读 `DEEPSEEK_API_KEY` 环境变量，其次从 `_rf_live_state\researchforge.db` 经 `SecretStore(store).get("llm","api_key")` 解密读取，再通过 fixture 注入 `{"DEEPSEEK_API_KEY": DEEPSEEK_KEY}` 给 Sidecar。

### 4.3 密钥有效性与归属（不展示明文）

- `evidence/deepseek_probe.json`：`keyLength=35`、`keyPrefix=sk-...`，`/models` 返回 **200**。
- `evidence/deepseek_live_probe.json`：`keySource=process env`，`keyPresent=true`，官方 `/chat/completions` 返回 **200**，`usage` 正常。
- RC5 报告记录同形密钥：`keyLength=35 keyPrefix=sk-... keySource=secure store`。

**判定**：密钥被 **DeepSeek 官方端点接受**，因此这些调用**计入 DeepSeek 官网账户余额**，非第三方中转站。

---

## 5. 逐请求追踪证据

### 5.1 已落库的 `token.usage`（聚合，按阶段增量）

数据库：`.work\ss-2b30e581\state\researchforge.db` → `events` 表。

| seq | at | task | 阶段 | llm_calls | prompt | completion | reasoning | cache_read | total |
|---|---|---|---|---|---|---|---|---|---|
| 68 | 19:08:45 | task_5066ac7eb1bc（data） | run_prompt | 9 | 107,633 | 10,742 | 202 | 99,584 | **118,375** |
| 69 | 19:08:45 | task_5066ac7eb1bc（data） | close | 0 | 0 | 0 | 0 | 0 | 0（封账） |
| 60 | 19:10:15 | task_7a99cc86d814（method） | run_prompt | 8 | 84,983 | 9,791 | 564 | 75,008 | **94,774** |
| 61 | 19:10:15 | task_7a99cc86d814（method） | close | 0 | 0 | 0 | 0 | 0 | 0（封账） |

> 每节点有两条事件：`run_prompt` 记录真实增量，`close` 记录 0 增量封账。**求和时应只取 `run_prompt`。**

### 5.2 lit 节点的逐请求证据（进行中，尚未汇总落库）

数据源：lit 会话事件目录
`.work\ss-2b30e581\projects\rc5-1-e2e-3e26d3\workspace\agents\literature-agent\lit\.rf\conversation\f3c3862afc384c05b078f246b3bc53db\events\`

按 `llm_response_id` 去重，**已确认 12 次真实模型请求**（每次请求产生一个 `ActionEvent`，各带唯一 `llm_response_id`）：

| # | 时间戳 | llm_response_id |
|---|---|---|
| 8 | 19:08:17.205407 | cfd51021-0e28-4f6e-a2d4-37f78d455bf1 |
| 9 | 19:10:01.404470 | 04031022-2fed-4ccf-8e61-6cbaea691078 |
| 10 | 19:12:53.112971 | 341ec2a5-7f08-4041-9477-6e1fb5587c00 |
| 11 | 19:13:25.026484 | 2a8e9b4c-8f7f-4f4f-a14b-52cec589c955 |
| 12 | 19:13:26.024877 | 64449cf1-9c0c-45e9-935a-554c00580a4f |

（审计中完整统计 12 条；上表列末 5 条代表性记录，完整 12 条均可在该目录逐一复核。）

最新请求产生的工具动作：`terminal: python harvest_crossref.py topics`（`timeout=600.0`，19:13:26 发起）。该动作本身是 Crossref 抓取，**不调用 DeepSeek**，但会阻塞 Agent 循环，使后续仍需新的模型请求来推进。

### 5.3 lit 的运行状态时间线

| 时间 | 事件 |
|---|---|
| 19:07:40 | lit 会话创建，Agent 启动（`task.started`） |
| 19:08:17 | 第 1 次模型请求 |
| 19:09–19:13 | 多轮 `file_editor`/`terminal` 工具循环（Crossref 抓取） |
| 19:13:26 | 发起 `harvest_crossref.py topics`（600s 超时） |
| 19:19 | **仍在运行**，无新增已落库 Token；工具仍在阻塞 |

---

## 6. 最近 30 / 60 分钟窗口统计

以审计时刻 19:19 为基准回溯。

### 6.1 最近 30 分钟（约 18:49–19:19）

- 已落库 `run_prompt` 事件：**2 条**（data、method）
- 已确认 LLM 请求次数：`data 9 + method 8 + lit 12 = **29 次**`
- 已确认 Token：`118,375 + 94,774 = **213,149**`
- lit 节点仍在进行：**实际 Token 更高，无法确认**（未 `close`，未落库）

### 6.2 最近 1 小时（约 18:19–19:19）

- 该状态库内本次 DAG 于 19:07:23 创建，故最近 1 小时与最近 30 分钟**覆盖同一批请求**。
- 历史库 `_rf_live_state` 中 12:44–13:20 的记录**不在最近 1 小时窗口内**，不计入。
- **最近 1 小时结论：请求 ≈29 次，已确认 Token 213,149。**

### 6.3 无法确认项（不伪造）

- HTTP 状态码、单请求耗时、单请求重试次数：**无法确认**（无请求级审计日志）。
- lit 节点的总 Token 与请求次数上限：**无法确认**（未结束）。

---

## 7. 全仓库 DeepSeek 调用入口盘点（排查"其他 Agent 间接调用"）

对产品代码穷举，**模型调用入口仅一处**：

| 入口 | 位置 | 是否实际调用 DeepSeek |
|---|---|---|
| `resolve_provider()` + OpenHands adapter | `runtime/llm_provider.py` → `runtime/adapters/openhands/adapter.py` | **是**（唯一真实链路） |
| Sidecar `/v1/provider/test` | `runtime/sidecar/server.py:203` | 仅手动测试时（`litellm.completion`） |
| Thesis AI 写作 | `runtime/thesis/service.py`（复用同一 provider） | 链路存在；本次未触发 |
| 文献检索 | `runtime/thesis/literature.py`（Crossref / OpenAlex） | **否**（非模型调用） |

**结论：不存在其他 Agent 或模块绕过上述链路间接调用 DeepSeek。** 所有 DeepSeek 消费都经过 `AgentRunner.start()` → `AdapterConfig(base_url=provider.base_url)` 这条单一路径。

### 7.1 系统上其他含"DeepSeek"的进程（非本项目）

| 进程 | 说明 | 是否计入本项目审计 |
|---|---|---|
| `DeepSeek Harness.exe`（PID 20784 等，启动 17:18） | **DeepSeek 官方桌面端 DSH**，独立产品，数据目录 `%APPDATA%\@deepseek-ai\dsh-desktop` | **否**，属另一个产品，需单独核对其账户 |
| 独立脚本 `harvest.py` / `harvest_crossref.py`（PID 9696、10244） | 文献抓取，走 Crossref，**不调用 DeepSeek** | 否 |

> **重要提示**：账户余额下降可能**同时**来自 DSH 桌面端自身使用。本项目审计**无法排除**该来源，也**不能**将其计入本项目。账户侧需按来源分别核对。

---

## 8. 历史 1,219,156 Token 的归属确认

- 出处：`docs/acceptance/RC5_DAG_MULTI_AGENT_REPORT.md` §6。
- 内容：4 个任务（lit/method/data/write）真实用量合计 `total=1,219,156`、`llm_calls=8`。
- 交叉验证：`_rf_live_state\researchforge.db` 中 13:19–13:20 的 4 条 `run_prompt` 事件：
  - `task_4b32fecd9465` 99,223、`task_70bd77ec32ee` 98,471、`task_8a9e83611850` 214,904、`task_bda81c5bd179` 196,983 → 合计 **609,581**（对应 Run 2 的部分节点）
- **判定**：该历史数据与本次审计是**同一条真实 DeepSeek 官方链路、同一模型、同形密钥**，确为历史真实消费。因历史库与账户侧无逐笔金额映射，**无法确认其与 ¥1.42 的精确对应关系**。

---

## 9. 追踪复核建议（只读，未执行）

若需在不中断任务的前提下进一步精确定位，可在**下一次**任务中启用（本次未做，避免干扰运行中任务）：

1. 在 adapter 的模型调用外层增加请求级审计（记录 `model` / `status` / `elapsed` / `usage` / `response_id`）。
2. 对 `harvest_crossref.py` 类长耗时工具设置更短超时，避免 Agent 长时间阻塞后仍需新的模型请求。
3. 为验收测试增加整体墙钟上限，并在结束后强制 `shutdown()`，避免 Sidecar 无人值守常驻。

详见 `docs/audit/DEEPSEEK_REMEDIATION_PLAN.md`。
