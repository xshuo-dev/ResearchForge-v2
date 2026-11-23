# 剩余功能实现报告（REMAINING_FEATURES_IMPLEMENTATION）

日期：2026-11-23
基线 HEAD：`97ba8357ddebf8d13fdb10c7a80f72f9a460be07`
修复分支：`fix/thesis-workspace-delivery-rc1`

> **口径声明**：逐项标注 REAL / PARTIAL / MOCK / MISSING / BLOCKED。**静态模板、模拟响应不得记为 AI 写作**；**BLOCKED 不得伪装成 PASS**。

---

## 0. 一句话结论

本轮**只对正式范围内、尚未完成的功能实施了开发**，核心是 **F6 AI 论文写作**（由 MISSING → 代码 REAL）。其余功能经核对**均已实现**，仅受**验证条件**限制（记 PARTIAL/BLOCKED）。**AutoResearchClaw 属明确范围决策，未接入。**

---

## 1. 本轮实施的开发（F6：AI 论文写作）

### 1.1 目标链路
论文工作区 UI → 前端命令/API → 后端业务服务 → Agent/模型层 → DeepSeek 官方 API → 返回结果 → 章节保存。

### 1.2 实现清单（修改 / 新增文件）

| 文件 | 改动 |
| --- | --- |
| `runtime/thesis/writing.py`（新增） | `ThesisWriter`：`outline / draft / rewrite(rewrite|expand|polish)`；`WritingResult` 携带 model/provider/tokens/elapsed/`source`；`ThesisWritingError`。复用 `runtime.llm_provider`，不新建客户端。 |
| `runtime/thesis/service.py` | `ThesisService.outline()`、`write_chapter(..., use_literature, save=False/True)`；`save=True` 覆盖章节并自增版本；缺 Key/调用失败抛真实错误，不降级模板。 |
| `runtime/sidecar/server.py` | 新增路由 `POST /v1/thesis/{project}/outline`、`POST /v1/thesis/{project}/chapters/{chapter}/write`。 |
| `apps/desktop/src-tauri/src/lib.rs` | 注册 `thesis_outline`、`thesis_write_chapter` 命令，经 sidecar 转发。 |
| `packages/contracts/ts/{client.ts,types.ts}` | 新增 `thesisOutline`、`thesisWriteChapter` 与 `ThesisWritingResult` 类型。 |
| `apps/desktop/src/client.ts` | 对应 `invoke` 封装与归一化。 |
| `packages/workbench-ui/src/components/ThesisPanel.tsx` | 章节页新增「AI 生成大纲 / 生成初稿 / 改写 / 扩写 / 润色」，先**预览**、用户**确认后**才覆盖章节。 |
| `tests/unit/test_thesis_writing.py`（新增） | 7 项测试：大纲生成+落盘、不保存不改动章节、保存覆盖+版本自增、三种改写模式、文献辅助、缺 Key 报真实错误、模型失败不模拟。 |

### 1.3 五项能力判定

| 能力 | 判定 | 依据 |
| --- | --- | --- |
| 1. 生成论文大纲 | **REAL（代码）/ BLOCKED（真实调用）** | `ThesisWriter.outline` + `ThesisService.outline` 落盘为大纲文档；真实 DeepSeek 调用缺 Key |
| 2. 根据用户要求生成章节初稿 | **REAL（代码）/ BLOCKED（真实调用）** | `ThesisWriter.draft` + `write_chapter(mode="draft")` |
| 3. 根据已选文献辅助写作 | **REAL（代码）/ BLOCKED（真实调用）** | `use_literature=True` 把已存文献格式化为编号引用注入提示 |
| 4. 改写、扩写和润色 | **REAL（代码）/ BLOCKED（真实调用）** | `rewrite(mode=rewrite|expand|polish)` |
| 5. 将生成内容保存到对应章节 | **REAL（代码）/ BLOCKED（真实调用）** | `save=True` → `store.save_thesis_chapter` 覆盖并自增版本；UI 需用户确认 |

> 判定说明：代码链路与落盘逻辑已用**打桩传输**的自动化测试证明（非模拟响应冒充 AI）；**真实模型响应未验证**，因无 `DEEPSEEK_API_KEY`，故真实端到端记 **BLOCKED**。

### 1.4 约束遵守
- **复用现有 DeepSeek Provider**（`runtime/llm_provider.py`），**未新增第二套模型客户端**，**未重构 Agent 架构**。
- **API Key 保护**：仅从环境读取；返回仅含 `keyPresent` 级布尔与模型/用量元数据；不写入源码、日志、数据库或前端。
- **用户确认后才覆盖**：UI 先预览，确认后调用保存。

---

## 2. 真实 Agent 执行（F-02）

- **代码链路 REAL**：`runtime/harness/agent_runner.py` + `runtime/adapters/openhands/adapter.py` 驱动真实模型回合、工具调用与产物落盘；审批门与两阶段取消见 `runtime/harness/{policy,executor}.py`。
- **实时 Agent 与历史回放严格区分**：实时走 sidecar 事件流，回放仅读取 `execution.log`，不重新执行回合。
- **真实任务执行 BLOCKED**：验收环境未设置 `DEEPSEEK_API_KEY`，未发起真实 Agent 任务。**不得宣称真实 Agent 任务验收通过。**

