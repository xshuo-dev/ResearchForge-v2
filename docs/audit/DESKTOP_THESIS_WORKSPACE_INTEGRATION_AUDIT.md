# 桌面端论文工作区入口缺失审计（只读）

日期：2026-11-11
审计对象：`dist/ResearchForge-0.1.0-win-x64/researchforge-desktop.exe`（用户实际运行的是 `E:\rf-diag-run\researchforge-desktop.exe`，与前者字节相同）
Git HEAD：`3de685d`（2026-11-11 21:01:05 +0800）
本轮性质：**只读审计**。未修改任何源码、Cargo 配置、Tauri 配置，未重新编译、未重新打包、未删除文件、未改动数据库与用户数据。
证据副本：`E:\ResearchForge\.work\diagnostics\startup-crash-20261111\`（`ui-probe.json`、`ui-probe-live.json`、`ui-probe-panels.json`、`ui-user-launch.png`、`ui-probe.py`）。

---

## 0. 一句话结论

P3 论文工作区的**代码是真实的**（前端 561 行面板、15 个已注册 Tauri 命令、sidecar 16 条 thesis 路由分支、`runtime/thesis` 9 个业务模块、真实 DOCX 导出证据齐全），但**发行包根本没有携带运行它所需的 Python 运行时**：桌面壳启动 Python sidecar 时退回系统 `Python313\python.exe`，报 `ModuleNotFoundError: No module named 'runtime'`，sidecar 起不来；所有「实时」能力（本地执行 / 深度科研 / 论文工作室 / 扩展中心）因此整层不可用。用户看到的「P0-C 回放界面」是这套壳在没有 sidecar 时的默认空状态，而状态标签本身还是**硬编码**的。

三道叠加的根因：

| 编号 | 根因 | 位置 |
|---|---|---|
| R1 | 发行包不含 `runtime/` 与 `.venv`，sidecar 无法启动 | `apps/desktop/scripts/p7_installer.py::stage()`；`dist/` 目录树 |
| R2 | 论文入口被双重门禁锁死：需要 sidecar + 需要「本地执行」里选中的项目 | `packages/workbench-ui/src/Workbench.tsx:275`、`:328` |
| R3 | 界面状态文案硬编码为回放/未连接，掩盖了真实运行状态 | `apps/desktop/src-tauri/src/lib.rs:798-800`；`Workbench.tsx:245-246`；`RunView` 回放横幅 |
| R4 | 载荷目录重复嵌套自身一份（46 个文件里 23 个是副本，重复约 4.5 MB） | `dist/ResearchForge-0.1.0-win-x64/ResearchForge-0.1.0-win-x64/`；`p7_installer.py::package()` |

---

## 1. 必须回答的 9 个问题

### Q1. P3 论文工作区的代码是否真实存在？

**是，REAL。** 逐层可查：

| 层 | 文件 | 规模 |
|---|---|---|
| 页面 | `packages/workbench-ui/src/components/ThesisPanel.tsx` | 561 行，5 个标签页（章节/文献/证据/校对/导出） |
| PDF 预览 | `packages/workbench-ui/src/components/ThesisPanel.tsx` 内 `PdfViewer` | 同文件 |
| 客户端 | `apps/desktop/src/client.ts`（15 个 thesis `invoke` 方法 + `normalize*`） | 29 157 B |
| Tauri | `apps/desktop/src-tauri/src/lib.rs`（`thesis_call` 助手 + 15 个 `#[tauri::command]`，共 16 个 `fn thesis_*`） | — |
| sidecar | `runtime/sidecar/server.py:85` `self.thesis = ThesisService(store)`；`:270-356` `_thesis()` 内 **16 条路由分支** | 1 036 行 |
| 业务 | `runtime/thesis/{model,docx,literature,bibliography,evidence,numbering,review,pdf,service}.py` | docx 394 行、service 432 行、literature 482 行 |
| 存储 | `runtime/sidecar/store.py:160-196`（`thesis_projects` / `thesis_chapters` / `thesis_documents`，schema v5） | — |
| 测试 | `tests/integration/test_thesis_service.py`、`tests/unit/test_thesis_core.py`、`tests/unit/test_thesis_docx_review.py`、`tests/test_academic_regression.py` | — |

