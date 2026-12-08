# 阅读工作区与工程健康：P0–P3 交付记录

日期：2026-12-08

本文件记录「P1 PDF 真页渲染 / P1 段落级 AI 问答 / P2 token 流式 / P2 请求级 provider 覆盖 /
P0 装饰性控件排查 / P3 工程健康」六项的落地情况、实测证据与仍未完成的部分。

## 结论

- **P1 PDF 真页渲染**：完成。阅读页现在用 pdf.js 把**原始版面**画进 canvas，页切换与缩放都在真实页面上生效。
- **P1 段落级 AI 问答**：完成。选中段落 → 自动注册文献条目 → `readLiterature` 返回 source/summary/keyPoints。
- **P2 token 级流式**：完成。`plan_stream()` 逐 delta 回调，走可注入 seam，5 个单测覆盖。
- **P2 请求级 provider 覆盖**：完成。请求级 override 不再写全局配置，并发两个 Agent 互不污染。
- **P0 装饰性控件**：全站静态审计 0 命中，人工复核确认无残留。
- **P3 拆分巨型文件**：`store.py` 5816 → 3235 行（-44%），拆出迁移表、共享常量、workbench 混合类。`durable.py` 未拆，理由见「未完成」。
- **P3 多平台视觉基线**：基线按平台分目录；当前平台没有基线时**带原因跳过**而不是红色失败，README 写明如何为 macOS/Linux 生成。
- **P3 密钥轮换**：模型中心新增「密钥轮换」卡片；轮换时间由侧车写入设置（写入即记录），只换密钥不动 provider/url/model，90 天以上给出提醒。

## 1. P1 — PDF 真页渲染

### 后端：新增原始字节通道

`GET /v1/projects/{id}/pdf-bytes?rel=…`

- 只接受 `.pdf`（否则 400），路径逃逸由 `projectfs.resolve_project_path` 拒绝（`../outside.pdf` → 400 `parent traversal is refused`）。
- 上限 40 MiB（`MAX_PDF_READER_BYTES`），超出返回 413 并说明原因，避免把一张扫描件塞进 webview。
- 返回 `{ rel, bytes, mime, dataBase64 }`。侧车自己不做栅格化，PDF 引擎与内嵌脚本都不会在宿主上执行。

### 前端：pdf.js 单文件构建的加载方式

`packages/workbench-ui/src/lib/pdfjs.ts`

- 单文件 ESM 构建没有独立的 `pdf.worker.mjs` 资源，`GlobalWorkerOptions.workerSrc` 无处可指。
- 走 pdf.js 官方的同线程路径：把 worker 模块挂到 `globalThis.pdfjsWorker`，`PDFWorker._setupFakeWorkerGlobal`
  直接使用它，不再尝试 `new Worker("./pdf.worker.mjs")`，也就没有必然失败的请求和噪声日志。
- 代价写清楚了：解析在 UI 线程；一次只渲染一页，成本可控。整篇连续滚动需要真正的 worker 资源。

`packages/workbench-ui/src/components/PdfPageCanvas.tsx`

- 按 `dataBase64` 缓存已解析文档，翻页/缩放只重绘；卸载时 `doc.destroy()`。
- `isEvalSupported: false`：只栅格化，不执行 PDF 里的任何脚本。

### 阅读页交互

- 文档区顶部新增工具条：`版面 / 文本` 双视图 + 上一页/下一页 + 缩放 −/+（60%–260%）+ 页码。
- 版面视图显示原始页面；文本视图保留按页筛选的段落列表用于选取与 AI 解释。

### 顺带修掉的契约缺陷

`/v1/projects/{id}/pdf` 之前把 `paragraphs` 返回成**数字**（`len(document.paragraphs)`），而
`PdfPageView.paragraphs` 声明的是数组。浏览器实测暴露了这一点：页头显示「3 页 · 3 个锚点 · **0 段**」，
点「文本」提示「该页没有可提取文本」，但锚点里明明有正文。

- 现在返回 `[{page, offset, text}]`，并保留 `paragraphCount` 作为计数。
- 修复后实测：`3 页 · 3 个锚点 · 3 段`，文本页签出现段落，点击后右侧卡片显示该段文本与「复制 / AI 解释这段」。

### 实测证据（真实浏览器，端口 4177 → 侧车 4317）

