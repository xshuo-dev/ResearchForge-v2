# ResearchForge Git 历史敏感数据清理报告

> 执行日期：2026-11-26
> 执行范围：**仅在独立副本中实施**，原始仓库 `E:\ResearchForge` 未做任何历史修改
> 清理方案：方案 B（备份后重写历史）
> 工具：`git-filter-repo` 31ebad4c8fb3（独立脚本，未安装为 git 子命令）
> 状态：本地清理与验证完成；**GitHub 远程更新待项目负责人批准（BLOCKED）**

---

## 一、执行摘要

| 指标 | 清理前 | 清理后 |
|---|---:|---:|
| 提交总数（全 refs） | 81 | **81** |
| develop 提交数 | 81 | 81 |
| main 提交数 | 4 | 4 |
| develop 领先 main | 77 | 77 |
| 分支数 | 6 | 6 |
| 标签 | 0 | 0 |
| develop 文件数 | 2,919 | **660** |
| evidence 文件数 | 2,397（88.8 MB） | **138** |
| `.git` 体积 | 629.7 MB | **11.7 MB** |
| 历史中唯一路径数 | 4,076 | **702** |
| 个人数据命中（全历史） | 24 个文件 | **0** |
| 密钥命中（全历史） | 0 | **0** |
| 不可达对象 | — | **0** |

**结论：在不丢失任何源码、测试、提交信息与分支结构的前提下，历史中的真实科研数据与本机个人信息已全部移除。提交数保持不变（81），提交标题与日期逐条一致，`main` 仍是 `develop` 的祖先。**

---

## 二、隔离边界与安全声明

- 原始仓库 `E:\ResearchForge`：**只读使用**，未执行任何 `filter-repo`、`reset`、`clean`、提交、推送。
- 全部清理操作在 `E:\RF-sanitize\repo2`（独立克隆）中完成。
- 原始 `evidence/` 目录、21 个业务改动、157 个未跟踪文件**全部原地保留**。
- 未执行 `git push`、未修改 GitHub 仓库、未修改任何协作者权限。
- 本报告不含任何真实用户名、主机名、密钥或科研正文原文。

---

## 三、第一阶段：备份与可恢复性验证

### 3.1 备份产物

