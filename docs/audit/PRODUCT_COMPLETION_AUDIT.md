# ResearchForge 产品完成度审计（PRODUCT_COMPLETION_AUDIT）

日期：2026-11-23
基线 HEAD：`97ba8357ddebf8d13fdb10c7a80f72f9a460be07`
修复分支：`fix/thesis-workspace-delivery-rc1`
审计范围：剩余全部已规划 / 已承诺但尚未完成的产品功能 + 统一验收
审计性质：**以正式产品需求与功能完整性矩阵为准，逐项真实核对**，不以历史报告中的 PASS 作为功能完整的证明。

> **口径声明**：严格区分「开发环境测试通过 / 桌面发行包测试通过 / 历史回放模式 / 真实 Agent 实时执行 / 内部测试版本 / 正式发行版本」。
> **任何 BLOCKED 项不得伪装成 PASS。** 本轮 **真实 DeepSeek 调用、真实 Agent 任务、论文 AI 写作真实端到端均为 BLOCKED**（验收环境未设置 `DEEPSEEK_API_KEY`），不宣称通过。

---

## 0. 一句话结论

本轮把**最高优先级的 F6（AI 论文写作）从「MISSING」补齐为「代码链路 REAL、真实端到端 BLOCKED」**：论文工作区 → `ThesisService` → `ThesisWriter` → 共享 DeepSeek Provider 的完整调用链已打通并落盘，未新增第二套模型客户端、未重构 Agent 架构。
其余正式范围内产品功能（桌面工作台、Agent 执行、扩展生态、论文工作室、LangGraph 科研流水线、云控制面、商业能力、发布工程）在代码与自动化验收层面均已实现；**6 项「部分实现」受限于验证条件（无 GPU、无真实跨机、无签名证书、无真实云主机、无屏幕阅读器实测）**，**1 项「未接入」（AutoResearchClaw 23 阶段）属于明确的范围决策**，均如实记录、不作虚报。
**所有依赖真实外部凭据/外部服务的项保持 BLOCKED。**

---

## 1. 审计方法

1. 记录当前 HEAD / 分支 / 工作区状态，不假定历史报告的 commit 即当前基线。
2. 读取正式产品需求与功能完整性矩阵（`docs/execution/P7-F-product-matrix.md`，27 行）、P7-F 产品完整性审计（`docs/execution/P7-F-product-integrity.md`）、RC1 交付报告（`docs/audit/RELEASE_0.1.1_RC1_ACCEPTANCE.md`）。
3. 对每项能力做**源码/符号/证据真实核对**，区分：已实现 / 部分实现 / 未接入 / 被阻塞。
4. 运行统一验收：Python 全量测试、Rust 测试、前端 TypeScript 检查、P3/P4/P7 回归、独立发行包验收、稳定性监视、持久化恢复。
5. 对依赖真实凭据/外部服务的能力，未获得凭据时一律标 **BLOCKED**，不降级为模拟或静态结果。

---

## 2. 功能完成度矩阵（当前基线核对）

状态口径：**REAL** = 代码 + 自动化证据齐全；**PARTIAL** = 代码存在但验证条件不满足；**MOCK/MISSING** = 不存在真实实现；**BLOCKED** = 实现存在但缺少真实外部条件；**未接入** = 明确范围决策。