---

## 3. 论文工作区完整性（F-08）

| 子能力 | 状态 | 依据 |
| --- | --- | --- |
| 论文项目管理（新建/选择/打开） | **REAL** | 不选项目也可直接打开工作区；rc2 实测新建工作区 |
| 章节管理（创建/编辑/保存） | **REAL** | rc2：新建项目 + 10 章 + 保存 + 重启后内容仍在 |
| 文献检索与管理（Crossref） | **REAL** | rc2：3 条真实 Crossref 结果并保存 |
| PDF 阅读与知识提取 | **REAL** | `runtime/thesis/pdf.py`；`evidence/p3_gate.json` |
| 证据管理（claim/comment/diff） | **REAL** | `runtime/thesis/{evidence,review}.py`；`evidence/p3_gate.json` |
| 论文审查与润色 | **REAL** | `runtime/thesis/review.py`；AI 润色见 §1 |
| Word 导入、导出及格式验证 | **REAL** | rc2 DOCX 37,200 B，sha256 见验收报告；`docx_opens: true` |
| 数据持久化与恢复 | **REAL** | rc2 重启后章节/正文仍在；`thesis_persistence_recovery: REAL` |

---

## 4. 高级科研引擎（F-09 / F-10 / F-11 / F-12）

- **LangGraph 六阶段流水线（F-09）：REAL**。`runtime/research/workflow.py`，`evidence/p4_gate.json` 11/11 真实运行，产出真实 PNG/CSV/报告。
- **ExperimentManifest + MetricVerifier（F-11）：REAL**。
- **GPU 检测与降级（F-12）：PARTIAL**。本机无 torch，仅证明检测与降级路径。
- **AutoResearchClaw 23 阶段（F-10）：未接入（范围决策）**。详见 `PRODUCT_COMPLETION_AUDIT.md` §4。**不宣称已集成。**

---

## 5. 扩展与生态（F-05 / F-06 / F-07 / F-18）

| 能力 | 状态 | 依据 |
| --- | --- | --- |
| Skills 解析/安装/索引（安装≠授权≠启用） | **REAL** | `runtime/skills/`；`docs/execution/P2_SKILLS.md` |
| MCP stdio + Streamable HTTP（工具级授权、SSRF 防护） | **REAL** | `runtime/mcp/`；`docs/execution/P2_MCP.md` |
| 插件默认关闭 + 二进制白名单/摘要校验 | **REAL** | `runtime/extensions/` |
| Marketplace（发布者/审核/目录/更新回滚/举报配额） | **REAL** | `runtime/market/`；`docs/execution/P2_REPORT.md` |

正式需求中这些模块的代码链路均已实现，本轮未发现需要补齐的缺失功能。

---

## 6. 云端与商业功能（F-13 ~ F-17 / F-20 / F-21）

| 能力 | 状态 | 依据 |
| --- | --- | --- |
| 云控制面（账号/租户/设备/同步/模型网关） | **REAL（未上真实云）** | `runtime/cloud/`；`evidence/p5_load.json` |
| 设备配对/撤销/出站 WSS | **PARTIAL** | 同机逻辑设备，未真实跨机 |
| 事件 seq 重放/ack、凭据脱敏、加密存储、选择性同步 | **REAL** | `runtime/cloud/{sync,store,security}.py` |
| 计划/订阅/额度账本/计价/用量预留结算 | **REAL** | `runtime/billing/`；`evidence/p6_gate.json` |
| 沙箱支付 + 真实支付拒绝 | **REAL（真实支付被代码禁用）** | 未接任何真实支付渠道，**不伪装成真实支付** |
| 运营后台 | **PARTIAL** | 仅 API/CLI，无独立前端 |
| Web 控制台 | **REAL** | `apps/web/` |

---

## 7. 明确延期 / 不在当前版本范围

| 项 | 处理 |
| --- | --- |
| AutoResearchClaw 23 阶段集成 | **范围决策，未接入**；需要独立授权与真实成本验证，见 `PRODUCT_COMPLETION_AUDIT.md` §4 |
| 真实支付渠道 | **不在当前版本**；代码强制禁用，仅沙箱 |
| 真实云主机部署 / 跨机安装 / GPU 实机 / 屏幕阅读器实测 | **验证条件不具备**，记 PARTIAL，不虚报 |

---

## 8. 未完成项汇总

| 项 | 状态 | 原因 |
| --- | --- | --- |
| 论文 AI 写作真实端到端 | **BLOCKED** | 无 `DEEPSEEK_API_KEY` |
| 真实 Agent 任务 | **BLOCKED** | 无 `DEEPSEEK_API_KEY` |
| 真实 DeepSeek API | **BLOCKED** | 无 `DEEPSEEK_API_KEY` |
| ARC 集成 | **未接入** | 范围决策 |

> **已解除（不再属于本节未完成项）**：前端 TypeScript 检查（`npm run typecheck`）现已 **PASS**（退出码 0、无错误），此前因同工作区另一进行中前端改造任务的未提交文件而记 BLOCKED；见 `FULL_PRODUCT_ACCEPTANCE_REPORT.md` §D 与 `RELEASE_BLOCKERS.md` §5。
