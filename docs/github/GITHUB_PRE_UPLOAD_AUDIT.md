# ResearchForge GitHub 建仓 — P0 本地项目审计报告

- **审计时间**: 2026-11-26 (Asia/Shanghai)
- **审计执行者**: Codex (agent)
- **审计方式**: 实际执行 Git 命令 + 目录扫描，非人工推测
- **项目根目录**: `E:\ResearchForge`

---

## 1. 审计命令与真实执行记录

### 1.1 Git 环境定位

| 命令 | 实际输出 |
| --- | --- |
| `git rev-parse --show-toplevel` | `E:/ResearchForge` |

项目根目录确认为 `E:\ResearchForge`，`.git` 目录位于该根目录内。

### 1.2 分支与工作区状态

**`git status`** — 摘要结果：

- 当前分支: `fix/thesis-workspace-delivery-rc1`
- 未暂存（已修改未提交）文件: **20 个**
- 未跟踪条目（`--untracked-files=all` 统计）: **26642 条**
- 已暂存文件: **0 个**
- 无删除、无重命名、无冲突标记

已修改未提交的 20 个文件清单：

```
apps/desktop/src-tauri/src/lib.rs
apps/desktop/src/client.ts
apps/web/src/main.tsx
packages/contracts/python/rf_contracts/__init__.py
packages/contracts/ts/client.ts
packages/contracts/ts/index.ts
packages/contracts/ts/types.ts
packages/workbench-ui/src/Workbench.tsx
packages/workbench-ui/src/components/pages/Models.tsx
packages/workbench-ui/src/lib/icons.tsx
packages/workbench-ui/src/lib/nav.ts
pytest.ini
runtime/adapters/openhands/adapter.py
runtime/adapters/openhands/events.py
runtime/harness/agent_runner.py
runtime/research/budget.py
runtime/sidecar/server.py
runtime/sidecar/store.py
runtime/supervisor/state.py
runtime/thesis/__init__.py
runtime/thesis/literature.py
```

**风险提示**：这 20 个文件是当前分支上的**未完成工作**（thesis workspace / rc1 相关改动）。首次上传前必须由用户确认这批改动的处理方式（保留为提交、或先恢复）。本次审计**未做任何改动、未执行 reset、未执行 checkout**。

### 1.3 分支列表

**`git branch -avv`** 实际输出：

```
  codex/brand-icon-redesign         97ba835 docs(brand): Scheme D brand guidelines, icon design & integration reports
* fix/thesis-workspace-delivery-rc1 02cb69c feat(ui): ResearchForge 2.0 Agent IDE conversation workspace checkpoint
  master                            e4ef9e3 feat(p0c): ResearchForge Desktop v0.1 (Tauri 2 + React + TS workbench)
  v6                                3de685d docs(release): release readiness report with GO/NO-GO per stage, ledger row and status update (task G)
```

- 本地分支共 **4 个**。
- 无任何远程跟踪分支（`-a` 未列出 `origin/*` 或 `upstream/*`），与 `git remote -v` 为空一致。
- 无 `main` 分支、无 `develop` 分支。当前默认主分支名为 `master`。

### 1.4 远程仓库

**`git remote -v`** 实际输出：

```
（空，无任何输出）
```

**结论**：本地仓库尚未配置任何远程，符合"迁移到 GitHub"的前置状态。

### 1.5 提交历史

**`git log --oneline -10`** 实际输出：

```
02cb69c feat(ui): ResearchForge 2.0 Agent IDE conversation workspace checkpoint
a65a06f feat(desktop): Phase B Windows Release Acceptance
7e7b2c5 docs(acceptance): NSIS temp file error fix report
9a7823b docs(ui): clarify which files are owned by the separate rc2 acceptance commit
abe061c docs(acceptance): state preserved distributions precisely
b3b2d0d docs(acceptance): record task baseline vs final landing commits
d491991 docs(ui): Enterprise UI 2.0 design system, pages and build acceptance reports
2e66503 docs(ui): add Enterprise UI 2.0 design system and pages reports
60d7b0c docs(acceptance): 0.1.2-rc1 full-product acceptance, F6 AI writing, rc2 evidence
273f499 feat(ui): add design tokens and full stylesheet for the enterprise UI
```