### Q2. 是否有完整可访问的 React 页面？

**代码上 REAL，可达性却是 BLOCKED。** `ThesisPanel` 是一个完整 overlay（`className="thesis-overlay"`），但它只在 `thesisOpen && live && selectedProjectId` 三者同时成立时渲染（`Workbench.tsx:328`）。实测点击「论文工作室」按钮：`wasDisabled: true`，点击后 `bodyHasThesisPanel: false`（`.work/diagnostics/startup-crash-20261111/ui-probe.json`）。

### Q3. Tauri 桌面程序是否注册了论文工作区路由？

**REAL。** 15 个命令注册在 `generate_handler!`（`lib.rs:1146` 起）：`thesis_create/load/save_chapter/set_template/export/search/verify/import_records/export_records/claims/add_claim/comments/add_comment/resolve_comment/diff/project_pdf`，全部经 `via_sidecar` 打到 `/v1/thesis...`（15 个真实路径模板）。注意 Tauri 这里是**命令调用**而非 SPA 路由——应用只有一个窗口，加载 `WebviewUrl::App("index.html")`（`lib.rs:1120-1124`），页面切换靠 React 状态（`thesisOpen`），不是 URL 路由。

### Q4. 用户能否从桌面导航进入论文工作区？

**不能（BLOCKED）。** 实测 DOM（`ui-probe.json`）：

```json
[{"text": "本地执行", "disabled": false},
 {"text": "深度科研", "disabled": false},
 {"text": "论文工作室", "disabled": true, "title": "请先在本地执行面板里选择一个项目"},
 {"text": "扩展中心", "disabled": false}]
```

入口按钮**存在**，但为禁用态；要解锁必须先有 `selectedProjectId`，而项目只能在「本地执行」面板里新建，新建又要 sidecar —— sidecar 已死，形成闭环死锁。

### Q5. DeepSeek 是否能够在论文工作区实际调用？

**MISSING（设计如此，但不是当前故障）。** `runtime/thesis/*.py` 中对 `deepseek`/`chat/completions`/`llm` 的匹配为 **0**；论文工作区的「文献检索」走 Crossref、」数字核验」走本地 verifier。模型调用只在 Agent 回合（`runtime/harness/agent_runner.py`，需要 `DEEPSEEK_API_KEY`，属「本地执行/深度科研」层）。因此即便修好 sidecar，论文工作区也不会调用 DeepSeek——这是产品分工，不是缺陷，但在对外描述里必须写清。

### Q6. Word 导出是否能生成真实 DOCX？

**REAL，有真实证据。** `evidence/p3_gate.json`：

```json
{"ok": true, "steps": {"chapters": 10, "export": {
   "head": "docx · 36.4 KB · 原生 docx",
   "path": "E:\\ResearchForge\\.tools\\p3-gate-projects\\论文门禁项目-9120fb\\thesis\\thesis.docx",
   "sha": "sha256 2efc179f12fbd37a10765903ec884b97be3bc420a1f01fd9736057966ae312db"}},
 "db": {"thesis_projects": 1, "thesis_chapters": 10, "thesis_documents": 6},
 "export_on_disk": true, "export_bytes": 37300}
```

由 `ThesisService.export()`（`runtime/thesis/service.py`）调用 `runtime/thesis/docx.py`（394 行）生成，非模板占位。

### Q7. 发行 ZIP 是否包含全部必要前端资源？

**前端资源 REAL（内嵌），运行所需后端资源 MISSING。**

