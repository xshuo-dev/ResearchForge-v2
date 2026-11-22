# Release Readiness Report — ResearchForge v6

**报告日期**：2026-11-11
**基线 commit**：`4c7b578`（本报告另起一个 commit）
**软件版本**：0.1.0（Windows x64，按用户安装，无需管理员）
**对应整改指令**：任务 A–G（保留 161/161 PASS 与全部 Git 历史；暂不公开发布；不启用真实支付）

---

## 0. 一句话结论

| 场景 | 结论 | 主要依据 |
| --- | --- | --- |
| 内部测试（内部研发/QA） | **GO** | 612 项测试通过、全部门禁绿、可本地安装运行 |
| 封闭试点（受控小范围，非生产） | **GO（附条件）** | 4 个条件未满足：第二台物理机、签名私钥、试点协议、HKCU 可见性 |
| 公开发布（对外销售/公开下载） | **NO-GO** | 无代码签名证书、法律文本未审、经营主体/支付/备案未办、ARC 未接入、6 条残余漏洞 |

本次整改**未**购买任何服务、**未**部署生产环境、**未**启用真实收款、**未**公开分发安装包。

---

## 0.1 验证层级与状态口径（F5 更新 · 2026-11-22）

为避免把「环境里能跑」误写成「发行包能跑」，把「回放」误写成「实时」，本轮明确以下口径。
**任何未完成的功能不得标记为 REAL，任何历史回放测试不得写成实时 Agent 测试。**

| 验证层级 | 含义 | 本轮结论 | 证据 |
| --- | --- | --- | --- |
| 开发环境测试通过 | 在源码仓库与开发虚拟环境（`.venv`）中运行测试 / 门禁 | **PASS**：`pytest` 108 passed / 1 skipped；p3 / p4 / p7_ux 门禁 `ok:true`；Rust 9 passed / 0 failed；TypeScript 检查通过 | `evidence/p3_gate.json`、`evidence/p4_gate.json`、`evidence/p7_ux.json`、`docs/audit/STARTUP_RUNTIME_FIX_REPORT.md` |
| 桌面发行包测试通过 | 脱离源码仓库与开发虚拟环境，双击发行包 EXE 实测 | **PASS（内部 RC1）**：`ResearchForge-0.1.1-rc1` 独立目录运行，sidecar 1.48 s 就绪，30 分钟稳定性观察通过，论文工作区/文献/DOCX 实测通过 | `evidence/rc1_acceptance.json`、`evidence/rc1_stability.json`、`docs/audit/RELEASE_0.1.1_RC1_ACCEPTANCE.md` |
| 历史回放模式 | 不接实时执行器，仅回放历史事件 | **未启用**：仅当显式设置 `RF_REPLAY_MODE` 时才会出现；默认启动为实时，状态来自真实生命周期 | `docs/audit/STARTUP_RUNTIME_FIX_REPORT.md` §3 |
| 真实 Agent 实时执行 | sidecar ready、本地执行器已连接、可跑真实 Agent 回合 | **部分可用**：sidecar 实时已连接、文献（Crossref）与 DOCX 真实可用；**Agent 回合需 `DEEPSEEK_API_KEY`，本轮未配置，未验证真实模型回合** | `evidence/rc1_acceptance.json` → `runtime_grid`（`DEEPSEEK_API_KEY: 未设置`） |
| 内部测试版本 | 内部 / QA 用途，未签名、未对外分发 | **当前即此**：`0.1.1-rc1` 为内部测试候选，未签名、未公开分发 | 本报告 §3、§4.3 |
| 正式发行版本 | 对外销售 / 公开下载 | **尚未达成**：无代码签名证书、法律文本未审、经营主体 / 支付 / 备案未办、ARC 未接入、6 条残余漏洞、无第二台机器验证（见 §4.3） | §4.3、§5 |

**明确不做的事（本轮）**：

- **未**把任何「历史回放」记录写成「实时 Agent 执行」；
- 论文工作区的 **AI 写作尚未实现**（F6 审计为 **MISSING**），**不得**标记为 REAL，也不得在验收中宣称通过（见 `docs/audit/AI_WRITING_INTEGRATION_AUDIT.md`）；
- 「内部测试版本」与「正式发行版本」严格区分：`0.1.1-rc1` 仅为内部测试候选，**未**公开分发、**未**覆盖 `0.1.0`。

---

## 1. 测试与验证结果（本机真实执行）

```
pytest -q                       →  612 passed, 6 skipped in 305.82s
node apps/web/scripts/build.mjs →  apps/web 可复现（两次构建字节一致）
cargo build --release           →  researchforge-desktop.exe  4 579 328 B
```

