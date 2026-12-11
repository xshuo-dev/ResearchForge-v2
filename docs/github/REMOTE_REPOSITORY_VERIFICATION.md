# ResearchForge 远程仓库只读核验报告

> 核验日期：2026-11-26
> 核验方式：只读（`git ls-remote` / `git ls-tree` / `git log` / `git grep` / GitHub REST GET）
> 本地仓库：`E:\ResearchForge`
> 当前分支：`fix/thesis-workspace-delivery-rc1` @ `ca595a5`
> 远程地址：`https://github.com/xshuo-dev/ResearchForge.git`
> 本轮未执行：删除、历史重写、提交、推送、合并、分支变更、权限修改

---

## 一、结论摘要

| 核验项 | 结论 | 状态 |
|---|---|---|
| 1. 本地 develop 与 origin/develop 关系 | 完全一致，双向差异 `0 / 0` | PASS |
| 2. 远程是否包含 RC8 / RC9 / V2 架构文档 | **完全不存在**，全部仅存在于本地未跟踪文件 | PASS（核实为"未上传"） |
| 3. 远程 evidence/ 具体清单 | 2,397 个文件 / 88.8 MB，含真实数据库与文档 | PASS（已逐类盘点） |
| 4. 历史中的真实 SQLite / PostgreSQL / thesis.docx / 个人数据 | **存在**，且已随 develop 推送到 GitHub | 风险确认 |
| 5. `_rf_live_token.txt` 是否进入远程历史 | **从未进入任何提交**，且被 `.gitignore` 拦截 | PASS |
| 6. main 与 develop 相差 76 / 77 commits 的原因 | 截图数据陈旧；真实为 77，develop 是 main 的线性超集 | PASS |
| 7. 朋友协作者邀请状态 | 已存在一条 **pending** 邀请：`csd-wzy` / write 权限 | PASS |

**一句话结论：仓库本身是 Private、无真实密钥泄露、Token 从未入库；但 88.8 MB 的 `evidence/` 已将含真实论文项目数据的 SQLite、2 份 `thesis.docx`、PostgreSQL 集群文件和本机个人路径推送到远程。因此"邀请朋友克隆"在密钥层面安全，在隐私层面需要项目负责人明确接受后才能执行。**

---

## 二、核验项 1：本地 develop 与 origin/develop

### 执行结果

```
$ git rev-list --left-right --count develop...origin/develop
0       0

$ git ls-remote --heads origin
ca595a5e34167f423c8aa1b764c03aa54b8dae1a    refs/heads/develop
e4ef9e34434a93c37c0c125f392a0cf02fbdec70    refs/heads/main

$ git log --oneline -3 origin/develop
ca595a5 docs(github): record completed repository setup and first upload status
4db9195 docs(github): add repository setup, security audit and collaboration docs
02cb69c feat(ui): ResearchForge 2.0 Agent IDE conversation workspace checkpoint
```

### 判定

- 本地 `develop` 与 `origin/develop` **指向同一个提交** `ca595a5`，左右计数均为 0，不存在未同步提交。
- 远程只有 `main`、`develop` 两个分支，无其他遗留远程分支。
- 当前工作区停在 `fix/thesis-workspace-delivery-rc1`，该分支内容已包含在 `develop` 历史中（`ca595a5` 即在 develop 上）。
- 本地仍保留 21 个未提交的业务代码修改（见第五节），它们**不在远程**。

**状态：PASS**

---

## 三、核验项 2：远程是否包含 RC8 / RC9 / V2 架构文档

### 执行结果

对 `origin/develop` 全树检索 `RC8`、`RC9`、`docs/architecture/`、`docs/roadmap/`：

```
$ git grep -I -l -E 'RC9|RC8' origin/develop
NO MATCH

$ git ls-tree -r --name-only origin/develop -- docs/architecture docs/roadmap
（空）
```

远程 `docs/` 共 81 个文件，其中仅 `docs/audit/THESIS_WORKSPACE_DELIVERY_REPORT.md` 与 "thesis" 相关，**没有任何 RC8/RC9 规划或 V2 架构内容**。

### 本地未跟踪文档（未上传，共 29 个）

