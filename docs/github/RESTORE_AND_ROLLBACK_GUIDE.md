# ResearchForge 恢复与回滚指南

> 适用对象：本次 Git 历史清理（2026-11-26）
> 备份根目录：`E:\RF-backup\20261126-224611\`
> 清理副本：`E:\RF-sanitize\repo2`
> 原则：**任何回滚都在新目录中验证后再切换**，不在 `E:\ResearchForge` 上直接执行破坏性命令

---

## 一、备份清单

| 文件 / 目录 | 用途 | 大小 |
|---|---|---:|
| `E:\RF-backup\20261126-224611\ResearchForge-mirror.git` | 完整裸镜像，含全部 ref 与对象 | 629.3 MB |
| `E:\RF-backup\20261126-224611\ResearchForge-all.bundle` | 单文件全量包，便于拷贝 | 14.6 MB |
| `E:\RF-backup\20261126-224611\tracked-changes.patch` | 21 个已跟踪文件的改动补丁 | 0.2 MB |
| `E:\RF-backup\20261126-224611\modified-files\` | 21 个改动文件的原始副本 | — |
| `E:\RF-backup\20261126-224611\untracked-files\` | 157 个未跟踪文件（RC8/RC9/V2 文档等） | 2.4 MB |
| `E:\RF-backup\20261126-224611\refs-before.txt` | 清理前 ref 与 SHA | — |
| `E:\RF-backup\20261126-224611\objects-before.txt` | 清理前对象清单（2,363 个） | — |
| `E:\RF-sanitize\ResearchForge-sanitized.bundle` | 清理后全量包 | 11.6 MB |

清理前关键 SHA：

```
main     e4ef9e34434a93c37c0c125f392a0cf02fbdec70
develop  ca595a5e34167f423c8aa1b764c03aa54b8dae1a
v6       3de685d6b348696196a1be1dcbb81f3e3e0fc814
```

清理后关键 SHA：

```
main     1aebffb
develop  803ea4a
```

---

## 二、场景 A：完整恢复原始仓库（灾难恢复）

适用：本地仓库损坏、误删、需要回到清理前的完整状态。

```powershell
# 1. 克隆备份镜像到新目录（不要覆盖现有仓库）
git clone E:\RF-backup\20261126-224611\ResearchForge-mirror.git E:\ResearchForge-restored

# 2. 校验
cd E:\ResearchForge-restored
git rev-list --all --count          # 期望 81
git for-each-ref --format='%(refname:short) %(objectname:short)'
git fsck --full