| 门禁脚本 | 结果 | 证据 |
| --- | --- | --- |
| `scripts/p7_sbom.py` | 657 组件，`missingLicenceText 0` | `evidence/p7_sbom.json` (305 780 B, `1cb5d447ee621eb2`) |
| `scripts/p7_osv_audit.py` | 6 条残余 advisory（4 个包） | `evidence/p7_osv_audit.json` (`b0f708235c87e0c6`) |
| `scripts/p7_licence_gate.py` | 10/10 检查通过，安装后逐字节一致 | `evidence/p7_licences.json` (`815da732b38b4805`) |
| `apps/desktop/scripts/p7_installer.py` | setup 13 824 B，`sha16 b45b23faa7822d20` | 见 §3 |
| `scripts/p7_installer_compat.py` | 26/26 检查通过（安装/升级/卸载/purge） | `evidence/p7_installer_compat.json` (`fed59a973ef684dd`) |
| `scripts/p7_signing_gate.py` | 15/15 检查通过（含多公钥轮换） | `evidence/p7_update_signing.json` (`7259ad3994964bf3`) |
| `scripts/p7_deploy_gate.py` | 19/19 检查通过，内存预算 752/2048 MB | `evidence/p7_deploy.json` (`2383f6b5cd19d210`) |
| `scripts/p7_reproducible_build.py` | web + desktop 均两次构建一致 | `evidence/p7_reproducible_build.json` |
| `scripts/p7_restore_drill.py` | 独立实例恢复，29 表一致 | `evidence/p7_restore_drill.json` |
| `scripts/p7_feature_matrix.py` | 27 行：20 已实现 / 6 部分 / 1 未接入 | `evidence/p7_feature_matrix.json` (`49ef5991a98de174`) |
| `scripts/p7_arc_verify.py` | ARC 上游存在但未接入（8 项核对） | `evidence/p7_arc_verification.json` (`997206dcd48584f0`) |
| `apps/desktop/scripts/p7_ux_gate.py` | 8/8（1280×720、4K、文字 200%） | `evidence/p7_ux.json` |
| `scripts/p7_pilot.py` | 11/11（双设备逻辑试点） | `evidence/p7_pilot.json` |
| `scripts/p7_stress.py` | sidecar 冷启 0.49 s、40 846 events/s | `evidence/p7_stress.json` |

---

## 2. 任务 A–G 完成情况

| 任务 | 状态 | 交付物 | commit |
| --- | --- | --- | --- |
| A 许可证全文 | ✅ 完成 | 9 个组件正文 + PROVENANCE + THIRD-PARTY-NOTICES；`missingLicenceText = 0` | `34ababe` |
| B 安装器兼容 | ✅ 完成（2 项 BLOCKED） | 按用户安装、升级清理、purge 卸载、26 项检查 | `e0d3524` |
| C 云端验收准备 | ✅ 完成 | `deploy/`（PG 调优、systemd 内存上限、健康检查/备份/恢复/回滚/监控） | `e037561` |
| D 商业合规准备 | ✅ 完成（草案） | `docs/legal/` 4 份草案 + 核查清单，全标 HUMAN REVIEW REQUIRED | `9ace364` |
| E 软件签名 | ✅ 完成（证书 BLOCKED） | `runtime/updater.py` 多公钥轮换、`scripts/p7_signing_key.py`、runbook | `0d41eb9` |
| F 产品完整性复核 | ✅ 完成 | ARC 一手核对 + 纠正 P4 记录 + 27 行能力矩阵 | `4c7b578` |
| G 最终交付 | ✅ 本报告 | 全量测试与扫描重跑、打包、GO/NO-GO | 本 commit |

### A 的三个必须坦白的上游事实

1. `func_timeout 4.3.5` 元数据写 LGPLv2，但 sdist 内正文是 **LGPL v3** → 原样分发、未修改；
2. `browser-use-sdk 3.12.1`、`tom-swe 1.0.3` 上游**没有任何许可证文件**（仓库已归档）→ 用 SPDX MIT 标准文本，版权行带占位符 → **HUMAN REVIEW REQUIRED**；
3. `opentelemetry-semantic-conventions-ai 0.4.13` 无对应 tag，正文取自 `main` 分支（provenance 已记录 refKind=branch）。

### B 的两项 BLOCKED（如实保留）

| 项 | 为什么 BLOCKED | 证据 |
| --- | --- | --- |
| 普通用户能看到 HKCU 卸载项 | 本会话沙箱禁止写 HKCU（`WinError 5`），无法在本机证明"普通用户可写" | `evidence/p7_installer_compat.json` → `registryProbe` |
| 真实跨机器安装 | 只有一台物理机 | 同上，`blocked[1]` |

---

## 3. 本地可运行版本（如何自己跑起来）

**产物**：`dist/ResearchForge-0.1.0-win-x64.zip`（2 668 490 B，`sha16 d46c3161bb203251`，23 个文件，含 10 份第三方许可证正文）

```text
1) 解压 zip → 运行 ResearchForgeSetup.exe --silent --dir %LOCALAPPDATA%\ResearchForge
   （默认就是按用户安装；不加参数双击安装亦可）
2) 启动 %LOCALAPPDATA%\ResearchForge\researchforge-desktop.exe
3) 主界面四个工作区：本地执行 / 深度科研 / 论文工作室 / 扩展中心
4) 卸载：%LOCALAPPDATA%\ResearchForge\uninstall.cmd
   彻底卸载并清理个人数据：uninstall.cmd --purge
```

