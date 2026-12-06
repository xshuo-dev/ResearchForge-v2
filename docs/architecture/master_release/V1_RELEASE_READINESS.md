# ResearchForge v1.0.0 — 发布就绪评估

日期：2026-12-01（2026-12-02 UI 2.0 冻结与发布收尾复测更新）
发布线：`E:\ResearchForge`（唯一候选发布线）
基线：分支 `fix/thesis-workspace-delivery-rc1`，HEAD `ca595a5e34167f423c8aa1b764c03aa54b8dae1a`
结论：**CONDITIONAL GO**（核心可交付，存在 4 项必须显式声明的边界）

本文件逐项核对任务书第九节定义的 15 项发布门禁。所有数字均来自本轮实际执行或本轮
重新核验，未沿用历史报告数字；历史数据在 `FULL_REGRESSION_REPORT.md` 中单独保留。

---

## 1. 15 项发布门禁

| # | 门禁 | 状态 | 本轮证据 |
|---|---|---|---|
| 1 | 主线源码完整 | **PASS** | `git status --porcelain` 共 247 项（28 修改 / 219 未跟踪 / 0 删除）；无文件丢失；RC1 祖先 `02cb69cf…` 仍可达 |
| 2 | Web 构建通过 | **PASS** | `node scripts/build.mjs` → `build ok: dist/app.js 7929111 bytes, dist/app.css 150852 bytes`；`apps/web` `tsc --noEmit` 退出码 0 |
| 3 | Desktop 构建通过 | **PASS（构建）** | `cargo check` 59.10s；`cargo test` 9 passed；release 3m18s；exe 5,105,664 bytes；NSIS 2,457,476 bytes。安装执行见门禁 13 |
| 4 | 数据库迁移连续 | **PASS** | `SCHEMA_VERSION = 33`；真实用户库 v5→v33：15→85 表，缺表 0、丢行 0；`test_rc21_migration_v33.py` 4 passed（含幂等、回滚、失败事务不留残表） |
| 5 | 备份和恢复通过 | **PASS** | 备份 368,137 文件 / 25.98 GB，文件数与大小一致；恢复演练目录中 RC5.1 可靠性测试 18 passed |
| 6 | RBAC 通过 | **PASS** | `runtime/security/rbac.py` + schema v33；`test_rc21_rbac.py` 10 passed（拒绝、越权、审计、列表过滤） |
| 7 | Python 执行安全边界明确 | **PASS（边界明确）** | `PYTHON_EXECUTION_BOUNDARY.md` + API `isolation=process`/`sandboxed=false`；6 项边界测试。隔离本身仍非沙箱，已如实声明 |
| 8 | 模型供应商能力有真实证据 | **PARTIAL / NOT VERIFIED** | 网关、路由、成本、审计单测 29 passed；`DEEPSEEK_API_KEY` 未设置，`ARK_API_KEY` 为付费端点且未获授权，**未发起任何真实推理** |
| 9 | 文献服务能力有真实证据 | **PARTIAL** | OpenAlex HTTP 200（28,219 bytes）；Crossref 本轮 SSL 不可达（3 skipped，BLOCKED）；Semantic Scholar / arXiv 未验证 |
| 10 | 科研闭环通过 | **PASS（确定性编排）** | `loop_6363b5eb2a354fc7`，8/8 步 completed，0 blocked / 0 failed；反例路径返回 `partial` 且不编造内容 |
| 11 | DOCX/PDF 交付通过 | **PASS** | E2E DOCX 37,075 bytes，sha256 `8d1fc0d6…e1e544`；PDF 导出 `runtime/thesis/pdf_export.py` 有真实字节断言（RC17 单元 + HTTP 集成） |
| 12 | 依赖和许可证检查通过 | **BLOCKED** | 审计完成（232 Python / 4 bundle / 409 Rust）；`lmnr-claude-code-proxy` 已从发行闭包排除，但项目 `LICENSE` 仍未定，需负责人书面决定 |
| 13 | 安装升级通过 | **PARTIAL** | 数据库升级与回滚演练 PASS；Rust release 构建 PASS；NSIS 静默安装 2026-12-02 复测仍 exit 2，未落地文件 |
| 14 | 回滚方案通过 | **PASS** | 迁移 `down` 在事务内执行，v33 仅删除 RBAC 三表且保留数据；备份树可直接整库替换（见第 4 节） |
| 15 | 独立验收 GO | **CONDITIONAL GO** | 见 `FINAL_INDEPENDENT_ACCEPTANCE.md` |

