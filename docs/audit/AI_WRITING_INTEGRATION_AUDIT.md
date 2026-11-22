# AI 论文写作集成审计（F6）

日期：2026-11-22
基线 HEAD：`3de685d6b348696196a1be1dcbb81f3e3e0fc814`
审计性质：**只读调用链审计 + 最小集成方案提交**。本轮**未实现** AI 写作，未新增第二套模型客户端，未重构 Agent 架构。

---

## 0. 一句话结论

**论文工作区的 AI 写作是 MISSING。** 论文侧（`runtime/thesis/*.py`、`ThesisService`、`ThesisPanel`、thesis 路由）
**没有任何模型调用**；全仓库**唯一**的 DeepSeek 调用链在 `runtime/harness/agent_runner.py`（面向通用 Agent 回合，经 OpenHands 适配层），
论文工作区**没有接上去**。因此生成大纲、章节初稿、文献辅助写作、改写/扩写/润色、保存到章节 **全部为 MISSING**。
本轮按任务书要求，**只提交最小集成方案，不擅自实现**。

> 关键提醒：项目已存在可用的 DeepSeek Provider（`runtime/llm_provider.py`，经 litellm 调 `deepseek-flash`），
> 集成方案**优先复用它**，不新增第二套客户端，不改动 Agent 架构。

---

## 1. 调用链逐层追踪

目标链路：论文工作区 UI → 用户触发 AI 写作 → 前端命令/API → 后端业务服务 → Agent/模型层 → DeepSeek 官方 API → 返回 → 保存到章节。

| 层 | 位置 | 论文 AI 写作的实际状态 |
|---|---|---|
| UI | `packages/workbench-ui/src/components/ThesisPanel.tsx` | **无** AI 写作控件；唯一「生成」是「生成 Word 文档」（DOCX 导出） |
| 前端命令 | `apps/desktop/src/client.ts`、`packages/contracts/ts/client.ts` | **无** AI/生成命令；仅有 `createThesis/loadThesis/saveThesisChapter/thesisSearch/...` |
| Tauri 命令 | `apps/desktop/src-tauri/src/lib.rs`（`thesis_*`） | **无** AI 命令；15 个命令全是存储/检索/导出 |
| sidecar 路由 | `runtime/sidecar/server.py::_thesis` | **无** AI 路由；16 条分支为 create/load/update_chapter/set_template/export/claims/comments/search/verify/import/export/diff |
| 后端业务 | `runtime/thesis/service.py::ThesisService` | **纯存储 + 论文逻辑**，无模型调用；`create()` 用静态 `SKELETONS` 建章 |
| 论文业务模块 | `runtime/thesis/{model,docx,literature,evidence,review,bibliography,numbering,pdf}.py` | **无** llm/model/deepseek/generate 调用（全量 grep 为 0） |
| 模型层 | `runtime/llm_provider.py`（DeepSeek via litellm） | **存在**，但**只被** `runtime/harness/agent_runner.py`（Agent 回合）消费 |
| Agent 层 | `runtime/harness/agent_runner.py` + `runtime/adapters/openhands/adapter.py` | **存在**，经 `POST /v1/agent/runs` 驱动通用 Agent；**论文未接** |
| DeepSeek API | `https://api.deepseek.com`，模型 `deepseek-flash` | 链路本身存在（Agent 回合），论文路径未到达 |
| 保存到章节 | `runtime/thesis/service.py::update_chapter` → `store.save_thesis_chapter` | **存在**（真实落盘），但只有人工编辑/静态内容能写入，无模型产出写入 |

结论：模型调用层**存在但未接线到论文**。论文侧从 UI 到存储**完全没有模型调用点**。

---

## 2. 五项能力逐项判定

| 能力 | 判定 | 依据 |
|---|---|---|
| 1. 生成论文大纲 | **MISSING** | 无对应 UI/命令/路由/服务方法；大纲来自 `ThesisProfile.create()` 的静态 `SKELETONS`（`model.py:26`），非模型生成 |
| 2. 根据用户要求生成章节初稿 | **MISSING** | 无章节初稿生成入口；新建工作区写入的是静态模板正文 |
| 3. 根据已选文献辅助写作 | **MISSING** | 文献仅用于检索/导入/证据；无「基于文献写作」的调用 |
| 4. 改写、扩写和润色 | **MISSING** | 无对应操作与模型调用 |
| 5. 将生成内容保存到对应章节 | **MISSING（链路存在、无上游）** | `update_chapter`/`save_thesis_chapter` 真实可用，但没有任何模型产出写入它 |

判定口径：**静态模板/模拟响应不记为 AI 写作**。因此以上**不得**标为 REAL / PARTIAL / MOCK。

补充说明：`runtime/thesis/evidence.py` 中有 `simulated` 数据来源标记，明确「不得当作真实」；这与 AI 写作无关，但也再次说明本项目对「真实 vs 模拟」有严格口径。

