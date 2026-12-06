# ResearchForge v1.0.0 — 最终独立验收

日期：2026-12-01
范围：RC12–RC21 产品化与 v1.0.0 发布准备（RF-MASTER-BASELINE-01）
方式：只读审计 + 本轮独立复跑 + 必要的授权内修复
最终结论：**CONDITIONAL GO**

---

## 1. 验收方法

1. 重新核验仓库、Schema、迁移、路由、前端与测试文件，不采信历史报告中的数字；
2. 本轮独立复跑关键测试切片（结果见第 2 节）；
3. 对每项能力要求“代码路径 + 测试/运行证据”，缺一即降级；
4. 区分四类证据：本地确定性测试、真实外部 API、真实模型调用、静态/模拟；
5. 不修改验收标准，不通过删除测试或放宽断言换取绿色。

本轮未执行：`commit`、`push`、`merge`、`reset`、`clean`、生产部署、生产库迁移、付费模型调用。

---

## 2. 本轮独立复跑证据

| 命令 | 结果 |
|---|---|
| `pytest tests/integration/test_rc21_{evidence_graph_api,rbac,python_execution_boundary,migration_v33}.py -q` | **30 passed in 14.85s**（RC21-F 复跑） |
| `pytest tests -q -k "rc12 or … or rc20"` | **195 passed, 1222 deselected in 62.36s** |
| `pytest tests/unit tests/integration -q -m "not realnetwork"`（本轮早前执行，日志留存） | **958 passed, 5 skipped, 4 deselected in 278.27s** |
| `pytest tests/integration/test_literature_verification_integration.py -q -m realnetwork` | **3 passed, 10 deselected in 7.42s** |

