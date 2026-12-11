# ResearchForge GitHub 建仓 — P1 安全审计报告

- **审计时间**: 2026-11-26 (Asia/Shanghai)
- **审计执行者**: Codex (agent)
- **项目根目录**: `E:\ResearchForge`
- **审计范围**: 当前工作区 + 已跟踪文件 + 未跟踪文件 + 全部 Git 历史（79 个提交）

---

## 1. 审计方法与工具

### 1.1 可用工具检查

任务书建议使用 `gitleaks` 等密钥扫描工具。本次实际检查结果：

| 工具 | 状态 |
| --- | --- |
| `gitleaks` | **未安装** |
| `trufflehog` | **未安装** |
| `detect-secrets` | **未安装** |
| `gh` (GitHub CLI) | **未安装**（影响 P3） |

### 1.2 实际采用的替代方法

因专用扫描工具不可用，本次使用**自建正则模式集**进行扫描，共 13 类规则，覆盖任务书要求的全部检查项：

| 规则类别 | 匹配目标 |
| --- | --- |
| `AWS_ACCESS_KEY` | AWS 访问密钥（`AKIA…`） |
| `GITHUB_TOKEN` | GitHub Token（`ghp_`/`gho_`/`ghu_`/`ghs_`/`ghr_`/`github_pat_`） |
| `OPENAI_LIKE_KEY` | OpenAI 风格密钥（`sk-…`） |
| `JWT` | JSON Web Token |
| `PRIVATE_KEY` | PEM/SSH/证书私钥块 |
| `SLACK_TOKEN` | Slack Token |
| `STRIPE_KEY` | Stripe 密钥 |
| `GOOGLE_API_KEY` | Google API Key（`AIza…`） |
| `DB_CONN_STRING` | 数据库连接串（postgres/mysql/mongodb/redis/amqp） |
| `SECRET_ASSIGNMENT` | `password=`/`secret=`/`api_key=` 等赋值 |
| `BEARER_TOKEN` | `Authorization: Bearer …` |
| `HOME_PATH` | 个人路径（`C:\Users\…`、`/home/…`、`/Users/…`） |
| `SECRET_FILE_NAME` | `.pem`/`.key`/`id_rsa`/`credentials.json`/`.env*` 类文件名 |

**扫描执行的四个阶段（均有真实执行记录）**：

| 阶段 | 范围 | 实际扫描量 |
| --- | --- | --- |
| A | 已跟踪文件 | **2909** 个文件 |
| B | 未跟踪文件（排除临时目录 `_rf_*`、`tmp*`、`rc*`、`pip-*`、`.tools` 等） | **832** 个文件（未跟踪总数 26644 条） |
| C | 密钥类文件名匹配 | 全部已跟踪 + 未跟踪路径 |
| D | **全部 Git 历史**（`git rev-list --all`，79 个提交） | 全量正则扫描 |

**合规说明**：扫描过程中**未输出任何疑似密钥的完整值**。本报告中所有命中均以 `前缀*** 长度=N` 形式记录，仅保留路径、行号与风险类型。

---

## 2. 总览结论

| 维度 | 结论 | 风险等级 |
| --- | --- | --- |
| **真实 API Key / Access Token / Secret** | **未发现** | ✅ 无 |
| **SSH 私钥 / 证书私钥** | **未发现** | ✅ 无 |
| **数据库连接字符串（含口令）** | **未发现** | ✅ 无 |
| **JWT / Bearer Token** | **未发现** | ✅ 无 |
| **浏览器 Cookie / 会话数据** | **未发现** | ✅ 无 |
| **个人机器路径与用户名** | **已暴露（存在于历史中）** | ⚠️ **中等** |
| **用户科研数据（论文内容）** | **已存在于已跟踪文件中** | ⚠️ **中等** |
| **本地运行产生的 Token 文件** | **工作区存在，尚未上传** | ⚠️ **需阻断** |
| **测试用假密钥（stub）** | 存在多处，**均为占位符，无风险** | ✅ 无 |

### 核心判断

> **本次审计未发现任何真实密钥泄露，无需触发密钥轮换。**
>
> 主要风险是**个人机器信息与用户科研内容**已进入 Git 历史，以及工作区存在一个**不得上传的实时 Token 文件**。由于目标仓库为 **Private**，暴露面限于协作者，风险可控，但仍需按本报告 §5 处理。

