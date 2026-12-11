# ResearchForge 0.1.1-rc1 发行包验收报告

日期：2026-11-22
基线 HEAD：`3de685d6b348696196a1be1dcbb81f3e3e0fc814`
修复分支：`fix/thesis-workspace-delivery-rc1`
验收对象：`ResearchForge-0.1.1-rc1-win-x64`（内部测试候选，**未签名、未公开分发**）
验收性质：**脱离源码仓库**，在独立目录 `E:\rf-rc1-accept\ResearchForge-0.1.1-rc1-win-x64` 运行实测。

> **口径声明**：本报告严格区分「开发环境测试通过 / 桌面发行包测试通过 / 历史回放模式 / 真实 Agent 实时执行 / 内部测试版本 / 正式发行版本」。
> **任何 BLOCKED 项不得伪装成 PASS。** 本轮 **AI 论文写作为 BLOCKED**，不宣称通过。

---

## 0. 一句话结论

**桌面发行包 `ResearchForge-0.1.1-rc1` 在独立目录中真实可用**：无 `RF_*` 环境变量、不依赖源码仓库与开发 `.venv`、不依赖系统 Python，双击 EXE 后 Sidecar 1.48 s 内就绪并稳定运行满 30 分钟；
论文工作区可**在不选择项目时直接打开**、可新建工作区、创建章节、写入内容、保存、重启后内容仍在；文献可**真实调用 Crossref** 并保存，DOCX 可真实导出并打开。
**AI 论文写作为 BLOCKED**（F6 审计确认论文侧无真实模型调用链，本轮未实现，未验证）。

---

## A. 启动验收

### A.1 环境隔离