- 全部提交总数（`git rev-list --all --count`）: **79**
- 最早提交: `c189728 2026-11-06 chore(p0): initialize ResearchForge P0 skeleton (empty repo baseline)`
- 最新提交: `02cb69c 2026-11-24 feat(ui): ResearchForge 2.0 Agent IDE conversation workspace checkpoint`
- 提交信息风格基本遵循 Conventional Commits（`feat:` / `docs:` / `chore:`）。

### 1.6 忽略文件

**`git status --ignored`** 实际结果：

- 忽略条目总数: **1392 条**
- 主要被忽略内容：`.venv/`、`node_modules/`、`.tools/`、`.uv-cache/`、`.uv-python/`、`.wheels/`、`apps/desktop/src-tauri/target/`、`apps/desktop/src-tauri/gen/`、`apps/desktop/dist/`、`apps/web/dist/`、`tmp*/`、`matplotlib-*/`、`pip-*/`、`pytest-cache-files-*`、`rc*/`、`_rf_*` 系列（部分）、`.probe/` 等。

现有 `.gitignore` 内容已在审计中读取，规则覆盖 secrets、Python、Node、构建产物、工具链缓存等，**总体质量良好**，但缺少部分任务书要求的条目（详见 P2 阶段）。

### 1.7 子模块

**`git submodule status`** 实际输出：

```
（空，无输出）
```

**结论**：无子模块。

### 1.8 Git LFS

**`git lfs ls-files`** 实际输出：

```
（空，无输出）
```

Git LFS 已安装（`git-lfs/3.5.1`），但**没有任何文件被 LFS 追踪**。所有二进制文件均以普通 Git blob 存储。

---

## 2. 逐项检查结论

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 1. 是否已初始化 Git | **是** | `.git` 存在于 `E:\ResearchForge\.git` |
| 2. 是否存在远程仓库 | **否** | `git remote -v` 为空 |
| 3. 当前分支及未提交修改 | **有未提交修改** | 分支 `fix/thesis-workspace-delivery-rc1`，20 个已修改未提交文件 |
| 4. 是否存在未跟踪文件 | **是，大量** | 26642 条未跟踪条目，绝大多数为临时/调试产物 |
| 5. 是否存在多个项目目录或嵌套 Git 仓库 | **否** | 全树递归扫描仅发现 1 个 `.git`（根目录自身），无嵌套仓库 |
| 6. 是否存在子模块 | **否** | `git submodule status` 为空 |
| 7. 是否存在 LFS 文件 | **否** | LFS 已安装但无追踪文件 |
| 8. 当前 Git 历史是否包含敏感文件 | **需 P1 深入确认** | 初步发现历史中包含 SQLite 数据库文件、用户文档与 Postgres 数据目录（详见 §3） |

嵌套 `.git` 扫描实际输出：

```
E:\ResearchForge\.git
```

仅此一项，确认无嵌套仓库、无多项目目录。

---

## 3. 仓库规模与文件构成

### 3.1 总体规模

| 指标 | 实测值 |
| --- | --- |
| 已跟踪文件数 | **2909** |
| 已跟踪文件总大小 | **约 97.9 MB** |
| 全部提交数 | **79** |
| 分支数 | **4** |
| 未跟踪条目数 | **26642** |

### 3.2 已跟踪文件类型分布（扩展名）

| 数量 | 扩展名 |
| --- | --- |
| 2208 | （无扩展名 / 数据库与 pgdata 内部文件） |
| 249 | `.py` |
| 90 | `.png` |
| 82 | `.json` |
| 79 | `.md` |
| 50 | `.tsx` |
| 37 | `.log` |
| 15 | `.ts` |
| 10 | `.conf` |
| 8 | `.map` |
| 7 | `.rs` |
| 6 | `.ps1` |
| 6 | `.svg` |
| 6 | `.sql` |
| 5 | `.sh` |
| 5 | `.txt` |
| 4 | `.init` |
| 3 | `.ico` |
| 3 | `.db` |
| 3 | `.db-wal` |
| 3 | `.db-shm` |
| 3 | `.csv` |
| 3 | `.jsonl` |
| 2 | `.service` |
| 2 | `.stat` |
| 2 | `.toml` |
| 2 | `.mjs` |
| 2 | `.opts` |
| 2 | `.lock` |
| 2 | `.css` |
| 2 | `.docx` |
| 1 | `.rfbak` |
| 1 | `.lockfile` |
| 1 | `.ini` |
| 1 | `.html` |
| 1 | `.gitignore` |
| 1 | `.timer` |
| 1 | `.gitattributes` |
| 1 | `*.env`（`deploy/scripts/limits.env`） |

