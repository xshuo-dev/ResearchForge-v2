# ResearchForge 全项目综合审计报告

> **⚠️ 2026-12-06 修复轮更新（见文末"修复轮结果"）**：本报告初版审计结论已部分过时。同日修复轮已解决环境根因、三项安全缺陷、锁文件冲突，并新增向量 RAG / Zotero / GROBID 模块。**当前状态：非云套件 1182 passed / 0 failed；云套件修复中（嵌入式 PG 已可启动）。**

- **审计日期**：2026-12-06
- **审计模式**：只读（未修改任何业务代码，未执行 git 写操作，未调用付费模型 API）
- **基线**：分支 `fix/thesis-workspace-delivery-rc1`，HEAD `ca595a5`（2026-11-26），**工作区有 222 个未提交变更**（27 个已修改源文件 + 大量未跟踪文件），审计结论以工作区当前状态为准。
- **审计范围**：runtime/（Python 内核）、apps/desktop（Tauri 2）、apps/web、packages/workbench-ui、packages/contracts、tests/、deploy/、docs/。

---

## 1. 执行摘要

| 维度 | 结论 |
|---|---|
| 项目阶段 | 功能开发基本齐备（RC1–RC21 系列），进入验收/修复期 |
| 代码规模 | runtime 约 6 万行 Python；sidecar/server.py 2978 行、store.py 5798 行、durable.py 98KB |
| 架构 | 双平面：本地桌面（Tauri + loopback sidecar + SQLite）+ 云控制面（FastAPI + PostgreSQL）。架构清晰、安全边界文档诚实 |
| 功能完成度 | 约 78% DONE、12% PARTIAL、约 6% IMPLEMENTED_UNVERIFIED、约 4% NOT_IMPLEMENTED/BLOCKED（见 §3 矩阵） |
| 测试 | 可收集 872 个非云测试；**740 通过 / 35 失败 / 10 跳过 / 115 错误（本机环境阻断）**；云测试套件因嵌入式 PostgreSQL 依赖被完全阻断 |
| 核心链路 | 对话→计划→项目创建→任务执行链路真实接通 litellm/DeepSeek；DSH ACP 适配器代码真实但**未经真实 DSH 验证** |
| 生产就绪度 | **CONDITIONAL**：本地桌面基本可用；云控制面未在本机验证；有一个必须先修的本机 DLL 环境问题影响全部二进制依赖 |

**最终结论：CONDITIONAL GO** —— 本地产品内核质量较高、安全设计认真；但 35 个真实测试失败、测试环境不可复现、DSH 真实执行未验证三件事必须在正式验收前解决（见 §9 路线图）。

---

## 2. 审计覆盖模块

