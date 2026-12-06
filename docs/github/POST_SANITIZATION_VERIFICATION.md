# ResearchForge 清理后验证报告

> 验证对象：`E:\RF-sanitize\repo2`（清理后副本）
> 对照对象：`E:\ResearchForge`（未修改的原始仓库，develop = `ca595a5`）
> 验证日期：2026-11-26
> 验证方式：只读比对与扫描（未修改任何仓库）

---

## 一、结论

| 维度 | 结论 | 状态 |
|---|---|---|
| 提交完整性 | 81 → 81，标题逐条一致 | PASS |
| 分支结构 | 6 分支全部保留，线性拓扑 | PASS |
| 源码完整性 | 0 个源码文件被非预期修改 | PASS |
| 测试完整性 | 81 个测试文件字节级一致 | PASS |
| 敏感数据 | 全历史 0 命中 | PASS |
| 密钥 | 全历史 0 命中 | PASS |
| 大文件/二进制 | 0 残留（最大 463 KB） | PASS |
| 对象库 | 0 不可达、fsck 干净 | PASS |
| 截图隐私 | 抽样通过，未做全量 OCR | PARTIAL |
| GitHub 远程 | 未推送，等待批准 | BLOCKED |

---

## 二、验证环境与命令基线

```powershell
$NEW = 'E:\RF-sanitize\repo2'
$OLD = 'E:\ResearchForge'
git --version          # 2.45.1.windows.1
python --version       # 3.13.0
```

---

## 三、提交与分支验证

### 3.1 提交数量

```powershell
git -C $NEW rev-list --all --count        # 81
git -C $NEW rev-list --count develop      # 81
git -C $NEW rev-list --count main         # 4
git -C $NEW rev-list --count main..develop  # 77
git -C $NEW rev-list --count develop..main  # 0
```

判定：

- 提交总数与清理前一致（81）；
- `develop` 仍领先 `main` 77 个提交，落后 0；
- `main` 是 `develop` 的祖先（`git merge-base --is-ancestor main develop` exit 0）；
- 合并提交数 0，历史保持线性。

### 3.2 提交信息一致性

```powershell
$o = git -C $OLD log --all --pretty='%s' | Sort-Object
$n = git -C $NEW log --all --pretty='%s' | Sort-Object
Compare-Object $o $n        # 无输出 → 81 条标题完全一致
```

结果：**SUBJECTS IDENTICAL (81)**。

日期区间：`2026-11-06` → `2026-11-26`，与清理前相同。

### 3.3 分支与 SHA

| 分支 | 旧 SHA | 新 SHA |
|---|---|---|
| `main` | `e4ef9e3` | `1aebffb` |
| `master` | `e4ef9e3` | `1aebffb` |
| `develop` | `ca595a5` | `803ea4a` |
| `fix/thesis-workspace-delivery-rc1` | `ca595a5` | `803ea4a` |
| `v6` | `3de685d` | `79b7881` |
| `codex/brand-icon-redesign` | `97ba835` | `e82b40f` |

标签：0 个（清理前后一致）。LFS：未使用。

**状态：PASS**

---

## 四、文件级完整性验证

### 4.1 逐 blob 比对（develop）

方法：分别导出两边的 `ls-tree -r`（path + blob SHA），求差集。

```
old=2919  new=660  removed=2259  added=0  modified=26
```

| 结果 | 数量 | 含义 |
|---|---:|---|
| 删除 | 2,259 | 全部为计划内敏感二进制 |
| 新增 | 0 | 没有意外引入文件 |
| 修改 | 26 | 全部为 PII 文本替换 |
| 未变 | 634 | 字节级一致 |

### 4.2 26 个修改文件的逐行审查

方法：对每个文件取旧/新 blob 做 `unified_diff(n=0)`，检查每一处 `+`/`-` 行是否命中 PII 规则或替换占位符。

```
TOTAL UNEXPECTED LINES: 0
```

即：**没有任何与个人信息无关的代码/文档被改动**。

### 4.3 源码与测试

```powershell
git -C $NEW ls-tree -r --name-only develop -- tests | Measure-Object -Line   # 81
git -C $OLD rev-parse develop:runtime/sidecar/store.py   # 0c6f3863…
git -C $NEW rev-parse develop:runtime/sidecar/store.py   # 0c6f3863…
```

`store.py` 一致，说明 v18 → v21 的 schema 迁移逻辑未被触碰。

语法检查：

```powershell
python -m compileall -q E:\RF-sanitize\repo2\runtime E:\RF-sanitize\repo2\packages\contracts\python
# exit 0
```

**状态：PASS**

---

## 五、敏感数据扫描

### 5.1 个人信息（全历史）

```powershell
foreach ($p in '<home-path>','<hostname>','<accept-dir>','<digits-user>','<github-user>') {
    git -C $NEW grep -I -l -F $p $(git -C $NEW rev-list --all)
}
```