---

## 3. 密钥类检查结果（逐项）

### 3.1 `.env` 类文件

**工作区扫描结果**：`Get-ChildItem -Recurse -Filter ".env*"` **无任何匹配**。当前工作区**不存在** `.env`、`.env.local`、`.env.production` 文件。

**已跟踪文件检查**：全仓库（含全部分支）仅存在一个 `*.env` 文件：

| 路径 | 性质 | 风险 |
| --- | --- | --- |
| `deploy/scripts/limits.env` | systemd 运行时资源限制配置 | **无密钥风险** |

**实际内容核验**（完整读取，确认无凭据）：

```
# Runtime limits shared by systemd and the helper scripts.
# Keep this file free of secrets: it is committed to the repository.
UVICORN_HOST=127.0.0.1
UVICORN_PORT=8787
...
RF_CLOUD_DATA=/var/lib/researchforge/cloud
RF_MAX_BODY_BYTES=1048576
RF_RATE_LIMIT=120
RF_LOGIN_ATTEMPTS=10
RF_COOKIE_SECURE=1
```

该文件**文件头明确声明不含密钥**，实测内容为端口、并发数、速率限制、路径等运行参数，**无任何凭据**。**结论：可安全保留在版本库中。**

> **重要**：`.env` 本身从未被提交，当前 `.gitignore` 已包含 `.env` / `.env.*` / `!.env.example`，规则有效。但这**不代表绝对安全**——若未来有人用 `git add -f` 强制添加，规则仍可被绕过。P2 将补充 pre-commit 防护建议。

### 3.2 API Key / Secret / Access Token

- 全部 13 类密钥模式在**工作区、已跟踪、未跟踪、历史**四个范围中，**未发现任何真实密钥**。
- `GITHUB_TOKEN`、`AWS_ACCESS_KEY`、`OPENAI_LIKE_KEY`、`SLACK_TOKEN`、`STRIPE_KEY`、`GOOGLE_API_KEY`、`PRIVATE_KEY`、`JWT`、`BEARER_TOKEN`、`DB_CONN_STRING` — **全部零命中**。

### 3.3 数据库连接字符串

- 全范围扫描 **零命中**。
- 代码中的数据库配置均通过环境变量注入，**未硬编码连接串**。

### 3.4 SSH 私钥 / 证书

- 私钥块模式 **零命中**。
- 文件名匹配仅命中 4 个 `.pem`，**全部位于未跟踪的临时 Python 安装目录**内：

| 路径 | 性质 | 风险 |
| --- | --- | --- |
| `_rf_ws_install/python/Lib/site-packages/botocore/cacert.pem` | AWS SDK 捆绑的 **CA 根证书** | **无风险**（公钥，非私钥） |
| `_rf_ws_install/python/Lib/site-packages/certifi/cacert.pem` | certifi 捆绑的 **CA 根证书** | **无风险** |
| `_rf_ws_install/python/Lib/site-packages/pip/_vendor/certifi/cacert.pem` | pip 捆绑的 **CA 根证书** | **无风险** |
| `_rf_ws_install/python/Lib/site-packages/litellm/proxy/auth/public_key.pem` | litellm 的 **公钥**（`public_key.pem`） | **无风险** |

**结论**：这些是第三方库自带的公钥/CA 证书，**非敏感材料**，且位于未跟踪的临时目录 `_rf_ws_install/` 中，不会进入版本库。

### 3.5 本地 SQLite 数据库

**已跟踪的 SQLite 数据库**（3 个主库 + 各自 `-wal`/`-shm`）：

| 路径 | 大小 | 说明 |
| --- | --- | --- |
| `evidence/test-appdata-backup-20261122-113732/com.researchforge.desktop/sidecar/researchforge.db` | 159,744 B | 桌面端 sidecar 数据库备份 |
| `evidence/test-appdata-backup-20261122-113925/com.researchforge.desktop/sidecar/researchforge.db` | 4,096 B | 同上（空库） |
| `evidence/test-appdata-backup-20261122-114304/com.researchforge.desktop/sidecar/researchforge.db` | 159,744 B | 同上 |
| （各目录下 `-wal` / `-shm` 文件各 3 个） | — | SQLite 预写日志与共享内存 |