- 前端：Tauri 把 `apps/desktop/dist/` 编进 exe（`index.html` 引用 `./app.js` + `./app.css`）；`apps/desktop/dist/` 被 `.gitignore:39` 忽略，属构建产物。两条独立证据：① 运行中的 exe 里**真实渲染出了**「论文工作室」按钮与 4 个入口（DOM 探针 `ui-probe.json`）；② 当前 `apps/desktop/dist/app.js`（7 423 991 B）内含 `论文工作室`、`thesis_create`、`thesis-overlay`。
- 后端：`dist/ResearchForge-0.1.0-win-x64/` 全树只有 `researchforge-desktop.exe`、`ResearchForgeSetup.exe`、`licences/**`（含 9 个第三方许可证正文与 `sbom.json`）——**没有 `runtime/`，没有 `.venv`**。`p7_installer.py::stage()` 只复制 exe、`LICENSE`、`LICENSE-note.txt`、`licences/sbom.json` 与第三方许可证。

### Q8. 为什么用户启动后只能看到 P0-C 回放界面？

因为「回放壳」是这套应用在 sidecar 缺失时**唯一能工作的部分**，而且它的状态文案是硬编码的。运行时证据：

`%APPDATA%\com.researchforge.desktop\audit.jsonl`（两次真实启动，21:22 与 21:26）：

```json
{"action":"sidecar_start_failed","detail":{"error":"sidecar did not become ready within 25s; stderr: C:\\Users\\<user>\\AppData\\Local\\Programs\\Python\\Python313\\python.exe: Error while finding module specification for 'runtime.sidecar' (ModuleNotFoundError: No module named 'runtime')"}}
```

`bootstrap` 实际返回值（`ui-probe-live.json`）：

```json
{"app": {"mode": "replay", "modeLabel": "历史事件回放", "liveRuntime": false},
 "root": "E:\\rf-diag-run",
 "store": {"dir": "C:\\Users\\<user>\\AppData\\Roaming\\com.researchforge.desktop"},
 "sidecar": null,
 "sidecarError": "sidecar did not become ready within 25s; stderr: ...No module named 'runtime'",
 "runs": 0}
```

链路：`lib.rs:1088-1092` 用 `root.parent()` 当 repo → `sidecar.rs:45-59` 找 `repo/.venv/Scripts/python.exe` 未命中 → 退回 PATH 的 `python`（Python 3.13）→ `PYTHONPATH=repo` 里没有 `runtime` 包 → `-m runtime.sidecar` 立即失败 → 25 s 后放弃 → `sidecarError` 被记录、`sidecar=None`。

而界面把这件事显示成「历史事件回放 · 非实时执行」「执行器 未连接」——`Workbench.tsx:245-246` 是**字面量**，`lib.rs:798-800` 的 `mode`/`liveRuntime` 也是**字面量**，与运行时状态无关。于是用户看到的就是一个声称为"回放"的壳：左侧「运行记录 0 / 未发现 execution.log」、中间「选择一个运行记录」、加上 P0-B 时期的回放横幅。

### Q9. 当前发布包与最新源码之间是否存在版本错位？

**有版本差，但没有功能性错位。**

| 项 | 值 |
|---|---|
| exe 构建时间 | 2026-11-08 16:42（对应提交 `ea99325`） |
| HEAD | `3de685d`（2026-11-11 21:01） |
| 该区间前端/后端源码改动 | `git log ea99325..HEAD -- packages/workbench-ui/src apps/desktop/src apps/desktop/src-tauri/src` → **空** |
| 唯一相关改动 | `121122a` 仅改 `apps/*/scripts/build.mjs`（CSS 拼接顺序，P7-19 可复现构建修复） |
| 结论 | 桌面 UI/壳代码与 HEAD 相同；**入口缺失不是版本错位造成的**，而是打包内容缺失 + 门禁设计 |

---

## 2. 端到端追踪（桌面入口 → 路由 → 页面 → API → 后端 → 存储 → 文件）