| 类别 | 文件 |
|---|---|
| RC8 验收/设计 | `docs/acceptance/RC8_INTELLIGENT_REVISION_REPORT.md`、`docs/architecture/RC8_INTELLIGENT_REVISION_DESIGN.md` |
| RC9 验收/规划 | `docs/acceptance/RC9_RESEARCH_PROJECT_MANAGEMENT_REPORT.md`、`docs/roadmap/RC9_RESEARCH_PROJECT_MANAGEMENT_PLAN.md`、`docs/audit/RC9_V2_ALIGNMENT_REPORT.md` |
| V2 架构（12 篇） | `docs/architecture/v2/` 下 `ARCHITECTURE_V2.md`、`ADR_INDEX.md`、`COMPONENT_RESPONSIBILITY.md`、`DATA_OWNERSHIP.md`、`DURABLE_TASK_ENGINE.md`、`IMPLEMENTATION_ROADMAP.md`、`MODEL_GATEWAY_DESIGN.md`、`OBSERVABILITY_DESIGN.md`、`RESEARCH_ORCHESTRATOR.md`、`RESEARCH_QUALITY_SYSTEM.md`、`RUNTIME_ADAPTER_DESIGN.md`、`SECURITY_ARCHITECTURE.md` |
| 架构基线/审计 | `docs/architecture/ARCHITECTURE_BASELINE_V2.md`、`RESEARCHFORGE_HARNESS_ARCHITECTURE_AUDIT.md`、`docs/audit/ARCHITECTURE_EVOLUTION_V2_REPORT.md`、`ARCHITECTURE_MAPPING.md`、`MIGRATION_ROADMAP.md`、`RESEARCHFORGE_ARCHITECTURE_AUDIT.md` |
| 规划/交付 | `docs/roadmap/RESEARCHFORGE_MASTER_DEVELOPMENT_PLAN.md`、`RESEARCHFORGE_RELEASE_TRACKER.md`、`ROADMAP_CONSISTENCY_AUDIT.md`、`docs/delivery/` 下 4 篇 |

### 判定

远程克隆者**看不到任何 RC8/RC9 规划与 V2 架构设计**，只能看到 RC1/RC2 时期的验收与交付记录。这是"上传范围被截断"的直接证据，不是文件丢失。

**状态：PASS（已核实为未上传；如需协作，这批文档属于"应上传"候选）**

---

## 四、核验项 3：远程 evidence/ 具体清单

### 总量

```
$ git ls-tree -r -l origin/develop -- evidence
2,397 files / 93,142,396 bytes = 88.8 MB
```

### 按目录分解

| 路径 | 文件数 | 大小 | 性质 |
|---|---:|---:|---|
| `evidence/p7_restore_drill/` | 2,228 | 78.1 MB | **PostgreSQL 集群数据目录**（source 1,114 + target 1,113 + `backup.rfbak` 1） |
| `evidence/screenshots/` | 65 | 9.1 MB | UI 验收截图（其中 12 张在 main 上） |
| `evidence/test-appdata-backup-20261122-113732/` | 6 | 0.2 MB | 应用数据备份（含真实 DB + thesis.docx） |
| `evidence/test-appdata-backup-20261122-114304/` | 6 | 0.2 MB | 同上 |
| `evidence/test-appdata-backup-20261122-113925/` | 5 | 0.3 MB | 应用数据备份（含 DB + WAL） |
| `evidence/logs/` | 27 | 0.1 MB | 运行日志（含本机路径） |
| `evidence/` 根目录 | 60 | ~0.9 MB | P0–P7 门禁 JSON、门禁探针脚本、SBOM、wheel 清单 |

### 需要重点关注的二进制/数据文件（逐项）

