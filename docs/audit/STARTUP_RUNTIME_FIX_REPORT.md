# 启动运行时修复报告（F1 / F3 / F4）

日期：2026-11-22
基线 HEAD：`3de685d6b348696196a1be1dcbb81f3e3e0fc814`（2026-11-11 21:01:05 +0800，分支 `fix/thesis-workspace-delivery-rc1`）
修复分支：`fix/thesis-workspace-delivery-rc1`
发行目标：`ResearchForge-0.1.1-rc1-win-x64`

---

## 0. 一句话结论

发行包**此前根本不携带 Python 运行时**，sidecar 退回系统 `Python313` 后报 `ModuleNotFoundError: No module named 'runtime'`，
所有「实时」能力整层不可用，界面状态还是硬编码的回放/未连接。本轮把**独立、锁定的 CPython 发行运行时**打进发行包，
并让运行状态全部来自真实生命周期。修复后，在完全脱离源码仓库的独立目录中，**双击发行版 EXE，sidecar 1.48 秒内就绪**，
顶部状态从「正在初始化 / 执行器 未连接」变为「**实时执行已连接 / 执行器已连接**」，并且能显式展示真实错误、不再伪装回放。

---

## 1. 实施前保护

| 项 | 结果 |
|---|---|
| Git 工作区检查 | 分支 `fix/thesis-workspace-delivery-rc1`，基线 `3de685d`；改动全部为本轮新增/修改，无用户数据文件 |
| 记录 HEAD / 分支 / 未提交文件 | 见上；修复前先记录 `3de685d` |
| 独立修复分支 | 已存在并基于基线；本轮全部改动在该分支上累积 |
| 保留 0.1.0 发行包 | **未覆盖、未删除**；`dist/` 下仅新增 `ResearchForge-0.1.1-rc1-win-x64` |
| 备份配置/数据结构 | `evidence/test-appdata-backup-20261122-*` 保留了测试期 APPDATA 副本；未删除论文数据、数据库、配置、历史执行记录 |
| 本轮可修改范围 | 见第 8 节「修改文件列表」 |

---

## 2. F1：Python Sidecar 发行打包

### 2.1 真实依赖排查

`runtime/` 是 Python 包树，sidecar 需要 `runtime.sidecar` 等模块；依赖来自 `requirements-desktop.txt`（锁定版）。
发行包此前只带 exe + 许可，**既没有 `runtime/` 也没有解释器**，于是退回系统 Python。

### 2.2 选型：可重复构建的独立 Python 发行运行时

采用**独立 CPython 发行运行时（私有解释器）**，而不是复制开发机 `.venv`：

- 解释器来源：`uv` 管理的 CPython **3.12.14**（`cpython-3.12.14-windows-x86_64-none`），`RUNTIME.json` 记录了来源解释器与锁定哈希。
- 依赖用**锁定**清单安装（`requirements-desktop.txt` + 锁文件，`lockSha256 = a42fccd8d9cfadd331cf1b8e5b1ee32743f82c99605a94c101472d348e55adb1`），
  共 194 个受管发行包、2 777 个基础文件、106 个 `runtime/` 文件，构建脚本见 `scripts/rc1_build_runtime.py`。
- **不复制开发机绝对路径依赖的 `.venv`**：payload 内的 `python/` 与 `runtime/` 都是构建产物，可重复构建。

### 2.3 运行时路径解析（开发 / release 分叉）

新增 `apps/desktop/src-tauri/src/runtime.rs::locate()`，解析顺序：

1. `RF_PYTHON`（显式覆盖，门禁与便携安装用，始终最高优先，来源 `override`）；
2. **发行包内解释器** `<安装目录>/python/python.exe`（来源 `packaged`）；
3. 源码检出旁的 `.venv`（来源 `repository`，仅当仓库包树在 exe 旁时）；
4. `PATH` 上的 `python` —— **仅 debug 构建**（`cfg!(debug_assertions)`），release **绝不**静默回退。

- 定位优先使用 `resource_dir`/exe 所在目录向上查找含 `runtime/sidecar/__init__.py` 的目录（`repo_candidates()`），
  不再依赖开发机 `root.parent()` 的绝对路径。
- release 找不到可用解释器时**返回明确错误**，错误信息包含：Python 路径、尝试来源、缺模块/初始化错误、退出码与 stderr，
  不再伪装成回放模式。

### 2.4 记录实际启动的 Python 路径 / 版本 / Sidecar 结果

`sidecar.rs` 记录 `python_version / python_source / packaged / ready_ms`；`runtime.rs` 记录每次尝试（`attempts`）。
诊断面板与 `bootstrap` 都读取这些真实字段（见 F4）。

实际启动记录（独立发行包，见 `RELEASE_0.1.1_RC1_ACCEPTANCE.md`）：

```
Python 路径  = E:\rf-rc1-accept\ResearchForge-0.1.1-rc1-win-x64\python\python.exe
Python 版本  = 3.12.14
解释器来源  = packaged（随发行包分发）
PYTHONPATH   = E:\rf-rc1-accept\ResearchForge-0.1.1-rc1-win-x64
Sidecar      = 已就绪 pid 12968 · 127.0.0.1:59844 · 493 ms
```

### 2.5 无法启动时的明确错误

`runtime::locate` 失败时返回结构化字符串（路径、尝试列表、错误）；sidecar spawn 失败写入 `sidecar_error`，
`bootstrap` 以 `mode="failed"` + `sidecarError` 原文返回，UI 显示「运行时初始化失败」并展示真实原因，**不降级为回放**。

---

## 3. F3：运行状态修正（去除硬编码）

### 3.1 移除的硬编码