**实测内容分析**（以只读模式打开，仅枚举表结构，**未导出数据内容**）：

- 每个库含 **15 张表**：`approvals`、`artifacts`、`audit`、`events`、`extensions`、`projects`、`run_history`、`runs`、`schema_migrations`、`settings`、`tasks`、`thesis_chapters`、`thesis_documents`、`thesis_projects`、`sqlite_sequence`。
- **凭据模式扫描**：对全部文本列做密钥正则扫描，**命中数 = 0**。✅ 无凭据。
- **含真实用户科研数据**：
  - `thesis_projects` 表含真实条目：项目标题、学位（`undergraduate`）、语言（`zh`）、模板等。
  - `thesis_chapters` 表在两个库中分别含 **10 条**章节记录（摘要、Abstract、绪论、相关技术、系统设计、系统实现、系统测试、结论与展望、参考文献、致谢），并含**正文内容长度**（非空）。
  - `projects` 表含真实项目名与**真实本机路径**（见 §3.7）。
  - `audit` 表含 4 条真实操作记录（`thesis_create`、`thesis_chapter_saved`、`thesis_search`、`thesis_export`）。

**结论**：⚠️ **这些数据库是本地运行的真实产物，含用户科研内容与个人路径，非测试桩数据。** 属于"用户上传/生成的科研文件"范畴，是否上传需用户明确确认（见 §5）。

### 3.6 用户上传的 PDF / DOCX 等科研文件

**已跟踪的用户科研文档**：

| 路径 | 说明 |
| --- | --- |
| `evidence/test-appdata-backup-20261122-113732/com.researchforge.desktop/projects/rc1-验收论文项目-df2c2e/thesis/thesis.docx` | **用户论文文档**（真实科研产出） |
| `evidence/test-appdata-backup-20261122-114304/com.researchforge.desktop/projects/rc1-验收论文项目-da4580/thesis/thesis.docx` | **用户论文文档**（真实科研产出） |

**结论**：⚠️ **这 2 个 DOCX 是真实用户科研产出**（对应 SQLite 库中同名的 thesis 项目），**非测试样例**。是否上传需用户确认。

> 注：项目内 `runtime/thesis/` 目录下的 `pdf.py`、`docx.py` 等是**处理这些格式的代码**，属正常源码，与"用户上传的文件"无关。

### 3.7 个人路径与机器环境配置

⚠️ **这是本次审计发现的主要暴露面。**

**真实个人路径 `C:\Users\<user>\…` 已存在于 Git 历史中**，涉及以下已跟踪文件：

**文档类（含真实用户名路径）**：

| 文件 | 说明 |
| --- | --- |
| `docs/P0_environment.md` | 环境探测文档 |
| `docs/P0_real_execution.md` | 真实执行记录 |
| `docs/acceptance/NSIS_TEMP_FILE_ERROR_FIX.md` | 安装器修复报告 |
| `docs/audit/RELEASE_0.1.1_RC1_ACCEPTANCE.md` | RC1 验收报告 |
| `docs/audit/THESIS_WORKSPACE_DELIVERY_REPORT.md` | 论文工作区交付报告 |
| `docs/ui/RESEARCHFORGE_UI_BUILD_ACCEPTANCE.md` | UI 构建验收 |
| `docs/ui/RESEARCHFORGE_WIN_RELEASE_ACCEPTANCE.md` | Windows 发布验收 |
| `docs/execution/P7-B-installer.md` | 安装器文档 |
| `docs/audit/DESKTOP_THESIS_WORKSPACE_INTEGRATION_AUDIT.md` | 桌面集成审计 |

**证据类（含真实用户名路径）**：

| 文件 | 说明 |
| --- | --- |
| `evidence/p0a_environment.json` | 环境探测结果（含用户名路径 12 处） |
| `evidence/p0b_alternative_routes.json`、`p0b_llm_via_sdk.json`、`p0b_run.json` | LLM 探测记录 |
| `evidence/rc1_acceptance.json`、`rc2_acceptance.json` | 验收证据（各含 5 处） |
| `evidence/p7_reproducible_build.json` | 可复现构建证据 |
| `evidence/test-appdata-backup-20261122-113732/com.researchforge.desktop/audit.jsonl` | 应用审计日志 |
| `evidence/logs/p0b_s1.log`、`p0b_s2.log` | 运行日志 |
| `evidence/p7_restore_drill/source/pgdata/postmaster.opts` | PostgreSQL 启动参数（含本机绝对路径 `E:/ResearchForge/.venv/…` 与端口） |