| 操作 | 观测 |
|------|------|
| 解析 `papers/demo.pdf` | canvas `class="rf-pdf-canvas"`，`width=703 height=910`，`aria-busy=false` |
| 页指示器 | `第 1 / 3 页`，缩放 `115 %` |
| 点「下一页」 | `第 2 / 3 页`，上一页按钮由 disabled 变可用，画布重绘 |
| 点「+」一次 | `130 %`，canvas 变 `795×1029`（795/703 = 130/115，严格成比例） |
| 缩到 100% | `612×792`，正好是 Letter 页 612×792 pt |
| 页面内 DOM | `textLayer` span 数量为 0 —— 可见内容是 canvas 绘制，不是文本层伪装 |
| 控制台 | 0 错误；`chunks/pdf-*.js` 与 `chunks/pdf.worker.min-*.js` 均 200 |

## 2. P1 — 段落级 AI 问答

- `PdfReader` 在首次解释前调用 `POST /v1/projects/{id}/collect` 把当前 PDF 注册为文献条目，拿到真实 `itemId`；
  没有 `itemId` 时 `readLiterature` 没有合法绑定对象。
- 选中段落后调 `readLiterature(projectId, itemId, { text })`，展示 `source / summary / keyPoints`。
- 实测：右侧「选中段落」卡片显示段落原文、`P 1` 来源标记、「复制」「AI 解释这段（需注册到文献库）」两个按钮。

## 3. P2 — token 级流式

`runtime/harness/plan_stream.py`

- `plan_stream(orchestrator, goal, on_token=…, max_tokens=…)` 用 `litellm.completion(stream=True)` 逐 delta 回调。
- UI 回调抛异常被隔离（慢 UI 不能中断模型调用）；真实错误包成 `OrchestratorError` 并保留原因。
- 走 `orchestrator._complete(..., stream=True)` 这个既有 seam，测试不触网。
- `tests/unit/test_plan_stream.py`：token 顺序与拼接、与非流式 `describe()` 一致、真实错误透传、空 goal 拒绝、UI 回调异常不影响结果（5 个用例）。

## 4. P2 — 请求级 provider 覆盖

`runtime/harness/request_provider.py`

- `resolve_request_provider(base_factory, override)`：支持 `provider/baseUrl/model/apiKey/keyEnv`，缺省字段回落全局。
- 空白 override 返回全局配置且**不修改**原对象；`key_source` 标为 `request override`。
- `agent_runner.start(provider_override=…)` 接入；并发两个 override 互不污染（有测试断言）。
- `tests/unit/test_request_provider.py`：5 个用例。

## 5. P0 — 装饰性控件全站排查

- 静态脚本扫描 `packages/workbench-ui/src/components` 下所有 `useState`，找「setter 被调用但 value 从未被读取」→ 0 命中。
- 人工复核 `Review.tsx`、`Skills.tsx`（正则误报）、`Mcp.tsx` / `Usage.tsx` 的 `DevStatus`（诚实的「未接入」标注，属设计）。
- 结论：无同类残留。

## 6. P3 — 工程健康

### 6.1 store.py 拆分

| 文件 | 行数 | 职责 |
|------|------|------|
| `runtime/sidecar/store.py` | 5816 → **3235** | `Store` 类：连接、迁移执行、任务/事件/预算/审批 |
| `runtime/sidecar/store_migrations.py` | +1621 | 33 个版本的 DDL（`MIGRATIONS`） |
| `runtime/sidecar/store_support.py` | +126 | `SCHEMA`、`SCHEMA_VERSION`、终态集合、`StoreError`、`_now`、`_json_dumps` |
| `runtime/sidecar/store_workbench.py` | +890 | 论文/协作/研究循环/会话的 JSON 列 CRUD（`WorkbenchStore` 混合类） |

`Store(WorkbenchStore)` 继承，对外方法名与调用方全部不变。`from runtime.sidecar.store import StoreError, SCHEMA_VERSION, _now`
等既有导入仍然有效（在 `store.py` 里再导出）。

拆分过程中真实踩到的坑（说明为什么这类重构必须有测试兜底）：混合类里用到了 `json`、`hashlib`，
第一版模块头没带齐，`test_rc17/rc18` 立刻以 `NameError` 报出来；补上后 86 个相关用例全绿。