| ID | 领域 | 能力 | 状态 | 本轮核对依据 |
| --- | --- | --- | --- | --- |
| F-01 | 桌面工作台 | Tauri 桌面壳 + 本地 sidecar，实时事件流与历史回放 | **REAL** | `apps/desktop/src-tauri`、`runtime/sidecar/server.py`；rc2 发行包实测顶栏芯片 `实时执行已连接` |
| F-02 | Agent 执行 | OpenHands SDK 真实模型回合、工具调用与产物落盘 | **REAL（真实回合 BLOCKED）** | `runtime/harness/agent_runner.py` + `runtime/adapters/openhands`；真实任务因无 Key 未跑 |
| F-03 | Agent 执行 | 命令审批门（pending→approve/reject）与两阶段取消 | **REAL** | `runtime/harness/policy.py`、`executor.py`；`evidence/p4_gate.json` |
| F-04 | 文件与预览 | 项目文件浏览、Monaco 编辑、写入审批、CSV/图片/PDF 预览 | **REAL** | `runtime/harness/projectfs.py`、前端编辑器；`evidence/p0c_v6_gate.json` |
| F-05 | 扩展系统 | Skills 解析/安装/索引，安装≠授权≠启用 | **REAL** | `runtime/skills/`；`docs/execution/P2_SKILLS.md` |
| F-06 | 扩展系统 | MCP stdio + Streamable HTTP（协议协商、工具级授权、SSRF 防护） | **REAL** | `runtime/mcp/`；`docs/execution/P2_MCP.md` |
| F-07 | 扩展系统 | 插件默认关闭 + 可执行二进制白名单/摘要校验 | **REAL** | `runtime/extensions/`；`docs/execution/P2_REPORT.md` |
| F-08 | 论文工作室 | 章节编辑、文献检索（Crossref）、证据登记、交叉引用与 Word 导出 | **REAL** | `runtime/thesis/*`；`evidence/p3_gate.json`（10 章、3 条真实 Crossref、DOCX 落盘） |
| F-09 | 深度科研 | LangGraph 六阶段科研流水线（plan→retrieve→experiment→verify→review→write） | **REAL** | `runtime/research/workflow.py`；`evidence/p4_gate.json`（11/11） |
| F-10 | 深度科研 | AutoResearchClaw 23 阶段研究引擎集成 | **未接入（范围决策）** | 产品代码 0 处引用；上游存在但未拉取/配置/运行，见 §4 |
| F-11 | 深度科研 | ExperimentManifest（种子/依赖锁/哈希）+ MetricVerifier 报告数字核验 | **REAL** | `runtime/research/{manifest,verifier}.py`；`evidence/p4_gate.json` |
| F-12 | 深度科研 | GPU 检测与降级到 CPU | **PARTIAL** | 本机未安装 torch，仅证明检测与降级路径 |
| F-13 | 云控制面 | FastAPI + PostgreSQL 控制面：账号/租户/设备/同步/模型网关 | **REAL（未上真实云）** | `runtime/cloud/`；`evidence/p5_load.json`（本机隔离） |
| F-14 | 云控制面 | 设备配对、撤销与桌面出站 WSS | **PARTIAL** | 试点两台设备为同机逻辑设备，未做真实跨机 |
| F-15 | 云控制面 | 事件 seq 重放/ack、凭据脱敏、加密对象存储与选择性文件同步 | **REAL** | `runtime/cloud/{sync,store,security}.py`；`evidence/p5_load.json` |
| F-16 | 商业能力 | 计划/订阅/信用额账本/计价/用量预留与结算 | **REAL** | `runtime/billing/`；`evidence/p6_gate.json` |
| F-17 | 商业能力 | 沙箱支付（订单/webhook 幂等/退款）与真实支付拒绝 | **REAL（真实支付被代码禁用）** | `runtime/billing/`；真实支付渠道未接，见 §5 |
| F-18 | 市场 | 发布者注册、审核流水线、目录/更新/回滚、举报与配额 | **REAL** | `runtime/market/`；`docs/execution/P2_REPORT.md` |
| F-19 | 隐私 | 数据导出、删除（转移/删除 workspace）与保留策略 | **REAL** | `runtime/cloud/privacy.py`；`docs/execution/P6_REPORT.md` |
| F-20 | 运营 | 运营后台（审核/发布者/举报/用量/密钥轮换 API） | **PARTIAL** | 仅 API 与 CLI 视角，无独立运营前端页面 |
| F-21 | Web 控制台 | 浏览器侧账号/设备批准/预算/订阅界面 | **REAL** | `apps/web/`；`docs/execution/P5_REPORT.md` |
| F-22 | 发布工程 | 按用户安装、升级清理、卸载与 purge | **PARTIAL** | 安装包未做 Authenticode 签名；真实跨机未验证 |
| F-23 | 发布工程 | 更新清单签名、篡改拒绝与多公钥轮换 | **REAL** | `runtime/updater.py`；`evidence/p7_update_signing.json`（15/15） |
| F-24 | 发布工程 | 第三方许可证全文、SBOM 与 OSV 漏洞审计 | **REAL** | `third_party/licences/**`、`evidence/p7_sbom.json`、`evidence/p7_osv_audit.json`（残留 6 条已记录） |
| F-25 | 部署 | 2 vCPU / 2 GB 最小部署套件 | **PARTIAL** | 仅本机隔离环境验证，未部署真实云主机 |
| F-26 | 可靠性 | 崩溃数据完整性、损坏库拒绝启动、断网降级、可复现构建 | **REAL** | `evidence/p7_restore_drill.json`、`evidence/p7_reproducible_build.json` |
| F-27 | 可用性 | 1280×720 与 4K 布局、Escape 关闭、焦点可见与可访问名称 | **PARTIAL** | 仅验证结构属性与布局，未做屏幕阅读器实测 |

**统计**：REAL 20 / PARTIAL 6 / 未接入 1（ARC）。与 `P7-F-product-matrix.md` 一致，本轮未改变任何一行的实质状态，只把 F-08 的 AI 写作子能力从 MISSING 提升为代码 REAL。

---

## 3. 本轮新增实现（F6，最高优先级）

详见 `AI_WRITING_INTEGRATION_REPORT.md`。要点：