**实测确认的暴露内容**（已脱敏）：

- SQLite `projects.root` 字段存储真实路径：`C:\Users\<user>\AppData\Roaming\com.researchforge.desktop\projects\rc1-验收论文项目-df2c2e`
- 文档与日志中出现真实用户名 `<user>`。

**源码安全性确认（重要）**：

对源码中出现路径引用的两个文件做了逐行核验，**确认源码使用的是占位符，未泄露真实路径**：

| 文件 | 行号 | 实际内容 | 判定 |
| --- | --- | --- | --- |
| `runtime/cloud/pg.py` | 7 | `resolves to `C:\\Users\\<user>\\AppData\\Local\\Temp\\python_PostgresServer`, which` | ✅ **占位符 `<user>`**，文档字符串 |
| `runtime/adapters/openhands/bootstrap.py` | 8 | `C:\\Users\\<user>\\.openhands`` several seconds into a run.` | ✅ **占位符 `<user>`**，文档字符串 |

**结论**：⚠️ **个人机器信息已固化在 Git 历史中**，且仓库中同时存在真实路径与占位符两种写法。因目标仓库为 Private，暴露面限于协作者，属中等风险，但**需如实报告，不得隐瞒**。

### 3.8 本地日志与调试记录

**已跟踪日志**：37 个 `.log` 文件，主要位于：

- `evidence/logs/`（26 个：rc1/rc2 验收、稳定性、typecheck、pip 安装等）
- `evidence/pip_six.log`、`evidence/pip_six_retry.log`
- `evidence/test-appdata-backup-*/…/sidecar/sidecar.log`（3 个）
- `workspaces/p0b-*/execution.log`（5 个）

**扫描结果**：

- 密钥正则扫描：**零命中**，无令牌、无凭据。✅
- 但 `evidence/logs/p0b_s1.log`、`p0b_s2.log` **含真实个人路径**（见 §3.7）。⚠️

**未跟踪的本地扫描/调试记录**（**不得上传**，P2 将加入忽略）：

| 路径 | 大小 | 说明 |
| --- | --- | --- |
| `.code-security/state.json` | 1,066,761 B | 本地安全扫描器完整输出（含大量代码片段与路径） |
| `_rf_debug_build.log`、`_rf_debug_err.log`、`_rf_debug_out.log` | — | 调试日志 |
| `_rf_rc5_acceptance.log`、`_rf_rc51_*.log`、`_rf_rc6*.log`、`_rf_rc62_*.log` | — | 验收日志 |
| `_rf_sidecar_relaunch.log`、`_rf_panic_*.txt`、`_rf_gdb_*.txt` | — | 运行/崩溃/调试记录 |

### 3.9 浏览器 Cookie / 会话数据

- 扫描范围内**未发现**浏览器 Cookie、会话存储、`*.cookie`、`sessions/` 类文件。✅
- 项目代码中的会话管理（`runtime/cloud/auth.py` 等）通过数据库/环境变量实现，**未发现硬编码会话数据**。

### 3.10 工作区中不得上传的实时 Token

⚠️ **高危阻断项（尚未上传，必须确保永不提交）**

| 路径 | 实测 | 风险 |
| --- | --- | --- |
| `_rf_live_token.txt` | **50 字符**的实时运行 Token | ⚠️ **敏感，禁止进入版本库** |

该文件位于工作区根目录，当前**未跟踪**。虽 `.gitignore` 现有规则未必覆盖它，**P2 必须显式阻断**，并在 P5 上传前最终核查。**此文件若被提交，即构成真实令牌泄露，需立即轮换。**

同目录相关 ID 文件（非密钥，但属运行内部标识）：

| 路径 | 实测形态 | 风险 |
| --- | --- | --- |
| `_rf_conv_id.txt` | 17 字符，`conv_…` 形态 | 低 |
| `_rf_rc2_conv_id.txt` | 17 字符，`conv_…` 形态 | 低 |
| `_rf_rc2_proj_id.txt` / `_rf_rc3_conv_id.txt` | 4 字符数字 ID | 低 |

### 3.11 测试用假密钥（占位符，无风险）