备份目录：`E:\RF-backup\20261126-224611\`

| 产物 | 大小 | 内容 | 校验结果 |
|---|---:|---|---|
| `ResearchForge-mirror.git` | 629.3 MB | 裸镜像，全部 8 个 ref | `fsck --full` 干净；refs 与原仓库**完全一致**；对象集 **2,363 个全部一致** |
| `ResearchForge-all.bundle` | 14.6 MB | 全部 ref 的单文件包 | `git bundle verify` → "records a complete history"；克隆恢复出 **81 commits / 2,397 个 evidence 文件** |
| `tracked-changes.patch` | 0.2 MB | 21 个已跟踪文件的改动（binary 安全） | 在原始 `ca595a5` 克隆上 `git apply --check` 通过（exit 0） |
| `modified-files/` | — | 21 个改动文件的逐字节副本 | 与工作区 SHA-256 **21/21 全部一致** |
| `untracked-files/` | 2.4 MB | 157 个未跟踪文件完整副本 | 文件数一致；RC9 路线、V2 架构文档均在 |
| `refs-before.txt` / `objects-before.txt` / `log-before.txt` / `status-before.txt` | — | 清理前快照 | 用于回滚比对 |

### 3.2 备份的 ref 清单（清理前）

```
refs/heads/codex/brand-icon-redesign            97ba835
refs/heads/develop                              ca595a5
refs/heads/fix/thesis-workspace-delivery-rc1    ca595a5
refs/heads/main                                 e4ef9e3
refs/heads/master                               e4ef9e3
refs/heads/v6                                   3de685d
refs/remotes/origin/develop                     ca595a5
refs/remotes/origin/main                        e4ef9e3
HEAD                                            ca595a5
```

**状态：PASS** —— 备份可恢复性经过实际克隆验证，不是"已备份"的口头结论。

---

## 四、第二阶段：清理范围识别

识别方法：对全部 ref 的完整历史做路径枚举（`git log --all --name-only`）、对象枚举（`git rev-list --objects --all`）、文件类型识别与样本内容检查。

### 4.1 识别结果

| 类别 | 位置 | 数量 | 判定依据 | 处置 |
|---|---|---:|---|---|
| PostgreSQL 集群 A | `evidence/p7_restore_drill/{source,target}/pgdata/` | 2,227 | 含 `PG_VERSION`、`base/1`、`base/5`、WAL | 删除 |
| PostgreSQL 备份包 | `evidence/p7_restore_drill/backup.rfbak` | 1 | 二进制备份 | 删除 |
| PostgreSQL 集群 B | `evidence/p7_pilot/pgsrv/pgdata/` | 1,113 | 与 A 同类，**仅存在于历史**（后被删除） | 删除 |
| 加密对象 | `evidence/p7_pilot/objects/.../xxx.enc` | 1 | 试点运行产生的加密上传对象 | 删除 |
| 真实 SQLite | `evidence/test-appdata-backup-*/.../researchforge.db{,-wal,-shm}` | 9 | 只读解析：15 张表，1 个项目 / 10 章 / 5 文档 | 删除 |
| 真实 docx | `evidence/test-appdata-backup-*/.../thesis/thesis.docx` | 2 | 合法 OOXML，含论文正文 | 删除 |
| 应用审计/日志 | 同上目录 `audit.jsonl` ×3、`sidecar.log` ×3 | 6 | 含 `C:\Users\<user>` 绝对路径 | 删除 |
| 含个人信息的截图 | `evidence/screenshots/rc1-*`、`rc2-*` | 14 | 实拍确认含论文题目/正文与 `C:\Users\<user>` | 删除 |
| 游离临时库 | `tmpcl61d_ib/x.db` | 1 | 历史中误提交的临时目录，后已删除 | 删除 |
| 本机路径/用户名 | 26 个文本文件 | 26 个文件 | `C:\Users\<user>`、`<HOST>\<user>`、`E:\<accept-dir>` | 文本替换脱敏 |

### 4.2 明确**保留**的内容

- 其余 51 张 UI 验收截图（`app-*`、`p1-*`、`p2-*`、`p3-*`、`p4-*`、`p7-ux-*`、`desktop.png`）——抽查确认仅出现项目路径 `E:\ResearchForge`，不含用户名或科研正文；`p3-01` 为"未命名论文"空白工作区。
- 27 份运行日志、60 个门禁 JSON（脱敏后保留）——保留可复现的验收证据链。
- 全部源码、测试、脚本、部署配置、许可证文本。
- `evidence/p7_restore_drill.json` 与 `scripts/p7_restore_drill.py`——**文件名相近但属于门禁脚本与结果，不含数据**，保留。

**状态：PASS** —— 未执行"整目录删除"，删除项逐类逐文件确认。

---

## 五、第三阶段：历史清理执行

### 5.1 实际命令（在 `E:\RF-sanitize\repo2` 内执行）

```powershell
python E:\RF-tools\git-filter-repo.py --force --invert-paths `
  --path evidence/p7_restore_drill `
  --path evidence/p7_pilot `
  --path-glob "evidence/test-appdata-backup-*" `
  --path-glob "evidence/screenshots/rc1-*" `
  --path-glob "evidence/screenshots/rc2-*" `
  --path tmpcl61d_ib `
  --path-glob "*.db" --path-glob "*.db-wal" --path-glob "*.db-shm" `
  --path-glob "*.rfbak" --path-glob "*.docx" `
  --replace-text E:\RF-sanitize\replace-rules.txt `
  --prune-empty=never