### 3.3 已跟踪文件大小 Top 25

| 大小 (字节) | 路径 |
| --- | --- |
| 16,777,216 | `evidence/p7_restore_drill/source/pgdata/pg_wal/000000010000000000000001` |
| 16,777,216 | `evidence/p7_restore_drill/target/pgdata/pg_wal/000000010000000000000001` |
| 802,816 | `evidence/p7_restore_drill/source/pgdata/base/4/1255` |
| 802,816 | `evidence/p7_restore_drill/source/pgdata/base/5/1255` |
| 802,816 | `evidence/p7_restore_drill/target/pgdata/base/4/1255` |
| 802,816 | `evidence/p7_restore_drill/source/pgdata/base/1/1255` |
| 802,816 | `evidence/p7_restore_drill/target/pgdata/base/1/1255` |
| 802,816 | `evidence/p7_restore_drill/target/pgdata/base/5/1255` |
| 598,016 | `evidence/p7_restore_drill/target/pgdata/base/5/1249` |
| 598,016 | `evidence/p7_restore_drill/source/pgdata/base/5/1249` |
| 532,480 | `evidence/p7_restore_drill/source/pgdata/base/4/2838` |
| 532,480 | `evidence/p7_restore_drill/source/pgdata/base/1/2838` |
| 532,480 | `evidence/p7_restore_drill/target/pgdata/base/1/2838` |
| 532,480 | `evidence/p7_restore_drill/target/pgdata/base/4/2838` |
| 532,480 | `evidence/p7_restore_drill/source/pgdata/base/5/2838` |
| 532,480 | `evidence/p7_restore_drill/target/pgdata/base/5/2838` |
| 466,944 | `evidence/p7_restore_drill/target/pgdata/base/1/1249` |
| 466,944 | `evidence/p7_restore_drill/source/pgdata/base/4/1249` |
| 466,944 | `evidence/p7_restore_drill/target/pgdata/base/4/1249` |
| 466,944 | `evidence/p7_restore_drill/source/pgdata/base/1/1249` |
| 462,977 | `evidence/screenshots/app-v6-04-raw-log.png` |
| 453,947 | `evidence/screenshots/app-04-raw-log.png` |
| 444,162 | `evidence/screenshots/app-v6-09-preview-log.png` |
| 416,838 | `evidence/screenshots/p7-ux-02-4k.png` |
| 370,070 | `apps/desktop/src-tauri/icons/icon.ico` |

### 3.4 `evidence/` 目录专项分析

`evidence/` 是仓库体积的主要来源，也是 P1/P5 需要重点决策的区域。

| 子目录 / 文件 | 已跟踪大小 | 已跟踪文件数 | 说明 |
| --- | --- | --- | --- |
| `evidence/` 合计 | **88.8 MB** | **2397** | 占全部已跟踪体积的 **90.7%** |
| `evidence/p7_restore_drill/` | **78.1 MB** | 大量 | PostgreSQL `pgdata` 完整数据目录（`source/` 与 `target/`），含 WAL 与 base 数据块 |
| `evidence/screenshots/` | 9.1 MB | 约 46 张 | 应用界面截图，属可复用验收证据 |
| `evidence/test-appdata-backup-20261122-113732/` | 0.2 MB | 少量 | 桌面端 AppData 备份快照，含 SQLite DB |
| `evidence/test-appdata-backup-20261122-113925/` | 0.3 MB | 少量 | 同上 |
| `evidence/test-appdata-backup-20261122-114304/` | 0.2 MB | 少量 | 同上，另含 `thesis.docx` |
| `evidence/logs/` | 0.1 MB | 若干 | 运行日志 |

