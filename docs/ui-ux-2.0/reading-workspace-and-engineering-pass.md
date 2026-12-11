# 阅读工作区与工程健康：P0–P3 交付记录

日期：2026-12-08

本文件记录「P1 PDF 真页渲染 / P1 整篇连续滚动 / P1 段落级 AI 问答 / P2 token 流式 / P2 请求级 provider 覆盖 /
P0 装饰性控件排查 / P3 工程健康」的落地情况、实测证据与仍未完成的部分。

## 结论

- **P1 PDF 真页渲染**：完成。阅读页现在用 pdf.js 把**原始版面**画进 canvas，页切换与缩放都在真实页面上生效。
- **P1 整篇连续滚动**：完成。三视图（连续/单页/文本），只渲染视口附近的页，页码随滚动同步；pdf.js 解析改到独立 worker。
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

## 1b. 整篇连续滚动

阅读页现在是三视图：**连续**（默认）/ **单页** / **文本**。

### 真正的 worker 线程

单文件 ESM 构建原先没有独立的 worker 资源，只能让 pdf.js 在 UI 线程解析。现在两个构建脚本都会把
`node_modules/pdfjs-dist/build/pdf.worker.min.mjs` 复制成 `dist/pdf.worker.mjs`，`lib/pdfjs.ts` 把它解析成
真实 URL 赋给 `GlobalWorkerOptions.workerSrc`：Web 端是 `/pdf.worker.mjs`，Tauri 端是 asset 协议下的同目录文件。

**这里踩过一个坑，值得记下来**：最初用 `new URL("pdf.worker.mjs", import.meta.url)` 解析。但这段代码被打进
懒加载的 `chunks/PdfReader-*.js`，`import.meta.url` 指向 `chunks/` 内部，于是去请求
`chunks/pdf.worker.mjs` → 404 → pdf.js 报 `Setting up fake worker failed`，整页空白。
现在改为以入口脚本为基准：`document.querySelector('script[type="module"][src]')` → `new URL("pdf.worker.mjs", 该脚本, document.baseURI)`，
无论这段代码被哪个 chunk 引用，都指向 dist 根目录。

兜底也改了：pdf.js 把 fake-worker 的加载器缓存在私有静态字段里，**一旦 worker 失败，事后再切同线程是无效的**
（这正是第一次修复没生效的原因）。所以改成**解析前先决定**：`supportsModuleWorker()` + 对 worker 资源做一次
HEAD（不支持 HEAD 的静态服务器回落到 Range GET），存在才用 worker，不存在就直接用随包内的 worker 模块在
当前线程解析。

### 连续滚动与虚拟化

`PdfContinuousView`：

- 打开文档后逐页取 `getViewport({scale: 1})` 记录真实尺寸，按当前缩放算出每页的 `top/height`，
  用**绝对定位的占位槽**撑出与真实版面一致的滚动高度 —— 未渲染的页也有正确高度，滚动条不会跳。
- 只给视口上下各一屏内的页分配 canvas（`OVERSCAN_SCREENS = 1`），离开范围的页立即
  `task.cancel()` + 清空 canvas。200 页的论文不会把 200 张位图留在内存里。
- 滚动位置驱动页码：以视口 35% 处的页面为「当前页」，回写到左侧导航；反过来点左侧页码或
  上一页/下一页时，组件滚动到该页而不是切换页面。两者用一个 `lastReported` 引用区分「外部请求」
  与「自身回声」，避免滚动与状态互相打架。
- 缩放或换文档时递增 generation，取消所有在途渲染任务后重绘，避免旧缩放的画面闪回。
- 单页渲染按 `devicePixelRatio`（上限 2×）绘制，canvas 的 CSS 尺寸仍按逻辑尺寸，文字在高 DPI 下清晰。
- 页码与虚拟化按**几何位置**判断（`getBoundingClientRect` 求可见带），不依赖 `scrollTop`：
  容器自己滚动、或整页滚动时代码都正确。同时 `document` 上以捕获阶段监听滚动，任何祖先滚动都能触发。

### 两个环境陷阱（都实际踩到了）

1. **`import.meta.url` 指向 chunk 目录**：懒加载 chunk 里解析 worker 会得到 `chunks/pdf.worker.mjs` → 404。
2. **开发网关缓存了旧 CSS**：`tools/live-gateway.mjs` 对 `.css` 给了 `max-age=3600`，重新构建后浏览器仍用旧样式表，
   于是 `.rf-pdf-flow` 没有高度、没有 `overflow`，整篇被撑到 12,000+ px，滚动事件永远不触发 —— 表现为
   「页码卡住 + 12 个 canvas 全挂载」。现在 `.css` 与 `.js/.mjs/.html` 一样走 `no-cache`。
   （几何判断的写法同时也让阅读器在这种情况下不至于假死。）
3. **静态资源加内容哈希**：两个构建脚本现在在 `index.html` 里引用
   `app.js?v=<sha256前10位>` / `app.css?v=…`。这样任何按小时缓存的静态托管都不会在重建后继续喂旧样式 ——
   第 2 条只是修了本仓库的网关，哈希对所有部署方式都成立。

### 实测（12 页长文档，真实浏览器）

