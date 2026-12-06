# ResearchForge 交付文档说明（README，交付文档 4/4）

> **用途**：说明本套交付文档的构成、阅读顺序、项目目录结构、适用范围与审计日期，帮助第三方技术人员快速定位所需信息。
> **审计基线**：Git 分支 `fix/thesis-workspace-delivery-rc1`，HEAD `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 检查点）。
> **审计日期**：2026-11-26（Asia/Shanghai）。
> **审计性质**：**只读审计**。本套文档为本次唯一新增产物；**未修改任何业务代码、数据库 Schema 与既有文档，未执行迁移，未格式化代码，未创建 commit。**

---

## 1. 本套文档构成

本套交付文档共 **4 份**，全部位于 `docs/delivery/` 目录：

| # | 文档 | 内容 |
|---|---|---|
| 1 | `RESEARCHFORGE_PROJECT_OVERVIEW.md` | 项目介绍、项目定位、核心目标、功能概览、开发阶段、当前完成度、主要技术特点 |
| 2 | `RESEARCHFORGE_TECHNICAL_DESIGN.md` | 完整系统架构（Mermaid）、技术栈、Harness 执行机制、Agent 设计、Provider Gateway、数据库设计（ER 图）、学术证据系统、核心模块调用关系 |
| 3 | `RESEARCHFORGE_DEVELOPMENT_STATUS.md` | RC1–RC6.3 阶段进度、已实现功能矩阵、测试与质量情况、当前限制与风险、遗留问题、后续开发路线 |
| 4 | `RESEARCHFORGE_DELIVERY_README.md` | **本文档**：文档导航、项目目录结构、阅读方式、适用范围与审计日期 |

### 各文档摘要

- **项目概览**：回答「ResearchForge 是什么、定位如何、做到哪一步、有哪些技术特点」。适合作为**第一篇**，快速建立整体认知。
- **技术设计**：回答「系统由哪些模块构成、如何协作、用了什么技术、数据如何存储、证据如何追溯」。适合**需要理解实现细节**的评审与开发人员。
- **开发状态**：回答「RC1–RC6.3 各阶段做了什么、测了什么、通过与否、有哪些限制与遗留问题、下一步做什么」。适合**验收与进度评估**。
- **本 README**：说明如何阅读本套文档及项目目录，便于**定位与导航**。

---

## 2. 如何阅读本套文档

### 2.1 推荐阅读顺序

```
项目概览 (OVERVIEW)
    └─→ 技术设计 (TECHNICAL_DESIGN)
            └─→ 开发状态 (DEVELOPMENT_STATUS)