```

关键参数说明：

- `--invert-paths`：所列路径为**删除**集合（filter-repo 默认语义是"仅保留"）。
- `--prune-empty=never`：即使某提交只改了被删文件，也**保留该提交**，确保 81 个提交与提交信息完整。

### 5.2 文本脱敏规则

| 规则 | 替换为 | 覆盖 |
|---|---|---|
| `C:\\+Users\\+<user>` | `<USERPROFILE>` | 正/反斜杠转义、JSON 双重转义 |
| `<HOST>\\+<user>` | `<USERPROFILE>` | `域\用户名` 形式 |
| `E:\\+<accept-dir>` | `<ACCEPT_DIR>` | 验收构建目录 |
| 独立数字用户名 | `<user>` | 文档表格中的裸用户名 |
| 主机名（姓氏拼音大写） | `<HOST>` | 机器名 |
| GitHub 凭据用户名 | `<github-user>` | 仅 1 处文档描述 |

### 5.3 过程中的一次修正（如实记录）

首次执行时误将 `--path` 当作"删除"语义（实际为"仅保留"），导致一份**一次性副本** `E:\RF-sanitize\repo` 被裁剪为只剩 evidence 文件。该副本从未参与交付，发现后立即改用正确语义在全新克隆 `repo2` 重做。原始仓库与备份全程未受影响。

### 5.4 执行结果

```
Parsed 81 commits
New history written in 1.75 seconds
Completely finished after 2.72 seconds
HEAD is now at 803ea4a docs(github): record completed repository setup and first upload status
```

**状态：PASS**

---

## 六、清理前后对照

### 6.1 提交数量与 HEAD

| 项目 | 清理前 | 清理后 |
|---|---|---|
| 提交总数（全 refs） | 81 | 81 |
| develop | `ca595a5` | `803ea4a` |
| main | `e4ef9e3` | `1aebffb` |
| master | `e4ef9e3` | `1aebffb` |
| v6 | `3de685d` | `79b7881` |
| codex/brand-icon-redesign | `97ba835` | `e82b40f` |
| fix/thesis-workspace-delivery-rc1 | `ca595a5` | `803ea4a` |

### 6.2 分支变化

| 分支 | 旧 SHA | 新 SHA | 变化 |
|---|---|---|---|
| `main` | `e4ef9e3` | `1aebffb` | 4 个提交全部重写（其中 2 个含脱敏内容） |
| `master` | `e4ef9e3` | `1aebffb` | 同 main（冗余分支，建议后续清理） |
| `develop` | `ca595a5` | `803ea4a` | 81 个提交全部重写 |
| `fix/thesis-workspace-delivery-rc1` | `ca595a5` | `803ea4a` | 与 develop 同指 |
| `v6` | `3de685d` | `79b7881` | 重写（该分支历史上含 p7_pilot 集群） |
| `codex/brand-icon-redesign` | `97ba835` | `e82b40f` | 重写（含本机路径文档） |

**所有 81 个提交的 SHA 均发生变化**（重写历史的必然结果），但：

- 提交标题（subject）**81/81 完全一致**；
- 提交日期区间保持 `2026-11-06` → `2026-11-26`；
- 拓扑保持线性：合并提交 0 个，`main` 仍是 `develop` 的祖先；
- `develop` 仍领先 `main` 77 个提交、落后 0 个。

### 6.3 文件级差异（develop，逐 blob 比对）

| 指标 | 数量 |
|---|---:|
| 原文件数 | 2,919 |
| 新文件数 | 660 |
| **删除** | **2,259** |
| **新增** | **0** |
| **内容修改** | **26**（全部为 PII 替换） |
| 字节级未变 | 634 |

---

## 七、删除的敏感文件清单（按类型）

### 7.1 当前 HEAD 中删除（2,259 个）

| 类型 | 数量 | 大小（约） |
|---|---:|---:|
| PostgreSQL 集群（restore drill source/target） | 2,227 | 78.1 MB |
| PostgreSQL 备份包 `.rfbak` | 1 | — |
| SQLite `.db` | 3 | 323 KB |
| SQLite `-wal` / `-shm` | 6 | 383 KB |
| `thesis.docx` | 2 | 74 KB |
| `audit.jsonl` / `sidecar.log` | 6 | 6 KB |
| UI 截图（rc1/rc2 系列） | 14 | 0.6 MB |

### 7.2 仅存在于历史、已随本次清理移除（1,115 个）

| 类型 | 数量 |
|---|---:|
| PostgreSQL 集群（p7_pilot，含 `PG_VERSION`、`base/`、WAL） | 1,113 |
| 加密对象 `.enc` | 1 |
| 误提交的临时 SQLite `tmpcl61d_ib/x.db` | 1 |

### 7.3 全历史唯一路径

```
清理前：4,076
清理后：   702
移除：   3,374
```

---

## 八、脱敏的文本文件（26 个）

`apps/desktop/scripts/rc1_acceptance.ps1`、`rc1_stability.ps1`、`docs/P0_environment.md`、`docs/P0_real_execution.md`、`docs/acceptance/NSIS_TEMP_FILE_ERROR_FIX.md`、`docs/audit/`（4 篇）、`docs/execution/P7-B-installer.md`、`docs/github/`（3 篇）、`docs/ui/`（2 篇）、`evidence/logs/p0b_s1.log`、`p0b_s2.log`、`evidence/` 下 8 个 JSON、`workspaces/` 下 2 个日志。

验证方式：对每个文件做逐行 diff，确认**每一处变更行都命中 PII 规则**或替换占位符。

```
26 个文件，非预期变更行：0
```

替换后示例（已脱敏）：

```
- **Machine:** `<HOST>`, Windows 11 (kernel 10.0, build 26200)
| Python (default) | 3.13.0 | `<USERPROFILE>\AppData\Local\Programs\Python\Python313\python.exe` |
```

---

## 九、保留的科研代码与测试资产

（develop 分支，清理后）

| 区域 | 文件数 | 完整性 |
|---|---:|---|
| `runtime/` | 105 | 逐 blob 比对，0 个被修改 |
| `apps/` | 56 | 0 个被修改 |
| `packages/` | 95 | 0 个被修改 |
| `tests/` | 81 | **81 个全部字节级一致** |
| `scripts/` | 49 | 0 个被修改 |
| `deploy/` | 13 | 0 个被修改 |
| `docs/` | 81 | 11 个脱敏，其余一致 |
| `third_party/` | 20 | 0 个被修改 |
| `evidence/` | 138 | 由 2,397 缩减，保留 JSON/日志/截图 |

补充验证：

- `git fsck --full`：无错误、无不可达对象；
- `python -m compileall runtime packages/contracts/python`：通过；
- 最大 blob 462,977 字节（截图），无大文件残留。

---

## 十、RC1–RC8 / v18 / RC9 / V2 完整性

| 项 | 状态 | 说明 |
|---|---|---|
| RC1–RC2 成果 | PASS | 对应提交 `963d786`、`45e56a0` 等存在于新历史；UI 截图与验收 JSON 保留（rc1/rc2 中含个人信息的 14 张除外） |
| RC3–RC7 | PASS（不在 Git 中） | 这些阶段成果从未提交，属于本地未跟踪文件；原始工作区与备份均完整保留，未受本次操作影响 |
| **RC8 Paper Reviser** | PASS（本地） | `runtime/thesis/paper_reviser.py`、`tests/unit/test_paper_reviser.py`、`tests/integration/test_revision_integration.py` **从未进入 Git**（`git ls-files` 确认为未跟踪）；原始文件完好，备份副本完好。因此新历史中也没有它，这是"从未提交"而非"被清理" |
| **v18 数据库迁移** | PASS | `runtime/sidecar/store.py` 在新旧仓库的 blob 哈希**完全相同**（`0c6f3863…`），其中 `SCHEMA_VERSION = 21`，含 v18（RC8）迁移路径与 `schema_version` 升级逻辑 |
| **RC9 路线文档** | PASS（本地） | `docs/roadmap/RC9_RESEARCH_PROJECT_MANAGEMENT_PLAN.md`、`docs/acceptance/RC9_*`、`docs/audit/RC9_V2_ALIGNMENT_REPORT.md` 均为未跟踪文件，原地保留 |
| **V2 架构文档** | PASS（本地） | `docs/architecture/v2/` 共 12 篇全部存在；另有 `ARCHITECTURE_BASELINE_V2.md` 等基线/审计文档 |
| 现有测试代码 | PASS | 81 个测试文件全部字节级一致 |

**重要提示：RC8 代码与 RC9/V2 文档目前仍不在 Git 历史中。** 本次清理只负责"去除敏感数据"，不负责"补交新成果"。是否把它们纳入版本管理，需要项目负责人另行决定。

---

## 十一、21 个未提交业务改动的保管

| 项目 | 结果 |
|---|---|
| 原始工作区是否保留 | 是（21 个 `M` 状态文件仍在 `E:\ResearchForge`） |
| 备份副本 | `E:\RF-backup\20261126-224611\modified-files\`（21 个文件） |
| 补丁 | `tracked-changes.patch`，可在原始提交上 `git apply` |
| SHA-256 比对 | **21/21 全部一致** |
| 是否进入新历史 | 否（克隆自提交历史，未包含工作区改动） |
| 是否可能丢失 | 否 |

改动文件清单：`apps/desktop/src-tauri/src/lib.rs`、`apps/desktop/src/client.ts`、`apps/web/src/main.tsx`、`packages/contracts/{python,ts}` 5 个、`packages/workbench-ui/` 5 个、`pytest.ini`、`runtime/adapters/openhands/{adapter,events}.py`、`runtime/harness/agent_runner.py`、`runtime/research/budget.py`、`runtime/sidecar/{server,store}.py`、`runtime/supervisor/state.py`、`runtime/thesis/{__init__,literature}.py`。

---

## 十二、新历史安全扫描结果

扫描范围：全部 refs、全部 81 个提交、全部对象、未跟踪文件（清理副本内无）、标签（0 个）。

| 扫描项 | 结果 |
|---|---|
| `C:\Users\<user>` | **0** |
| 主机名（姓氏拼音） | **0** |
| 验收构建目录 `E:\<accept-dir>` | **0** |
| 裸数字用户名 | **0** |
| GitHub 凭据用户名 | **0** |
| `sk-*` / `ghp_*` / `github_pat_*` / `AKIA*` | **0** |
| 带口令的 `postgres://` 连接串 | **0** |
| `-----BEGIN … PRIVATE KEY-----` | **0** |
| pgdata / `.db` / `.docx` / `.rfbak` / rc1-rc2 截图 路径 | **0** |
| 不可达对象 | **0** |
| 工作区未提交内容 | 无（克隆工作区干净） |

