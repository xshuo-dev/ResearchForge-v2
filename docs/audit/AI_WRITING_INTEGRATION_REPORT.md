# AI 论文写作集成报告（AI_WRITING_INTEGRATION_REPORT）

日期：2026-11-23
基线 HEAD：`97ba8357ddebf8d13fdb10c7a80f72f9a460be07`
修复分支：`fix/thesis-workspace-delivery-rc1`
对应任务：F6（最高优先级）
对应提交：`b0d8566 feat(thesis): real AI writing chain over the shared DeepSeek provider (F6)`

> **口径声明**：区分「代码链路 REAL」与「真实模型端到端」。**真实端到端因无 `DEEPSEEK_API_KEY` 记 BLOCKED，不宣称通过。** 静态模板与模拟响应不记为 AI 写作。

---

## 0. 一句话结论

**论文工作区的 AI 写作已从「MISSING」补齐为「代码链路 REAL」**：五项能力（生成大纲、章节初稿、文献辅助写作、改写/扩写/润色、保存到章节）全部打通
`ThesisPanel → ThesisService → ThesisWriter → 共享 DeepSeek Provider → 章节落盘`，**复用现有 Agent Runner 的同一 Provider，未新增第二套模型客户端、未重构 Agent 架构**。
**真实模型端到端 BLOCKED**（验收环境未设置 `DEEPSEEK_API_KEY`）。

---

## 1. 调用链逐层核对

| 层 | 位置 | 状态 |
| --- | --- | --- |
| UI | `packages/workbench-ui/src/components/ThesisPanel.tsx`（`runOutline` L333、`runWrite` L350、`adoptAi` L376） | **已接线**：大纲 / 初稿 / 改写 / 扩写 / 润色按钮，预览后确认保存 |
| 前端命令 | `packages/contracts/ts/client.ts`（`thesisOutline`、`thesisWriteChapter`）、`packages/contracts/ts/types.ts`（`ThesisWritingResult`） | **已接线** |
| 桌面客户端 | `apps/desktop/src/client.ts`（`thesisOutline` L615、`thesisWriteChapter` L620） | **已接线** |
| Tauri 命令 | `apps/desktop/src-tauri/src/lib.rs`（`thesis_outline` L676、`thesis_write_chapter` L690，已注册） | **已接线** |
| sidecar 路由 | `runtime/sidecar/server.py`（`POST /v1/thesis/{p}/outline`、`POST /v1/thesis/{p}/chapters/{c}/write`） | **已接线** |
| 后端业务 | `runtime/thesis/service.py::ThesisService`（`outline()` L460、`write_chapter()` L482） | **已接线** |
| 论文模型层 | `runtime/thesis/writing.py::ThesisWriter`（`outline/draft/rewrite`） | **新增，复用 Provider** |
| 共享模型层 | `runtime/llm_provider.py::resolve_provider` / `litellm_model`（DeepSeek via litellm） | **复用**（与 Agent Runner 同一 Provider） |
| DeepSeek API | `https://api.deepseek.com`，模型 `deepseek-flash` | 链路存在，**真实调用未验证** |
| 保存到章节 | `store.save_thesis_chapter`（覆盖 + 版本自增） | **已接线，真实落盘** |

**关键**：`ThesisWriter` **不是**第二套模型客户端，它只是 `runtime.llm_provider` 之上的一层受控封装，与 `runtime/harness/agent_runner.py` 消费的是**同一个** `resolve_provider()`。

---

## 2. 五项能力逐项判定

