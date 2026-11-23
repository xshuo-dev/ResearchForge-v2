# ResearchForge 全量产品验收报告（FULL_PRODUCT_ACCEPTANCE_REPORT）

日期：2026-11-23
基线 HEAD：`97ba8357ddebf8d13fdb10c7a80f72f9a460be07`
修复分支：`fix/thesis-workspace-delivery-rc1`
验收对象：`ResearchForge-0.1.2-rc1-win-x64`（内部测试候选，**未签名、未公开分发**）

> **口径声明**：严格区分「开发环境测试通过 / 桌面发行包测试通过 / 历史回放模式 / 真实 Agent 实时执行 / 内部测试版本 / 正式发行版本」。
> **任何 BLOCKED 项不得伪装成 PASS。** 真实 DeepSeek / 真实 Agent 任务 / 论文 AI 写作真实端到端因无 `DEEPSEEK_API_KEY` 记 **BLOCKED**。

---

## 0. 一句话结论

**自动化验收整体通过，真实外部调用部分如实记为 BLOCKED。**
Python 619 passed / 6 skipped、Rust 9 passed、P3/P4/P7 门禁全部通过、独立发行包 rc2 在脱离源码仓库的独立目录中真实可用（Sidecar 4.9 s 就绪、论文工作区不选项目可打开、真实 Crossref、DOCX 真实导出并打开、重启后内容仍在、30 分钟稳定监视）。
**真实 DeepSeek 调用、真实 Agent 任务、论文 AI 写作真实端到端为 BLOCKED**（无 API Key）；**前端 TypeScript 检查为 PASS**（退出码 0，见 §D）。

---

## A. 基线与隔离

| 项 | 值 |
| --- | --- |
| 任务基线 HEAD | `97ba8357ddebf8d13fdb10c7a80f72f9a460be07`（本轮任务开始时） |
| 验收落盘分支 | `fix/thesis-workspace-delivery-rc1`（tip 为本报告收尾文档提交） |
| 本轮实现提交 | `b0d8566` F6 真实 AI 写作链路；`60d7b0c` 验收报告与 rc2 证据；`2e66503` UI 配套文档 |
| 发行版本 | `0.1.2-rc1`（`Cargo.toml` / `tauri.conf.json` 由 `0.1.1-rc1` 提升） |
| 保留版本 | 用户 0.1.0 可执行副本 `E:\rf-diag-run\researchforge-desktop.exe`（4,579,328 B）**未覆盖、未删除**；`dist/` 下 `ResearchForge-0.1.1-rc1-win-x64`（+zip）**未覆盖、未删除**，仅**新增** `ResearchForge-0.1.2-rc1-win-x64`；全部历史证据保留 |

---

## B. Python 全量测试

- 命令：`.venv\Scripts\python.exe -m pytest -q`
- 结果：**619 passed, 6 skipped**（306.10 s）
- 日志：`.tools/acceptance/pytest_full.log`
- 含 F6 新增 `tests/unit/test_thesis_writing.py`（7 项）。

## C. Rust 测试

- 命令：`cargo test --release`
- 结果：**9 passed, 0 failed**
- 日志：`.tools/acceptance/cargo_test_rc2.log`

## D. 前端 TypeScript 检查 —— **PASS**

- 命令：`npm run typecheck`（= `tsc --noEmit -p apps/desktop/tsconfig.json && tsc --noEmit -p apps/web/tsconfig.json`）
- **结果：退出码 0，无任何 TypeScript 错误。** 日志：`evidence/logs/typecheck_rc2_verify.log`（复核）、`evidence/logs/typecheck_rc2.log`。
- 该检查此前记 **BLOCKED**：同一工作区内另一个进行中的前端改造任务（「Enterprise UI 2.0 品牌重塑」）的未提交文件（`packages/workbench-ui/src/components/**`、`packages/workbench-ui/src/Workbench.tsx`）导致 `tsc` 报 160 个错误。**当时本任务范围内文件 0 错误，未虚报 PASS。**
- **该前端改造任务现已落定并提交**（`5df94ad`、`5c13df3`、`c1b277b`、`b5b686e`、`273f499`），其树已自洽，`packages/workbench-ui/**`、`packages/contracts/**`、`apps/desktop/src/client.ts` 的导入与类型接线齐备。重跑后错误归零。
- **本轮任务未修改该并发任务的任何文件；本检查的 PASS 来自该任务落定后的真实重跑结果。**

## E. P3 / P4 / P7 回归

| 门禁 | 结果 | 关键证据 |
| --- | --- | --- |
| P3 论文工作区 | **ok: true** | `evidence/p3_gate.json`：打开工作区、10 章、保存「已保存 摘要（版本 1）」、3 条真实 Crossref、DOCX 37,300 B、sha16 `5d668bc7e16f040c` |
| P4 深度科研 | **ok: true** | `evidence/p4_gate.json`：11/11 checks true，真实 6 阶段运行 `rr_1d41fb498ffc4877`、审核门、指标核验、真实 PNG/JSON/MD 产物 |
| P7 UX | **ok: true** | `evidence/p7_ux.json`：8/8 checks true（无控制台错误、Escape 关闭、可访问名称、焦点可见、1280×720 与 4K 无溢出、文本缩放、四工作区可见） |

## F. 后端验收（`.tools/acceptance/full_acceptance.py`，2026-11-23T11:07）

证据：`.tools/acceptance/full_acceptance.out.json`