`SECRET_ASSIGNMENT` 规则命中的 8 处，**经逐行核验全部为测试桩/占位符**，**不构成真实泄露**：

| 文件 | 行号 | 实际内容（已脱敏） | 判定 |
| --- | --- | --- | --- |
| `runtime/mcp/servers/loopback_http.py` | 20 | `CLIENT_SECRET = "s3cret-for-tests-only"` | ✅ 测试桩 |
| `tests/cloud/test_transport.py` | 264 | `private_key="unused"` | ✅ 测试桩 |
| `tests/cloud/test_web_console.py` | 74 | `password = "correct horse battery"` | ✅ 测试桩 |
| `tests/unit/test_secrets.py` | 23 | `SECRET = "sk-test-0123456789abcdef0123456789"` | ✅ 测试桩（测试 `redact()` 用） |
| `tests/unit/test_thesis_writing.py` | 43, 144 | `api_key="sk-test"` | ✅ 测试桩 |
| `tests/unit/test_conversation_service.py` | 53, 169 | `api_key="stub-key"` | ✅ 测试桩（未跟踪新测试） |

**结论**：这些是**测试专用假密钥**，用途明确（测试脱敏逻辑与桩配置），**无需处理**。

### 3.12 Git 历史中的凭据类模式复核

对全部 79 个提交执行 `Authorization: Bearer` / `password=` / `api_key=` 等模式扫描，命中均为**代码变量引用，非硬编码密钥**：

| 命中位置 | 实际内容性质 | 判定 |
| --- | --- | --- |
| `runtime/adapters/openhands/adapter.py:104` | `api_key=self.config.api_key` | ✅ 变量引用 |
| `runtime/llm_provider.py:80` | `api_key=api_key, key_source=source` | ✅ 变量引用 |
| `runtime/thesis/writing.py:111` | `api_key=config.require_key()` | ✅ 从配置读取 |
| `runtime/harness/agent_runner.py:286` | `api_key=api_key` | ✅ 变量引用 |
| `runtime/cloud/app.py:524` | `api_key=payload.get("apiKey", "")` | ✅ 从请求体读取 |
| `scripts/p0b_run.py:114`、`scripts/_smoke_adapter.py:39`、`scripts/_probe_sdk_llm.py:38` | `api_key=key["value"]` / `ref["value"]` | ✅ 从配置字典读取 |
| `tests/runtime-integration/test_usage_accounting.py:34` | `api_key="x"` | ✅ 测试桩 |
| `tests/cloud/test_rotation.py:103` | `password=correct horse battery` | ✅ 测试桩 |
| `runtime/cloud/keys.py:35` | 注释中提及 `password=hunter2` 风格**为反例说明** | ✅ 注释，非真实值 |

**结论**：✅ **历史中无任何硬编码真实凭据**。项目采用"密钥从配置/环境变量注入"的正确模式。

### 3.13 Git 内部配置检查

| 检查项 | 实际结果 | 判定 |
| --- | --- | --- |
| `git config --local --list` | 仅基础配置：`core.filemode=false`、`core.ignorecase=true`、`core.symlinks=false`、`lfs.repositoryformatversion=0` | ✅ 无敏感配置 |
| `user.name` | `ResearchForge P0` | ⚠️ **占位身份**（见 §6） |
| `user.email` | `p0@researchforge.local` | ⚠️ **占位身份**（见 §6） |
| Git hooks | **仅有 `.sample` 模板，无任何激活的 hook** | ⚠️ 建议启用 pre-commit（见 §6） |

---

## 4. 敏感信息是否存在于 Git 历史（专项回答）

任务书特别要求：**"仅将 .env 加入 .gitignore 不代表安全。如果敏感信息已经提交到 Git 历史，必须单独报告。"**

### 4.1 真实密钥类：**不存在**

✅ **经全历史正则扫描（79 个提交，13 类密钥规则），未发现任何真实 API Key、Token、私钥、数据库连接串、JWT。**

**无需触发密钥轮换。**

### 4.2 个人数据与机器信息类：**已存在于历史中**

⚠️ **以下内容已固化在 Git 历史中，无法通过修改 `.gitignore` 消除：**