| 能力 | 判定 | 说明 |
| --- | --- | --- |
| 1. 生成论文大纲 | **REAL（代码）/ BLOCKED（真实）** | `ThesisWriter.outline` 构造含题目/学位/学科/要求的提示；结果经 `ThesisService.outline` 存为大纲文档并审计 |
| 2. 根据用户要求生成章节初稿 | **REAL（代码）/ BLOCKED（真实）** | `ThesisWriter.draft` + `write_chapter(mode="draft")`；`save=False` 只预览 |
| 3. 根据已选文献辅助写作 | **REAL（代码）/ BLOCKED（真实）** | `use_literature=True` 时把已存文献（work 文档）格式化为编号引用注入提示，并禁止虚构其他文献 |
| 4. 改写、扩写和润色 | **REAL（代码）/ BLOCKED（真实）** | `rewrite(mode=rewrite|expand|polish)`，三种模式映射不同提示 |
| 5. 将生成内容保存到对应章节 | **REAL（代码）/ BLOCKED（真实）** | UI 先预览，用户确认后 `saveThesisChapter`（或 `save=True`）覆盖章节并自增版本 |

**判定口径**：代码链路与落盘由**打桩传输**的自动化测试证明（`tests/unit/test_thesis_writing.py`），**不是**用模拟响应冒充 AI；**真实模型响应未验证**，记 BLOCKED。

---

## 3. 如何复用现有 DeepSeek Provider

- `ThesisWriter.__init__(provider_factory=resolve_provider, complete=None)`：默认复用 `resolve_provider()`；`complete` 默认走 litellm，测试可打桩网络。
- `_run()` 先 `config.require_key()`；缺 Key 抛 `ThesisWritingError`（文案含缺失环境变量名），**不降级为模板/模拟**。
- 经 `litellm.completion(model=litellm_model(config), messages=..., api_key=config.require_key(), api_base=config.base_url, max_tokens=...)` 发起**单次受控 completion**。
- 返回 `WritingResult.describe()`：`text / model / provider / promptTokens / completionTokens / totalTokens / elapsedMs / source:"deepseek"`。**不含密钥。**

---

## 4. API Key 保护

- 密钥**仅从环境**（`DEEPSEEK_API_KEY`）读取，不写入配置文件、数据库、日志、前端或提交记录。
- 诊断与返回**只暴露** `keyPresent` 级布尔与模型/用量元数据；`ProviderConfig.describe()` 仅输出掩码（`keyPresent/keyLength/keyPrefix`）。
- 验收只记录模型、请求状态、token 用量与脱敏证据，**不记录 Key**。

---

## 5. 用户确认后才覆盖

- UI：`runWrite` 默认 `save: false` → 仅预览（`setAiPreview`）；用户点「采用」→ `adoptAi` 调 `saveThesisChapter` 覆盖当前章节。
- 后端：`write_chapter(..., save=False)` 不触碰章节；`save=True` 才覆盖并自增版本。
- 测试 `test_draft_without_save_does_not_touch_the_chapter` / `test_draft_with_save_overwrites_and_bumps_version` 分别锁定两种行为。

---

## 6. 测试

`tests/unit/test_thesis_writing.py`（7 项，随全量 pytest 运行，结果 619 passed / 6 skipped）：

| 测试 | 验证 |
| --- | --- |
| `test_outline_is_generated_and_persisted` | 大纲生成 + 落盘为 outline 文档 + 元数据 |
| `test_draft_without_save_does_not_touch_the_chapter` | `save=False` 不改章节 |
| `test_draft_with_save_overwrites_and_bumps_version` | `save=True` 覆盖 + 版本自增 |
| `test_rewrite_modes_reuse_the_model` | rewrite/expand/polish 三种模式 |
| `test_literature_assisted_draft_formats_stored_works` | 文献辅助注入 |
| `test_missing_key_raises_a_real_error` | 缺 Key 返回真实错误（含 `DEEPSEEK_API_KEY`），不模拟成功 |
| `test_model_failure_is_surfaced_not_simulated` | 模型失败返回真实错误，不模拟 |

---

## 7. 验收状态

| 项 | 状态 |
| --- | --- |
| 代码链路（UI→服务→Provider→落盘） | **REAL**（自动化测试 + 门禁） |
| 真实 DeepSeek API 调用 | **BLOCKED**（无 `DEEPSEEK_API_KEY`） |
| 论文 AI 写作真实端到端（含章节保存） | **BLOCKED**（无 `DEEPSEEK_API_KEY`） |

**未获得真实 API Key 前，不宣称 AI 论文写作真实验收通过。**