**状态：PASS**

### 残留风险（如实说明）

1. 保留的 51 张截图经**抽样**检查（含最大文件与 raw-log 类）未发现用户名或个人正文，但未做全量 OCR；其中可能包含 `E:\ResearchForge` 项目路径。
2. `evidence/p0a_environment.json` 保留 CPU 型号、内存容量、系统 build 号等机器指纹（不含用户名/主机名/序列号）。
3. GitHub 端强制推送后，旧对象仍可能在服务端缓存中按 SHA 访问一段时间（私有仓库，且无人克隆过旧历史）。

**状态：PARTIAL（上述 1、2 项为可接受的残留，需负责人知情）**

---

## 十三、GitHub 远程更新方案（待批准，未执行）

### 13.1 现状

```
origin  https://github.com/xshuo-dev/ResearchForge.git
origin/main     e4ef9e3   （旧）
origin/develop  ca595a5   （旧）
仓库可见性      Private
协作者          xshuo-dev (admin)；csd-wzy 邀请 pending(write)，尚未接受
```

### 13.2 推荐方案：原仓库强制推送（需批准）

**前提条件（必须逐条确认）：**

1. 项目负责人书面批准；
2. `csd-wzy` 尚未接受邀请、未克隆（当前状态满足）；
3. 确认 `main` / `develop` 未开启"禁止强制推送"（当前**未核实**，需在 GitHub Settings → Branches 查看）。