---

## 3. 已存在、可复用的模型调用链

- **Provider**：`runtime/llm_provider.py::resolve_provider()`
  - 默认 DeepSeek：`DEEPSEEK_BASE_URL=https://api.deepseek.com`、`DEEPSEEK_MODEL=deepseek-flash`、`DEEPSEEK_KEY_ENV=DEEPSEEK_API_KEY`。
  - 密钥**只从环境/凭据引用读取**，`ProviderConfig.describe()` 只输出**掩码**（`keyPresent/keyLength/keyPrefix`），**不落盘、不打日志**。
  - `litellm_model()` 给出 litellm 前缀（`openai/deepseek-flash`）。
- **调用方式**：Agent 回合经 OpenHands 适配层使用该 Provider；模型调用在 Agent 回合层统一负责。
- **结论**：论文 AI 写作**不需要新模型客户端**，只需在论文服务里复用该 Provider 发起一次受控的模型调用。

---

## 4. 最小集成方案（本轮仅提交，未实施）

原则：复用现有 DeepSeek Provider；不新增第二套模型客户端；不重构 Agent 架构；保护 API Key；不把静态模板当 AI。

### 4.1 需要修改的文件

1. **`runtime/thesis/model.py`**（或新增 `runtime/thesis/writing.py`）
   - 新增 `ThesisWriter`：封装「生成大纲 / 生成初稿 / 文献辅助 / 改写扩写润色」的**提示构造 + 模型调用**。
   - 复用 `runtime.llm_provider.resolve_provider()` + `litellm_model()`，**不新建客户端**。
2. **`runtime/thesis/service.py::ThesisService`**
   - 新增方法：`outline(project_id, requirement)`、`draft_chapter(project_id, chapter_id, prompt)`、
     `rewrite(project_id, chapter_id, instruction)` 等；返回值带**来源标记**（`source: "deepseek"`、`model`、`tokens`），**不返回密钥**。
   - 产出写入**复用** `self.store.save_thesis_chapter(...)`，保留版本号，不新增存储结构。
3. **`runtime/sidecar/server.py::_thesis`**
   - 新增路由分支：`POST /v1/thesis/{project}/outline`、`POST /v1/thesis/{project}/chapters/{chapter}/write` 等，
     调 `ThesisService` 新方法；失败返回**真实错误**（Provider 未配置 / API 失败），不静默为空。
4. **`packages/contracts/ts/{client.ts,types.ts}` + `apps/desktop/src/client.ts`**
   - 增加对应 `invoke` 方法与类型。
5. **`packages/workbench-ui/src/components/ThesisPanel.tsx`**
   - 章节页新增「AI 生成大纲 / 生成初稿 / 改写扩写润色」按钮，调用上述命令，展示来源标记与真实错误。
6. **`apps/desktop/src-tauri/src/lib.rs`**
   - 注册对应 `#[tauri::command]`，经 `via_sidecar` 转发。
7. **测试**
   - `tests/unit/test_thesis_core.py` / `tests/integration/test_thesis_service.py` 增加：用**打桩 Provider** 验证调用链与落盘，
     并断言未配置 Key 时返回**明确错误**（不伪装成功）。

### 4.2 如何复用现有 DeepSeek Provider

- 调用 `resolve_provider()` 取 `ProviderConfig`；`require_key()` 在无 Key 时抛 `ProviderError`（文案含缺失的环境变量名）。
- 用 `litellm_model(config)` 得到模型标识，经 litellm 发一次 completion；把 `model`、`prompt_tokens/completion_tokens`（如可得）记入返回，**不记录 Key**。
- **保持** `llm_provider.py` 现有「密钥只读环境、describe 只掩码」的约束，不得新增任何落盘/打印 Key 的路径。

### 4.3 如何保护 API Key

- 沿用环境变量 `DEEPSEEK_API_KEY`，不写入配置文件、数据库、日志或前端。
- 前端只接收「是否已配置 Key」的布尔与模型/用量元数据；诊断面板仅显示 `apiKeyPresent`。
- 集成验收时只记录模型、请求状态、token 用量与脱敏证据，**不记录 Key**。

### 4.4 完成定义（DoD）

- 五项能力可分别触发，返回**真实模型响应**并**保存到对应章节**。
- 无 Key / API 失败时返回**明确错误**，不降级为静态模板，不伪装成功。
- 静态模板生成与模拟响应**不得**标为 AI 写作。

---

## 5. 本轮限制

- **未实现**任何 AI 写作代码，未改动 `runtime/thesis/` 的模型调用（当前为 0）。
- 未新增第二套模型客户端，未重构 Agent 架构。
- 因此发行包验收中 `ai_writing = BLOCKED`，**不宣称 AI 论文写作验收通过**。