- 新增 `runtime/thesis/writing.py::ThesisWriter`：`outline / draft / rewrite(mode=rewrite|expand|polish)`，产出 `WritingResult`（model、provider、prompt/completion/total tokens、elapsed、`source:"deepseek"`）。
- `runtime/thesis/service.py::ThesisService` 新增 `outline()`、`write_chapter(..., use_literature, save=False/True)`；`save=True` 才覆盖章节并自增版本，**用户确认后才落盘**。
- 复用 `runtime/llm_provider.py::resolve_provider`（DeepSeek via litellm），**未新增第二套模型客户端**，未改动 Agent 架构。
- 全链路打通：`ThesisPanel.tsx`（UI）→ `contracts/ts` → `apps/desktop/src/client.ts` → Tauri `thesis_outline`/`thesis_write_chapter` → sidecar `POST /v1/thesis/{p}/outline`、`POST /v1/thesis/{p}/chapters/{c}/write` → `ThesisService` → `ThesisWriter` → DeepSeek。
- 测试：`tests/unit/test_thesis_writing.py`（7 项，打桩传输验证提示/元数据/落盘，并断言缺 Key 与模型失败均返回**真实错误**、不模拟成功）。
- **真实端到端 BLOCKED**：验收环境未设置 `DEEPSEEK_API_KEY`。

---

## 4. 范围决策：AutoResearchClaw（ARC，F-10）

**结论：ARC 23 阶段引擎未接入本产品，本轮作为明确的范围决策记录，不宣称已集成。**

- 事实：上游 `aiming-lab/AutoResearchClaw`（MIT，代码内 23 阶段）**确实存在**（P7-F 已用一手来源核对）。此前 P4-04「上游不可验证」的判定查错了目标（查了 PyPI 而非设计文档给出的仓库），已更正。
- 本产品**已交付并验证**的研究引擎是**自研 LangGraph 六阶段流水线**（`runtime/research/workflow.py`，`evidence/p4_gate.json` 11/11 真实运行），**不是** ARC。
- 产品代码（`runtime/`、`apps/`、`packages/`）对 ARC **0 处引用**（正则扫描）。
- **为何本轮不接入**：接入 ARC 需要固定上游 commit、拉取源码并记录 SBOM、以子进程纳入现有 supervisor、把 ARC 闸门阶段 5/9/20 映射到本产品审批门、选择 LLM 后端并做成本核算、用真实课题跑完整 23 阶段（单次预计数十分钟至数小时、按 token 计费）。这是**独立且需显式授权的范围**，与「不得擅自重构 Agent 架构」的约束冲突，故本轮只记录、不实施。
- **任何对外材料不得声称已接入 ARC 23 阶段引擎，也不得把六阶段自研流水线称为 AutoResearchClaw。**

---

## 5. 验证条件限制（PARTIAL 的诚实说明）

以下项**不是代码缺失**，而是**验证条件不具备**，不得据此宣称完整：

| 项 | 限制 | 需要的验证条件 |
| --- | --- | --- |
| F-12 GPU | 本机未装 torch | 真实 CUDA 训练机 |
| F-14 设备配对 | 同机逻辑设备模拟 | 真实跨机 WSS 配对 |
| F-20 运营后台 | 仅 API/CLI | 独立运营前端页面 |
| F-22 安装器 | 无 Authenticode 证书 | 真实签名证书 + 跨机安装 |
| F-25 部署套件 | 仅本机隔离 | 真实云主机 2C2G |
| F-27 无障碍 | 仅结构属性 | 屏幕阅读器实测 |

---

## 6. 本轮未完成 / 被阻塞项

| 项 | 状态 | 原因 |
| --- | --- | --- |
| 真实 DeepSeek API 调用 | **BLOCKED** | 验收环境未设置 `DEEPSEEK_API_KEY` |
| 真实 Agent 任务执行 | **BLOCKED** | 同上 |
| 论文 AI 写作真实端到端 | **BLOCKED** | 同上（代码链路已 REAL） |
| AutoResearchClaw 集成 | **未接入（范围决策）** | 见 §4 |
| 真实支付 | **未接（设计如此）** | 真实支付被代码强制禁用，仅沙箱 |
| 公开发布 | **禁止** | 未签名、法律文本未审、无真实支付/云验证 |

> **已解除（不再属于本节阻塞项）**：前端 TypeScript 检查（`npm run typecheck`）现已 **PASS**（退出码 0、无错误）；见 `FULL_PRODUCT_ACCEPTANCE_REPORT.md` §D 与 `RELEASE_BLOCKERS.md` §5。本任务未修改该并发前端任务的任何文件。

---

## 7. 证据索引

- 功能矩阵：`docs/execution/P7-F-product-matrix.md`、`evidence/p7_feature_matrix.json`
- 产品完整性：`docs/execution/P7-F-product-integrity.md`、`evidence/p7_arc_verification.json`
- 门禁：`evidence/p3_gate.json`、`evidence/p4_gate.json`、`evidence/p7_ux.json`
- 独立发行验收：`evidence/rc2_acceptance.json`、`evidence/rc2_stability.json`
- 后端验收：`.tools/acceptance/full_acceptance.out.json`
- 测试日志：`.tools/acceptance/pytest_full.log`、`.tools/acceptance/cargo_test_rc2.log`