**重要观察**：

1. `evidence/p7_restore_drill/{source,target}/pgdata/` 是**真实的 PostgreSQL 数据目录**，包含 `base/`、`pg_wal/`、`global/`、`postgresql.conf`、`pg_hba.conf`、`postmaster.opts` 等文件。这类内容：
   - 体积大且不可再生（虽然是测试库）；
   - **可能包含数据库路径、端口、认证配置甚至测试数据**；
   - 不属于源码，不适合进入版本库。
2. `evidence/test-appdata-backup-*/` 内含**真实运行产生的 SQLite 数据库**（`researchforge.db` 及其 `-wal`/`-shm`）和用户论文文档 `thesis.docx`，属**本地运行产物与用户数据**。
3. 上述内容**当前已处于被跟踪状态**（已存在于 Git 历史中），若要移除需要用户明确批准修改历史或至少新增提交。**本次审计未做任何删除操作。**

### 3.5 项目目录结构（已跟踪部分）

```
ResearchForge/
├── apps/
│   ├── desktop/          # Tauri 2 + React + TS 桌面端
│   │   ├── src-tauri/    # Rust 后端（Cargo、tauri.conf.json、icons）
│   │   ├── scripts/      # 验收/构建脚本
│   │   └── src/          # React 前端
│   └── web/              # Web 端
├── packages/
│   ├── contracts/        # Python + TS 契约层
│   └── workbench-ui/     # 工作台 UI 组件库与品牌资源
├── runtime/              # 核心运行时（adapters、harness、sidecar、
│                         #   supervisor、thesis、mcp、market、billing、cloud 等）
├── scripts/              # 构建、探测、验收脚本
├── tests/                # unit / integration / cloud / security / runtime-integration
├── third_party/licences/ # 第三方许可证与溯源
├── deploy/               # PostgreSQL、systemd 部署配置
├── docs/                 # acceptance / adr / audit / brand / execution / legal / ui
├── evidence/             # 验收证据（体积主要来源，需决策）
├── workspaces/           # 实验工作区样本（已跟踪少量）
├── pytest.ini
├── requirements.lock.txt
├── package.json / package-lock.json / tsconfig.base.json
├── .gitignore
└── .gitattributes
```

### 3.6 README 现状

已跟踪的 README 仅存在于子目录：

```
apps/desktop/README.md
deploy/README.md
deploy/systemd/README.md
docs/legal/README.md
```

**根目录 `README.md` 不存在**。按任务书 P2 要求需创建专业根级 README。

---

## 4. 未跟踪文件概况

未跟踪条目共 **26642 条**，绝大部分为调试与临时产物。主要类别：

| 类别 | 代表路径 | 说明 |
| --- | --- | --- |
| 一次性调试脚本 | `_rf_*.py`、`_rf_*.cjs`、`_rf_*.js`、`_rf_*.ps1` | 大量 `_rf_` 前缀探针与补丁脚本，约 100+ 个 |
| 调试日志与输出 | `_rf_*.log`、`_rf_*.txt`、`_rf_panic_*`、`_rf_gdb_*` | 含 `_rf_old_disas.txt`（37 MB）等大文件 |
| 临时目录 | `_rf_*`、`tmp*/`、`rc*` 系列、`.rf-*` 系列 | 验收过程的临时工作区与备份 |
| 工具链缓存 | `.tools/`、`.uv-cache/`、`.uv-python/`、`.wheels/`、`.venv/` | 可再生 |
| 截图与图片 | `screen1.png`、`shot.png`、`codex-current-render.png` 等 | 本地截图 |
| 可执行文件 | `magpie-windows-amd64.exe`（111 MB）、`_rf_regcopy.exe`、`_rf_regtest.exe` | 第三方工具与测试二进制 |
| 本地扫描结果 | `.code-security/state.json`（约 1 MB） | 本地安全扫描器输出 |
| 文档草稿 | `CODEX_DESKTOP_RECOVERY_REPORT.md`、`MODEL_CALL_DIAGNOSIS.md`、`RELEASE_READINESS_REPORT.md` | 未纳入版本控制的分析报告 |
| 文档目录 | `docs/audit/`、`docs/acceptance/`、`docs/architecture/`、`docs/delivery/`、`docs/roadmap/` | **属于有价值的项目文档，建议评估纳入** |
| 代码文件 | `runtime/thesis/*`、`runtime/harness/*`、`runtime/costguard/`、`tests/*`、`apps/web/src/live-client.ts` | **属于源代码/测试，建议纳入** |