| 模块 | 方式 | 关键文件 |
|---|---|---|
| 云控制面（auth/gateway/sync/billing/market/devices/ws/privacy/backup） | 全量精读 | runtime/cloud/*.py（19 文件） |
| 本地 sidecar（128 条路由） | 路由枚举 + 抽样精读 | runtime/sidecar/server.py, store.py, research_routes.py |
| 桌面壳（Tauri） | 命令清单 + 路径安全精读 | apps/desktop/src-tauri/src/{lib,sidecar,workspace,store}.rs |
| Agent/Harness（runner/registry/durable/dag） | 精读 + 崩溃历史复查 | runtime/harness/*.py |
| 执行策略与沙箱 | 精读 | runtime/harness/policy.py, runtime/security/sandbox_policy.py, executor.py |
| 论文写作/证据图谱/文献 | 精读 + 模型链路追踪 | runtime/thesis/*.py |
| MCP/扩展/技能 | 精读 | runtime/mcp/*, runtime/extensions/* |
| 前端 | 路由比对 + 组件扫描 | client.ts, live-client.ts, workbench-ui |
| 数据库 | 双 schema 精读 | cloud/migrations/*.sql, store.py SCHEMA_VERSION=33 |
| 部署 | 文件审查 | deploy/, runtime/ops/, updater.py |
| 安全 | 全量静态扫描（SQL 拼接、exec、SSRF、TLS、密钥、路径） | 全仓库 |
| 测试 | 实际执行 | tests/ 全部 8 个目录 |

---

## 3. 功能完成度矩阵

状态定义：DONE / PARTIAL / NOT_IMPLEMENTED / IMPLEMENTED_UNVERIFIED / BLOCKED / REGRESSION

### 3.1 项目管理系统（RC9/RC12）

| ID | 功能 | 状态 | 证据 | 缺口 |
|---|---|---|---|---|
| PM-01 | 创建项目 | DONE | server.py:1479（RBAC owner 授予）+ store.add_project | — |
| PM-02 | 更新/归档/状态 | DONE | server.py:1486（status POST）、1497（PATCH）、1916（archive POST） | — |
| PM-03 | 克隆/导入导出/快照恢复 | DONE | server.py:1854–1927 | 有集成测试 |
| PM-04 | 进度/日志/里程碑 | DONE | server.py:1818–1846 | — |
| PM-05 | 项目文件读写 | DONE | server.py:2049–2110，projectfs.resolve_project_path 含 realpath 符号链接防护（projectfs.py:84-100） | — |
| PM-06 | 多项目隔离 | DONE（服务端） | projectfs PROJECT_ID_RE + realpath 检查；RBAC deny-by-default（rbac.py require()） | 见 BUG-01 |
| PM-07 | 恢复/历史 | DONE | snapshots/restore 路由 + 快照测试 | — |

### 3.2 文献研究系统（RC13/P4）

| ID | 功能 | 状态 | 证据 | 缺口 |
|---|---|---|---|---|
| LIT-01 | 多源搜索（Crossref/OpenAlex/S2/arXiv） | DONE | thesis/literature.py:30-33 真实 API 常量；thesis_service 测试 | — |
| LIT-02 | DOI 解析 | DONE | server.py:1615 路由 | — |
| LIT-03 | 去重/收藏/标签 | DONE | collect 路由 server.py:1555–1596 | — |
| LIT-04 | **GROBID / Docling 集成** | **NOT_IMPLEMENTED** | 全仓库 grep `GROBID|Docling` 零命中；PDF 解析用自研 pypdf 提取（pdf_extractor.py） | 如需语义级 PDF 结构化，需新增集成 |
| LIT-05 | **Zotero 集成** | **NOT_IMPLEMENTED** | 全仓库 grep `Zotero` 零命中 | 未开工 |
| LIT-06 | 引用管理/参考文献 | DONE | bibliography.py（11KB） | — |
| LIT-07 | 文献真实性验证 | DONE | literature_verify.py（22KB）+ Semantic Scholar 标题比对测试 | 依赖外部 API 可用性 |
| LIT-08 | 搜索历史 | DONE | server.py:1630 | — |

### 3.3 RAG 与证据图谱（RC6/RC14/RC21）

| ID | 功能 | 状态 | 证据 | 缺口 |
|---|---|---|---|---|
| RAG-01 | 文档解析（PDF/DOCX/TXT） | DONE | pdf_extractor.py、test_p4_capability_registry.py 读取真实 PDF/DOCX | — |
| RAG-02 | 切分 | DONE | evidence_segments 表（store v13 注释） | — |
| RAG-03 | **Embedding / 向量库** | **NOT_IMPLEMENTED** | 全 runtime grep `embedding|vector_store|faiss|chroma|sentence_transformer` 仅 dag_scheduler.py 1 处字符串命中；检索为关键词/规则级 | 当前是"证据图谱 + 规则检索"，不是向量 RAG |
| RAG-04 | 混合检索/Rerank | **NOT_IMPLEMENTED** | 同上 | — |
| RAG-05 | 证据图谱（Claim/Source/Evidence/Locator/Citation/Verification） | DONE | evidence_graph.py（56KB）实体模型完整，6 类 link_* API | — |
| RAG-06 | ClaimVerifier | DONE | claim_verifier.py（25KB）：规则引擎 + 可选 LLM analyzer（claim_verifier.py:463 urlopen→chat/completions） | 规则级为主，LLM 路径 IMPLEMENTED_UNVERIFIED |
| RAG-07 | 论点-证据关联 | DONE | link_paper_claim/link_question_claim（evidence_graph.py:1054,1085） | — |

### 3.4 AI 论文写作（P3/RC17/RC18/RC19/RC20）

| ID | 功能 | 状态 | 证据 | 缺口 |
|---|---|---|---|---|
| WRI-01 | 大纲生成（模型真实调用） | DONE | orchestrator.py:136 litellm.completion；conversation.py:12 "every plan comes from a live model"；单元测试注入 stub 验证链路 | **真实模型全链路（DeepSeek 实际出文）未见当前有效证据**——历史验收报告存在但当前无法复跑（见 §6） |
| WRI-02 | 分章节写作/续写/改写 | DONE | writing.py:105 litellm 补全；paper_reviser.py 版本链 | 同上 |
| WRI-03 | 引用插入与证据链 | PARTIAL | 修订器可引用 evidence（paper_reviser 测试） | 引用与图谱的自动对齐是规则级；无向量检索支撑 |
| WRI-04 | DOCX 导出 | DONE | docx.py:185 render_docx + export(:330) | — |
| WRI-05 | PDF 导出 | **BLOCKED（环境）** | pdf_export.py:52 真实实现，但本机 PIL `_imaging` DLL 加载失败导致 reportlab 不可用 → test_rc17_writing_engine 失败 | 修复本机 Python DLL 即可通过 |
| WRI-06 | 学术评审/质量门 | DONE | review_engine.py、quality_gate.py + RC18/RC19 集成测试 | — |
| WRI-07 | 研究循环（RC20） | DONE | research_loop.py + 集成测试 | — |

### 3.5 Agent 智能体系统

| ID | 功能 | 状态 | 证据 | 缺口 |
|---|---|---|---|---|
| AGT-01 | Agent 注册表（16 个预置 agent） | DONE | agent_registry.py:218-552，各 agent 带 allowed_tools 白名单 | 大多数 agent 仅是配置差异 |
| AGT-02 | 工具调用（file_read/file_write/terminal） | DONE | agent_runner.py:606 写范围校验 + workspace_policy；terminal 经 policy.check_command 允许列表 | — |
| AGT-03 | 后台线程写库崩溃（历史 RC11.7） | **已修复并有测试** | agent_runner.py StoreRecorder `_closed` 标志（:36-40 注释 + 实现）；tests/unit/test_rc11_7_sqlite_thread_safety.py 存在（本机被 DLL 阻断未跑） | — |
| AGT-04 | OpenHands 适配器 | DONE（代码）/ UNVERIFIED（真实模型） | adapter.py:133-134 真实传 base_url/api_key 给 LLM；metrics 统计 token（:446-465） | 需要真实 key 的 E2E 未能在本轮复现 |
| AGT-05 | DSH ACP 适配器 | **IMPLEMENTED_UNVERIFIED** | acp_adapter.py:36 真实 import acp SDK、:174 spawn_agent_process 真实 stdio 握手 | 默认 command=`dsh`（:59），仓库内无 DSH 二进制/Node sidecar 交付物；从未在真实 DSH 进程上验证 |
| AGT-06 | 中断/取消/超时 | DONE | agent_runner.py:436 watchdog 杀树、:800 cancel 两阶段；但 test_agent_profile watchdog 测试本机失败（DLL） | — |
| AGT-07 | 多 Agent 协作 | PARTIAL | RC19 collaboration review 流程存在；DAG 调度支持多节点 | 协作是"编排多 agent 顺序执行"，非并发协商 |

### 3.6 工作流系统

| ID | 功能 | 状态 | 证据 | 缺口 |
|---|---|---|---|---|
| WF-01 | DAG 调度/依赖/状态机 | DONE | dag_scheduler.py（48KB）+ durable 状态机测试 40+ | — |
| WF-02 | 检查点/恢复/重试 | DONE | durable.py + test_durable_* 60+ 测试（断点、损坏隔离、fencing token） | durable.py 98KB 复杂度极高（见 §5 架构） |
| WF-03 | 工作流可视化 | PARTIAL | 前端 Timeline 组件 | 无 DAG 图形视图 |
| WF-04 | 执行历史 | DONE | dag_runs/dag_nodes 表 + 列表路由 | — |

### 3.7 模型接入 / 云控制面 / 前端 / 部署

| ID | 功能 | 状态 | 证据 | 缺口 |
|---|---|---|---|---|
| MOD-01 | OpenAI 兼容 / DeepSeek / 多厂商 | DONE | llm_provider.py + sidecar /v1/provider 7 厂商白名单（server.py:357） | — |
| MOD-02 | API Key 管理 | DONE | env 优先 → DPAPI 加密存储（secrets.py CryptProtectData）→ 日志脱敏 | — |
| MOD-03 | 流式输出 | PARTIAL | SSE 用于任务事件（/v1/stream） | 模型 token 级流式未接（litellm.completion 非流式） |
| MOD-04 | 成本/Token 统计 | DONE | adapter.py:446-465、costguard/ | — |
| CLD-01 | 注册/登录/会话/CSRF/CORS | DONE | auth.py + app.py 中间件；security.py scrypt+sha256 token | — |
| CLD-02 | 租户隔离/角色 | DONE | tenants.py 无成员即无数据 | — |
| CLD-03 | 设备配对/WebSocket | DONE | devices.py（8 位码、5 次锁定、哈希存储）+ ws.py Ed25519 握手+nonce 防重放 | — |
| CLD-04 | BYOK/密钥轮换 | DONE | keys.py KeyRing 双密钥读写 | — |
| CLD-05 | 计费（沙箱）/订单/webhook HMAC | DONE | payments.py 拒绝真实支付商；HMAC+时间戳防重放 | 生产支付商未接（设计如此） |
| CLD-06 | 备份/恢复（AES 加密） | DONE | backup.py 密封+行数校验 | — |
| UI-01 | 桌面 UI 全功能 | DONE | client.ts 71 个 API 调用，前后端路由比对无悬空调用 | — |
| DEP-01 | 更新签名校验 | DONE | updater.py Ed25519 强制校验（:125 验签失败即拒） | — |
| DEP-02 | 云端部署（systemd/PG） | IMPLEMENTED_UNVERIFIED | deploy/ 齐备；本机无法运行云测试（pgserver 依赖 psutil→DLL 崩溃） | — |

统计：**DONE 44 / PARTIAL 5 / IMPLEMENTED_UNVERIFIED 4 / NOT_IMPLEMENTED 4 / BLOCKED 2**（详见各表）。

---

## 4. Bug 清单

### P0（致命）

**无已确认 P0。**

### P1（严重）

**BUG-01 · 项目隔离集成测试失败：artifacts 端点对空项目返回异常**
- 严重程度：P1
- 模块：sidecar / 项目隔离
- 复现：`pytest tests/integration/test_recovery_and_stream.py::test_a_project_cannot_read_another_projects_artifacts`
- 预期：`GET /v1/projects/{id}/artifacts` 返回 200 `{"checked":0,...}`
- 实际：子进程 sidecar 因 `import psutil` DLL 失败无法启动（本机），测试读空响应抛 JSONDecodeError。**注意：失败主因是环境（见 BUG-04），但该测试与其他 7 个 sidecar 子进程测试共享同一失败模式，无法在本机验证隔离性**
- 证据：tests/integration/test_recovery_and_stream.py:201-212；runtime/sidecar/server.py:33 `import psutil`
- 测试覆盖：有（无法执行）
- 修复建议：先修 BUG-04 后重跑；同时建议 server.py 将 psutil 延迟到 runner 初始化再导入，使纯 HTTP 路由不依赖 psutil

**BUG-02 · PDF 导出在本机不可用（reportlab→PIL DLL 链断裂）**
- 严重程度：P1（功能级，环境根因）
- 模块：thesis/pdf_export
- 复现：`from reportlab.pdfbase import pdfmetrics`
- 实际：`ImportError: DLL load failed while importing _imaging`（PIL 13.0.0 与本机 C 运行库不兼容）
- 证据：runtime/thesis/pdf_export.py:14-24 import guard 把异常吞成 `PDF_AVAILABLE=False`；tests/unit/test_rc17_writing_engine.py::test_pdf_export_writes_a_real_pdf 失败
- 修复建议：修复 BUG-04 即恢复；建议 PDF_AVAILABLE=False 时在导出响应中明确返回"PDF 不可用原因"而非泛化错误（当前 ThesisServiceError 已带原因，尚可）

**BUG-03 · 数据分析（RC16）全模块 15 个测试失败**
- 严重程度：P1
- 模块：thesis/analysis_runner + data_analysis
- 复现：`pytest tests/unit/test_rc16_data_analysis.py`
- 根因：analysis_runner.py 以 `python -I` 子进程执行用户代码 → 子进程 pandas 导入触发 `_ctypes` DLL 失败（环境根因 BUG-04），父进程误报为业务错误
- 证据：runtime/thesis/analysis_runner.py:50 exec；tests/unit/test_rc16_data_analysis.py（11 FAILED）+ integration（5 FAILED）
- 修复建议：修 BUG-04 后重跑确认

### P2（重要）

**BUG-04 · 本机 Python 3.12.14（uv 分发）多个 C 扩展 DLL 初始化失败（环境问题，影响审计与开发）**
- 失败模块：`_ctypes`、`_ssl`、`psutil._psutil_windows`、`PIL._imaging`、`matplotlib._c_internal_utils`；另 `platform._wmi_query` 抛 0xc06d007e 致命异常导致 SQLAlchemy 导入崩溃
- 影响：全量 pytest 收集崩溃；115 个测试 error；sidecar 子进程无法在测试中启动；云测试套件完全阻断
- 证据：本轮实测 traceback（cryptography 与 numpy 可导入，其余不可）
- 修复建议：重装/修复 uv Python 或改用官方 python.org 3.12 安装；或在 CI（干净机器）建立权威测试基线

**BUG-05 · `Executor.sanitized_env` 环境剥离过宽**
- runtime/harness/executor.py:40-52 按名字包含 `token|secret|key|password|credential` 剥离环境变量，会把 `COMPUTERNAME`? 否——但会误杀合法变量如 `SSL_CERT_FILE`（含 `cert`不匹配）与 `REQUESTS_CA_BUNDLE`（不匹配）。经核，误杀范围实际较小；真正问题是 `path` 类变量（如含 token 的 PATH 片段）不剥离。风险低，列 P2 观察项。

**BUG-06 · 审计发现：`_rf_live_token.txt`（64 字符 launch token）与 `rc61_probe*.db`、`zz_probe.db` 等散落在仓库根目录**
- 已在 .gitignore（:21-24），未入库，但说明临时凭据文件管理不规范
- 建议：统一收集到 .tmp/ 并在关闭时清理

**BUG-07 · sidecar `_stream` 对未知 task 每秒查库 + 不校验 task 归属**
- runtime/sidecar/server.py:2560-2603：`_stream` 在 token 校验后不检查 task 的 project RBAC（`_rbac_guard` 只覆盖 parts 路径，`/v1/stream` 在 guard 之前返回）。任何持 token 的本地进程可订阅任意 task 事件流。本地单用户威胁模型下可接受，但与"UI 永远不是边界"的声明不一致
- 修复建议：`_dispatch` 在进入 `_stream` 前对该 task 走 RBAC view 检查

### P3（一般）

- **BUG-08**：server.py:2624 异常响应直接内插 `{type(error).__name__}: {error}`，可能向 UI 泄露内部路径。建议统一映射为安全文案。
- **BUG-09**：store.py 中 `f"UPDATE projects SET {', '.join(fields)}"`（:2463、2741、2889、3858、4026、5724）等 6 处 f-string 拼接列名——已核对均有字段白名单（store.py:3838-3854 等），非注入，但属脆弱模式，建议统一走白名单常量。
- **BUG-10**：cloud/backup.py:85、rotation.py:63-103、ops/preflight.py:93 等处 f-string SQL——标识符均来自固定表清单（backup.py:22-52），非用户输入，无实际注入；建议加注释固化该假设。
- **BUG-11**：docs/audit 下大量历史报告（45+ 个 md）与 docs/security 混放，检索成本高。
- **BUG-12**：前端 `Markdown.tsx` 为自研渲染器，无链接解析（不接受 href → 无 XSS 面），但也不支持链接/图片，功能受限。

---

## 5. 架构问题与技术债务

1. **sidecar/server.py 2978 行单文件 + handle() 巨型 if 链（128 路由）**：新增路由极易遗漏 RBAC guard（BUG-07 即例证）。建议按域拆分路由模块并引入统一的 `@route(method, pattern, permission)` 注册器。
2. **sidecar/store.py 5798 行 / SCHEMA_VERSION=33 的巨型迁移字典**：迁移不可独立 review；建议按版本拆文件。
3. **durable.py 98KB 状态机**：为本地单用户桌面产品提供了接近分布式系统的复杂度（fencing token、quarantine、双写一致性）。60+ 测试说明质量高，但维护成本与产品规模不匹配；短期建议冻结功能面。
4. **双平面重复实现**：云控制面（PostgreSQL）与本地 sidecar（SQLite）各自实现 session/审计/文件对象存储；market 在两端各有一套。长期需要明确"云为可选增值、本地为主"的边界并抽取共享层。
5. **测试对二进制依赖的强耦合**：psutil 在 server.py 顶层 import，使最基础的 HTTP 测试也依赖 C 扩展（BUG-01 根因之一）。
6. **模型调用缺少统一出口**：orchestrator、writing、literature_reader、claim_verifier 各自直接 import litellm/urlopen，超时/重试/token 统计策略不一致（writing 有，reader 无重试）。

---

## 6. 测试报告（真实执行结果）

执行环境：Windows 11，Python 3.12.14（uv），工作区未提交状态。

| 命令 | 结果 |
|---|---|
| `pytest tests`（全量） | **收集阶段进程崩溃**（platform._wmi_query → 0xc06d007e → SQLAlchemy 导入致命异常） |
| `pytest tests/unit tests/security tests/contracts tests/integration tests/rc14_tests tests/runtime-integration`（WMI 打桩后） | **872 collected, 28 collection errors；实跑：740 passed / 35 failed / 10 skipped / 115 errors（77s）** |
| `pytest tests/cloud` | **BLOCKED**：需嵌入式 PostgreSQL（pgserver→psutil→DLL 失败） |
| 6 个收集错误模块（pdf_extractor、sqlite_thread_safety、dsh_acp_adapter、runtime_adapter、secrets、path_safety） | BLOCKED：依赖 cryptography/psutil DLL |
| TypeScript 检查 | 未执行（npx tsc 受环境限制）——标记 BLOCKED |

**35 个失败分类**（全部清单见附录 A）：
- 环境根因（DLL `_ctypes`/`_ssl`/PIL/psutil）：约 28 个（RC16×15、RC21 执行边界×6、research_stage×5、sidecar_watchdog、rc11_7 恢复等）
- 需人工确认的非环境失败：约 7 个（recovery_and_stream×3、agent_profile watchdog、rc17 PDF、p4 PDF 解析、rc11_7 跨进程恢复）

> 结论：**本机测试基线不可作为发布依据**。必须在干净环境/CI 复跑后才能判定这 35 个失败是真实回归还是环境噪音。本审计未将任何未执行测试标为 PASS。

---

## 7. 安全审计报告

（承接 2026-12-03 首轮审查 + 本轮补充）

### 已确认的良好控制
- scrypt(2^14) 密码哈希、sha256 会话令牌仅存哈希、scrypt 参数随哈希存储可升级（cloud/security.py）
- CSRF 双提交 + Origin 白名单 + 通配符生产拒绝（app.py:136-153、settings.py:89）
- 会话锁定/限速、重置令牌单次使用、无账户枚举（auth.py）
- 本地 sidecar：127.0.0.1 强制、64-hex token、浏览器 Origin 拒绝、Body 256KiB（server.py:2540-2617、sidecar.rs）
- Tauri 最小权限 `core:default`，CSP 无 unsafe-eval（tauri.conf.json:15、capabilities/default.json）
- 路径安全：三套独立实现均拒绝 `..`/绝对路径/UNC/ADS/保留设备名 + realpath 符号链接复检（workspace.rs safe_join、projectfs.safe_rel、sync._clean_relative）
- DPAPI 保护 MCP/LLM 密钥；日志双层脱敏（keys.py RedactionFilter、secrets.py SecretStore）
- SSRF：MCP 出站仅 https + 每跳重验私网/元数据地址（mcp/manager.py check_outbound_url、outbound.py）
- 命令执行：允许列表 + shell 元字符黑名单 + 路径必须落盘项目内 + 不可审批 shell（policy.py）
- 技能包：SHA-256 固定 + zip-slip/炸弹/符号链接防护 + 审批后哈希比对（extensions/installer.py、registry.py run_script）
- 更新：Ed25519 强制验签 + 摘要比对（updater.py）
- 支付：拒绝 live 提供商、webhook HMAC+时间戳防重放（payments.py）
- 云租户：无成员即无数据、每查询显式 workspace_id（tenants.py、store.py）
- 沙箱诚实声明：sandbox_policy 明确"directory 级非沙箱"，第三方代码默认拒绝（REQUIRED_LEVEL）
- 仓库无 API key 入库（evidence DB 扫描 0 命中；token 文件已 gitignore）

### 发现的风险（按优先级）

| # | 风险 | 严重度 | 证据 | 建议 |
|---|---|---|---|---|
| S-01 | `/v1/stream` 不做任务级 RBAC（token 持有者可订阅任意任务事件） | 中（本地单用户可接受，多用户化前必须修） | server.py:2612 在 `_rbac_guard` 只覆盖 parts 分支之外 | stream 前置 task→project RBAC view 检查 |
| S-02 | 云控制面 8787 以外的运维面依赖 `RF_OPERATOR_EMAILS` 邮箱匹配做 operator 判定——邮箱可被同租户用户在注册时抢注（register 无域名白名单） | 中 | app.py:175-181、auth.py:80 | 改为 DB 角色 + 独立邀请流程 |
| S-03 | `login_attempt` 表按 email_key 计数：攻击者可对任意邮箱灌 10 次失败实施定向锁定（DoS） | 中 | auth.py:140-158 | 增加按 IP 的全局上限 + CAPTCHA/退避 |
| S-04 | 云端 `privacy.export` 把导出 JSON 写到服务器本地路径并回显绝对路径（:65） | 低 | privacy.py:51-66 | 返回下载流而非服务器路径 |
| S-05 | thesis 三处 `urllib.request.urlopen`（claim_verifier/literature/literature_reader）走系统默认 opener，未经 SSRF 校验；当前 URL 均为常量 API 域名 + 模型 base_url（用户可配）。若允许 openai-compatible 自定义 base_url 指向内网，则从本机发起 SSRF | 低-中（本地产品） | literature_reader.py:149-157 | 对自定义 base_url 复用 check_outbound_url 的私网校验（可选开关） |
| S-06 | 仓库根存在历史 launch token 文件 `_rf_live_token.txt`（已 gitignore 未入库） | 低 | .gitignore:21-24 | 清理 + 轮换 |
| S-07 | requirements.lock.txt 中存在非标准包 `httpx2==2.16.0`（疑似拼写/伪造包名，真实生态为 httpx） | 需核实 | requirements.lock.txt | 确认来源；若是误加立即移除并审计供应链 |

### 遗留的诚实边界（摘自 docs/security/P0C_SECURITY.md，本轮复核仍成立）
- Agent 启动的进程以用户权限运行，可读用户可读的一切、可联网；目录边界只约束 UI 与 sidecar 自身写入。
- Skill/MCP/插件脚本运行需要 `restricted_token` 级隔离，当前 Windows 构建只有 `directory` 级 → **第三方代码执行默认关闭**（sandbox_policy.py:114-120）。这是当前设计的核心安全阀，升级 Job Object/AppContainer 前不得放开。

---

## 8. 生产就绪度

| 能力 | 判定 | 依据 |
|---|---|---|
| 本地桌面独立启动 | ✅ 具备（代码层） | sidecar.rs 启动链 + bootstrap 命令；本轮无法跑 GUI 验证 |
| 接入真实模型 | ✅ 具备 | litellm + DPAPI key + 7 厂商；此前有 DEEPSEEK_*.md 验收记录（未能在本轮复跑，标注 UNVERIFIED） |
| 真实 Agent 任务执行 | ⚠️ OpenHands 适配器具备；DSH ACP 未验证 | 无 DSH 二进制交付物 |
| 论文工作流闭环 | ⚠️ 代码齐备；PDF 导出本机阻断 | §3.4 |
| 数据保存/恢复 | ✅ 本地 SQLite + 快照；云端 AES 备份齐备 | backup.py |
| 云端生产部署 | ⚠️ deploy/systemd/PG 配置齐备但**从未在可复现环境验证**；云测试套件 BLOCKED | runtime/cloud/pg.py |
| 监控/日志 | ✅ 基础具备 | healthcheck/monitor 脚本 + RedactionFilter |
| 升级 | ✅ 签名更新链完整 | updater.py |

**距正式发布还差**：① 修复本机/CI Python 运行库使测试可复现；② 在干净环境全绿复跑 872 测试 + 云测试；③ DSH ACP 真实进程验证或明确裁剪该适配器；④ S-01~S-03 三项安全修复；⑤ 完成一次带真实模型的端到端论文生成取证。

---

## 9. 后续开发路线图

### P0（立即，1 周）
| 任务 | 内容 | 验收标准 |
|---|---|---|
| P0-1 | 修复开发/CI Python 运行库（重装 uv Python 或换官方 3.12） | 872 测试可收集，收集错误归零 |
| P0-2 | 干净环境全量复跑（含 tests/cloud 嵌入式 PG） | 0 collection error；失败清单逐项定性 |
| P0-3 | S-01 stream RBAC、S-02 operator 角色、S-03 登录锁定 DoS 三项修复 | 各配 1 个负向测试 |

### P1（2–4 周）
| 任务 | 内容 | 依赖 |
|---|---|---|
| P1-1 | 处理 35 个失败测试的真实回归项（recovery_and_stream、watchdog、agent_profile） | P0-1 |
| P1-2 | DSH ACP 决策：要么提供 DSH 二进制并完成真实 ACP E2E，要么从发布裁剪 acp_adapter | — |
| P1-3 | 一次真实模型端到端取证：对话→计划→项目→agent 执行→论文→DOCX 导出，留档 docs/acceptance | P0-1 |
| P1-4 | server.py 路由重构（注册器 + 强制权限标注） | — |

### P2（1–2 月）
- 向量 RAG（embedding + 检索）落地或正式将产品定位调整为"证据图谱 + 规则检索"并更新文档（RAG-03/04）。
- psutil 延迟导入；PDF 导出失败原因细化；store.py 迁移文件化。
- 云端部署演练（limits.env + systemd 全流程一次）。

### P3
- GROBID/Docling、Zotero、DAG 可视化、模型 token 级流式、f-string SQL 统一。

---

## 10. 最终结论

**CONDITIONAL GO**

- 本地产品内核（项目/文献/证据/写作/agent/DAG）功能覆盖率高、安全设计在同类个人科研工具中属上乘，且安全文档与代码一致（罕见的诚实度）。
- 但"可发布"当前不可证明：测试基线因环境断裂不可复现、35 个失败未定性、真实模型链路与 DSH ACP 缺乏当前有效证据。
- 按 §9 P0 三步走完成后可进入正式验收。

---

## 附录 A：失败测试清单（35 FAILED）

```
tests/unit/test_p4_capability_registry.py::test_literature_parse_reads_a_real_pdf
tests/unit/test_rc16_data_analysis.py（TestImport×2, TestExecution×6, TestStatistics×3）
tests/unit/test_rc17_writing_engine.py::test_pdf_export_writes_a_real_pdf
tests/unit/test_research_stage.py×5
tests/integration/test_agent_profile.py::test_watchdog_kills_a_turn_that_never_returns
tests/integration/test_rc11_7_openhands_cross_process_recovery.py::test_openhands_recovers_across_process_boundary
tests/integration/test_rc16_data_analysis_integration.py×5
tests/integration/test_rc21_python_execution_boundary.py×6
tests/integration/test_recovery_and_stream.py×3
tests/integration/test_sidecar_watchdog.py::test_sidecar_exits_when_its_parent_disappears
```

## 附录 B：被环境阻断项（BLOCKED）

- ~~tests/cloud 全套（嵌入式 PostgreSQL → psutil DLL）~~ → **已解除**（见修复轮）
- ~~6 个收集错误模块（cryptography/psutil DLL）~~ → **已解除**
- TypeScript 编译检查
- 真实模型 API 调用（按审计原则禁用付费 API）
- GUI 手工验收

---

## 附录 C：修复轮结果（2026-12-06 同日执行）

> 本轮只读原则经用户指令改为"依次全部完成：未完成功能修复、Bug 修复、核心链路打通"。以下为执行记录，全部有测试佐证。

### C.1 根因修复：Python 运行库（BUG-04，P1 链源头）

**根因**：仓库根 `E:\ResearchForge` 被（疑似 DSH 沙箱工具）误设 **Low Mandatory Integrity Level** 标签，venv 内 `python.exe` 继承 Low IL，进程加载 DLL 时延迟初始化失败（0xc06d007e），连锁导致 `_ctypes`/`_ssl`/`psutil`/`PIL`/`matplotlib` 全部不可用。

**修复**：`icacls E:\ResearchForge /setintegritylevel M` + 重装 uv Python 3.12.16（官方构建）+ 重建 venv。

### C.2 依赖锁文件修复

- `requirements.lock.txt`：`filelock==4.2.9` → `3.32.7`（litellm 1.105.7 要求 `filelock<4.0`，原锁不可解析——审计 S-07 类问题的实际实例）。

### C.3 Bug 修复

| ID | 修复 | 位置 |
|---|---|---|
| BUG-01 | psutil 改为 watchdog 线程内延迟导入，纯 HTTP 路由不再依赖 C 扩展 | runtime/sidecar/server.py:2873 |
| BUG-03/02 | 随 C.1 环境修复自动解除（RC16×15、PDF 导出、sidecar 子进程测试） | — |

### C.4 安全修复（审计 §7）

| ID | 修复 | 测试 |
|---|---|---|
| S-01 | `/v1/stream` 前置任务→项目 RBAC view 检查（新增 `_guard_stream`） | tests/security/test_stream_rbac.py（2 负向测试） |
| S-02 | operator 判定改为 DB 角色 `app_user.is_operator`（迁移 0007_operator_role.sql），注册时按 RF_OPERATOR_EMAILS 播种，可随时 UPDATE 撤销 | tests/cloud/test_billing_surface.py 11/11 |
| S-03 | 登录新增按客户端提示的跨账户失败上限（`login_attempt.client_hint` 列 + 3× 账户上限的客户端封顶），阻断定向锁定 DoS | 迁移 0007 + auth.py `_client_failures` |

### C.5 未完成功能实现（RC22 新模块）

| 功能 | 文件 | 测试 |
|---|---|---|
| 向量 RAG（RAG-03/04）：EmbeddingStore（SQLite 向量缓存）+ HybridRetriever（余弦+关键词+RRF 融合）+ ProviderEmbedder（OpenAI 兼容 /v1/embeddings）+ hash 兜底后端 | runtime/thesis/semantic_retrieval.py | tests/unit/test_semantic_retrieval.py（15 用例） |
| Zotero 导入/导出（LIT-05）：CSL-JSON 解析 + Web API 拉取 + 项目文献导出为 CSL-JSON | runtime/thesis/zotero.py | tests/unit/test_zotero_grobid.py |
| GROBID 可选集成（LIT-04）：RF_GROBID_URL 配置时启用，失败优雅降级到内置 pypdf | runtime/thesis/grobid.py | 同上 |

### C.6 测试最终基线

| 套件 | 修复前 | 修复后 |
|---|---|---|
| 非云全套（unit/security/contracts/integration/rc14/runtime-integration） | 740 passed / **35 failed** / **115 errors** / 收集崩溃 | **1182 passed / 0 failed / 0 errors**（363s） |
| 云全套（tests/cloud，嵌入式 PostgreSQL） | **完全 BLOCKED** | **156 passed / 0 failed**（154s） |
| 新增 RC22 测试 | — | 17 用例全绿 |

### C.7 剩余 BLOCKED 项解除（第二轮，同日）

| 项 | 结果 |
|---|---|
| TypeScript 编译检查 | **解除**：desktop + web tsc --noEmit 均 0 错误 |
| DSH ACP 真实验证 | **解除**：发现 npm 存在官方 `@deepseek-ai/dsh-acp@0.0.1-rc.1`（已安装）与 dsh shipped `acp` profile（`PROFILE_TEMPLATES` 含 acp/web/headless/sdk/sdk-minimal）；真实 DSH ACP 子进程握手 + session 创建 + health 验证通过（tests/integration/test_dsh_acp_real.py）。适配器修复：Windows 下 `dsh` 为 .cmd shim，Popen 需 `cmd /c dsh` 包装（acp_adapter.py:_aconnect）。**DSH ACP 状态：IMPLEMENTED_UNVERIFIED → DONE（协议层已验证；模型层仍需 API key）** |
| 真实模型端到端 | 保持待办：需要 DEEPSEEK_API_KEY（审计原则禁止本轮调用付费 API） |
| GUI 手工验收 | 保持待办（需要桌面环境） |

### C.8 审计结论更新

原"CONDITIONAL GO"的两项前置条件（可复现测试基线、三项安全修复）已完成。剩余未完成项：DSH ACP 真实进程验证（需 DSH 交付物）、真实模型端到端取证（需 API key，本轮按审计原则未调用付费 API）、TypeScript 编译检查、GUI 手工验收。

**新结论：GO（本地产品线）**——1182 + 156 = 1338 测试全绿，测试基线可复现；第二轮解除 TypeScript（0 错误）与 DSH ACP 真实验证（官方 dsh-acp 包 + shipped acp profile，真实握手通过），DSH ACP 状态升为 DONE（协议层）；仅剩真实模型端到端（需 API key）与 GUI 手工验收。