- **未设置任何 `RF_*` 环境变量**（验收脚本记录 `env_rf_keys: []`）。
- **不依赖 `E:\ResearchForge` 源码仓库**：整个验收在 `E:\rf-rc1-accept\` 独立目录进行。
- **不依赖开发环境 `.venv`**：使用的 Python 解释器是发行包自带 `python\python.exe`，来源标记为 `packaged`。
- **不依赖系统 Python**：发行包内已绑定独立 CPython 运行时，`runtime.rs` 在 release 模式**不回退**到系统 `PATH`。

### A.2 双击 EXE 启动

- 直接启动发行包内 `researchforge-desktop.exe`（`Start-Process`，`-WindowStyle Hidden`，无额外参数）。
- **Sidecar 就绪耗时 1.48 s**（< 30 s）。
- 实际启动的 Python 可执行文件：`E:\rf-rc1-accept\ResearchForge-0.1.1-rc1-win-x64\python\python.exe`，版本 **Python 3.12.14**。
- `PYTHONPATH`：`E:\rf-rc1-accept\ResearchForge-0.1.1-rc1-win-x64`（发行包根目录）。
- 解释器来源：`packaged（随发行包分发）`。
- 启动早期状态显示 `正在初始化` / `执行器 正在启动`；就绪后切换为 `实时执行已连接` / `执行器已连接 :<port>`。

### A.3 30 分钟稳定性

30 分钟稳定性监视脚本 `apps/desktop/scripts/rc1_stability.ps1` 直接以发行包 EXE 为子进程运行，每 60 s 通过 CDP 探针 `rc1_stability_probe.py` 读取顶栏状态芯片，确认应用未崩溃且 Sidecar 保持实时连接。

> **脚本修正说明**：本监视脚本先前存在两处缺陷，本轮已修复并重跑：
> 1. 探针调用误用 `-- $port`，导致 Python 把 `"--"` 当成端口而抛 `ValueError`（stderr 被抑制，探针返回空 → `live=0`）；已改为 `$port`。
> 2. PowerShell 变量大小写不敏感，数据字典变量 `$report` 覆盖了路径变量 `$REPORT`，导致 `Set-Content -Path` 收到字典对象、JSON 未落盘；已将数据变量改名为 `$reportData`。
> 修复后重新执行完整 30 分钟监视，结果写入 `evidence/rc1_stability.json`。

**稳定性结果**（`evidence/rc1_stability.json`）：

| 项 | 值 |
| --- | --- |
| 目标时长 | 1800 s |
| 实际运行 | **1810.6 s** |
| 是否存活 | **survived = true**（`crash_seconds = null`，无崩溃） |
| 检查总次数 | 60（每 30 s 一次） |
| CDP 探针次数 | 30（每 60 s 一次） |
| 探针判定实时连接 | **30 / 30（全部 live）** |
| 应用 pid / CDP 端口 | 34292 / 51242 |
| 起止 UTC | 1795341467.57 |
| 原始日志 | `evidence/logs/rc1_stability.out.log`、`evidence/logs/rc1_stability.err.log` |

监视期间应用未退出，Sidecar 在每一轮探针中均报告 `实时执行已连接`。**未崩溃、无重启，满足「至少稳定运行 30 分钟」。**

### A.4 结论

| 验收项 | 要求 | 结果 |
| --- | --- | --- |
| 无 `RF_*` 环境变量 | 不设置 | **PASS** |
| 不依赖源码仓库 | 不依赖 `E:\ResearchForge` | **PASS** |
| 不依赖开发 `.venv` | 不依赖 | **PASS** |
| 不依赖系统 Python | 不依赖 | **PASS** |
| 双击发行版 EXE | 可直接启动 | **PASS** |
| Sidecar < 30 s ready | < 30 s | **PASS（1.48 s）** |
| 稳定运行 ≥ 30 分钟 | ≥ 30 min | **PASS（见 §A.3）** |

---

## B. 论文工作区验收

证据：`evidence/rc1_acceptance.json`；截图 `evidence/screenshots/rc1-01..06`。

| 验收项 | 要求 | 结果 | 证据 |
| --- | --- | --- | --- |
| 打开论文工作室 | 可进入 | **PASS** | `rc1-02-studio-no-project.png` |
| 不选择项目也能进入 | 无项目门禁 | **PASS**（`thesis_overlay_present: true`，未选项目即打开真实 ThesisPanel） | 同上 |
| 新建论文工作区 | 可新建 | **PASS**（创建项目 `prj_9f4d03883f08`） | `rc1-03-chapters.png` |
| 创建章节 | 可建章 | **PASS**（创建后共 10 章） | 同上 |
| 写入实际内容 | 可写入 | **PASS**（写入摘要正文并保存，提示 `已保存 摘要（版本 1）`） | 同上 |
| 保存 | 可保存 | **PASS** | `save_notice` |
| 关闭应用 | 可关闭 | **PASS** | — |
| 重新打开 | 可重开 | **PASS** | — |
| 验证内容仍然存在 | 持久化 | **PASS**（重启后章节仍为 10，正文 `body_after_restart` 与写入一致，`body_persisted: true`） | `rc1-06-restart-content.png` |

数据库落盘证据：`C:\Users\<user>\AppData\Roaming\com.researchforge.desktop\sidecar\researchforge.db` 中
`thesis_projects=1`、`thesis_chapters=10`、`thesis_documents=5`。

> 论文工作区为**真实 ThesisPanel**，**未使用静态假页面**；新建工作区的章节正文来自静态骨架模板（`ThesisProfile.create()`），这是**模板内容**而非 AI 写作，**不记为 AI 写作**（见 §D）。

---

## C. 文献与 DOCX 验收

### C.1 Crossref 真实请求

- 文献检索**真实调用 Crossref**（`prov: crossref · 921ms`），返回真实结果：
  - `Is Attention All You Need?` — Patrick Mineault · 2025（unverified）
  - `Attention Is All You Need: An Analysis Of The Valuation Of Artificial Intelligence Tokens` — Mfon Akpan · 2024（unverified）
  - `All You Need Is LSD` — Leo Butler · 2018（unverified）
- 文献可保存入库（`thesis_documents=5`）。

### C.2 DOCX 导出

| 项 | 值 |
| --- | --- |
| 导出方式 | 原生 docx（`python-docx`） |
| 生成路径 | `C:\Users\<user>\AppData\Roaming\com.researchforge.desktop\projects\rc1-验收论文项目-163fb6\thesis\thesis.docx` |
| 文件大小 | **37200 B**（36.3 KB） |
| SHA256 | `8575340b2bdfe4749c55c79d943ffb6ab3be03867f6bc69b002874dd6d044c27` |
| 是否可打开 | **是**（`docx_opens: true`，解析出 15 个段落） |

---

## D. AI 写作验收 —— **BLOCKED（不宣称通过）**

**状态：BLOCKED。**

F6 审计（`docs/audit/AI_WRITING_INTEGRATION_AUDIT.md`）逐层追踪
论文工作区 UI → 前端命令 → Tauri 命令 → sidecar 路由 → 后端业务服务 → 模型层 → DeepSeek API → 保存到章节，
确认**论文侧没有任何模型调用点**：`runtime/thesis/*.py`、`ThesisService`、thesis 路由均无模型调用；
全仓库唯一 DeepSeek 调用链在 `runtime/harness/agent_runner.py`（通用 Agent 回合），**论文工作区未接入**。

五项能力逐项判定：

| 能力 | 判定 |
| --- | --- |
| 1. 生成论文大纲 | **MISSING**（大纲来自静态 `SKELETONS`，非模型生成） |
| 2. 生成章节初稿 | **MISSING** |
| 3. 根据已选文献辅助写作 | **MISSING** |
| 4. 改写、扩写和润色 | **MISSING** |
| 5. 将生成内容保存到对应章节 | **MISSING（链路存在、无上游）** |

按任务书要求，本轮**仅提交最小集成方案，未擅自实现**，未新增第二套模型客户端、未重构 Agent 架构。
因此**未配置 DeepSeek API Key、未发起真实论文写作请求、未验证返回内容保存到章节**，`evidence/rc1_acceptance.json` 中 `ai_writing.status = "BLOCKED"`。

> **不把静态模板生成或模拟响应标记为 AI 写作**：新建工作区的模板正文、DOCX 导出均为真实但**非模型**产出，不计入 AI 写作。

---

## E. 回归验收

| 检查 | 要求 | 结果 | 证据 |
| --- | --- | --- | --- |
| `p3_gate.py` | 论文工作区门禁 | **PASS**（`ok:true`：10 章、真实 Crossref、真实 DOCX） | `evidence/p3_gate.json` |
| `p4_gate.py` | 研究门禁 | **PASS**（`ok:true`，artifacts 齐备、审批流程完整） | `evidence/p4_gate.json` |
| `p7_ux_gate.py` | UX 门禁 | **PASS**（`ok:true`：无控制台错误、Esc 关闭、可访问名、焦点可见、无溢出、文本缩放） | `evidence/p7_ux.json` |
| Python 单元测试 | 完整相关测试 | **PASS**（pytest 108 passed / 1 skipped；论文相关 28 passed） | `docs/audit/STARTUP_RUNTIME_FIX_REPORT.md` §6 |
| Rust 测试 | `cargo test` | **PASS**（9 passed / 0 failed） | 同上 |
| TypeScript 检查 | `npm run typecheck` | **PASS** | 同上 |

> 注：`p7_ux_gate.py` 的 `focus_is_visible` 曾出现一次瞬时时序抖动，复跑连续 3 次全绿，判定为程序化 `:focus-visible` 检查的时序问题，**非回归**。

---

## F. 发行包结构与产物

发行包目录：`dist\ResearchForge-0.1.1-rc1-win-x64`（独立验收副本位于 `E:\rf-rc1-accept\ResearchForge-0.1.1-rc1-win-x64`）。

| 项 | 值 |
| --- | --- |
| 总文件数 | 24515 |
| `python\`（发行版独立 Python 运行时） | 24339 文件（CPython 3.12.14 基线） |
| `runtime\`（应用 Python 依赖 + 运行配置） | 152 文件 |
| `licences\` | 21 文件 |
| `researchforge-desktop.exe` | 4609536 B，SHA256 `694F37665620B7B3EE9DF59AAE6EBEAD9B96B0F03633062561D36F8DA794764B` |
| `ResearchForgeSetup.exe`（安装器） | 13824 B，SHA256 `DE79DF7568F8DAFDDF4DC057C3277A3797E8C69902AD2767DB9955B8056BD217` |
| 便携 ZIP | `dist\ResearchForge-0.1.1-rc1-win-x64.zip`，194220642 B，SHA256 `1BB76BEEDB93050B54EDE8730A4845EDC8AA3611233298C4C82F6322CFAC5785` |
| 运行时清单 | `RUNTIME.json`：Python 3.12.14、2777 个基线文件、194 个锁定发行、锁 SHA `a42fccd8d9cfadd331cf1b8e5b1ee32743f82c99605a94c101472d348e55adb1` |

依赖版本**全部锁定**（`runtime/requirements-desktop.txt`，194 项），保证其他 Windows 机器可重复构建。

**0.1.0 保护**：`0.1.0` 发行包（用户副本 `E:\rf-diag-run\researchforge-desktop.exe`，SHA256 `4C9D7A...`）**未覆盖、未删除**；`dist\` 仅新增 `0.1.1-rc1`。

---

## G. 未解决问题

1. **AI 论文写作 BLOCKED**：论文侧无真实模型调用链，本轮未实现（最小集成方案见 `AI_WRITING_INTEGRATION_AUDIT.md` §4）。**不得宣称 AI 论文写作验收通过。**
2. **真实 Agent 回合未验证**：Sidecar 实时已连接，但 `DEEPSEEK_API_KEY` 未配置，未发起真实模型回合；该能力属「真实 Agent 实时执行」，本轮**部分可用**。
3. **正式发行版本未达成**：`0.1.1-rc1` 为**内部测试候选**，无代码签名、无法律文本审查、无第二台机器验证，**未公开分发**。
4. 稳定性脚本两处缺陷（`-- $port`、变量名碰撞）已修复并重跑；旧的未落盘运行不作证据。

---

## H. 验收结论

| 验收项 | 结论 |
| --- | --- |
| A. 启动 | **PASS** |
| B. 论文工作区 | **PASS** |
| C. 文献与 DOCX | **PASS** |
| D. AI 写作 | **BLOCKED（不宣称通过）** |
| E. 回归 | **PASS** |

**总体**：`ResearchForge-0.1.1-rc1` 作为**内部测试候选**，核心交付（Sidecar 发行、论文工作区、文献、DOCX、回归）**通过**；**AI 论文写作明确为 BLOCKED**，未伪装成 PASS。**未公开发布、未分发。**