**关键区分**：未跟踪文件中既有**应当纳入版本库的源码与文档**（`runtime/thesis/` 新增模块、`tests/` 新增测试、`docs/audit/` 与 `docs/acceptance/` 等），也有**应当永久忽略的临时产物**（`_rf_*`、`tmp*/`、`.tools/` 等）。P2 的 `.gitignore` 补充需精确处理，避免"一刀切"导致源码漏传。

---

## 5. P0 结论与进入 P1 的交接事项

### 已确认（PASS）

- Git 已初始化，项目根目录明确为 `E:\ResearchForge`。
- 无嵌套 Git 仓库、无子模块、无 LFS 文件。
- 无任何远程仓库配置。
- 现有 `.gitignore` 已覆盖 secrets、Python、Node、构建产物等基础规则。
- 提交历史完整（79 个提交，2026-11-06 至 2026-11-24）。

### 待用户决策（BLOCKED / 需确认）

1. **20 个未提交的已修改文件**：这些是 `fix/thesis-workspace-delivery-rc1` 分支上的真实工作成果。首次上传前必须确认是「保留为提交上传」还是「暂不上传」。**Codex 不会自行提交或恢复。**
2. **26642 条未跟踪条目的取舍**：需要明确哪些源码/文档纳入上传，哪些临时产物永久忽略。
3. **`evidence/` 目录（88.8 MB，占已跟踪体积 90.7%）的处置**：尤其是 78.1 MB 的 PostgreSQL `pgdata` 数据目录与含真实 SQLite 库的 AppData 备份。需用户明确是否：
   - 保留（接受 GitHub 私有仓库体积增长）；
   - 从版本库移除（需新增提交，历史清理需另行批准）。
4. **分支命名**：现有主分支为 `master`，任务书要求建立 `main`。需确认 `master` 与 `main` 的切换方式。

### 移交 P1（安全审计）的重点线索

- 历史中存在 **3 个 SQLite 数据库文件**（`researchforge.db` + `-wal` + `-shm`，分布在 3 个 AppData 备份目录）——需检查是否含凭据、用户数据。
- 历史中存在 **2 个 `thesis.docx`**（用户科研文档）——属用户数据，需确认是否上传。
- 历史中存在 **完整 PostgreSQL 数据目录**——需检查配置文件中的连接串、口令、路径。
- 存在 **1 个已跟踪的 `*.env` 文件**：`deploy/scripts/limits.env`——需确认其内容性质（初步判断为 systemd 资源限制配置，但必须验证是否含密钥）。
- 存在 **37 个已跟踪 `.log` 文件**——日志中可能含路径、令牌、请求体。
- 无 `gitleaks` / `trufflehog` / `detect-secrets` / `gh` CLI 可用，P1 需使用自建正则扫描。

---

## 6. 本次审计未执行的操作（合规声明）

本次 P0 阶段**仅执行读取类命令**（`rev-parse`、`status`、`branch`、`remote`、`log`、`ls-files`、`submodule`、`lfs`、目录扫描、文件读取）。

**未执行**以下任何操作：

- ❌ 未执行 `git push`
- ❌ 未执行 `git reset --hard`
- ❌ 未执行 `git checkout` / `git switch` 切换分支
- ❌ 未执行 `git commit`
- ❌ 未执行 `git filter-repo` 或任何历史重写
- ❌ 未执行任何文件删除、移动或覆盖
- ❌ 未修改任何业务代码
- ❌ 未读取或输出任何疑似密钥的完整值（涉及 `.env` 类文件仅记录路径与键名结构）

现有源代码与 Git 历史保持原样，未受任何影响。