| 类型 | 已进入历史的具体内容 | 涉及文件数（约） |
| --- | --- | --- |
| 真实个人路径 | `C:\Users\<user>\…` | 20+ |
| 真实用户名 | `<user>` | 20+ |
| 本机绝对路径 | `E:/ResearchForge/.venv/Lib/site-packages/pgserver/…`（pgdata） | 1 |
| 用户科研内容 | SQLite 中论文章节、项目元数据；2 个 `thesis.docx` | 5+ |
| 运行审计记录 | 真实操作日志（thesis_create 等） | 4+ |

### 4.3 处置说明（重要）

- 这些内容**已提交**，**删除文件不会从历史中移除**——历史中的 blob 仍可通过提交哈希访问。
- 彻底清除**必须重写 Git 历史**（如 `git filter-repo`），而任务书**明确禁止未经批准执行 `git filter-repo`**。
- **本次审计未执行任何历史重写**，也**不建议在首次建仓前重写历史**（会破坏 79 个提交的完整性与可追溯性）。
- **因目标仓库为 Private**，这些信息的暴露面**限于仓库 Owner 与协作者**，**不构成公开泄露**。
- **若后续仓库转为 Public 或共享范围扩大，必须重新评估并执行历史清理。**

**结论：如实报告为——历史中存在个人数据与机器路径，但不存在真实密钥；建议维持 Private 可见性，暂不重写历史。**

---

## 5. 发现项汇总与处置建议

| 编号 | 风险类型 | 位置 | 严重度 | 是否已上传 | 处置建议 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| F-01 | 实时运行 Token | `_rf_live_token.txt` | **高** | **否（未跟踪）** | P2 显式加入忽略；P5 阻断核查 | ⏳ 待处理 |
| F-02 | 个人机器路径/用户名 | `docs/P0_environment.md`、`docs/P0_real_execution.md`、`docs/acceptance/NSIS_TEMP_FILE_ERROR_FIX.md`、`docs/audit/*`、`docs/ui/*`、`docs/execution/P7-B-installer.md` | 中 | **是（已在历史）** | 维持 Private；如转 Public 需清理历史 | ⚠️ 已暴露 |
| F-03 | 个人机器路径 | `evidence/p0a_environment.json`、`evidence/p0b_*.json`、`evidence/rc1_acceptance.json`、`evidence/rc2_acceptance.json`、`evidence/p7_reproducible_build.json`、`evidence/logs/p0b_s*.log` | 中 | **是（已在历史）** | 同上 | ⚠️ 已暴露 |
| F-04 | 本机绝对路径 | `evidence/p7_restore_drill/source/pgdata/postmaster.opts` | 中 | **是（已在历史）** | 随 F-02/F-03 一并评估 | ⚠️ 已暴露 |
| F-05 | 用户科研数据（SQLite） | `evidence/test-appdata-backup-*/…/researchforge.db`（3 库 + wal/shm） | 中 | **是（已跟踪）** | **需用户确认是否上传** | ⏳ 待确认 |
| F-06 | 用户科研文档（DOCX） | `evidence/test-appdata-backup-*/…/thesis.docx`（2 个） | 中 | **是（已跟踪）** | **需用户确认是否上传** | ⏳ 待确认 |
| F-07 | 本地扫描器输出 | `.code-security/state.json` | 低 | 否（未跟踪） | P2 加入忽略 | ⏳ 待处理 |
| F-08 | 本地调试日志 | `_rf_debug_*.log`、`_rf_rc*.log`、`_rf_panic_*.txt` 等 | 低 | 否（未跟踪） | P2 加入忽略 | ⏳ 待处理 |
| F-09 | 第三方 CA 公钥（误报） | `_rf_ws_install/…/*.pem`（4 个） | 无 | 否（未跟踪） | 无，属正常公钥，且位于临时目录 | ✅ 已排除 |
| F-10 | 测试桩假密钥（误报） | `tests/*/test_*.py`、`runtime/mcp/servers/loopback_http.py`（8 处） | 无 | 部分（已在历史） | 无，属测试占位符 | ✅ 已排除 |
| F-11 | 源码路径为占位符（安全） | `runtime/cloud/pg.py:7`、`runtime/adapters/openhands/bootstrap.py:8` | 无 | 是 | 无，已确认使用 `<user>` 占位符 | ✅ 已排除 |
| F-12 | Git 提交身份为占位 | `user.name=ResearchForge P0`、`user.email=p0@researchforge.local` | 低 | — | 建议配置真实身份（见 §6） | ⏳ 待用户确认 |
| F-13 | 无密钥扫描防护 hook | `.git/hooks/` 仅模板 | 低 | — | 建议启用 pre-commit 密钥扫描 | ⏳ 建议项 |