原始日志：`E:\ResearchForge_Backups\RF_MASTER_BASELINE_01\reports\`。

说明：5 个 skip 为环境门控（实时 provider / 平台），不掩盖失败；4 个 deselected 即
`realnetwork` 组，已单独运行。测试期间出现的 `PytestUnhandledThreadExceptionWarning`
来自解释器退出时后台线程，未导致任何用例失败，已记录未屏蔽。

---

## 3. 分维度验收矩阵

### 3.1 后端科研业务内核 — **PASS**

| 能力 | 证据 |
|---|---|
| Project Manager / 自然语言建项目 | `runtime/thesis/project_manager.py`；RC12 43 项 |
| 文献检索与解析 | `runtime/thesis/literature*.py`；RC13 24 项 |
| Evidence Graph（实体、关系、溯源、验证约束） | `runtime/thesis/evidence_graph.py`；RC14 27 项；RC21 API 10 项 |
| 研究设计 | `runtime/thesis/study_design.py`；RC15 24 项 |
| 数据分析与隔离执行 | `runtime/thesis/data_analysis.py`；RC16 23 项 |
| 论文写作与 DOCX/PDF 导出 | `runtime/thesis/writing_engine.py`、`pdf_export.py`；RC17 17 项 |
| 质量门禁与返工 | RC18 15 项 |
| 多 Agent 协作 | RC19 13 项 |
| 八步科研闭环 | RC20 9 项 + E2E 实跑 |
| 项目级 RBAC（v33） | `runtime/security/rbac.py`；10 项 |

服务层约束经真实 SQLite 验证：未知 ID、重复关系、非法关系被拒绝；无来源证据不能标记
`verified`；验证历史 append-only。

### 3.2 真实模型能力 — **NOT VERIFIED（BLOCKED：授权）**

- `DEEPSEEK_API_KEY` 未设置；`ARK_API_KEY` 属付费端点，未获授权；
- 本轮**未发起任何真实推理请求**，未产生费用；
- 网关、路由、CostGuard、审计、密钥脱敏为单测 PASS（29 项）；
- 因此“真实模型驱动的论文写作/论断判定”不能计为 PASS，也不得写入宣传材料。

关闭条件：一次明确授权的有界调用，记录 request id、model、tokens、elapsed、响应哈希。

### 3.3 真实文献能力 — **PASS（Crossref/OpenAlex）/ 部分 NOT VERIFIED**

- Crossref：HTTP 200，1.64 s，`10.1038/nature12373`，Nature，8 作者；
- OpenAlex：HTTP 200，1.17 s，2013 年，8 作者；
- 三例真实核验写入 Evidence Graph：`VERIFIED` / `NOT_FOUND` / `PARTIALLY_VERIFIED`，
  历史 3 行，未覆盖；
- 规则：网络失败 = `SOURCE_UNAVAILABLE`，绝不等于“文献不存在”；模型回答/搜索摘要不能产生 `VERIFIED`；
- Semantic Scholar、arXiv、出版商 PDF 下载、真实 429 行为：**NOT VERIFIED**，未假设通过。

### 3.4 Web 前端 — **PASS**

- `tsc --noEmit` 干净；构建产物 `app.js 7,929,111 bytes`、`app.css 150,852 bytes`；
- 27 个页面组件，新增 Evidence Graph、质量门禁、多 Agent 协作、科研闭环 4 个页面；
- 四页均调用 `LiveClient` 真实接口，具备 loading / error / empty / live-guard 状态，无静态假数据；
- 修复了既有构建缺陷（Rollup 未转译 workspace TS）与 `Models.tsx` 三个类型错误（类型化修复，未用 `any`）。

### 3.5 Desktop 客户端 — **PASS（构建与运行）/ PARTIAL（安装）**

- TypeScript 通过；客户端证据图方法与 Web 归一化一致；Tauri 请求白名单覆盖 `/v1/`；
- `cargo check` 59.10s、`cargo test` 9 passed、release 构建 3m18s；
- 应用真实启动：窗口“ResearchForge · 科研工作台”，sidecar `readyMs=964`、`port=53604`，
  无 token 请求 401，强杀后 sidecar 进程树 12 s 内退出；
- NSIS 安装包 2,457,476 bytes 已生成；**静默安装 exit 2（2026-12-02 自定义目录与默认目录复测均复现，未落地文件）**，MSI BLOCKED（WiX 下载）；
- 详见 `final_closure/DESKTOP_INSTALLATION_REPORT.md`。

### 3.6 完整科研闭环 — **PASS（确定性编排）/ 模型写作 NOT VERIFIED**

真实 HTTP sidecar + 真实 SQLite + 真实文件：

```
POST /v1/thesis/{project}/research-loop
run loop_6363b5eb2a354fc7 → completed, 8/8 steps, 0 blocked, 0 failed
DOCX 37,075 bytes, sha256 8d1fc0d699467de0858e2859b2dc166e958dbd5aef39be3e705608fcc7e1e544
```

反例：无文献时返回 `partial`，`literature`/`delivery` 标记 blocked 并给出原因，补齐后可
`resume` 完成——证明系统不编造内容。

边界：章节正文为种子文本，**未调用模型**；编排、持久化、门禁、交付为真实验证。

### 3.7 安全与发布准备 — **PARTIAL**

| 项 | 状态 | 说明 |
|---|---|---|
| 项目级 RBAC | PASS | 服务端强制，deny-by-default，审计落库 |
| 密钥扫描 | PASS | 本轮 0 命中；`.env.example` 为空占位 |
| 密钥脱敏 | PASS | 仅返回 `keyPresent`/`keyPrefix` |
| 数据库迁移安全 | PASS | 事务、幂等、失败不留残表、v5→v33 零丢行 |
| 备份与恢复 | PASS | 25.98 GB 备份 + 恢复演练 18/18 |
| Python 执行隔离 | PARTIAL | 凭据/超时有效；无 FS/网络隔离 |
| 多租户认证 | NOT VERIFIED | 身份为本地 header，仅适用 loopback 单机 |
| 依赖许可证 | **BLOCKED** | 审计完成；项目 `LICENSE` 未定；`lmnr-claude-code-proxy` 专有需排除/授权 |
| 安装包 / 升级包 | PARTIAL | NSIS 生成 PASS；静默安装 exit 2；MSI BLOCKED |

---

## 4. 本轮发现并修复的真实缺陷

| # | 缺陷 | 根因 | 修复 | 回归 |
|---|---|---|---|---|
| 1 | 首次文献核验永远无法写入图 | `record_verification()` 未建立 Evidence→Source 边，被图的不变量正确拒绝 | 在核验前幂等 `link_evidence_source` | 664 项通过；3 例真实核验落库 |
| 2 | Web 构建失败 | Rollup TS 插件未覆盖 `packages/workbench-ui` | 增加 workspace `include` | 构建成功 |
| 3 | `Models.tsx` 3 个类型错误 | 动态方法查表退化为 `never` | 类型化 `ProviderApi` + 泛型查表 | `tsc` 干净 |

第 1 项尤其重要：它说明“无来源不得 verified”的约束确实在生效，而不是文档口号。

---

## 5. 不得标记为 PASS 的项目

1. 真实模型推理与真实模型写作质量；
2. 真实模型驱动的 Claim Verification 判定（RC6.4 遗留状态未改变）；
3. NSIS/MSI 安装包的完整安装流程（便携启动与构建已验证）；
4. Semantic Scholar / arXiv / 出版商 PDF 下载 / 真实限流行为；
5. OS 级 Python 沙箱；
6. 多租户托管认证；
7. 视觉回归与无障碍审计。

---

## 6. 最终结论

| 维度 | 结论 |
|---|---|
| 后端科研业务内核 | **PASS** |
| 真实模型能力 | **NOT VERIFIED（BLOCKED：付费授权）** |
| 真实文献能力 | **PASS（Crossref/OpenAlex）**；其余 NOT VERIFIED |
| Web 前端 | **PASS** |
| Desktop 客户端 | **PASS（构建+运行）**；安装 PARTIAL |
| 完整科研闭环 | **PASS（确定性）**；模型写作 NOT VERIFIED |
| 安全与发布准备 | **PARTIAL** |

**总体：CONDITIONAL GO。**

RC21-F 整改后，Rust/Tauri 构建、桌面启动、Python 边界声明、临时文件治理与全量回归均
已完成。仍不满足无条件 GO 的原因是三项强制门禁：**真实付费模型未验证**、
**项目 LICENSE 未定且存在专有依赖**、**NSIS 安装包未完成安装验证**。不存在已发现的
功能性 FAIL 或数据完整性缺陷。

放行到正式 v1.0.0 需完成 `V1_RELEASE_READINESS.md` 第 5 节剩余条件，并重新独立验收。

本文件不构成 GitHub 上传、合并或生产部署授权；这些动作仍需用户明确批准。

---

## 7. UI 2.0 冻结复核（2026-12-02）

本轮只做 UI 基线冻结与发布收尾复测，未新增 RC22，未改变 RC12–RC21 验收结论。

| 复核项 | 结果 | 证据 |
|---|---|---|
| 工作区保护 | PASS | 分支 `fix/thesis-workspace-delivery-rc1`、HEAD `ca595a5e…`；501 项变更、0 删除；RC1 祖先 `02cb69cf…` 仍可达 |
| Web/Desktop TypeScript | PASS | 两处 `npx tsc --noEmit` 均 exit 0 |
| Web/Desktop 构建 | PASS | `app.js 7938559/7698671 bytes`，`app.css 161106 bytes` |
| Rust release | PASS | `Finished release profile ... in 1m 47s` |
| 25 导航路由 | PASS | 25/25 渲染，标题缺失 0，横向溢出 0 |
| Composer / 侧栏 / 键盘 | PASS | 底边 669/717/845/945；侧栏 248→64→248；Enter 拦截、Shift+Enter 放行、Tab 可移动 |
| 侧栏对比度 | PASS | `--rail-text-mute` 3.78 → 5.15 |
| Python 执行边界 | PASS | `test_rc21_python_execution_boundary.py` 6 passed in 10.54s |
| RC21 后端切片 | PASS | evidence_graph_api + rbac + python_boundary + migration_v33：30 passed in 11.48s |
| RC12–RC20 切片 | PASS | `-k "rc12 or ... or rc20"`：195 passed, 1223 deselected in 98.68s |
| 全量回归（非 realnetwork） | PASS | 963 passed, 5 skipped, 4 deselected in 367.95s |
| 真实网络文献测试 | PASS | `test_literature_verification_integration.py -m realnetwork`：3 passed, 10 deselected in 6.11s |
| NSIS 安装 | FAIL / BLOCKED | 静默安装 exit 2（自定义目录与默认目录），未落地文件；因未产生安装，卸载/重装/安装后启动均未执行，未用便携启动冒充 |
| 真实模型 | NOT VERIFIED / BLOCKED | `DEEPSEEK_API_KEY` UNSET；`ARK_API_KEY` SET 但未获付费授权，未发起请求 |
| ESLint / 组件测试 | NOT VERIFIED | 仓库无对应工具链 |
| 125%/150%/4K | NOT VERIFIED | 本机 DPI 96、最大 1920×1080，无法真实切换 |
| 项目 LICENSE | BLOCKED | 仍无 `LICENSE`；需负责人书面决定 |
| 专有依赖 | PARTIAL | `lmnr-claude-code-proxy` 已从发行闭包排除；`lmnr` Apache-2.0 保留 |

**UI 2.0 核心交付：PASS，已冻结。**

总体发布结论保持 **CONDITIONAL GO**。UI PASS 不能抵消以下强制门禁：
真实付费模型未验证、项目 LICENSE 未定、NSIS 安装未通过。

UI 复测细节见 `docs/architecture/ui_dark_harness/UI_TEST_REPORT.md` §12；
截图见 `docs/architecture/ui_dark_harness/screenshots/freeze-*.png`。

回归日志中出现的 `PytestUnhandledThreadExceptionWarning`（数据库文件在解释器退出时
已关闭）和 `PytestUnraisableExceptionWarning`（asyncio event loop closed）均为
后台线程/事件循环退出噪声，未导致任何用例失败；本轮未屏蔽、未删除测试。
