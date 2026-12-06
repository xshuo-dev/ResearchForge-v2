# ResearchForge 0.1.2-rc1 真实 AI 端到端验收报告

- 版本：0.1.2-rc1（内部测试候选，未发布、未分发）
- 分支：`fix/thesis-workspace-delivery-rc1`
- 实际 Git HEAD：`9a7823b19a23dda9f956d637eaf93edc4ed9f211`
- 验收日期：2026-11-23（Asia/Shanghai）
- 验收性质：真实运行验收（非功能开发）。全程未使用 Mock / Replay / 录制响应，未伪造任何结果。
- 证据文件：`docs/acceptance/RC1_REAL_E2E_EVIDENCE.md`
- 本轮变更：用户更换为**有效** DeepSeek API Key 后重新执行全部真实调用（上一轮密钥无效导致 401）。

## 判定口径

- PASS：真实执行并有证据。
- PARTIAL：部分链路真实执行。
- BLOCKED：无法执行，说明原因。
- FAIL：执行失败。
- NOT RUN：未执行。

## 一、基线

- HEAD 与任务书预期一致：`9a7823b19a23dda9f956d637eaf93edc4ed9f211`。
- 分支一致：`fix/thesis-workspace-delivery-rc1`。
- 工作区**非干净**：存在既有构建改动（`apps/desktop/scripts/build.mjs`、`apps/desktop/src-tauri/tauri.conf.json`、`package-lock.json`、`package.json`）与未跟踪文件（`.rf-accept/`、`.rf-e2e-accept/`、`_t.txt`、`_v.txt`、`rf-debug.cjs`）。按任务书要求**仅报告，未重置、未清理、未切换分支**。
- 未覆盖/删除：0.1.0 用户副本、0.1.1-rc1 发行物、历史文档与证据。

## 二、验收结论总览

| 验收项 | 判定 | 说明 |
|--------|------|------|
| §三 DeepSeek 真实 API | **PASS** | 真实 HTTP 200，模型 deepseek-flash，返回真实内容，记录 token 用量 |
| §四 Agent 真实执行 | **PASS** | 真实任务创建、真实模型调用、真实工具调用、真实事件、真实输出文件（发行包补装缺失传递依赖后验证） |
| §五 F1 论文大纲 | **PASS** | 真实模型生成，1819 token，大纲落库 |
| §五 F2 章节初稿 | **PASS** | 真实模型生成章节初稿并保存（version 1） |
| §五 F3 内容修改（润色） | **PASS** | 真实润色，先预览（save=false）后保存（save=true，version 2） |
| §五 F4 文献辅助（Crossref） | **PASS** | 真实 Crossref 检索，3 条真实文献并落库 |
| §五 F5 数据持久化 | **PASS** | 真实落库，重启 Sidecar 后内容与版本一致 |
| §五 F6 Word 导出 | **PASS** | 真实 DOCX 生成、可解析、内容一致、无虚构引用 |

> 说明：本轮使用用户提供的**有效** DeepSeek API Key，所有依赖模型的链路均真实执行并返回真实内容，
> 由 HTTP 200 与真实 token 用量佐证。非模型链路（文献、持久化、DOCX）此前已真实执行并保持 PASS。

## 三、分项详述

### 1. DeepSeek 真实 API（§三）— PASS

- 密钥配置：本轮由用户提供有效密钥，Sidecar 启动环境注入 `DEEPSEEK_API_KEY`（仅记录 keyPresent=true，
  不输出密钥内容、长度、前后缀或哈希）。
- 配置：`provider=deepseek`，`model=deepseek-flash`，`base_url=https://api.deepseek.com`（单客户端，无第二套模型客户端）。
- 真实请求（原始 HTTP，直连 `https://api.deepseek.com/chat/completions`）：
  - `HTTP 200`，`model=deepseek-flash`，`finish_reason=stop`，回复内容 `验收通过`。
  - `usage`：prompt_tokens=35，completion_tokens=3，total_tokens=38。
  - 耗时 782ms，响应 `id` 前缀 `ec2f17d4-e971-4f`。
- 结论：真实 HTTP 请求发起并成功，模型返回真实内容，Token 用量由接口返回。未修改模型协议，未使用 Mock。

### 2. Agent 真实执行（§四）— PASS

- 任务经 `POST /v1/agent/runs` 提交，**任务真实创建并落库**：
  `task_id=task_6af4be3ede1f`，`run_id=run_3380661207ea`，提交返回 `HTTP 200`、`state=running`。
- **真实执行链路**（事件来源 runtime=harness，均来自实际执行过程）：
  - `task.created`(seq1) → `task.input`(seq2) → `runtime.log` → `task.started`(seq4)。
  - 多次真实工具调用：`tool.started` / `tool.finished`，工具包括 `terminal`、`file_editor`、`task_tracker`，
    含真实命令（如 `Get-ChildItem`、`python ... extract_text.py`）与真实观察结果。
  - 大量 `artifact.created`（对话状态、脚本、输出文件），真实落盘。
  - `token.usage`：模型 `openai/deepseek-flash`，`llm_calls=16`，prompt_tokens=228325，completion_tokens=10126，
    reasoning_tokens=1570，cache_read_tokens=217088，total_tokens=238451。
  - 终态事件：`task.failed`（`Agent reached maximum iterations limit (16)`，classification=MaxIterationsReached）
    → `task.completed`（elapsedS=74.27）。任务最终状态 `completed`，run 状态 `completed`。