统计：PASS 10 项，PARTIAL 2 项，BLOCKED 2 项，NOT VERIFIED 1 项，CONDITIONAL GO 1 项，无 FAIL。

---

## 2. 本轮实际执行的发布检查

### 2.1 敏感信息扫描（只读，未回显任何值）

```powershell
rg -l -g '!**/.venv/**' -g '!**/node_modules/**' -g '!**/.git/**' -g '!**/dist/**' `
  -e 'sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN .*PRIVATE KEY-----|xox[baprs]-[A-Za-z0-9-]{10,}' .
```

结果：**0 个文件命中**。

宽模式（`api_key|secret|password|access_token` 后接 24 位以上字面量）命中 2 个文件：

- `docs/github/GITHUB_SECURITY_AUDIT.md:272` —— 审计文档中的**脱敏示例**；
- `tests/unit/test_secrets.py:23` —— 测试用**假值**。

密钥类文件扫描：仅 `/.env.example`（全部为空占位）与 `deploy/scripts/limits.env`（非敏感运行参数）。
`.gitignore` 已覆盖 `.env`、`*.key`、`*credentials*`、`_rf_*_token.txt`、`*.db`、`/*.exe`、`/screen*.png`。

结论：**未发现真实凭据进入工作区跟踪范围**。若历史上曾有密钥进入 Git 历史，仍需按
`docs/github/GIT_HISTORY_SANITIZATION_REPORT.md` 的结论处理，本文件不重复断言。

### 2.2 依赖与许可证

```text
Python distributions: 232
license 元数据为空: 134（按 classifier 进一步判定后仍缺 98）
声明 GPL/LGPL: 3 —— func_timeout(LGPLv2)、matplotlib、scipy
Node: 10 个 package.json，54 条依赖声明
```

人工核对官方许可证文本后：

| 包 | 元数据标记 | 实际许可证 | 商业分发判断 |
|---|---|---|---|
| `func_timeout 4.3.5` | LGPLv2 | LGPL-2.1 | 可作为独立依赖使用；修改其源码或静态链接需开源衍生部分 |
| `matplotlib 3.11.0` | GPL/LGPL classifier | Matplotlib License（PSF/BSD 风格） | 可分发 |
| `scipy 1.18.1` | GPL/LGPL classifier | BSD-3-Clause | 可分发 |

结论：**无 AGPL**；唯一 copyleft 依赖为 LGPL 的 `func_timeout`，在“不修改、动态依赖”前提下
不阻断分发。剩余 98 个无元数据包需在正式分发前生成 `THIRD_PARTY_NOTICES`（当前缺失）。

### 2.3 工作区状态

```text
total 247 = 28 modified + 219 untracked + 0 deleted
untracked 分布: tests 74, docs 65, 根目录 37, runtime 34, packages 6, apps 1, 其他 2
```

根目录 37 项包含历史调试脚本（`_diag*.py`、`_t.ps1`、`*.ps1`、`w32.cs`）、临时报告
（`CODEX_DESKTOP_RECOVERY_REPORT.md`、`MODEL_CALL_DIAGNOSIS.md`）与校验文件
（`SHA256SUMS.txt/.sig`）。这些**不是产品源码**，上传前必须归档，不得直接进入发布提交。

---

## 3. GitHub 上传准备清单

| 项 | 现状 | 上传前动作 |
|---|---|---|
| `README.md` | 存在（13,943 bytes） | 复核安装/运行/截图章节与 v1.0.0 一致 |
| `CHANGELOG.md` | **缺失** | 需按 RC1→RC21 生成，禁止虚构发布日期 |
| `LICENSE` | **缺失** | 需产品负责人确定许可证后再上传 |
| `THIRD_PARTY_NOTICES` | **缺失** | 由 2.2 节清单生成 |
| `.env.example` | 存在且为空占位 | 保持 |
| 根目录临时文件（37 项） | 未跟踪 | 移入 `.work/` 或归档，不进入提交 |
| `magpie-windows-amd64.exe` 等大二进制 | 已被 `/*.exe` 忽略 | 确认未 `git add -f` |
| `evidence/` 大目录 | 部分被忽略 | 上传前复核是否含主机路径/密钥 |
| 提交策略 | 未 commit | 需用户批准后按阶段拆分提交 |

**本任务未执行 `git add` / `commit` / `push` / `PR` / `Release`。**

---

## 4. 回滚方案

### 4.1 代码回滚

1. 停止 sidecar 进程；
2. 用 `E:\ResearchForge_Backups\RF_MASTER_BASELINE_01\mainline_full_backup\` 覆盖工作树
   （该备份已做 SHA-256 校验与恢复演练）；
3. 保留 `.work/` 与用户数据目录不动；
4. 重启后执行 `GET /v1/health` 与 `PRAGMA integrity_check`。

### 4.2 数据库回滚

1. 停止写入；
2. 从 `backups/` 或 P1 备份树恢复 `researchforge.db`；
3. 若只需回退 schema，调用 `migrate(to=32)`：v33 的 `down` 仅删除
   `users` / `project_members` / `permission_audit`，业务数据不受影响；
4. 校验 `schema_migrations` 仅剩 ≤32 的记录，且 `integrity_check = ok`。

### 4.3 已演练证据

- 备份恢复演练：恢复目录中 `test_rc5_harness_reliability.py` → 18 passed；
- 迁移回滚：`test_rc21_migration_v33.py` 覆盖 v33→v32 回退与再次升级；
- 失败迁移：故意破坏的 v33 迁移后 schema 仍为 32，无残留表。

---

## 5. 放行条件（RC21-F 整改后更新）

| 原条件 | 现状 |
|---|---|
| Rust 工具链 + Tauri 构建 + 安装包 | 工具链与构建 **完成**（2026-12-02 复测 release 1m55s）；NSIS 静默安装仍 exit 2，MSI BLOCKED |
| 一次授权的付费模型调用 | **未完成**（无授权凭据） |
| Python 执行边界决定 | **完成**：采用方案 A，API 与文档明确 `sandboxed=false` |
| CHANGELOG / LICENSE / NOTICES / 临时文件 | CHANGELOG、NOTICES、临时文件归档 **完成**；NOTICES 已修正 4 个 UNKNOWN 并记录专有包排除；`LICENSE` **BLOCKED**（待负责人决定） |
| UI 2.0 深色 Harness | **PASS 并冻结**：25/25 路由、0 横向溢出、Web/Desktop `tsc` 0 错误、构建与 Rust release PASS；ESLint/组件测试/高 DPI 为 NOT VERIFIED |
| 版本号一致性 | **BLOCKED**：`tauri.conf.json` 与 `Cargo.toml` 仍为 `0.1.2-rc1`，`CHANGELOG.md` 已声明 `1.0.0`；正式发布前需负责人确认并统一版本号 |
| 最终全量回归 | **PASS**：`tests/unit tests/integration -m "not realnetwork"` → 963 passed, 5 skipped, 4 deselected in 367.95s；真实网络文献 3 passed；RC21 切片 30 passed；RC12–RC20 切片 195 passed |

整改细节与逐项证据：`final_closure/`（10 份交付）。

在上述剩余项完成前，**不得对外宣称 v1.0.0 已正式发布**。