| 文件 | 大小 | 真实数据库 | 含用户科研数据 | 测试必需 | 已在 Git 历史 | 建议 |
|---|---:|:--:|:--:|:--:|:--:|---|
| `evidence/test-appdata-backup-20261122-113732/.../sidecar/researchforge.db` | 159,744 B | 是（SQLite 3） | **是** | 否 | 是 | 移出版本管理 |
| `evidence/test-appdata-backup-20261122-114304/.../sidecar/researchforge.db` | 159,744 B | 是（SQLite 3） | **是** | 否 | 是 | 移出版本管理 |
| `evidence/test-appdata-backup-20261122-113925/.../sidecar/researchforge.db` | 4,096 B | 是（SQLite 3） | 是（空库 + WAL） | 否 | 是 | 移出版本管理 |
| 对应 `.db-shm` ×3 | 32,768 B 各 | 共享内存映像 | 间接 | 否 | 是 | 移出版本管理 |
| 对应 `.db-wal` ×3 | 317,272 / 0 / 0 B | 预写日志 | **是（317 KB 含未落盘记录）** | 否 | 是 | 移出版本管理 |
| `.../projects/rc1-验收论文项目-df2c2e/thesis/thesis.docx` | 37,200 B | — | 是（真实 docx，约 200 字） | 否 | 是 | 移出版本管理 |
| `.../projects/rc1-验收论文项目-da4580/thesis/thesis.docx` | 37,200 B | — | 是（同上） | 否 | 是 | 移出版本管理 |
| `evidence/p7_restore_drill/backup.rfbak` | — | 备份包 | 可能 | 否 | 是 | 排除 |
| `evidence/p7_restore_drill/source|target/pgdata/**` | 2,227 | 是（PostgreSQL 集群：`PG_VERSION`、`base/1`、`base/5`、`pg_wal`） | 可能（恢复演练源库） | 仅演练时 | 是 | 排除 |
| `evidence/test-appdata-backup-*/.../audit.jsonl` ×3 | 1.1–3.0 KB | 否 | **是（含 `C:\Users\<user>\...`）** | 否 | 是 | 脱敏或排除 |
| `evidence/p0a_environment.json` | — | 否 | **是（主机名/CPU/内存/Python 路径）** | 否 | 是（main 亦有） | 脱敏 |

### SQLite 内容实证（只读解析，未输出个人内容）

对 `113732` 与 `114304` 两份 159,744 字节的 `.db` 做只读解析（复制到临时目录打开，不写回仓库）：

```
magic: SQLite format 3
tables: schema_migrations, run_history, audit, sqlite_sequence, projects, tasks, runs,
        events, artifacts, approvals, settings, extensions,
        thesis_projects, thesis_chapters, thesis_documents
row counts: projects=1, thesis_projects=1, thesis_chapters=10, thesis_documents=5, audit=4
```

**结论：这不是空壳测试库，而是含 1 个论文项目、10 个章节、5 份文档记录的真实应用数据库快照。**

### thesis.docx 实证

- 合法 OOXML 包（`PK\x03\x04`，17 个 part），`word/document.xml` 含约 202 个正文字符。
- 内容体量判断为"验收用样例论文"，**不是**完整学位论文全文；但所在目录名为"rc1-验收论文项目"，属于真实用户项目数据，仍按个人数据处置。

### main 上的 evidence

`origin/main` 仅含 37 个 evidence 文件（12 张截图、4 份日志、21 个 P0 门禁 JSON），**不含** SQLite、docx、pgdata。即：敏感二进制只存在于 `develop`。

**状态：PASS（清单已逐类核实）**

---

## 五、核验项 4：历史中的敏感数据

### 5.1 真实数据库与科研文件

| 类型 | 数量 | 引入提交 | 首次引入日期 |
|---|---:|---|---|
| SQLite `.db` / `.db-wal` / `.db-shm` | 9 | `dd05b49` fix(desktop): deliver thesis workspace in 0.1.1-rc1 release (F1-F6) | 2026-11-22 |
| `thesis.docx` | 2 | `dd05b49` | 2026-11-22 |
| PostgreSQL `pgdata` 集群文件 | 2,227 | `121122a` test(release): ... independent restore drill (P7-18..P7-22) | 2026-11-08 |
| `backup.rfbak` | 1 | `121122a` | 2026-11-08 |

`evidence/` 相关提交共 **28 个**，全部位于 `develop`；`main` 未被污染。

### 5.2 个人数据 / 本机环境信息（文本）

```
$ git grep -I -l -F '<user>' origin/develop
24 个文件
$ git grep -I -l -F 'C:\Users\' origin/develop
12 个文件
```

分布：

