# ResearchForge 新私有仓库迁移报告

> 执行日期：2026-11-27
> 决策：方案 2 —— 新建私有仓库，不触碰旧仓库历史
> 新仓库：<https://github.com/xshuo-dev/ResearchForge-v2>（Private）
> 旧仓库：<https://github.com/xshuo-dev/ResearchForge>（Private，未修改、未删除、未归档）
> 清理基线：`E:\RF-sanitize\repo2`（81 commits，HEAD `803ea4a`）
> 发布快照：`E:\RF-release\repo`（87 commits，HEAD `46bcb50`）

---

## 一、执行摘要

| 项目 | 结果 |
|---|---|
| 新仓库地址 | `https://github.com/xshuo-dev/ResearchForge-v2` |
| 可见性 | Private |
| 默认分支 | main |
| develop | `46bcb50596762837c765a8a89c9f8fcbfda7edf8`（87 commits） |
| main | `1aebffb43f6513b0052aa777fdb28505102a2132`（4 commits） |
| develop 领先 main | 83 commits |
| 文件总数 | 765 |
| 仓库体积 | 12.2 MB |
| 新增提交 | 6 个（RC6/RC7、RC5.1、RC8、RC9、文档、测试暂缓） |
| 安全扫描（87 commits） | 密钥 0 / 个人信息 0 / 敏感二进制 0 |
| 旧仓库邀请 | 已撤销（`csd-wzy`，write） |
| 朋友邀请 | **未发出（BLOCKED，等待负责人确认）** |

**结论：新仓库已建立并完成独立克隆验证，历史干净、成果完整、核心测试通过。旧仓库与原始工作区未受任何修改。**

---

## 二、P0：保护和复核

| 检查项 | 结果 | 状态 |
|---|---|---|
| Bundle SHA-256 | `7F93B6DE870E7C22072BFF1F8270787E952553B0FE908FD0630162F9A985F995`，与上轮记录**完全一致** | PASS |
| 清理后提交数 | 81（develop 81 / main 4） | PASS |
| 分支数与关系 | 6 个分支；`main` 是 `develop` 祖先；77 ahead / 0 behind | PASS |
| 备份可恢复 | 从 `ResearchForge-all.bundle` 实际克隆：81 commits、2,397 个 evidence 文件、develop = `ca595a5` | PASS |
| 21 个业务修改 | 原始工作区仍为 21 个 `M`，备份副本 SHA-256 21/21 一致 | PASS |
| 未跟踪文件 | 160 个（157 + 本轮 3 份报告），全部原地保留 | PASS |
| 破坏性操作 | 未对 `E:\ResearchForge` 执行 reset/clean/filter-repo/提交/推送 | PASS |

---

## 三、P1：未进入 Git 历史的成果审查

### 3.1 审查方法

1. 逐个读取 160 个未跟踪文件与 21 个修改文件；
2. 检查 import 依赖（`runtime.thesis.*`、`runtime.harness.*`、`runtime.costguard.*`、`live-client`）；
3. 在原始工作区运行 RC8/RC9 相关测试（107 passed）；
4. 对全部未跟踪文件做密钥/个人信息/连接串正则扫描；
5. 逐类判定 A / B / C。

### 3.2 分类结果

| 类别 | 数量 | 说明 |
|---|---:|---|
| **A. 纳入新仓库** | **126**（105 未跟踪 + 21 修改） | 见 3.3 |
| **B. 暂缓** | **26** | 见 3.4 |
| **C. 永不上传** | **29** | 见 3.5 |
| 合计 | 181（160 未跟踪 + 21 修改） | — |

### 3.3 A 类：必须纳入（126）

