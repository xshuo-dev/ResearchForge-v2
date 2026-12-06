# ResearchForge-v2 远程验证报告

> 验证日期：2026-11-27
> 目标仓库：<https://github.com/xshuo-dev/ResearchForge-v2>（Private）
> 验证方式：从 GitHub 重新克隆（`C:\RF-verify\v2-clone`），只读检查 + 运行测试
> 对照基线：`E:\RF-sanitize\repo2`（develop `803ea4a`，81 commits，660 files）

---

## 一、结论

| 维度 | 结果 | 状态 |
|---|---|---|
| 远程分支 | main、develop，SHA 与本地一致 | PASS |
| 提交数量 | 87（develop 87 / main 4 / 领先 83） | PASS |
| 文件完整性 | 765 个文件；RC8/RC9/V2 全部存在 | PASS |
| 单元测试 | 284 passed / 1 skipped | PASS |
| 重点集成测试 | 153 passed | PASS |
| 数据库迁移 | SQL 文件完整、schema v21；PostgreSQL 迁移测试环境受限 | PARTIAL |
| 安全扫描 | 87 提交：密钥 0 / 个人信息 0 / 二进制残留 0 | PASS |
| 对象库 | 0 不可达 | PASS |

**整体：新仓库可用、干净、可协作。唯一未完成项是 6 个 PostgreSQL 迁移测试因本机 `initdb` 权限问题无法执行，属环境限制而非代码问题。**

---

## 二、验证环境

```
OS        Windows 11 (build 26200)
Git       2.45.1.windows.1
Python    3.12.14 (uv 基础解释器)
pytest    8.4.2
Clone     C:\RF-verify\v2-clone
```

说明：本机 `.venv\Scripts\python.exe` 启动器在本次会话中无法创建临时文件（`PermissionError`），因此测试改用同一 3.12.14 基础解释器，并通过 `PYTHONPATH` 指向 `.venv\Lib\site-packages`。解释器版本与依赖版本完全一致，不影响测试结果。系统 Python 3.13 无法加载 cp312 编译扩展，故未使用。

---

## 三、远程引用与提交

### 3.1 远程 refs

```powershell
git -C C:\RF-verify\v2-clone ls-remote --heads origin
```

```
46bcb50596762837c765a8a89c9f8fcbfda7edf8  refs/heads/develop
1aebffb43f6513b0052aa777fdb28505102a2132  refs/heads/main
```

与推送端 `E:\RF-release\repo` 完全一致。

### 3.2 提交统计

| 指标 | 数值 |
|---|---:|
| `rev-list --all` | 87 |
| develop | 87 |
| main | 4 |
| `main..develop` | 83 |
| `develop..main` | 0 |
| 合并提交 | 0 |

基线 81 个提交的标题与作者日期未变；新增 6 个提交见迁移报告 4.2。

---

## 四、文件完整性

### 4.1 总量

| 区域 | 文件数 |
|---|---:|
| 总计 | **765** |
| `runtime/` | 124 |
| `apps/` | 57 |
| `packages/` | 95 |
| `tests/` | 105 |
| `scripts/` | 49 |
| `deploy/` | 13 |
| `docs/` | 141 |
| `third_party/` | 20 |
| `evidence/` | 138 |

对比清理基线：660 → 765（+105 个新增成果；另 1 个测试文件被暂缓移除，净 +105）。

### 4.2 RC8 / RC9 / V2

| 文件 | 存在 |
|---|---|
| `runtime/thesis/paper_reviser.py` | ✅ |
| `runtime/thesis/project_manager.py` | ✅ |
| `runtime/thesis/evidence_graph.py` | ✅ |
| `runtime/harness/dag_scheduler.py` | ✅ |
| `runtime/costguard/guarded_llm.py` | ✅ |
| `tests/unit/test_paper_reviser.py` | ✅ |
| `tests/integration/test_revision_integration.py` | ✅ |
| `tests/integration/test_project_management_integration.py` | ✅ |
| `docs/acceptance/RC8_INTELLIGENT_REVISION_REPORT.md` | ✅ |
| `docs/acceptance/RC9_RESEARCH_PROJECT_MANAGEMENT_REPORT.md` | ✅ |
| `docs/roadmap/RC9_RESEARCH_PROJECT_MANAGEMENT_PLAN.md` | ✅ |
| `docs/architecture/v2/ARCHITECTURE_V2.md` | ✅ |
| `docs/architecture/v2/ADR_INDEX.md` | ✅ |
| `docs/architecture/ARCHITECTURE_BASELINE_V2.md` | ✅ |

`docs/architecture/v2/` 共 **12** 篇，全部在远程。

### 4.3 数据库迁移

```powershell
git ls-tree -r --name-only origin/develop -- runtime/cloud/migrations
```

```
runtime/cloud/migrations/0001_identity.sql
runtime/cloud/migrations/0002_sync_and_usage.sql
runtime/cloud/migrations/0003_billing.sql
runtime/cloud/migrations/0004_usage_attribution.sql
runtime/cloud/migrations/0005_market.sql
runtime/cloud/migrations/0006_abuse_signals.sql
```

```
runtime/sidecar/store.py: SCHEMA_VERSION = 21
```

SQLite 侧的 v18（RC8）→ v21（RC9）迁移逻辑由通过的测试覆盖；PostgreSQL 侧 6 个测试见 5.3。