### 关于"密钥已暴露需轮换"的说明

**本次审计未发现任何真实密钥，因此不触发轮换建议。**

唯一例外是 F-01（`_rf_live_token.txt`）：该实时 Token **当前未上传**，只要确保其永不提交，**无需轮换**；但若发生误提交，**必须立即轮换**。

---

## 6. 补充建议

1. **提交身份**：当前 Git 身份为占位符 `ResearchForge P0 <p0@researchforge.local>`。首次上传前建议配置真实提交者身份，避免协作者提交记录混乱。**此属用户个人选择，未擅自修改。**
2. **pre-commit 防护**：建议在 P2 引入 `pre-commit` + `gitleaks`/`detect-secrets` 配置，在提交层阻断密钥。本次因工具未安装，**未实际配置**，列为建议项（NOT VERIFIED）。
3. **可见性约束**：因历史含个人数据（F-02~F-06），**仓库必须保持 Private**。任务书已明确禁止设为 Public，与之一致。
4. **证据目录治理**：`evidence/` 占已跟踪体积 90.7%，且混有真实用户数据。建议长期方案是将其迁移出版本库（如单独的 evidence 仓库或对象存储），但**需用户决策，未擅自执行**。

---

## 7. P1 结论

| 检查项 | 结论 | 状态 |
| --- | --- | --- |
| `.env` / `.env.local` / `.env.production` | 工作区不存在；仅 `deploy/scripts/limits.env` 被跟踪，**确认无密钥** | **PASS** |
| API Key / Secret / Access Token | **未发现真实密钥**；仅测试桩占位符 | **PASS** |
| 数据库连接字符串 | **未发现** | **PASS** |
| SSH 私钥 / 证书 | **未发现**；4 个 `.pem` 均为第三方公钥 | **PASS** |
| 本地 SQLite 数据库 | 发现 3 个已跟踪库，**无凭据**，但**含真实用户科研内容** | **PARTIAL** |
| 用户科研文件（PDF/DOCX） | 发现 2 个已跟踪 `thesis.docx`，**属真实用户产出** | **PARTIAL** |
| 浏览器 Cookie / 会话数据 | **未发现** | **PASS** |
| 本地日志与调试记录 | 已跟踪日志无凭据但含个人路径；未跟踪日志需忽略 | **PARTIAL** |
| 个人路径与机器配置 | **真实路径与用户名已存在于历史** | **PARTIAL** |
| Git 历史敏感信息 | **无真实密钥**；**个人数据与机器路径已入历史** | **PARTIAL** |
| 密钥扫描工具 | `gitleaks` 等**未安装**，采用自建正则替代 | **NOT VERIFIED**（工具级扫描未执行） |

### 总体风险等级

> **中等风险（无高严重度密钥泄露）**
>
> - 密钥安全：**良好**（未发现真实凭据，代码采用配置注入的正确模式）。
> - 个人数据：**需关注**（个人路径与用户科研内容已在历史中，依赖 Private 可见性保护）。
> - 上传前阻断：**必须确保** `_rf_live_token.txt` 等实时令牌文件永不提交。

**P1 安全审计完成，可进入 P2。P2 需优先处理 F-01（实时 Token 阻断）与 F-07/F-08（本地扫描与调试产物忽略）。**

---

## 8. 本次审计未执行的操作（合规声明）

**仅执行读取/扫描类操作**：文件枚举、正则扫描、SQLite 只读结构枚举、`git grep` 历史检索、`git config --list`、`git ls-files`。

**未执行**：

- ❌ 未执行 `git push`、`git commit`、`git add`、`git reset`、`git checkout`、`git filter-repo`
- ❌ 未删除、移动、修改任何文件
- ❌ 未修改 Git 历史或任何业务代码
- ❌ **未输出任何疑似密钥的完整值**（全部以脱敏形式记录）
- ❌ 未导出 SQLite 数据库的数据内容（仅枚举表名、列名与行数）
- ❌ 未将任何 Token 写入代码、配置、日志或本报告