# 3. 校验 develop 指向
git rev-parse develop               # 期望 ca595a5e34167f423c8aa1b764c03aa54b8dae1a
```

确认无误后，再决定是否用新目录替换原目录（建议先重命名原目录保留，而不是删除）。

---

## 三、场景 B：用单文件包恢复

适用：只带走了 `ResearchForge-all.bundle` 一个文件。

```powershell
git bundle verify E:\RF-backup\20261126-224611\ResearchForge-all.bundle
git clone E:\RF-backup\20261126-224611\ResearchForge-all.bundle E:\ResearchForge-from-bundle
cd E:\ResearchForge-from-bundle
git rev-list --all --count          # 期望 81
git ls-tree -r --name-only HEAD -- evidence | Measure-Object -Line   # 期望 2397
```

说明：bundle 克隆会把分支落为 `refs/remotes/origin/*`，需要时可重建本地分支：

```powershell
git branch develop origin/develop
git branch main origin/main
```

---

## 四、场景 C：恢复 21 个未提交业务改动

### 方式 1：补丁（推荐，可审计）

```powershell
# 在"与 ca595a5 提交状态一致"的工作树上应用
cd <目标仓库>
git apply --check E:\RF-backup\20261126-224611\tracked-changes.patch
git apply       E:\RF-backup\20261126-224611\tracked-changes.patch
git status --short
```

注意：

- 若目标是**清理后的新仓库**，提交内容与旧仓库不同（哈希变了但文件内容一致），补丁通常仍可应用；若失败，用方式 2。
- 应用前先确认工作区干净，避免覆盖已有改动。

### 方式 2：直接复制文件（最稳）

```powershell
$bk = 'E:\RF-backup\20261126-224611\modified-files'
foreach ($f in (Get-ChildItem $bk -Recurse -File)) {
    $rel = $f.FullName.Substring($bk.Length + 1)
    $dst = Join-Path 'E:\ResearchForge' $rel
    New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
    Copy-Item -LiteralPath $f.FullName -Destination $dst -Force
}
```

复制后逐个核对哈希：

```powershell
git -C E:\ResearchForge ls-files --modified | Measure-Object -Line   # 期望 21
```

---

## 五、场景 D：恢复未跟踪文件（RC8/RC9/V2 文档等）

```powershell
$bk = 'E:\RF-backup\20261126-224611\untracked-files'
foreach ($f in (Get-ChildItem $bk -Recurse -File)) {
    $rel = $f.FullName.Substring($bk.Length + 1)
    $dst = Join-Path 'E:\ResearchForge' $rel
    New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
    Copy-Item -LiteralPath $f.FullName -Destination $dst -Force
}
```

校验关键文件：

```powershell
Test-Path E:\ResearchForge\docs\architecture\v2\ARCHITECTURE_V2.md
Test-Path E:\ResearchForge\docs\roadmap\RC9_RESEARCH_PROJECT_MANAGEMENT_PLAN.md
Test-Path E:\ResearchForge\runtime\thesis\paper_reviser.py
```

---

## 六、场景 E：GitHub 远程回滚（仅在已强制推送之后）

前提：清理后的历史已经推送到 `origin`，现在需要恢复旧历史。

GitHub 不会立即清除旧对象，因此可以用旧的 SHA 强制推回。

```powershell
# 1. 从备份镜像中推出旧 ref
cd E:\RF-backup\20261126-224611\ResearchForge-mirror.git

# 2. 确认旧 SHA 仍可解析
git cat-file -t e4ef9e34434a93c37c0c125f392a0cf02fbdec70   # commit
git cat-file -t ca595a5e34167f423c8aa1b764c03aa54b8dae1a   # commit

# 3. 推回 main
git push --force-with-lease=main:1aebffb origin main

# 4. 推回 develop
git push --force-with-lease=develop:803ea4a origin develop

# 5. 校验
git ls-remote --heads origin
```

说明：

- `--force-with-lease` 里写的是**当前远程值**（清理后的新 SHA），请先用 `git ls-remote` 确认。
- 若分支保护阻止，先临时允许 force push。
- 若旧对象已被 GitHub GC 清除（通常不会这么快），则只能推送备份镜像中的对象：直接 `git push origin 'refs/heads/*:refs/heads/*' --force`，因为镜像里对象齐全。

---

## 七、回滚后的验证清单

| 检查 | 命令 | 期望 |
|---|---|---|
| 提交数 | `git rev-list --all --count` | 81（旧）或 81（新） |
| refs | `git for-each-ref --format='%(refname:short) %(objectname:short)'` | 6 个分支，SHA 与所选版本一致 |
| 完整性 | `git fsck --full` | 无错误 |
| 工作区 | `git status --short` | 仅 21 个 `M`（若已恢复改动） |
| 关键文档 | `Test-Path docs/architecture/v2/ARCHITECTURE_V2.md` | True |
| 敏感数据 | 见 `POST_SANITIZATION_VERIFICATION.md` | 旧版本会有命中，属预期 |

---

## 八、禁止事项

- 不要在 `E:\ResearchForge` 上执行 `git reset --hard`、`git clean -fdx`、`git filter-repo`。
- 不要删除 `E:\RF-backup\20261126-224611\`，直到新历史推送并稳定运行至少一个迭代。
- 不要在未确认远程 SHA 的情况下使用 `--force`（不带 `--force-with-lease`）。
- 不要让协作者在旧克隆上继续工作后再切换历史（会产生不可合并的分叉）。