| 项 | 状态 | 证据 |
| --- | --- | --- |
| 论文持久化与恢复 | **REAL** | 10 章，重启后正文仍在 |
| DOCX 生成并打开 | **REAL** | 37,049 B，sha256 `eb4a6acf58e27acfc2050d695a703464eb2d7c5173e3adde02c918ef2f29ddb5`，17 段，`fallback: false` |
| Crossref 真实检索 | **REAL** | 796 ms，3 条结果，首条「Is Attention All You Need?」 |
| DeepSeek 真实 API | **BLOCKED** | `DEEPSEEK_API_KEY` 未设置 |
| Agent 真实任务 | **BLOCKED** | `DEEPSEEK_API_KEY` 未设置 |
| 论文 AI 写作真实端到端 | **BLOCKED** | `DEEPSEEK_API_KEY` 未设置 |

## G. 独立发行包验收（rc2，脱离源码仓库）

验收在**独立目录** `E:\rf-rc2-accept\ResearchForge-0.1.2-rc1-win-x64` 运行，脚本 `apps/desktop/scripts/rc2_acceptance.{py,ps1}`。证据：`evidence/rc2_acceptance.json`、`evidence/logs/rc2_acceptance_run.log`、截图 `evidence/screenshots/rc2-*.png`。

**环境隔离**：

- 未设置任何 `RF_*` 环境变量（`env_rf_keys: []`）。
- 不依赖 `E:\ResearchForge` 源码仓库。
- 不依赖开发环境 `.venv`，不依赖系统 Python。

**启动（A）**：

| 项 | 值 |
| --- | --- |
| 双击 EXE 启动 | 直接启动 `researchforge-desktop.exe` |
| Sidecar 就绪 | **4.9 s**（< 30 s） |
| 实际 Python | `E:\rf-rc2-accept\ResearchForge-0.1.2-rc1-win-x64\python\python.exe` |
| Python 版本 | **3.12.14** |
| 解释器来源 | `packaged（随发行包分发）` |
| 顶栏状态 | `实时执行已连接` / `执行器已连接 :61036` / `v0.1.2-rc1` / `Python 3.12.14` |

**论文工作区（B）**：

- **不选择项目也能打开论文工作室**（`thesis_open_no_project` 通过，`thesis_overlay_present: true`）。
- 新建论文工作区 → 进入项目（`prj_e270c44ddd7a`）。
- 创建 **10 个章节**，写入实际内容并保存（「已保存 摘要（版本 1）」）。
- 关闭应用、重新打开 → **内容仍在**（`chapters_after_restart: 10`、`body_persisted: true`）。

**文献与 DOCX（C）**：

- **真实调用 Crossref**：3 条真实结果（首条「Is Attention All You Need?」），来源 `crossref · 905ms`，已保存。
- **导出 DOCX**：37,200 B，sha256 `668ae03bbfecbbe340076cebd219442f40660d4249b4dbf878876276821d8b88`，15 段，**`docx_opens: true`**。
- 实际路径：`...\projects\rc2-验收论文项目-872afe\thesis\thesis.docx`。

**AI 写作（D）**：**BLOCKED**（`DEEPSEEK_API_KEY` 未设置）。rc2 证据中 `ai_writing.status = "BLOCKED"`，未宣称通过。

## H. 30 分钟稳定性监视

- 脚本：`apps/desktop/scripts/rc2_stability.ps1`（直接以发行包 EXE 为子进程，CDP 探针 `rc2_stability_probe.py`）。
- 目标时长 1800 s，每 60 s 探针一次顶栏实时连接状态。
- 证据：`evidence/rc2_stability.json`、`evidence/logs/rc2_stability_run.log`。

| 项 | 值 |
| --- | --- |
| 应用 PID | `35492`（发行包 `researchforge-desktop.exe`，CDP 端口 63406） |
| 目标时长 | 1800 s |
| 实际运行 | **1811.2 s** |
| 是否存活 | **`survived: true`**（无崩溃，`crash_seconds: null`） |
| 检查次数 | 60（其中探针 30 次） |
| 探针实时连接 | **30 / 30 次 `live: true`**（每次均检测到顶栏「实时执行已连接」芯片） |
| stderr | 空（无崩溃、无报错） |

**结果：PASS。** 发行包 EXE 在无任何 `RF_*` 环境变量、脱离源码仓库与开发环境 `.venv`、不依赖系统 Python 的独立目录中，连续稳定运行超过 30 分钟，Sidecar 实时连接全程保持。监视结束后应用被干净终止。

## I. 真实外部调用验收汇总

| 项 | 状态 | 原因 |
| --- | --- | --- |
| 真实 DeepSeek API | **BLOCKED** | 无 `DEEPSEEK_API_KEY` |
| 真实 Agent 任务 | **BLOCKED** | 无 `DEEPSEEK_API_KEY` |
| 论文 AI 写作真实端到端 | **BLOCKED** | 无 `DEEPSEEK_API_KEY`（代码链路已 REAL） |
| Crossref | **REAL** | 已实测 |
| DOCX | **REAL** | 已实测并打开 |

## J. 验收总表

| 验收项 | 状态 |
| --- | --- |
| Python 全量测试 | **PASS**（619/6） |
| Rust 测试 | **PASS**（9/9） |
| P3 / P4 / P7 回归 | **PASS** |
| 独立发行包启动 / 论文工作区 / 文献 / DOCX / 持久化 | **PASS** |
| 30 分钟稳定性 | **PASS**（1811.2 s，30/30 探针实时连接，无崩溃） |
| 前端 TypeScript 检查 | **PASS**（退出码 0，无错误） |
| 真实 DeepSeek / Agent / AI 写作端到端 | **BLOCKED（无 API Key）** |