| 项 | 清理前（文件数） | 清理后（文件数） |
|---|---:|---:|
| Windows 用户目录 | 10 | **0** |
| 主机名 + 用户名 | 4 | **0** |
| 验收构建目录 | 4 | **0** |
| 裸用户名 | 24 | **0** |
| GitHub 凭据用户名 | 1 | **0** |

### 5.2 密钥（全历史）

扫描 81 个提交的全部文本 blob：

```
sk-*  /  ghp_*  /  github_pat_*  /  AKIA*
postgres://<user>:<password>@<host>
-----BEGIN … PRIVATE KEY-----
```

结果：**NO MATCH**。

### 5.3 路径/对象残留

```powershell
git -C $NEW rev-list --objects --all |
  Select-String 'pgdata|test-appdata-backup|tmpcl61d|\.docx|\.rfbak|\.sqlite|\.db-wal|\.db-shm|screenshots/rc[12]-'
```

结果：**NONE**。

全历史唯一路径：`4,076 → 702`。

### 5.4 对象库健康度

```powershell
git -C $NEW fsck --full --no-progress   # 无输出
git -C $NEW fsck --unreachable          # 0 条
```

**状态：PASS**

---

## 六、体积与二进制

| 指标 | 清理前 | 清理后 |
|---|---:|---:|
| `.git` | 629.7 MB | **11.7 MB** |
| develop 文件数 | 2,919 | 660 |
| evidence 文件数 | 2,397（88.8 MB） | 138 |
| 最大 blob | — | 462,977 B（截图） |

最大 5 个 blob 全部是验收截图（`app-v6-04-raw-log.png` 等），无数据库、无文档、无安装包。

**状态：PASS**

---

## 七、保留内容抽查

### 7.1 截图（51 张）

抽查对象：`rc1-03-chapters`、`rc1-06-restart-content`、`rc1-01-diagnostics`（这三张在清理前含个人信息，已删除）、`app-01-conversation`、`p4-02-review`、`p3-01-chapters`、`p3-04-export`、`app-v6-04-raw-log`（清理后保留）。

结论：

- 保留截图中出现的本机路径仅为项目路径 `E:\ResearchForge\...`，**不含用户名或用户目录**；
- `p3-01` 为"未命名论文"空白工作区，`p4-02` 为合成实验数据，均无个人科研内容；
- 已删除的 14 张（rc1/rc2 系列）确认含真实论文题目、摘要草稿与 `C:\Users\<user>`。

### 7.2 门禁 JSON 与日志

- 脱敏后保留，可复现验收链路；
- `p0a_environment.json` 仍含 CPU 型号、内存容量、系统 build 号（无用户名/主机名）。

**状态：PARTIAL（截图为抽样验证，非全量 OCR）**

---

## 八、清理后仓库可用性

| 检查 | 结果 |
|---|---|
| `git status` | 干净（无未提交、无未跟踪） |
| 检出分支 | `fix/thesis-workspace-delivery-rc1` = `803ea4a` |
| `git bundle verify`（清理后包） | 完整历史 |
| `python -m compileall` | 通过 |
| 依赖安装 | 未执行（副本无 `.venv`，依赖仍在原始工作区） |

说明：本轮未在新副本中跑完整测试套件，因为测试依赖 `E:\ResearchForge\.venv` 的大量第三方包；但 81 个测试文件与源码逐字节一致，功能等价性由文件级比对保证。

---

## 九、残留风险与建议

| 风险 | 等级 | 建议 |
|---|---|---|
| 保留截图中可能含有项目路径 | 低 | 如需彻底，可后续单独替换截图 |
| 机器指纹（CPU/内存/OS build）仍在 1 个 JSON | 低 | 可接受；如需可再脱敏 |
| GitHub 旧对象缓存 | 低 | 私有仓库；无人克隆；必要时联系 GitHub Support |
| 协作者持有旧克隆 | 无（当前未接受邀请） | 推送后再让对方 clone |
| RC8/RC9/V2 未入库 | 中 | 单独决策是否提交，不属于本次清理 |

---

## 十、是否可以安全邀请朋友克隆

**可以（条件满足）。**

依据：

1. 清理后历史中个人数据 0 命中、密钥 0 命中、二进制残留 0；
2. 仓库为 Private，权限模型不变（write）；
3. 清理副本 660 个文件、11.7 MB，克隆成本低；
4. 朋友将看不到：论文数据库、thesis.docx、pgdata、用户目录路径、主机名。

前提：

- 必须先完成 GitHub 远程更新（强制推送或新仓库），再让对方接受邀请；
- 对方必须**全新克隆**，不得复用任何旧副本；
- 21 个未提交改动与 RC8/RC9/V2 文档不在仓库中，朋友看不到——若需要协作，需另行决定是否提交。

**当前状态：BLOCKED** —— 远程尚未更新，等待项目负责人批准。