**步骤：**

```powershell
# 1. 在清理副本中添加上游
cd E:\RF-sanitize\repo2
git remote add origin https://github.com/xshuo-dev/ResearchForge.git

# 2. 先推 main（旧值 e4ef9e34434a93c37c0c125f392a0cf02fbdec70）
git push --force-with-lease=main:e4ef9e34434a93c37c0c125f392a0cf02fbdec70 origin main

# 3. 再推 develop（旧值 ca595a5e34167f423c8aa1b764c03aa54b8dae1a）
git push --force-with-lease=develop:ca595a5e34167f423c8aa1b764c03aa54b8dae1a origin develop

# 4. 校验
git ls-remote --heads origin
```

**不推 `master` / `v6` / `codex/brand-icon-redesign`**：GitHub 上本来就只有 `main`、`develop` 两个分支；`master` 与 `main` 重复，建议后续删除本地冗余分支。

**若分支保护阻止强制推送**（GitHub 返回 `protected branch hook declined`）：

- 临时在 Settings → Branches 中允许 force push，推送完成后恢复保护；或
- 采用 13.3 的新仓库方案。

### 13.3 备选方案：新建仓库（最彻底）

1. 新建私有仓库（如 `ResearchForge-v2`）；
2. 推送清理后的 `main`、`develop`；
3. 归档或删除旧仓库；
4. 重新邀请 `csd-wzy`。