- 文档：`docs/P0_environment.md`、`docs/P0_real_execution.md`、`docs/acceptance/NSIS_TEMP_FILE_ERROR_FIX.md`、`docs/audit/*`（4 篇）、`docs/execution/P7-B-installer.md`、`docs/github/*`（3 篇）、`docs/ui/*`（2 篇）
- 证据：`evidence/logs/p0b_s1.log`、`p0b_s2.log`、`evidence/p0a_environment.json`、`p0b_alternative_routes.json`、`p0b_llm_via_sdk.json`、`p0b_run.json`、`p7_reproducible_build.json`、`rc1_acceptance.json`、`rc2_acceptance.json`、`evidence/test-appdata-backup-.../audit.jsonl`
- 运行目录：`workspaces/p0b-approval-approve/execution.log`、`workspaces/p0b-experiment/execution.log`

泄露内容为：Windows 用户名 `<user>`、`C:\Users\<user>\AppData\Local\Programs\Python\Python313\python.exe`、`E:\rf-rc1-accept\...` 等本机路径，以及 `p0a_environment.json` 中的 CPU 型号、内存容量、系统 build 号。

### 5.3 密钥类扫描

对 **全部 81 个提交** 执行正则扫描（`sk-*`、`ghp_*`、`github_pat_*`、`AKIA*`、带口令的 `postgres://`、`-----BEGIN ... PRIVATE KEY-----`）：

```
commits scanned: 81
NO MATCH ACROSS ALL COMMITS
```

历史中唯一的 `.env` 类文件：

| 文件 | 内容判定 |
|---|---|
| `.env.example` | 已脱敏：所有值留空或为占位符，并附有"禁止提交真实密钥"说明 |
| `deploy/scripts/limits.env` | systemd 运行时参数（端口、并发、限流），**无密钥** |

未发现 `id_rsa`、`*.pem`、`*.key`、浏览器 Cookie、会话文件。

### 5.4 结论

- **密钥层面：干净。** 无真实 API Key / Token / 密码 / 私钥进入历史。
- **隐私层面：已泄露。** 真实论文项目数据库（10 章 5 文档）、2 份 docx、PostgreSQL 集群文件、本机用户名与路径，均已随 `develop` 到达 GitHub。

**状态：风险已确认（非 PASS）**

---

## 六、核验项 5：`_rf_live_token.txt`

### 执行结果

```
$ git log --all --oneline -- '_rf_live_token.txt'
（无输出，exit=0）

$ git rev-list --objects --all | Select-String '_rf_live_token'
NO MATCH

$ git status --porcelain --ignored
!! _rf_live_token.txt

$ git check-ignore -v _rf_live_token.txt
.gitignore:90:/_rf_*    _rf_live_token.txt

$ Test-Path .\_rf_live_token.txt
True   （本地 50 字节，2026-11-23 修改）
```

### 判定

- 该文件**只存在于本地工作区**，被 `.gitignore` 第 90 行 `/_rf_*` 规则忽略。
- **从未进入任何提交、任何树对象、任何 ref**，因此不存在于 GitHub 远程历史。
- 从未被跟踪 → 无需轮换，也无需改写历史。
- 风险提示：50 字节约为一个短 Token 的长度，即使未入库，仍建议按"仅本机使用、定期轮换"管理，且不要复制进任何文档。

**状态：PASS（远程历史零暴露）**

---

## 七、核验项 6：main 与 develop 的 77 个提交差异

### 截图与实际对比

| 指标 | 截图 | 实际（2026-11-26 核验） |
|---|---|---|
| develop 提交数 | 80 | **81** |
| develop ahead of main | 76 | **77** |
| 最新提交 | `4db9195` | **`ca595a5`** |

原因：截图拍摄于 `ca595a5` 推送之前。`ca595a5`（`docs(github): record completed repository setup and first upload status`）是本会话生成的上传状态报告提交，推送后计数 +1，并将 ahead 数从 76 变为 77。**没有丢提交，也没有重复提交。**

### 差异结构

```
$ git rev-list --count main..develop   → 77
$ git rev-list --count develop..main   → 0
$ git rev-list --count origin/main     → 4
$ git rev-list --count origin/develop  → 81
```

`develop..main = 0` 说明 **develop 是 main 的严格线性超集**，main 上没有任何 develop 缺失的提交（未发生分叉，无 merge commit 冲突）。

### 77 个提交的构成

| 提交类型 | 数量 |
|---|---:|
| `feat` | 40 |
| `docs` | 24 |
| `test` | 6 |
| `fix` | 4 |
| `chore` | 2 |
| 其他（无类型前缀） | 1 |

