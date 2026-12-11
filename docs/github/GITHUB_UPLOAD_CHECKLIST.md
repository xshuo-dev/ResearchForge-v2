# ResearchForge GitHub 建仓 — P5 上传前最终检查清单

- **检查时间**: 2026-11-26 (Asia/Shanghai)
- **执行者**: Codex (agent)
- **项目根目录**: `E:\ResearchForge`
- **检查阶段**: P5（上传前最终检查）

---

## 1. 实际执行的检查命令

| 命令 | 实际结果 |
| --- | --- |
| `git status` | 工作区有 **22 个已修改未提交**文件 + **大量未跟踪条目**；**无暂存内容**、**无删除**、**无冲突**。当前分支 `fix/thesis-workspace-delivery-rc1` |
| `git diff --check` | **exit=0**，**无空白错误** ✅ |
| `git diff --cached` | **空**（无已暂存内容） |
| `git ls-files` | **2909** 个已跟踪文件 |

### 已修改未提交的 22 个文件

```
.gitignore                                        <- 本次 P2 新增的修改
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

**说明**：其中 **21 个**是本次任务开始前就已存在的业务改动（thesis workspace / rc1 相关工作），
**1 个**（`.gitignore`）是本次 P2 为安全目的所做的修改。**均未提交。**

> **本次检查过程中的一处修正**：P1 阶段以只读方式打开 SQLite 时，Windows 触发了 `-shm`
> 共享内存文件的写入，导致 `evidence/test-appdata-backup-20261122-113925/…/researchforge.db-shm`
> 出现意外的二进制改动。已在 P5 通过 `git checkout -- <file>` **单独恢复该文件**到提交状态，
> **未影响任何业务文件、未产生新提交、未重写历史**。当前已修改列表已回到正确的 22 个文件。

---

## 2. 可以上传的文件范围

以下内容**属于项目资产，应纳入上传**：

| 类别 | 路径 | 说明 |
| --- | --- | --- |
| 源代码 | `apps/`, `packages/`, `runtime/`, `scripts/` | 桌面端、前端、运行时、脚本 |
| 测试 | `tests/` | unit / integration / cloud / security / runtime-integration |
| 配置 | `pytest.ini`, `package.json`, `tsconfig.base.json`, `deploy/` | 测试与构建配置、部署配置 |
| 依赖清单 | `requirements.lock.txt`, `runtime/requirements-desktop.txt`, `package-lock.json` | 锁定的依赖版本 |
| 文档 | `README.md`, `docs/`（acceptance、adr、audit、brand、execution、legal、ui 等） | 项目文档与验收报告 |
| 安全/治理文档 | `docs/github/*.md`, `.env.example` | 本次建仓产生的文档与脱敏配置样例 |
| 品牌资源 | `packages/workbench-ui/src/assets/brand/` | 图标与 logo |
| 第三方许可 | `third_party/licences/` | 第三方许可证与溯源 |
| 工作区样本 | `workspaces/`（已跟踪部分） | 示例 agent 工作区 |
| 部署配置 | `deploy/`（PostgreSQL、systemd） | 部署脚本与配置（**无密钥**） |

**默认应上传**，但 **`evidence/` 目录需按 §5 决策**（见下）。

---

## 3. 不允许上传的文件范围

以下内容**严禁进入版本库**。本次通过扩充 `.gitignore` **已阻断**，并在上传前做了复核：

| 类别 | 规则 / 路径 | 依据 |
| --- | --- | --- |
| 环境与密钥文件 | `.env`, `.env.*`（除 `!.env.example`） | 含真实凭据 |
| **实时运行 Token** | `_rf_live_token.txt`, `_rf_*_token.txt` | **P1 高危项**，50 字符实时令牌 |
| 会话标识 | `_rf_conv_id.txt`, `_rf_*_conv_id.txt`, `_rf_*_proj_id.txt` | 运行内部标识 |
| 私钥 / 凭据 | `*.key`, `*credentials*`, `.secrets/` | 敏感材料 |
| 本地安全扫描输出 | `.code-security/` | 含代码片段与路径 |
| 数据库文件 | `*.sqlite`, `*.sqlite3`, `*.db`, `*.db-wal`, `*.db-shm` | 本地数据 |
| Python 环境 | `.venv/`, `venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/` | 可再生产物 |
| Node 产物 | `node_modules/`, `dist/`, `build/` | 可再生产物 |
| Rust 产物 | `apps/desktop/src-tauri/target/`, `…/gen/` | 构建产物 |
| 日志 | `*.log` | 运行日志，可能含路径/调试信息 |
| 覆盖率 | `coverage/`, `.coverage`, `htmlcov/` | 测试产物 |
| 编辑器/系统元数据 | `.idea/`, `.vscode/`, `.DS_Store`, `Thumbs.db` | 非项目资产 |
| 验收临时产物 | `_rf_*`, `.rf-*`, `rc[0-9]*`, `oh_editor_history_*`, `py-test-sub`, `pytest-cache-files-*` | 调试/临时 |
| 本地截图/二进制 | 根目录 `screen*.png`, `shot*.png`, `*.exe` | 本地临时（`evidence/screenshots/` 除外） |

**复核结果**：`git check-ignore` 确认上述令牌与临时产物**已被忽略**；
`runtime/thesis/*`、`tests/*`、`docs/audit/*`、`apps/web/src/*`、`evidence/screenshots/*`
等源码/文档/证据**未被误排除**。

---

## 4. 当前 Git 状态（快照）

| 指标 | 实测值 |
| --- | --- |
| 当前分支 | `fix/thesis-workspace-delivery-rc1` |
| 分支总数 | **5**（`codex/brand-icon-redesign`、`develop`、`fix/…rc1`、`master`、`v6`） |
| `develop` 分支 | **已创建**（基于当前 HEAD `02cb69c`，未切分支、未提交） |
| `main` 分支 | **不存在**（现有默认分支名为 `master`） |
| 已跟踪文件 | 2909 |
| 已跟踪总大小 | 约 **97.9 MB** |
| 已修改未提交 | 22（21 个原有业务改动 + `.gitignore`） |
| 已暂存 | 0 |
| 已删除 | 0 |
| 远程 | **无**（`git remote -v` 为空） |
| 提交总数 | 79 |
| `git diff --check` | 通过（无空白错误） |

---

## 5. 需要人工确认的事项（关键）

### ⚠️ 必须确认后才能上传

1. **21 个原有业务改动的处理方式**
   这 21 个文件是 `fix/thesis-workspace-delivery-rc1` 上未完成的工作。**上传前需确认**：
   - （a）**保留为提交一起上传**（若你认为这批改动已稳定）；
   - （b）**暂不上传**，先切回稳定状态再传；
   - **Codex 不会自行提交或丢弃这批改动。**

2. **`evidence/` 目录的处置**（占已跟踪体积 **90.7%**，约 **88.8 MB**）
   - `evidence/p7_restore_drill/`（**78.1 MB**）是 **PostgreSQL `pgdata` 完整数据目录**
     （`source/`、`target/` 两套，含 WAL 与 base 数据块），属**本地测试数据**，
     体积大且可能含机器路径（`postmaster.opts` 已含 `E:/ResearchForge/.venv/…`）。
   - `evidence/test-appdata-backup-*/`（3 个目录）含**真实 SQLite 库**与 **2 个 `thesis.docx`
     用户科研文档**（含真实论文章节内容与个人路径）。
   - **选项**：
     - **A（保留）**：整体上传，接受私有仓库体积增长（当前 88.8 MB，未超私有仓库上限，但会随历史持续增长）。
     - **B（移除部分）**：将 `p7_restore_drill/`、`test-appdata-backup-*` 移出版本库（需新增提交；历史清理需另行批准）。
     - **C（保留现状）**：不改动，按原样上传。
   - **需你明确选择。Codex 未做任何删除。**

3. **`main` 与 `master` 的命名**
   现有默认分支为 `master`，任务书要求建立 `main`。**需确认**：
   - 上传时将 `master` 内容放到 `main`（推荐）；
   - 或保留 `master` 命名。
   - **Codex 未重命名任何分支。**

4. **首次上传批准（P6 前置条件）**
   任务书明确要求：**只有获得你明确批准后才执行首次 push**。当前**尚未批准**，
   **P6 未执行**。

### ℹ️ 建议项（不阻断）

5. **Git 提交身份**：当前为占位 `ResearchForge P0 <p0@researchforge.local>`，建议配置真实身份。
6. **密钥扫描工具**：`gitleaks` 等未安装，当前依赖自建正则；建议上传前或 CI 中启用正式扫描。

---

## 6. 是否存在历史敏感信息

**回答：存在个人数据与机器路径，不存在真实密钥。**（详见 [GITHUB_SECURITY_AUDIT.md](GITHUB_SECURITY_AUDIT.md)）

| 类型 | 是否存在 | 说明 |
| --- | --- | --- |
| **真实 API Key / Token / 私钥** | **否** | 全历史 13 类密钥规则**零命中**；无需轮换 |
| **数据库连接字符串（含口令）** | **否** | 零命中 |
| **个人机器路径 / 用户名** | **是** | `C:\Users\<user>\…` 已固化在历史中（docs、evidence、pgdata） |
| **用户科研内容** | **是** | SQLite 论文章节、2 个 `thesis.docx` 已跟踪 |
| **本机绝对路径** | **是** | `postmaster.opts` 等含 `E:/ResearchForge/…` |
| **测试桩假密钥** | 是（**无风险**） | 均明确为占位符 |

> **重要**：已进入历史的信息**无法通过修改 `.gitignore` 或删除文件消除**，
> 彻底清除需重写历史（`git filter-repo`），而任务书**禁止未经批准执行**。
> 因目标仓库为 **Private**，暴露面限于协作者，**建议维持 Private 并暂不重写历史**。

---

## 7. 上传风险等级

> **整体风险等级：中等（无高严重度密钥泄露）**

| 维度 | 等级 | 说明 |
| --- | --- | --- |
| 密钥泄露风险 | **低** | 未发现真实凭据，代码采用环境变量注入的正确模式 |
| 个人数据暴露 | **中** | 个人路径与用户科研内容已在历史中，依赖 Private 可见性保护 |
| 体积风险 | **中** | `evidence/` 占 90.7%，`p7_restore_drill` 78.1 MB 需决策 |
| 完整性风险 | **低** | 无删除、无冲突、`diff --check` 通过、历史完整（79 提交） |
| 误传风险 | **低** | `.gitignore` 已阻断令牌与临时产物，并已实测验证 |

**在满足以下条件前，上传应保持暂停：**

1. §5 的 21 个业务改动处置方式已确认；
2. `evidence/` 处置方式已确认；
3. `main`/`master` 命名已确认；
4. **GitHub 私有仓库已创建（当前 BLOCKED，等待登录）**；
5. **你已明确批准首次上传**。

---

## 8. 本次检查未执行的操作（合规声明）

**仅执行读取类命令**（`status`、`diff --check`、`diff --cached`、`ls-files`、`check-ignore`），
并对一个因只读 SQLite 检查意外改动的 `-shm` 文件做了**单独、范围受限的恢复**。

**未执行**：

- ❌ 未执行 `git push`（**P6 未执行，等待批准**）
- ❌ 未执行 `git commit`、`git add`
- ❌ 未执行 `git reset --hard`、`git filter-repo`、任何历史重写
- ❌ 未删除、移动或覆盖任何业务文件
- ❌ 未修改任何科研业务代码
- ❌ 未修改 Git 历史

**建议的下一步（P6）**：在完成 §5 确认、创建私有仓库并获得你明确批准后，
Codex 将创建必要提交、配置 `origin`、推送 `main` 与 `develop`，并验证远程与本地一致。