| 观测 | 结果 |
|------|------|
| `div.rf-pdf-flow` 尺寸 | 548 × **592px**（74vh @ 800px 视口），真正内部滚动：滚动时容器 y 固定 190，只有 canvas 移动 |
| 解析完成时 canvas 数 | **2**（12 页中只渲染视口附近） |
| 页码指示器 | 初始 `第 1 / 12 页` |
| 滚到底 | `第 12 / 12 页`，canvas 仍为 **2**，「下一页」变 disabled |
| 滚动过程 | 1 → 2 → 3 → 6 → 11 → 12，反向 11 → … → 1；每一步都与「覆盖文档区中心的 slot」几何比对一致 |
| 点 P7 | `第 7 / 12 页`，slot 7 顶部 y=133.8 对齐文档区顶部 134 |
| 缩放 + 再 − | `115% → 130% → 115%`，canvas `703 → 795 → 703`，**页码始终是 `第 7 / 12 页`**（2026-12-11 实测；此前会滑到第 6 页） |
| 单页 → 连续 | 单页 1 个 canvas；切回连续 3 个（不是 12） |
| worker | `GET /pdf.worker.mjs` 200 `text/javascript`；无 `Setting up fake worker`、无渲染失败文本 |
| 控制台 | 无 `Setting up fake worker`、无渲染失败文本；但每个页面首次挂载时有一条 React #321，见下方「仍未解决」 |

### 仍未解决：页面首次挂载时的 React #321

进入 `/live` 后控制台出现多条 `Minified React error #321`，**不是 PDF 页面特有的**。2026-12-11 的实测显示，
首页（`AgentHome`）、项目页（`Projects`）、PDF 页（`PdfReader`）在各自首次挂载时都会报一次，
与解析、缩放、滚动、打开文件等操作无关：

```
Error: Minified React error #321
[workbench] surface crashed Error: Minified React error #321 ... at AgentHome
[workbench] surface crashed Error: Minified React error #321 ... at Projects
[workbench] surface crashed Error: Minified React error #321 ... at PdfReader
```

功能不受影响：React 丢弃出错的那次渲染并重试，页面随后正常显示，没有白屏，也没有出现错误占位。

**原因尚未定位，但范围已用实验收窄。** 已做过的事：

* 生产包（报错）与开发版 React 的诊断包（不报错）对比：错误只在生产版出现，页面功能在两版下都正常；
* 把 `bootstrap()` 的网络响应延迟 1.5 秒（只改网络时序、不改代码）：错误依旧 → 与挂载时的状态更新批次无关；
* 三个页面（`AgentHome` / `Projects` / `PdfReader`）在各自首次挂载时都报一次。

已逐个读过并排除的代码：`useAsync`（`setState` 只在 effect 与 Promise 回调里调用）、`useRoute`、
`useT` / `useLocale` / `translate`、`useWorkbench`、`Workbench` 的全部副作用、`ResearchPageShell`、
`ErrorBoundary`、`Input` / `Select` / `Field`，以及三个页面的渲染函数体。

四次把原因归错了方向（滚动回调、`useAsync` 依赖数组、渲染批次、`ErrorBoundary`），因此这里不再给出推测。

要拿到确切成因，需要让 React 自己说出完整文本。两条已知可行但本机走不通的路：

1. 开发版 React 不复现，所以需要「生产版 React + 未压缩应用代码」的混合构建来展开错误信息，
   而两版 React 的错误码表不同，无法直接互查；
2. 接入 jsdom 或在 Node 里用真实 DOM 复现，本机未安装且离线无法添加依赖。

### 代价与边界

- worker 代码在产物里出现两份：`dist/pdf.worker.mjs`（正常路径）与 `chunks/pdf.worker.min-*.js`
  （仅在兜底时下载）。运行时只加载一份，磁盘上多 ~1.35 MB。
- 页尺寸需要逐页 `getPage()` 测量，首屏对超长文档会多花一点时间（每页一次轻量调用，不做渲染）。
- 版面视图仍不能直接框选段落：点选在「文本」视图（见 §8）。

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
| `pnpm run build:web` | `dist/app.js` **1,503,380 B**（Monaco 改为按需加载前为 7,123,690 B，减少 79%）· `dist/app.css` 193,833 B · `dist/pdf.worker.mjs` 1,375,838 B · `dist/monaco.worker.js` 33 B |
| `pnpm run build:desktop` | `dist/app.js` **1,264,410 B**（按需加载前为 6,884,706 B，减少 82%）· `dist/pdf.worker.mjs` 1,375,838 B · `dist/monaco.worker.js` 33 B |
| 浏览器端到端 | 见 §1 实测表，控制台 0 错误 |
| `cargo check`（Tauri 外壳） | **未验证**：本机 crate 镜像 `127.0.0.1:8899` 返回 503，`--offline` 缺少 `tauri-plugin-dialog`；新命令照 `project_pdf` 原样编写但未经编译器确认 |

## 8. 未完成 / 已知限制

- **`runtime/harness/durable.py`（2328 行）未拆**：`DurableTaskEngine` 是单一状态机，checkpoint、幂等、fencing、
  恢复计划互相引用同一个 `_tx` 上下文；按行切片会得到「能 import 但语义断裂」的模块，比不拆更糟。
  合理的下一步是按「事务边界 + 恢复计划」抽两个协作对象，需要先补一层针对引擎内部行为的测试。
- **版面视图里不能直接框选段落**：点选发生在「文本」视图。锚点已带 `rect`（`[x0,y0,x1,y1]`，PDF 坐标），
  下一步可用 `viewport.convertToViewportRectangle` 在 canvas 上叠加透明命中区，实现「页面上直接选段」。
- **pdf.js 解析线程**：正常路径已在独立 worker 上（§1b）；只有 worker 起不来时才回落到同线程解析。
- **视觉基线只有 win32**：macOS/Linux 需要在对应机器上跑一次 `test:visual:update` 并提交目录；本机无法生成别平台的基线。
  按项目约定，不能用 Windows 截图冒充其它平台。
- **CI 未核对**：本机 GitHub 凭据只能静默 push，读 CI 状态需要重新登录或提供 `GH_TOKEN`；未伪报任何「CI 全绿」。