| 区域 | 文件数 | 纳入理由 |
|---|---:|---|
| 21 个已跟踪修改 | 21 | RC9 集成层（sidecar server/store、桌面/Web/contracts、adapter、pytest 配置）。107 个相关测试通过，非半成品 |
| `runtime/thesis/` 新增 | 9 | RC6–RC9 核心：evidence_graph、claim_verifier、literature_verify、pdf_extractor、quality_evaluator、research_workflow、review_engine、paper_reviser、project_manager |
| `runtime/harness/` 新增 | 6 | agent_registry、conversation、dag_scheduler、orchestrator、pricing、workspace_policy；`dag_scheduler` 被 RC9 会话工作区依赖 |
| `runtime/costguard/` | 4 | `server.py` 与 `adapter.py` 直接 import（`GuardedLLM`、`CostGuard`、`RequestAuditor`），缺失会导致启动失败 |
| `apps/web/src/live-client.ts` | 1 | `main.tsx` 直接 import，缺失会导致 Web 构建失败 |
| `tools/live-gateway.mjs` | 1 | `/live` 本地开发网关，代码注释与文档引用 |
| 测试（unit 12 / integration 13） | 25 | 与新增模块一一对应 |
| `docs/acceptance/` RC1–RC9 | 18 | 各阶段验收记录 |
| `docs/architecture/`（含 v2 12 篇） | 23 | 架构基线、RC6–RC8 设计、V2 ADR/组件/数据归属/路由等 |
| `docs/roadmap/` | 4 | RC9 计划、总计划、发布跟踪、路线一致性审计 |
| `docs/delivery/` | 4 | 交付说明、开发状态、项目概览、技术设计 |
| `docs/audit/` 架构类 | 8 | 架构演进、映射、迁移路线、RC9-V2 对齐、目标架构、风险登记、插件兼容矩阵 |
| `docs/github/` 迁移记录 | 3 | 历史清理报告、恢复指南、清理后验证 |

依赖关系核实：

```
paper_reviser  -> evidence_graph
project_manager -> (独立, sqlite)
dag_scheduler  -> agent_registry / orchestrator / workspace_policy
server.py      -> costguard.budget / costguard.audit
adapter.py     -> costguard.guarded_llm
main.tsx       -> live-client
```

结论：这些模块不能拆分上传，否则 import 失败。

### 3.4 B 类：暂缓（26）

| 项目 | 数量 | 原因 |
|---|---:|---|
| `docs/audit/` 运行/追踪类 | 21 | DeepSeek/Magpie 调用追踪、配额与并发报告、成本分析、最终建议、双代理压测等；含本机路径（7 份），属内部运行记录，需脱敏后再决定 |
| `CODEX_DESKTOP_RECOVERY_REPORT.md` | 1 | 桌面环境恢复记录，含本机路径；属排障笔记 |
| `MODEL_CALL_DIAGNOSIS.md` | 1 | 模型调用诊断，含本机路径 |
| `archify-verify/archify-test.html` | 1 | 923 KB 生成产物，非源码 |
| `tests/unit/test_rc5_harness_reliability.py` | 1 | **在本机预存在 11/11 失败（原工作区同样失败）**，已从发布快照移除，待修复后单独提交 |
| `docs/audit/*_test_data_raw.txt` | 4 | 已归入 C（原始测试数据） |

说明：`test_rc5_harness_reliability.py` 初选为 A，验证阶段发现失败后转为 B，并新增一个移除提交（见 4.2）。

### 3.5 C 类：永不上传（29）

| 类型 | 数量 | 示例 |
|---|---:|---|
| 本地 UI 自动化脚本 | 17 | `clickat.ps1`、`dumpwin.ps1`、`enumbtn.ps1` 等窗口句柄/截图脚本 |
| 临时文件 | 2 | `_t.txt`、`_v.txt`（内容均为 `x`） |
| Win32 互操作试验 | 2 | `w32.cs`、`win32.cs` |
| 校验和/签名残留 | 2 | `SHA256SUMS.txt`、`SHA256SUMS.sig` |
| 调试脚本 | 1 | `rf-debug.cjs` |
| 原始测试数据 | 4 | `docs/audit/P*_test_data_raw.txt` |
| 含真实用户名的旧报告 | 1 | `docs/github/REMOTE_REPOSITORY_VERIFICATION.md`（含 `C:\Users\<user>` 原文） |

### 3.6 敏感信息审查