### 时间跨度

- 最早：`7b03918` `feat(runtime): P0-C v6 monorepo, sidecar IPC and replay workbench`（2026-11-06）
- 最晚：`ca595a5`（2026-11-26）

### main 的 4 个提交

```
e4ef9e3 feat(p0c): ResearchForge Desktop v0.1 (Tauri 2 + React + TS workbench)
5746d52 docs(p0): correct script count in acceptance report
d989977 feat(p0): P0-A audit and P0-B real OpenHands SDK execution
（+ 1 个 P0 基线提交）
```

### 判定的实际含义

1. `main` 停留在 P0 基线（4 commits），是"可公开发布的稳定点"。
2. `develop` 承载 P0-C → RC1 → RC2 → 发布工程（P7）→ 桌面论文工作区（0.1.1-rc1）→ GitHub 建仓文档的完整演进，共 81 commits。
3. 77 = 81 − 4，即"main 之后的所有开发成果"，**不是**异常分叉或丢失。
4. 按既定协作规范，`develop` 需经审核后才合并回 `main`，当前 77 个提交尚未合并属于预期状态，**但不是"可以立即合并"的状态**——其中包含 evidence 敏感数据与未完成业务改动。

**状态：PASS（差异原因已定位）**

---

## 八、核验项 7：协作者邀请状态

### 执行结果（GitHub REST，只读 GET）

```
repo: xshuo-dev/ResearchForge | private=True | default=main | pushed=2026-11-26 14:36:15

collaborators:
  xshuo-dev | role=admin | admin=True push=True pull=True

pending invitations:
  csd-wzy | perm=write | created=2026-11-26 14:25:28 | expired=False
```

### 判定

- 仓库确为 **Private**，默认分支 `main`。
- 当前**只有 Owner `xshuo-dev` 一个有效协作者**（admin）。
- 已存在 1 条**尚未被接受**的邀请：`csd-wzy`，权限 `write`，创建于 2026-11-26 14:25:28，未过期。
- 不存在第二个已接受协作者，也未授予任何 Admin 权限。

### 需要注意

该邀请是**已经发出的**，不是"待批准的新操作"。一旦 `csd-wzy` 在 GitHub 上点击接受，即可立即 clone 私有仓库并获得全部 88.8 MB evidence 与个人路径。**如果这不是预期对象，需要立即在 Settings → Collaborators 撤销**；如果是预期朋友，则只需确认。

**状态：PASS（状态已核实）**

---

## 九、克隆者可见内容清单（安全边界）

若朋友现在接受邀请并 clone `develop`，他将获得：

**可见且敏感：**

- 2,397 个 evidence 文件（88.8 MB），含 3 份 SQLite 库（1 个项目 / 10 章节 / 5 文档）、2 份 `thesis.docx`、2,227 个 PostgreSQL 集群文件、`backup.rfbak`
- 24 个含 `C:\Users\<user>` 的文件、12 个含完整本机路径的文件、主机 CPU/内存/系统版本快照
- 27 份运行日志与 3 份 `audit.jsonl`

**可见但不敏感：**

- 全部源代码、测试、P0–P7 门禁 JSON、截图、许可证文本
- `.env.example`（已脱敏）、`deploy/scripts/limits.env`（无密钥）

**不可见：**

- `_rf_live_token.txt`（从未入库）
- 任何真实 API Key / Token / 密码 / 私钥（全历史零匹配）
- RC8 / RC9 / V2 架构文档（未上传）
- 21 个未提交的业务代码修改（未上传）

---

## 十、"是否可以安全邀请朋友克隆"——明确结论

### 分层结论

| 维度 | 结论 |
|---|---|
| 仓库可见性 | **安全**：Private，未公开 |
| 密钥/凭证 | **安全**：全历史零密钥匹配，Token 从未入库 |
| 个人隐私 | **不安全**：真实论文项目 DB、docx、pgdata、本机路径已在远程 |
| 权限模型 | **合规**：write 权限，未授予 Admin |

### 最终判定：**有条件可以（Conditional GO）**

允许邀请的前提是同时满足：