- 顶部状态 chip 原先固定为「历史事件回放 · 非实时执行」「执行器 未连接」（`Workbench.tsx`）。
- `lib.rs::bootstrap` 原先固定返回 `mode="replay" / modeLabel="历史事件回放" / liveRuntime=false`。

### 3.2 状态来源

`lib.rs::bootstrap` 现在由**真实生命周期**推导 `mode`：

| 条件 | mode | 文案 |
|---|---|---|
| sidecar 已就绪（`sidecar_info.is_some()`） | `live` | 实时执行已连接 |
| 操作者显式 `RF_REPLAY_MODE` 时 | `replay` | 历史事件回放 |
| 已尝试启动且产生错误（`sidecar_error.is_some()`） | `failed` | 运行时初始化失败 |
| 启动前窗口 | `initializing` | 正在初始化 |

`「正在关闭」` 由 sidecar 生命周期在关闭流程中体现（sidecar 停掉后不再满足 `is_some()`，回到非 live 态）。

### 3.3 要求对照

- sidecar ready 后显示实时执行：**满足**（验收实测 `实时执行已连接`）。
- sidecar 启动失败显示真实错误：**满足**（`sidecarError` 原文 + 诊断面板）。
- 回放模式只在确实回放时显示：**满足**（仅 `RF_REPLAY_MODE` 才为 `replay`）。
- 不只改 UI 标签：**满足**（状态来源改为 `bootstrap` 真实字段，前端只读）。
- 重启应用后正确恢复：**满足**（每次启动重新解析运行时并重连 sidecar，验收做了重启验证）。

---

## 4. F4：启动诊断面板

新增 `RuntimePanel.tsx` 与 Tauri 命令 `runtime_info` / `retry_sidecar`，展示用户可理解的运行信息：

- Python 运行时路径、Python 版本、解释器来源（override/packaged/repository/path）
- Sidecar 状态（pid / 端口 / 就绪耗时）、Sidecar 错误
- API 服务状态（loopback 健康应答）
- 当前工作区根、Shell 版本、最近采集时间
- **仅暴露 `apiKeyPresent`（布尔），不展示任何 API Key / 密码 / 令牌**

入口：顶部第一个状态 chip（`.status-chip.diag`）可点击打开诊断面板，并提供「重试 Sidecar」按钮。

---

## 5. 验收证据摘要

完整验收见 `RELEASE_0.1.1_RC1_ACCEPTANCE.md`。关键证据：

- 启动到 live：**1.48 s**（< 30 s 要求）。
- 无 `RF_*` 环境变量、不依赖 `E:\ResearchForge`、不依赖开发 `.venv`、不依赖系统 Python。
- 顶部 chip 启动前 `正在初始化 / 执行器 正在启动 / v0.1.0 / Python —`，就绪后 `实时执行已连接 / 执行器已连接 :53279 / v0.1.1-rc1 / Python 3.12.14`。

---

## 6. 回归

- `p3_gate.py`：**PASS**（`ok:true`，10 章、真实 Crossref、真实 DOCX）。
- `p4_gate.py`：**PASS**（`ok:true`，artifacts 齐备）。
- `p7_ux_gate.py`：**PASS**（连续 3 次全绿；详见 `RELEASE_0.1.1_RC1_ACCEPTANCE.md` §E 对一次瞬时抖动的说明）。
- Rust `cargo test`：**9 passed / 0 failed**。
- 前端 `npm run typecheck`：**通过**。

---

## 7. 尚未解决 / 风险

- **F6：论文 AI 写作真实调用链缺失**（详见 `AI_WRITING_INTEGRATION_AUDIT.md`）。本轮按任务书**未擅自实现**，仅提交最小集成方案，因此 AI 写作验收为 **BLOCKED**，不宣称通过。
- `p7_ux_gate.py` 的 `focus_is_visible` 曾出现一次瞬时失败（`3px / none / none`），复跑连续 3 次全绿，判定为程序化 `:focus-visible` 检查的时序抖动，非回归。
- 30 分钟稳定性监视结果见 `RELEASE_0.1.1_RC1_ACCEPTANCE.md` §A。

---

## 8. 修改文件列表（本轮）

**新增**
- `apps/desktop/src-tauri/src/runtime.rs`
- `packages/workbench-ui/src/components/RuntimePanel.tsx`
- `runtime/requirements-desktop.txt`
- `scripts/p7_runtime_closure.py`、`scripts/rc1_build_runtime.py`
- `apps/desktop/scripts/rc1_acceptance.ps1`、`rc1_acceptance.py`、`rc1_stability.ps1`、`rc1_stability_probe.py`
- `docs/audit/`（本轮报告）、`evidence/`（证据、截图、日志）

**修改**
- `apps/desktop/src-tauri/src/lib.rs`（bootstrap 真实状态、runtime_info/retry_sidecar 命令、运行时解析接入）
- `apps/desktop/src-tauri/src/sidecar.rs`（记录 python 版本/来源/就绪耗时）
- `apps/desktop/src-tauri/tauri.conf.json`、`Cargo.toml`（版本 `0.1.1-rc1`）
- `apps/desktop/scripts/p7_installer.py`（打包 runtime payload、版本取自 tauri 配置）
- `packages/workbench-ui/src/Workbench.tsx`（状态来源、论文入口门禁、诊断入口）
- `packages/workbench-ui/src/components/ThesisPanel.tsx`（面板内新建/选择项目）
- `packages/workbench-ui/src/styles.css`（诊断面板样式，纯新增，未改动既有 focus 规则）
- `packages/workbench-ui/src/index.ts`、`packages/contracts/ts/{client.ts,types.ts}`、`apps/desktop/src/client.ts`