- 全量扫描 160 个未跟踪文件：发现 1 处 `sk-` 模式命中，经人工核对为文件名 `task-Codex_Dream_Skin_Loopback_Fix.xml` 的误报，**不是密钥**；未发现真实 API Key / Token / 私钥。
- 7 份 audit 文档含 `C:\Users\<user>` 路径 → 归入 B，未上传。
- `REMOTE_REPOSITORY_VERIFICATION.md` 含真实用户名字面量 → 归入 C，未上传。

---

## 四、P2：发布快照

### 4.1 构建方式

```
git clone E:\RF-sanitize\repo2 E:\RF-release\repo     # 以 81 次提交为历史基础
git checkout develop                                  # 803ea4a
# 仅复制 A 类清单中的 126 个文件（清单：E:\RF-release\A-files.txt）
```

未复制整个工作区；未复制 `evidence/`、`.venv`、`node_modules`、`dist`、`.tools`。

### 4.2 新增提交（6 个）

```
46bcb50 test(rc5): defer harness reliability suite pending Windows fix
031ee49 docs: publish RC1-RC9 acceptance, V2 architecture and delivery records
7a96b24 feat(rc9): research project management and live conversation workspace
c55bf81 feat(rc8): evidence-backed intelligent revision and paper reviser
2158ef7 feat(harness): conversation orchestrator, DAG scheduler and guarded model calls (RC5.1)
7d6f87d feat(research): evidence graph, claim verification and quality pipeline (RC6/RC7)
```

基线 `803ea4a` 及其之前 81 个提交保持不变（消息、顺序、作者日期均未改）。

### 4.3 结果统计

| 指标 | 数值 |
|---|---:|
| 提交总数 | 87（81 + 6） |
| develop | 87 |
| main | 4 |
| develop 领先 main | 83 |
| 文件总数 | 765 |
| runtime | 124 |
| apps | 57 |
| packages | 95 |
| tests | 105 |
| docs | 141 |
| evidence | 138 |
| third_party | 20 |
| `.git` | 12.2 MB |

### 4.4 数据库迁移完整性

- `runtime/sidecar/store.py`：`SCHEMA_VERSION = 21`，含 v18（RC8）及后续步骤的迁移分支；
- `runtime/cloud/migrations/`：`0001`–`0006` 六个 SQL 迁移文件全部存在；
- 快照中的迁移文件与清理基线**逐字节一致**（未修改）；
- SQLite schema 迁移由通过的测试覆盖（`test_evidence_graph`、`test_evidence_store` 等）。
- PostgreSQL 迁移测试 6 个在本机因 `initdb` 无法 chmod 而无法运行（环境限制，见验证报告）。

### 4.5 RC8 / RC9 / V2 完整性

| 资产 | 路径 | 状态 |
|---|---|---|
| RC8 代码 | `runtime/thesis/paper_reviser.py` | 已入库 |
| RC8 测试 | `tests/unit/test_paper_reviser.py`、`tests/integration/test_revision_integration.py` | 已入库，通过 |
| RC8 文档 | `docs/acceptance/RC8_*`、`docs/architecture/RC8_*` | 已入库 |
| RC9 代码 | `runtime/thesis/project_manager.py` + 21 个集成修改 | 已入库 |
| RC9 测试 | 项目隔离/管理/路由 3 个集成测试 + 单元测试 | 已入库，通过 |
| RC9 文档 | `docs/acceptance/RC9_*`、`docs/roadmap/RC9_*` | 已入库 |
| V2 架构 | `docs/architecture/v2/` 12 篇 + `ARCHITECTURE_BASELINE_V2.md` | 已入库 |

### 4.6 快照安全扫描

| 扫描项 | 结果 |
|---|---|
| 87 个提交的密钥模式 | 0 |
| 个人信息（用户目录/主机名/用户名） | 0 |
| pgdata / db / docx / rfbak / rc1-rc2 截图对象 | 0 |
| 不可达对象 | 0 |

---

## 五、P3：创建 GitHub 私有仓库

| 项目 | 结果 |
|---|---|
| 仓库名 | `ResearchForge-v2` |
| 地址 | `https://github.com/xshuo-dev/ResearchForge-v2` |
| 可见性 | Private（API 返回 `private=True`） |
| 初始化 | **未**创建 README / .gitignore / LICENSE（`auto_init=false`），目录由推送填充 |
| 默认分支 | main |
| 协作者 | 仅 `xshuo-dev`（admin），pending 邀请 0 |
| 覆盖检查 | 创建前 GET 返回 404，确认不存在同名仓库；未触碰 `ResearchForge` |