优点：旧对象彻底不随仓库存在；缺点：需重建仓库设置与邀请（当前无 Issue/PR，成本低）。

### 13.4 推送后必须做

- `git ls-remote` 确认远程 SHA = 本地新 SHA；
- 用全新目录 `git clone` 验证：81 个提交、660 个文件、无 pgdata；
- 再让 `csd-wzy` 接受邀请并**重新克隆**（不要复用任何旧副本）；
- 若此前有人克隆过旧历史，必须通知其删除并重新克隆。

**状态：BLOCKED（等待批准）**

---

## 十四、已知的后续事项（不在本轮范围）

1. RC8 代码、RC9/V2 文档仍为未跟踪状态，是否提交需单独决策；
2. 21 个业务改动需要在新工作副本中重新落地（补丁可直接应用）；
3. `master` 与 `main` 重复，`fix/thesis-workspace-delivery-rc1` 与 `develop` 同指，建议后续精简；
4. 保留截图中可能存在的项目路径 `E:\ResearchForge`，如需彻底去除可单独处理；
5. GitHub 分支保护、PR 审核规则尚未核实实际生效状态。

---

## 十五、验收状态

| 验收项 | 状态 |
|---|---|
| 完整仓库备份 | PASS |
| 全部分支/标签备份 | PASS（6 分支 / 0 标签 / 8 refs） |
| 未提交改动备份 | PASS（21 文件 + 补丁，哈希一致） |
| 备份可恢复验证 | PASS（镜像 refs/对象一致；bundle 克隆成功） |
| 独立副本执行 | PASS |
| 敏感二进制清理 | PASS（3,374 个历史路径移除） |
| 文本个人信息脱敏 | PASS（26 文件，0 非预期变更） |
| 提交数量与信息保留 | PASS（81 → 81，标题逐条一致） |
| 分支结构保留 | PASS（6 分支，线性拓扑） |
| 对象库无残留 | PASS（0 不可达，路径扫描 0 命中） |
| 新历史安全扫描 | PASS（PII 0 / 密钥 0） |
| RC8 Paper Reviser | PASS（本地未跟踪文件完好；从未入库） |
| v18 迁移 | PASS（`store.py` 哈希一致） |
| RC9 / V2 文档 | PASS（本地 12 + 6 篇完好） |
| 21 个业务改动 | PASS（未进入历史，未丢失） |
| GitHub 远程更新 | **BLOCKED（等待批准）** |
| 协作者邀请 | **BLOCKED（等待更新完成）** |

---

## 十六、交付物位置

| 产物 | 路径 |
|---|---|
| 清理后仓库 | `E:\RF-sanitize\repo2` |
| 清理后单文件包（11.6 MB） | `E:\RF-sanitize\ResearchForge-sanitized.bundle` |
| Bundle SHA-256 | `7F93B6DE870E7C22072BFF1F8270787E952553B0FE908FD0630162F9A985F995` |
| 完整备份 | `E:\RF-backup\20261126-224611\` |
| 脱敏规则 | `E:\RF-sanitize\replace-rules.txt` |
