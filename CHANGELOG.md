# Changelog

本文件记录 ResearchForge 的阶段成果。格式参考 Keep a Changelog。
版本 `1.0.0` 目前处于**发布候选**状态，尚未执行正式发布。

## [Unreleased]

### Added

- Python 覆盖率门禁（53% floor，实测 55.54%）、`pip-audit` 依赖审计与 `pnpm audit` 扫描。
- Bandit SAST 配置；ADR 架构决策记录目录；新开发者上手指南 `docs/ONBOARDING.md`。
- 为 `runtime/` 下 139 处原本静默的 `except Exception` 添加日志记录。

### Changed

- `filelock` 3.32.7 → 4.5.1（修复 14 个 CVE）；`pytest` 8.4.2 → 9.0.3（修复 PYSEC-2026-1845）。
- `litellm` → 1.108.30、`openhands-sdk` → 1.64.1（兼容性平衡）。
- 测试适配 `agent-client-protocol` 1.0 API（`TextContentBlock` / `AgentMessageChunk`）。

### Security

- Bandit 基线：0 High / 27 Medium / 29 Low。
- orjson 3.13.0 的 4 个 PYSEC 上游未修复；代码库未直接使用，CI 中记录忽略。

## [1.0.0] — 2026-12-01（Release Candidate）

### Added

- 科研项目工作台：自然语言创建项目、项目列表、论文工作区、文件与历史记录。
- 文献引擎：Crossref / OpenAlex 真实检索与 DOI 核验，元数据标准化、去重与来源追踪。
- Evidence Graph：Claim / Evidence / Source / Citation / Locator / Verification 实体与
  有向关系，支持支持/反驳/部分支持/不确定，验证历史 append-only。
- PDF 解析与证据定位：按页提取、物理页码与印刷页码区分、文本哈希、重复导入去重。
- 研究设计与数据分析：研究问题、方法、变量、实验设计；CSV/TSV/JSON/XLSX 导入，
  子进程执行分析代码，产物哈希与可复现记录。
- 论文写作与导出：章节管理、版本历史、真实 DOCX 与 PDF 导出。
- 质量门禁：Claim Verification、Citation Verification、质量评分、失败原因与自动返工。
- 多 Agent 协作：专业 Agent 注册、DAG 调度、并发、失败隔离、冲突检测。
- RC20 八步科研闭环：文献 → 证据 → 设计 → 分析 → 写作 → 质量 → 协作 → 交付，
  支持断点恢复与 `partial` 诚实状态。
- 项目级 RBAC（Schema v33）：用户、项目成员、viewer/editor/owner 角色、默认拒绝、
  权限审计；桌面单用户自动映射为 `local-owner`。
- Web 工作台新增证据图谱、质量门禁、多 Agent 协作、科研闭环四个页面（真实 API）。
- `--selftest` 无窗口自检、panic 诊断日志、sidecar 父进程看门狗。

### Changed

- 数据库 schema 由 v5 增量迁移至 v33；真实用户库升级 15 → 85 张表，缺表 0、丢行 0。
- Web 构建管线修复：Rollup 现在转译 `packages/workbench-ui` 的 TypeScript。
- `Models.tsx` 三处类型错误改为类型化实现（未使用 `any`，未关闭严格模式）。
- Desktop 升级为 Dark Harness UI 2.0：统一深色设计系统、对话页三栏工作台、
  25 个已实现页面主题统一；Web/Desktop `tsc` 0 错误，构建与 Rust release 通过。
- 桌面 Python 依赖闭包重新生成：排除专有 `lmnr-claude-code-proxy`，
  补齐数据分析所需的 `pandas` / `tzdata`。

### Fixed

- 文献核验：`record_verification()` 未建立 Evidence→Source 边，导致首次核验被图拒绝；
  现先幂等建立 provenance 再核验。
- 桌面端在 WebView2 默认数据目录被占用时启动崩溃（`0x800700AA`）；支持通过
  `RF_WEBVIEW_DATA_DIR` 隔离。
- 开发机构建时 `link.exe` 无法写系统 Temp（LNK1104）；文档记录 TMP/TEMP 重定向方案。
- 侧栏弱化文字对比度不足（`#657083` 在 `#0D1118` 上约 3.78:1）；改为
  `#7b869a` 后实测 5.15:1。

### Security

- API 密钥仅以 `keyPresent` / `keyPrefix` 形式返回，响应中不出现明文。
- 分析子进程剥离含 KEY/TOKEN/SECRET/PASSWORD/CREDENTIAL 的环境变量，`-I` 隔离
  `PYTHONPATH` 与 user site-packages。
- 分析执行**不是** OS 沙箱：API 明确返回 `isolation=process`、`sandboxed=false`。
- Sidecar 仅绑定 `127.0.0.1`，每次启动生成一次性 token；无 token 请求返回 401。

### Known limitations

- 真实付费模型调用未验证（无授权凭据）；模型驱动的写作与论断判定不计为通过。
- Semantic Scholar、arXiv、出版商 PDF 下载未验证。
- Python 分析执行无文件系统/网络隔离。
- Tauri MSI 打包依赖 WiX 下载，本环境未生成；NSIS 安装包已生成。
- 项目自身 `LICENSE` 尚未确定；`lmnr-claude-code-proxy` 为专有依赖，分发前必须排除或授权。

## 历史阶段

RC1–RC21 的逐阶段实现、测试与验收证据见：

- `docs/architecture/master_release/`（RC12–RC21 基线、Tracker、验收）
- `docs/architecture/master_release/final_closure/`（v1.0.0 发布门禁整改）
- `docs/acceptance/`（各阶段验收报告）