- 详细使用说明：`docs/execution/P7-21-user-guide.md`
- 云端控制面（可选）：`deploy/README.md`（仅本地或隔离测试环境；**不要**部署到生产）
- 模型通道：桌面端 Agent 需要 `DEEPSEEK_API_KEY`（用户自带），无 key 时其余功能可用

**已知限制**：安装包**未做 Authenticode 签名**，Windows SmartScreen 会提示未知发布者。

---

## 4. 三个场景的 GO / NO-GO

### 4.1 内部测试：**GO**

满足条件：

- 612 通过 / 6 跳过（跳过项都是需要外部条件的：真实模型 key、第二台机器、junction 权限等）；
- 全部门禁脚本 exit 0，证据文件齐全且有 sha16；
- 安装/升级/卸载在本机真实执行并通过逐字节校验；
- 可复现构建通过（前端两次构建字节一致）。

### 4.2 封闭试点：**GO（附条件）**

必须先满足 4 个条件：

| # | 条件 | 当前状态 |
| --- | --- | --- |
| 1 | 第二台物理机上的安装/升级/卸载与设备配对实测 | **BLOCKED**（只有一台机器） |
| 2 | 由产品所有者离线生成并托管真实签名私钥，准备版客户端内置公钥 | 未开始（脚本与 runbook 已就绪） |
| 3 | 与试点用户签署书面试点协议（非生产、可终止、数据归属） | 未起草完成（`docs/legal/` 仅产品侧草案） |
| 4 | 在普通（非沙箱）Windows 用户下确认 HKCU 卸载项写入 | **BLOCKED**（本会话沙箱） |

试点期间的额外要求：只用 `sandbox` 支付提供者；不接真实收款；试点环境与任何生产环境隔离；每周导出一次备份。

### 4.3 公开发布：**NO-GO**

阻断项（每条都足以单独阻断）：

1. **无代码签名证书** → 安装包未签名，用户会看到未知发布者提示；
2. **法律文本未审** → 4 份草案全部标记 HUMAN REVIEW REQUIRED，且经营主体、支付商户、ICP 备案、生成式 AI 备案均未办理；
3. **ARC 未接入** → 对外不得宣称 23 阶段引擎；当前只有自研 6 阶段流水线；
4. **6 条残余漏洞** → `pytest 8.4.2`（dev）、npm `diff 5.2.0`（传递）、cargo `glib 0.18.5`、`proc-macro-error 1.0.4`（构建期），需有处置结论；
5. **无真实云主机验证** → 2C2G 部署套件只在本机隔离环境跑通；
6. **无第二台机器验证** → 跨机同步/配对未实测。

---

## 5. HUMAN REVIEW REQUIRED（必须由人决定，不得由工程代替）

1. 两份无上游许可证文件的组件（`browser-use-sdk`、`tom-swe`）的版权行填写；
2. 4 份法律文本的最终定稿与生效方式；
3. 是否办理生成式 AI 服务备案（需律师意见）；
4. 是否采购 Authenticode 代码签名证书，及签名私钥保管人；
5. 试点协议文本与试点用户名单；
6. 6 条残余漏洞的接受或修复决策；
7. 定价与自动续费的合规展示方式。

---

## 6. 本报告的自我限制

- 全部测量都在**一台** Windows 机器上完成，`notACloudMeasurement: true`；
- 云控制面只在本机/隔离环境跑通，未接触任何生产服务器；
- 特性矩阵的「已实现」= 本机探测通过，不含性能规模与长期稳定性；
- 未验证 ARC 在 Windows 下的可运行性（未安装、未运行）；
- 沙箱限制导致 HKCU 写入与跨机测试无法在本机完成，已如实记为 BLOCKED，未用代替手段伪装通过。

---

## 7. 复跑方法

```powershell
# 全部测试
.\.venv\Scripts\python.exe -m pytest -q

# 逐项门禁
.\.venv\Scripts\python.exe scripts\p7_sbom.py
.\.venv\Scripts\python.exe scripts\p7_osv_audit.py
.\.venv\Scripts\python.exe scripts\p7_licence_gate.py
.\.venv\Scripts\python.exe scripts\p7_signing_gate.py
.\.venv\Scripts\python.exe scripts\p7_deploy_gate.py
.\.venv\Scripts\python.exe scripts\p7_feature_matrix.py --markdown
.\.venv\Scripts\python.exe scripts\p7_arc_verify.py
.\.venv\Scripts\python.exe apps\desktop\scripts\p7_installer.py
.\.venv\Scripts\python.exe apps\desktop\scripts\p7_ux_gate.py
```

单测若失败，先看 `evidence/` 中对应 JSON 的 `checks` 字段定位，不要放宽断言。

---

**等待正式试点授权。** 在获得授权前：不连接生产服务器、不启用真实收款、不公开分发安装包。