1. `csd-wzy` 确认为预期中的朋友，且你接受他获得上述第九节的**全部个人数据**（论文项目库、docx、恢复演练数据、本机路径）；
2. 你接受该数据在 GitHub 私有仓库中长期留存——即使日后从工作区移除，**历史仍可被 clone 到**（除非执行历史重写）。

### 如果上述任一条件不成立

则判定为 **BLOCKED**，正确顺序是：

1. 先撤销或暂缓 `csd-wzy` 的 pending 邀请；
2. 处置 `evidence/`（移出版本管理 + 本地私有备份）；
3. 就"是否重写历史"单独决策（方案 A / B，见下）；
4. 处置完成并复核后，再重新发出邀请。

### 不建议的做法

- ❌ 只把 `evidence/` 加进 `.gitignore` 就邀请——**对已跟踪文件无效**，克隆者依旧拿到全部历史数据；
- ❌ 直接 `git rm -r evidence` 后推送——只清理最新提交，历史 blob 仍在；
- ❌ 邀请后再做 `filter-repo`——协作者本地已持有副本，重写无法回收。

---

## 十一、两种历史处置方案（仅建议，本轮未执行）

| | 方案 A：保留历史 | 方案 B：重写历史 |
|---|---|---|
| 做法 | 接受 evidence 对协作者可见，仅在未来提交中停止新增 | 备份后 `filter-repo` 移除 `evidence/` 二进制，强推所有 ref |
| 风险 | 个人数据长期对每个协作者可见；仓库 88.8 MB 无法瘦身 | 所有 commit hash 改变（81 个全变）；协作者必须重新 clone；不可逆 |
| 成本 | 0（仅需知情同意） | 高：需全量备份、需通知所有克隆者、需重建分支保护与 PR 引用 |
| 对 79/81 个提交的影响 | 无 | 全部 81 个提交 hash 变更，79 个 develop 独有提交全部重写 |
| 敏感文件是否清除 | 否 | 是（前提：执行后验证 `rev-list --objects` 无残留） |
| 前置条件 | Owner 书面知情同意 | Owner 明确批准 + 完整本地备份 + 无其他协作者持有副本 |

**当前建议**：在朋友 clone 之前先做决策。若朋友是长期核心协作者且数据可共享 → 方案 A 可接受；若数据涉及未发表成果 → 方案 B，且必须在邀请前完成。

---

## 十二、本轮验收状态

| 验收项 | 状态 | 依据 |
|---|---|---|
| 本地 develop 与远程一致性 | PASS | 差异 0/0，`ls-remote` 指向同一 SHA |
| RC8/RC9/V2 文档远程存在性 | PASS（核实不存在） | `git grep` 零匹配，无 `docs/architecture`、`docs/roadmap` |
| 远程 evidence 清单 | PASS | 2,397 文件 / 88.8 MB，逐目录与逐文件核实 |
| SQLite 真实性验证 | PASS | 只读解析出 15 张表，1 项目 / 10 章 / 5 文档 |
| 历史密钥扫描 | PASS | 81 个提交全量正则扫描零匹配 |
| `_rf_live_token.txt` 历史核查 | PASS | 任何 ref / 对象均无，`gitignore` 拦截 |
| 76 vs 77 commits 解释 | PASS | 截图早于 `ca595a5`，develop 为 main 线性超集 |
| 协作者状态 | PASS | 1 admin + 1 pending write 邀请 |
| **个人数据暴露评估** | **风险确认** | 真实论文 DB / docx / pgdata / 本机路径已在远程 |
| 是否可安全邀请克隆 | **有条件通过** | 密钥安全，隐私需 Owner 明确接受 |
| evidence 清退 | BLOCKED | 本轮只读，未执行任何删除 |
| 历史重写 | BLOCKED | 需 Owner 单独批准，本轮禁止 |

---

## 十三、本轮未执行的操作（边界声明）

- 未删除、未移动任何文件；
- 未执行 `git reset` / `git clean` / `git filter-repo`；
- 未创建提交、未推送、未合并；
- 未切换或新建分支；
- 未修改 `.gitignore`、未修改仓库设置；
- 未邀请、撤销或修改任何协作者权限；
- 未读取或输出任何密钥明文（GitHub 凭据仅在内存中用于只读 GET）。

所有结论均来自本次实际执行的只读命令与 REST GET，未使用推测数据。