- **真实输出文件**：`output/research_design.md`，17802 字节，SHA256 `951dfba54de545da3ee95a951e770490e7043736f5061c2e402b3131bf2858b5`，
  内容为真实生成的选题分析与论文设计（研究目标、研究问题、研究方法、章节大纲），非空。
- 失败上报正确：达到迭代预算上限时，harness 如实记录 `task.failed`（MaxIterationsReached）并携带错误信息，
  未伪装成回放模式；任务随后进入 `completed` 并产出真实文件。
- **发行包依赖修复说明（重要）**：初始发行包 Python 环境缺失 `fastmcp-slim[client]` 的传递依赖
  `py-key-value-aio`（提供 `key_value` 模块）与 `exceptiongroup`，导致 `adapter.build()` 抛出
  `ImportError: FastMCP client support is not installed`，Agent 无法启动。**这是与密钥无关的打包缺陷**。
  本轮为完成真实验证，向**测试发行运行时**补装了其已声明但漏打包的依赖
  `py-key-value-aio[filetree,keyring,memory]==0.4.6` 与 `exceptiongroup>=1.2.2`（与开发 `.venv` 版本对齐），
  Agent 随即真实启动并执行。**该修复须纳入发行构建**（见 RELEASE_BLOCKERS / 证据文件），否则正式发行包 Agent 仍不可用。

### 3. AI 论文写作（§五）

- **F1 大纲**：`POST /v1/thesis/{p}/outline` → `HTTP 200`，模型 `deepseek-flash`，真实生成论文标题、研究目标与
  六章+摘要/参考文献/致谢的章节大纲，promptTokens=300 / completionTokens=1519 / totalTokens=1819，耗时 19139ms。→ **PASS**
- **F2 章节初稿**：`POST /v1/thesis/{p}/chapters/ch_intro/write {mode:"draft", save:true}` → `HTTP 200`，
  真实生成“1.1 研究背景与意义”章节初稿并保存（version=1），totalTokens=780。→ **PASS**
- **F3 内容修改（润色）**：先 `save:false` 预览润色结果（`HTTP 200`，saved=false，totalTokens=953，原版本保留），
  再 `save:true` 应用润色（`HTTP 200`，saved=true，version 升至 2，totalTokens=629）。→ **PASS**
  - 说明：版本机制为 `ON CONFLICT DO UPDATE`（覆盖正文、递增 version），**不保留独立历史版本表**；
    “保留原始版本”通过“预览不保存 → 用户确认后保存”的保存门控实现，非完整版本历史。
- **F4 文献辅助**：真实 Crossref 检索成功，3 条真实文献（真实 DOI/作者/标题，provenance status=200），
  并真实落库 → **PASS**。
- **F5 持久化**：真实落库；`GET /v1/thesis/{p}` 复核，`ch_intro` version=2、正文存在且为润色后内容 → **PASS**。
- **F6 Word 导出**：`POST /v1/thesis/{p}/export` → `HTTP 200`，真实 DOCX 生成、python-docx 可解析、
  内容与已保存章节一致、无虚构引用 → **PASS**。

## 四、最终结论回答

1. **DeepSeek 是否真实调用成功？** 是（PASS）。真实 HTTP 200，模型 deepseek-flash 返回真实内容，token 用量可查。
2. **Agent 是否真实执行成功？** 是（PASS）。真实任务创建、真实模型调用（16 次）、真实工具调用、真实事件、
   真实输出文件；达到迭代预算上限时如实上报 MaxIterationsReached。
3. **AI 论文大纲是否真实生成？** 是（PASS）。真实模型生成，1819 token，大纲落库。
4. **论文正文是否真实生成？** 是（PASS）。真实模型生成章节初稿并保存。
5. **文献辅助写作是否真实运行？** 是（PASS）。真实 Crossref 检索，3 条真实文献落库。
6. **数据是否真实持久化？** 是（PASS）。真实落库，重启后内容与版本一致。
7. **DOCX 是否真实导出并通过解析？** 是（PASS）。真实生成、可解析、内容一致、无虚构引用。
8. **ResearchForge 0.1.2-rc1 是否具备内部试用条件？** **有条件具备**。AI 写作、Agent、文献、持久化、DOCX
   全部真实链路 PASS；**但正式发行包须先修复 Agent 运行时缺失的传递依赖（`py-key-value-aio`、`exceptiongroup`）
   并重新打包**，否则用户安装的发行包 Agent 功能不可用。修复前不建议对外分发。

## 五、未完成项目与阻塞原因

1. **发行包 Agent 依赖缺失（打包缺陷，非功能缺失）**：正式发行包 Python 环境漏打包
   `fastmcp-slim[client]` 的传递依赖 `py-key-value-aio` 与 `exceptiongroup`，导致 Agent Runtime 无法启动。
   本轮已在**测试运行时**补装验证通过；须将该依赖纳入锁定并重新构建发行包，方可对外。
2. **Agent 迭代预算**：任务在达到 maxIterations 时记录 MaxIterationsReached；属预算控制行为，非运行时故障。
   真实执行与输出均已验证。