| 环节 | 实现位置 | 状态 | 证据 |
|---|---|---|---|
| 桌面入口按钮 | `Workbench.tsx:271-285` | **PARTIAL**：按钮存在，禁用 | `ui-probe.json` |
| 页面组件 | `ThesisPanel.tsx`（561 行，5 页签） | **REAL** | 代码 + `evidence/screenshots/p3-01..04` |
| 窗口/路由 | 单窗口 `index.html`，状态驱动 | **REAL** | `lib.rs:1120-1124` |
| Tauri 命令 | 15 个 `thesis_*` 命令 | **REAL** | `lib.rs` + `generate_handler!` |
| sidecar 路由 | `server.py:270-356` | **REAL** | 16 条 `parts[1] == "thesis"` 分支 |
| 业务服务 | `runtime/thesis/service.py` | **REAL** | 432 行 + 3 个测试文件 |
| 存储 | `thesis_projects/chapters/documents`（v5） | **REAL** | `store.py:160-196` |
| DOCX 导出 | `runtime/thesis/docx.py` | **REAL** | `p3_gate.json` 37 300 B / sha16 `2efc179f12fbd37a` |
| 文献检索 | `runtime/thesis/literature.py`（Crossref） | **REAL**（外网依赖） | `p3_gate.json` 三条真实检索记录 |
| DeepSeek 调用 | 不属于论文工作区 | **MISSING**（设计） | `runtime/thesis` 中 0 处模型引用 |
| 发行包可达性 | 缺 Python 运行时 | **BLOCKED** | `audit.jsonl`、`bootstrap.sidecar=null` |

在「有 sidecar 的仓库环境」里，整条链是通的（`p3_gate.py` 与 `p7_ux_gate.py` 都跑过真实窗口）；在「用户安装的真实发行包」里，链条在 sidecar 启动处断裂。

---

## 3. 桌面端与 Web 端的功能差异

| 能力 | 桌面（exe） | Web（`apps/web`） |
|---|---|---|
| 入口 | 单窗口 + 4 个 ghost button | `/` 回放工作台；`/cloud` 控制台 |
| `live` 客户端 | `main.tsx` 传入 `liveClient`（总是 truthy） | **未传**（`<Workbench client={webClient} />`），因此四个入口全为禁用 |
| 论文工作室 | 有代码、有按钮、需 sidecar + 项目 | **完全不可用**（无 live） |
| 云端控制台（P5/P6） | 无 | `/cloud` 真实可用（`tests/cloud/test_web_console.py` 4 passed） |

结论：**论文工作区只在桌面端存在，而桌面端当前不可用** —— 即没有任何一个交付形态能真正走到论文工作区。

### 2.1 载荷目录实测（本轮重新清点）

`dist/ResearchForge-0.1.0-win-x64/` 共 **46 个文件 / 9 947 476 B**，其中 **23 个是嵌套副本**（`ResearchForge-0.1.0-win-x64/ResearchForge-0.1.0-win-x64/**`，含第二份 `researchforge-desktop.exe` 4 579 328 B 与第二份 `ResearchForgeSetup.exe`）——即打包脚本把输出目录当成了自己的输入源（R4）。顶层 23 个文件里：exe 1 + setup 1 + 许可证与 NOTICES 21，**`runtime/` 与 `.venv/` 均不存在**（`has runtime dir: False | has .venv: False`）。

前端资源确实在 exe 内：`apps/desktop/dist/app.js` 7 423 991 B 含 `论文工作室`、`thesis_create`、`thesis-overlay`；`apps/web/dist/app.js` 7 626 869 B 含 `论文工作室` 与 `thesis-overlay` 但**不含** `thesis_create`（Web 客户端没有 15 个 live 方法）——这与“Web 端不传 live”的差异一致。

---

## 4. 最小修复方案（本轮不实施）

按「先让入口可达，再让状态诚实」排序：

**F1（必须）：让发行包携带运行时**
1. `apps/desktop/scripts/p7_installer.py::stage()` 增加 `runtime/`、`requirements.lock.txt` 与打包好的 venv（或内嵌 Python）到 payload；同步更新 `install-manifest.json` 的 `payloadFiles`。
2. `apps/desktop/src-tauri/src/lib.rs:1088-1091` 的 `repo = root.parent()` 改为「向上查找包含 `runtime/sidecar/__init__.py` 的目录」，找不到时用安装目录本身。
3. 让安装器写入 `RF_PYTHON`（指向随包 Python），`sidecar.rs:45-59` 已支持该变量。