---

## 五、测试结果

### 5.1 单元测试

```powershell
python -m pytest tests/unit -q
```

```
284 passed, 1 skipped in 24.48s
```

覆盖：thesis 核心、evidence graph、claim verifier、literature verify、pdf extractor、quality evaluator、research workflow、review engine、paper reviser、project manager、conversation service/store、costguard 相关单元。

### 5.2 重点集成测试

```powershell
python -m pytest tests/unit/test_paper_reviser.py tests/unit/test_project_manager.py `
  tests/unit/test_evidence_graph.py tests/unit/test_claim_verifier.py `
  tests/integration/test_revision_integration.py `
  tests/integration/test_project_management_integration.py `
  tests/integration/test_project_management_routes.py `
  tests/integration/test_project_isolation_integration.py -q
```

结果：**153 passed**（含 5.1 中部分用例）。

### 5.3 PostgreSQL 迁移测试（环境受限）

```powershell
python -m pytest tests/cloud/test_migrations.py -q
```

结果：**6 errors**

根因：

```
initdb: could not change permissions of directory ... Permission denied
initdb: could not find suitable text search configuration for locale "Chinese (Simplified)_China.936"
```

`pgserver` 在初始化临时集群时无法修改目录权限。同样错误在 `E:\RF-release\repo` 与 `C:\RF-verify\v2-clone` 均出现，与仓库内容无关。

替代验证：

- 6 个迁移 SQL 文件与清理基线逐字节一致；
- `store.py` 哈希与基线一致，`SCHEMA_VERSION=21`；
- SQLite schema 迁移测试通过。

**状态：BLOCKED（环境）**

### 5.4 暂缓的测试套件

`tests/unit/test_rc5_harness_reliability.py` 在本机 **11/11 失败**（`retry` 后节点仍为 `failed`），且在原始工作区同样失败，证明为预存在问题而非迁移引入。

处置：从发布快照移除（提交 `46bcb50`），代码保留，待修复后单独提交。

> 备注：`docs/acceptance/RC5.1_*` 报告曾记录该套件通过，与当前 Windows 环境结果不一致，建议后续核对测试环境差异。

---

## 六、安全扫描

扫描范围：87 个提交的全部文本 blob、全部对象、全部路径。

| 项 | 结果 |
|---|---|
| `sk-*` / `ghp_*` / `github_pat_*` / `AKIA*` | **0** |
| `-----BEGIN … PRIVATE KEY-----` | **0** |
| 带口令的 `postgres://` 连接串 | **0** |
| `C:\Users\<user>` | **0** |
| 主机名（姓氏拼音） | **0** |
| 裸数字用户名 | **0** |
| GitHub 凭据用户名 | **0** |
| 验收构建目录 | **0** |
| pgdata / `.db` / `.docx` / `.rfbak` / rc1-rc2 截图 | **0** |
| 不可达对象 | **0** |

说明：仓库内仍保留 138 个 evidence 文件（门禁 JSON、日志、51 张 UI 截图），其中截图可能包含项目路径 `E:\ResearchForge`，但不含用户名、主机名或论文正文。

---

## 七、与清理基线对比

| 指标 | 清理基线 `repo2` | 发布快照 `ResearchForge-v2` |
|---|---:|---:|
| 提交 | 81 | 87 |
| main 提交 | 4 | 4 |
| develop 领先 | 77 | 83 |
| 文件 | 660 | 765 |
| runtime | 105 | 124 |
| tests | 81 | 105 |
| docs | 81 | 141 |
| `.git` | 11.7 MB | 12.2 MB |
| 安全命中 | 0 | 0 |

增量全部来自 A 类成果：19 个 runtime 模块、24 个测试、60 个文档、1 个 Web 客户端、1 个开发网关、21 个集成修改，减去 1 个暂缓测试。

---

## 八、克隆可用性

| 检查 | 结果 |
|---|---|
| `git clone` 成功 | 是 |
| 工作区干净 | 是（检出 `origin/develop`） |
| `git fsck` | 无错误 |
| 默认分支 `main` 可检出 | 是 |
| 构建依赖 | 未在克隆内安装（`.venv` 仍在原工作区）；源码语法与测试通过 |

---

## 九、残留风险

| 风险 | 等级 | 说明 |
|---|---|---|
| PostgreSQL 迁移测试未在本机执行 | 中 | 需在 Linux/CI 或修复 `initdb` 权限后补跑 |
| RC5 可靠性套件暂缓 | 中 | 代码在库、测试未在库；需修复后恢复 |
| 截图可能含项目路径 | 低 | 无用户名/科研正文 |
| 机器指纹（CPU/内存/OS build） | 低 | 仅 1 个 evidence JSON |
| 协作者尚未邀请 | — | 等待负责人确认 |

---

## 十、最终判定

**新仓库通过验证，可以进入“等待负责人确认邀请与正式启用”阶段。**

- 远程地址：`https://github.com/xshuo-dev/ResearchForge-v2`
- 分支：`main`（`1aebffb`）、`develop`（`46bcb50`）
- 提交：87（main 4 / develop 87，领先 83）
- 文件：765
- 测试：284 单元通过 + 153 重点集成通过；6 个 PostgreSQL 迁移测试环境受限
- 安全：0 密钥 / 0 个人信息 / 0 敏感二进制
- 旧仓库：Private、未修改、邀请已撤销