推送前核对：

```
origin  https://github.com/xshuo-dev/ResearchForge-v2.git
main    -> 1aebffb
develop -> 46bcb50
```

---

## 六、P4：推送与独立验证

### 6.1 推送

```
git push -u origin main       # [new branch] main -> main
git push -u origin develop    # 031ee49..46bcb50 develop -> develop
```

未使用 `--force`，未强推旧仓库。

### 6.2 远程 refs

```
46bcb50596762837c765a8a89c9f8fcbfda7edf8  refs/heads/develop
1aebffb43f6513b0052aa777fdb28505102a2132  refs/heads/main
```

### 6.3 独立克隆验证

从 GitHub 全新克隆到 `C:\RF-verify\v2-clone`：

| 检查 | 结果 |
|---|---|
| 提交数 | 87 |
| develop / main | 87 / 4 |
| 领先 | 83 |
| 文件数 | 765 |
| RC8/RC9/V2 文件 | 全部存在（v2 12 篇） |
| 单元测试 | **284 passed, 1 skipped** |
| 重点集成测试 | 153 passed |
| 安全扫描 | 0 密钥 / 0 个人信息 / 0 二进制残留 |
| 不可达对象 | 0 |

详细矩阵见 `NEW_REPOSITORY_VERIFICATION.md`。

---

## 七、P5：旧仓库处置

| 项目 | 结果 |
|---|---|
| 旧仓库是否删除 | 否 |
| 历史是否修改 | 否（`develop` 仍 `ca595a5`，`main` 仍 `e4ef9e3`） |
| 可见性 | Private（未变） |
| 是否归档 | 否（`archived=False`） |
| pending 邀请 | `csd-wzy`（write，id 346543289）**已撤销** |
| 撤销后 pending | 0 |
| 协作者 | 仅 `xshuo-dev`（admin） |

建议：新仓库稳定运行一个迭代后再将旧仓库归档（GitHub Settings → Archive），归档前保持现状即可。

---

## 八、禁止事项核对

| 禁止项 | 是否遵守 |
|---|---|
| 修改原始工作区历史 | 遵守（`E:\ResearchForge` HEAD 仍 `ca595a5`） |
| 删除原始数据 | 遵守（evidence、备份、未跟踪文件均在） |
| 丢弃 21 个修改 | 遵守（工作区 + 备份 + 已纳入新仓库） |
| 直接强推旧远程 | 遵守（旧仓库零推送） |
| 提前邀请朋友克隆 | 遵守（两个仓库均无 pending 邀请） |
| 纳入未审核文件 | 遵守（C 类 29 个全部排除） |

---

## 九、状态与后续

| 项 | 状态 |
|---|---|
| P0 备份与复核 | PASS |
| P1 成果审查与分类 | PASS |
| P2 发布快照 | PASS |
| P3 私有仓库创建 | PASS |
| P4 推送与克隆验证 | PASS |
| P5 撤销旧邀请 | PASS |
| PostgreSQL 迁移测试 | BLOCKED（环境：`initdb` 无法 chmod） |
| 朋友邀请 | BLOCKED（等待负责人确认） |
| 旧仓库归档 | 未执行（建议项，等待稳定期） |

### 需要负责人决定

1. 是否邀请 `csd-wzy`（建议在新仓库 Settings → Collaborators 中重新邀请，权限 Write）；
2. 是否将 B 类 26 个文件（脱敏后）逐步纳入；
3. 是否修复并恢复 `test_rc5_harness_reliability.py`；
4. 是否在一个迭代后归档旧仓库 `ResearchForge`。

### 本地产物

| 产物 | 路径 |
|---|---|
| 发布快照仓库 | `E:\RF-release\repo` |
| A 类清单 | `E:\RF-release\A-files.txt` |
| 清理基线 | `E:\RF-sanitize\repo2` |
| 完整备份 | `E:\RF-backup\20261126-224611\` |