**F2（必须）：解除论文入口死锁**
`Workbench.tsx:275` 的 `disabled={!live || !selectedProjectId}` 与 `:328` 的渲染条件，应允许「无项目时打开面板并由面板内『新建工作区』创建」；或启动时用 `GET /v1/thesis` 回填第一个工作区为 `selectedProjectId`。

**F3（应该）：状态诚实化**
- `lib.rs:798-800` 的 `mode`/`modeLabel`/`liveRuntime` 由 `self.sidecar.lock()` 实际状态推导，不再字面量。
- `Workbench.tsx:245-246` 的两个 chip 改读 bootstrap；`sidecarError` 非空时要显式展示失败原因与修复提示（现在错误只显示在面板内部，顶部永远是「未连接」）。

**F4（应该）：首发诊断**
sidecar 失败时给一个一次性诊断面板（显示 `RF_PYTHON`、解释器路径、`sidecarError` 全文），而不是静默降级到回放壳。

**F5（可选）：文档校正**
`RELEASE_READINESS_REPORT.md §3` 的安装步骤（「解压 → 安装 → 运行 → 点击四个入口」）必须补上「需要仓库内 `.venv` 与 `runtime/`」这一前提，或实现 F1 后删除该前提。

---

## 5. 修复后的真实验收标准

必须在**用户可执行的真实发行包**上验证，不能只在仓库里跑门禁：

1. 干净用户目录安装（`%LOCALAPPDATA%\ResearchForge`），**不设置任何 `RF_*` 环境变量**启动。
2. `bootstrap` 必须返回 `sidecar != null` 且 `sidecarError == null`；`audit.jsonl` 出现 `sidecar_start` 而非 `sidecar_start_failed`。
3. 「论文工作室」按钮在**未选项目**时也可点击（F2），面板内能新建工作区（10 章本科模板）。
4. 写一章正文 → 保存 → 关闭重开仍在（SQLite 落盘，`thesis_chapters` 行数 +1）。
5. 文献页点检索，返回真实 Crossref 结果（无网络时显示真实错误，不得静默为空）。
6. 导出 Word：磁盘上出现 >0 字节 docx，可被 `python-docx` 打开且章节数正确；记录 sha256 与字节数。
7. 状态诚实：顶部 chip 显示「实时执行」而不再是「历史事件回放」；停掉 sidecar 后必须显示失败原因。
8. 回归：`apps/desktop/scripts/p3_gate.py`、`p7_ux_gate.py`、`p4_gate.py` 全绿；`pytest -q` 维持 612 passed / 6 skipped 基线。
9. 新增门禁：断言发行包 payload 内含 `runtime/` 与可执行 Python，且 `missingLicenceText` 仍为 0。

---

## 6. 本轮限制与未证明事项

- **未修改任何代码、配置或构建产物**；仅在 `.work/diagnostics/startup-crash-20261111/` 写入诊断脚本、JSON 与截图。
- 未重新运行全量 `pytest`：本轮引用的是 `RELEASE_READINESS_REPORT.md §7` 记录的历史运行（612 passed、6 skipped），非本轮复跑。
- 未在「安装到 `%LOCALAPPDATA%` 后双击」的形态下复现：用户运行的 `E:\rf-diag-run` 副本已达到同样的 sidecar 失败态（`audit.jsonl` 两次同样错误），因此结论不依赖安装位置；但安装形态仍需在 F1 修复后按第 5 节重新验收。
- 未验证 ARC 23 阶段引擎（与本问题无关，见 `docs/execution/P7-F-product-integrity.md`）。
- 论文工作区在「sidecar 正常」时的完整可用性由 `p3_gate.py` 记录（10 章、真实检索、真实 docx），但那是在**仓库目录**中运行的；发行包形态下仍属 **BLOCKED**。