```

1. **先读「项目概览」**：建立对项目定位、功能范围与完成度的整体认识。
2. **再读「技术设计」**：理解架构、执行机制、Agent、Provider、数据库与证据系统的实现细节。
3. **最后读「开发状态」**：对照各 RC 阶段的测试结果、限制、遗留问题与后续计划。

### 2.2 面向不同读者的路径

| 读者类型 | 建议阅读路径 |
|---|---|
| 项目验收人员 | 项目概览 → 开发状态（功能矩阵、测试结果、遗留问题）→ 技术设计（架构与数据设计） |
| 技术评审人员 | 技术设计（架构、技术栈、证据系统）→ 开发状态（测试与限制） |
| 潜在合作开发人员 | 技术设计（全部）→ 项目概览（定位与边界）→ 开发状态（遗留问题） |
| 后续接手工程师 | 本 README → 技术设计 → 开发状态 → 代码目录（见第 3 节） |
| 需要了解架构与功能的人员 | 项目概览 → 技术设计 |

### 2.3 阅读时需注意的口径

- **状态口径**：功能状态仅使用 **PASS / PARTIAL / BLOCKED / PLANNED / NOT VERIFIED**，含义见《开发状态》第 0 节。
- **测试口径**：不同阶段、不同测试集合的结果**不可简单相加**为「全项目测试总数」。各集合均在《开发状态》第 3 节**分列**，未做合并冒充。
- **实现 vs 规划**：**规划中的能力（RC6.4–RC6.6）一律标注 PLANNED，不写成已交付功能**；规划中的模块不描述为已实现。
- **NOT VERIFIED**：缺少足够验证证据的内容**如实标注**，不臆断为已实现或已验证。
- **无宣传表述**：本套文档不含营销性、夸大性语言，对能力边界与缺陷**如实披露**（如 RC5.1 的 13 项测试签名问题、OCR 的 PARTIAL 状态）。
- **敏感信息**：本套文档**不包含任何 API Key、密钥前缀或敏感凭据**。

---

## 3. 项目目录结构

以下为与本套文档相关的主要目录结构（**仅列与理解架构、测试、文档相关的部分**，已忽略依赖缓存、构建产物与临时文件）。

```
ResearchForge/
│
├── apps/                          # 应用层
│   ├── desktop/                   # 桌面壳（Tauri 2）：Thin host 转发 Sidecar
│   │   ├── src/                   #   前端宿主代码（client.ts 等）
│   │   └── src-tauri/             #   Rust/Tauri 配置与命令（lib.rs、Cargo.toml、tauri.conf.json）
│   ├── web/                      # Web 静态构建（Workbench UI 的回放构建）
│   ├── api/                      # API 入口（main.py）
│   └── evidence/                 # 证据相关目录（含 screenshots）
│
├── packages/                     # 共享包
│   ├── workbench-ui/             # 工作台 UI（React + TypeScript）：组件、页面、路由、样式、品牌资产
│   │   └── src/components/pages/  #   页面：ConversationWorkspace、Models、Literature、Evidence、Thesis、Research 等
│   └── contracts/                # 前后端共享契约
│       ├── ts/                   #   TypeScript 契约（types.ts、client.ts、index.ts）
│       └── python/               #   Python 契约（rf_contracts）
│
├── runtime/                      # 后端运行时（Python）
│   ├── sidecar/                  #   本地 Sidecar：HTTP 路由、SQLite Store、研究路由、工作区
│   │   ├── server.py             #     HTTP 路由 + SSE 流 + Provider 路由
│   │   ├── store.py              #     SQLite 持久化 + 迁移（Schema v13）
│   │   └── research_routes.py    #     研究流程/命令路由
│   ├── harness/                  #   Harness 执行内核
│   │   ├── orchestrator.py       #     目标解析（真实模型）
│   │   ├── conversation.py       #     会话与两步确认
│   │   ├── agent_registry.py     #     专业科研 Agent 注册表
│   │   ├── dag_scheduler.py      #     DAG 调度、失败传播、产物验证
│   │   ├── agent_runner.py       #     Agent 运行、事件落库、看门狗
│   │   ├── executor.py           #     本地进程执行与进程树终止
│   │   ├── policy.py             #     命令白名单与路径防护
│   │   ├── workspace_policy.py   #     Agent 工作区隔离
│   │   ├── pricing.py            #     Token/费用统计
│   │   └── agent_config.py       #     Agent 配置
│   ├── adapters/openhands/       #   Agent 运行时（唯一导入 openhands 的模块）
│   │   ├── adapter.py            #     Agent 循环、工具、审批门、取消
│   │   ├── events.py             #     SDK 事件 → rf.task.event.v1 映射
│   │   └── bootstrap.py          #     运行时环境准备
│   ├── thesis/                   #   论文工作台 + 学术证据系统
│   │   ├── service.py            #     论文服务
│   │   ├── writing.py / docx.py  #     撰写 / DOCX 导出
│   │   ├── literature.py         #     文献检索（Crossref/OpenAlex/Arxiv）
│   │   ├── bibliography.py       #     参考文献
│   │   ├── review.py / model.py / numbering.py / pdf.py
│   │   ├── evidence.py           #     旧证据容器（quote_present）
│   │   ├── evidence_graph.py     #     ★ Evidence Graph 证据图
│   │   ├── literature_verify.py  #     ★ Literature Verification 文献核验
│   │   └── pdf_extractor.py      #     ★ PDF Evidence Extraction
│   ├── research/                 #   阶段化研究流程（LangGraph）与运行器
│   ├── costguard/                #   成本防护：审计、预算、受守护的 LLM
│   ├── supervisor/               #   任务状态机（终态不可变）
│   ├── llm_provider.py           #   LLM Provider 解析（DeepSeek 官方 API）
│   ├── security/                 #   密钥（DPAPI）、沙箱策略
│   ├── mcp/                      #   MCP 管理器与传输
│   ├── extensions/               #   插件与技能扩展
│   ├── skills/                   #   技能目录
│   ├── market/ billing/ cloud/   #   市场 / 账单 / 云控制面
│   └── requirements-desktop.txt  #   桌面运行时依赖锁
│
├── tests/                        # 测试
│   ├── unit/                     #   单元测试（store、evidence_graph、literature_verify、pdf_extractor、rc5_harness_reliability 等）
│   ├── integration/              #   集成测试（conversation、evidence_graph、literature、pdf、rc5_dag_reliability_e2e 等）
│   ├── contracts/                #   事件契约测试
│   ├── runtime-integration/      #   运行时集成测试
│   ├── security/                 #   安全测试
│   ├── cloud/                    #   云控制面测试
│   └── support/                  #   测试支撑
│
├── docs/                         # 文档
│   ├── delivery/                 #   ★ 本套交付文档（本次新增）
│   ├── acceptance/               #   各 RC 阶段验收报告
│   ├── architecture/             #   架构审计与设计
│   ├── audit/                    #   审计与风险
│   ├── execution/                #   执行阶段报告
│   ├── adr/                      #   架构决策记录
│   ├── ui/ brand/ legal/ security/
│   └── P0_*.md / RELEASE_READINESS_REPORT.md（位于 docs/ 与仓库根）
│
├── scripts/                      # 构建、探测、门禁脚本
├── tools/                        # 工具（如 live-gateway.mjs）
├── workspaces/                   # 运行期工作区
├── evidence/                     # 证据与日志
├── third_party/ deploy/ artifacts/
├── package.json                  # monorepo 工作区与脚本
├── pytest.ini                    # pytest 配置与 realnetwork 标记
└── requirements.lock.txt          # Python 依赖锁
```

> **说明**：仓库中存在大量以 `_rf_*`、`_probe*`、`tmp*`、`matplotlib*`、`pip-*` 等命名的**临时/调试产物与依赖缓存**，为开发过程残留，**不属于交付产物**，本套文档未将其纳入目录说明。

---

## 4. 文档适用范围

### 4.1 覆盖范围

本套文档覆盖：

- 项目定位、核心目标与功能概览；
- 系统整体架构、各模块职责与调用关系；
- 技术栈（前端、后端、数据库、模型接入、通信协议、PDF 解析、测试框架）；
- Harness 核心执行机制（规划、会话、DAG、并行、工具、SSE、失败传播、暂停恢复、持久化）；
- 多模型 Provider 架构（设计、调用链、密钥安全、Token 记录、错误处理、已验证模型）；
- 专业科研 Agent（注册表与核验状态）；
- RC1–RC6.3 开发历程与各阶段验收；
- RC6 学术证据系统（Evidence Graph、Literature Verification、PDF Evidence Extraction）；
- 数据库设计（核心表、迁移机制、Schema 版本、实体关系）；
- 功能完成度矩阵、测试与质量情况、当前限制与风险、遗留问题；
- 后续开发路线（RC6.4–RC6.6，标注为计划）。

### 4.2 不覆盖范围

- **发行/部署操作手册**：安装、打包、签名、分发流程不在本套文档范围（相关见 `docs/execution/`、`RELEASE_READINESS_REPORT.md`）。
- **产品使用手册/用户操作指南**：面向终端用户的操作步骤不在本套文档范围（相关见 `docs/execution/P7-21-user-guide.md`）。
- **合规与法律文本**：许可证、隐私、条款等见 `docs/legal/`。
- **品牌资产规范**：见 `docs/brand/`。

### 4.3 适用读者

- 项目验收人员；
- 技术评审人员；
- 潜在合作开发人员；
- 后续接手项目的工程师；
- 需要了解项目架构和功能的相关人员。

---

## 5. 审计信息与工作区保护结果

### 5.1 审计基线

| 项 | 值 |
|---|---|
| 当前分支 | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 检查点，**未变**） |
| 审计日期 | 2026-11-26（Asia/Shanghai） |
| 审计方式 | 只读审计（git status / 源码 / 配置 / 测试 / 既有验收报告交叉核验） |

### 5.2 工作区保护结果

本次审计严格遵守「只读、仅新增交付文档」的最高优先级要求：

| 检查项 | 结果 |
|---|---|
| 是否检查 Git 分支、HEAD、工作区状态 | **是**（分支 `fix/thesis-workspace-delivery-rc1`，HEAD `02cb69c`） |
| 是否保护 RC1–RC6.3 既有代码与文档 | **是**（全部保留，未触碰） |
| 是否修改业务代码 | **否** |
| 是否修改数据库 Schema | **否** |
| 是否执行数据库迁移 | **否** |
| 是否执行代码格式化或自动修复 | **否** |
| 是否删除/覆盖已有文件 | **否** |
| 是否执行 `git reset` / `git clean` | **否** |
| 是否创建 commit | **否** |
| 新增内容 | **仅 `docs/delivery/` 下 4 份交付文档** |

> 审计开始时工作区已存在大量**未提交**的 RC2–RC6.3 工作（含已修改的 tracked 文件与大量 untracked 文件）。本次审计**未对其做任何改动、覆盖或清理**，仅在其上**新增** `docs/delivery/` 目录。

### 5.3 审计方法说明

- **代码核验**：直接读取核心模块源码，确认符号、签名与语义（如 `dag_scheduler.py` 的 `_detect_output_file`、`store.py` 的终态集合与迁移版本）。
- **配置核验**：从实际配置文件读取版本号（`package.json`、`Cargo.toml`、`tauri.conf.json`、`pytest.ini`、`requirements*.txt`）。
- **Schema 核验**：以脚本解析 `store.py::MIGRATIONS`，逐版本确认表与列，核对 v11/v12/v13 归属。
- **测试核验**：实际重跑离线测试套件与 RC6 证据专项测试，复现 RC5.1 的 13 项签名失败。
- **报告交叉核验**：将既有验收报告的声明与代码、测试逐项对照，发现差异如实记录（如架构审计文档中「Schema v6」「Provider Gateway PARTIAL」等**为历史快照，与当前实际不符**，本套文档以**当前代码**为准）。

---

## 6. 相关文档索引

**本套交付文档（`docs/delivery/`）**：

- `RESEARCHFORGE_PROJECT_OVERVIEW.md`
- `RESEARCHFORGE_TECHNICAL_DESIGN.md`
- `RESEARCHFORGE_DEVELOPMENT_STATUS.md`
- `RESEARCHFORGE_DELIVERY_README.md`（本文档）

**既有关键文档（供深入参考）**：

- 验收报告：`docs/acceptance/RC1_*.md` ～ `docs/acceptance/RC6.3_EVIDENCE_EXTRACTION_REPORT.md`
- 架构与设计：`docs/architecture/RESEARCHFORGE_HARNESS_ARCHITECTURE_AUDIT.md`、`docs/architecture/RC6_EVIDENCE_GRAPH_ARCHITECTURE.md`、`docs/architecture/RC6.3_PDF_EXTRACTION_DESIGN.md`
- 审计与风险：`docs/audit/FINAL_RISK_LIST.md`、`docs/audit/RELEASE_BLOCKERS.md`
- 架构决策：`docs/adr/`
- 发布就绪：`RELEASE_READINESS_REPORT.md`（仓库根）

---

## 7. 文档维护说明

- 本套文档的**结论随代码变更而变化**。若后续 RC 阶段（RC6.4–RC6.6）或可靠性修复落地，需**重新审计代码与测试**后同步更新，尤其应更新：
  - 《开发状态》的功能矩阵与测试结果；
  - 《技术设计》的 Agent 核验表、证据系统能力与「未核实内容汇总」；
  - 遗留问题清单（13 项测试签名失败、OCR PARTIAL 等）。
- **不得**为使文档与报告一致而**修改业务代码**；若报告与代码不一致，应**记录差异**。