### 6.2 多平台视觉基线

- `snapshotPathTemplate` 本来就按 `{platform}` 分目录，但只有 `win32/` 有基线；其他平台会因字体渲染差异直接失败。
- 新增 `tests/visual/baseline.ts`：当前平台没有基线目录时，**带原因跳过**
  （提示在该平台执行 `pnpm run test:visual:update` 并提交对应目录），而不是给一个和 UI 无关的红灯。
- `tests/visual/README.md` 增加「Platforms」小节，写清 per-platform 的原因与新增平台的两条命令。

### 6.3 密钥轮换

- 侧车在**写入密钥时**记录 `llm.key_rotated_at`（`POST /v1/provider` 与 `POST /v1/provider/import-env` 都记录），
  时间戳归后端所有，UI 只读，避免界面计时与真实密钥脱节。
- `GET/POST /v1/provider` 的状态里带上 `keyRotatedAt`（`ProviderStatus.keyRotatedAt?`，两类客户端均已映射）。
- 模型中心新增「密钥轮换」区块：上次轮换时间、已使用天数、90 天以上红色提醒、「轮换密钥」→「新密钥」→「确认轮换」。
- 轮换只提交 `apiKey`，`provider/baseUrl/model` 取自已保存状态 —— 换掉泄露的密钥不会顺手把工作区指向另一个模型。
- `tests/integration/test_provider_key_rotation.py`：未写入时无记录、写入即盖章、GET 回读一致且不回显密钥、只换密钥不动 provider/model、env 导入同样盖章（4 个用例）。

## 7. 验证

| 项目 | 结果 |
|------|------|
| `pnpm run test:visual` | 65 passed / 52 skipped（与基线一致；`baseline.ts` 在 win32 正常放行） |
| `pytest tests/unit tests/security tests/contracts tests/integration` | **1191 passed, 10 skipped**（439.7s） |
| `pytest` 拆分相关子集（store/conversation/writing/collab/loop/quality/project/literature） | 86 passed |
| `pytest` 轮换 + env 导入 + 文件审批/PDF 路由 | 17 passed |
| `pnpm run typecheck`（desktop + web） | 通过 |
| `pnpm run build:web` | `dist/app.js` 7,123,622 B · `dist/app.css` 193,343 B · `chunks/pdf-*.js` 649,693 B · `chunks/pdf.worker.min-*.js` 1,383,129 B |
| `pnpm run build:desktop` | `dist/app.js` 6,884,638 B · `dist/app.css` 193,360 B（同源 chunks） |
| 浏览器端到端 | 见 §1 实测表，控制台 0 错误 |
| `cargo check`（Tauri 外壳） | **未验证**：本机 crate 镜像 `127.0.0.1:8899` 返回 503，`--offline` 缺少 `tauri-plugin-dialog`；新命令照 `project_pdf` 原样编写但未经编译器确认 |

## 8. 未完成 / 已知限制

- **`runtime/harness/durable.py`（2328 行）未拆**：`DurableTaskEngine` 是单一状态机，checkpoint、幂等、fencing、
  恢复计划互相引用同一个 `_tx` 上下文；按行切片会得到「能 import 但语义断裂」的模块，比不拆更糟。
  合理的下一步是按「事务边界 + 恢复计划」抽两个协作对象，需要先补一层针对引擎内部行为的测试。
- **版面视图里不能直接框选段落**：点选发生在「文本」视图。锚点已带 `rect`（`[x0,y0,x1,y1]`，PDF 坐标），
  下一步可用 `viewport.convertToViewportRectangle` 在 canvas 上叠加透明命中区，实现「页面上直接选段」。
- **pdf.js 解析在 UI 线程**：见 §1。整篇连续滚动或超大扫描件需要真正的 worker 资源（构建期产出独立 chunk 并在运行时指定 `workerSrc`）。
- **视觉基线只有 win32**：macOS/Linux 需要在对应机器上跑一次 `test:visual:update` 并提交目录；本机无法生成别平台的基线。
  按项目约定，不能用 Windows 截图冒充其它平台。
- **CI 未核对**：本机 GitHub 凭据只能静默 push，读 CI 状态需要重新登录或提供 `GH_TOKEN`；未伪报任何「CI 全绿」。
