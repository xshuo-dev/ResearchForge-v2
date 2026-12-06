# ResearchForge v1.0.0 — 最终发布决定

日期：2026-12-01
任务：RF-RC21-FINAL-CLOSURE
决定：**不判定 GO；维持 CONDITIONAL GO**

---

## 1. 直接回答

| 问题 | 回答 |
|---|---|
| 是否正式 GO？ | **否**。3 项强制门禁未达：真实模型、许可证合规、安装包安装。 |
| 是否仍有 CONDITIONAL GO 项？ | **是**，见 `FINAL_RELEASE_GATE_MATRIX.md`。 |
| 是否具备 v1.0.0 发布条件？ | **源码与产品主体具备**；发布物料与合规未闭环，不能对外宣布正式版。 |
| 是否具备 GitHub 上传条件？ | **源码层面基本具备**（敏感扫描 0 命中、构建与测试通过）；**LICENSE 未定前不得公开上传**。 |
| 是否执行了 commit/push/部署？ | **否**。 |

## 2. 本轮真实完成

1. Rust 工具链核验并完成 `cargo check`（59.10s）、`cargo test`（9 passed）、
   Tauri release 构建（3m18s）、NSIS 安装包（2,457,476 bytes）。
2. 桌面应用真实启动：窗口“ResearchForge · 科研工作台”，sidecar `readyMs=964`、
   `port=53604`，无 token 请求返回 401，强杀应用后 sidecar 进程树 12 s 内退出。
3. Python 执行边界文档化并落到 API：`isolation=process`、`sandboxed=false`，
   6 项边界测试通过（含两项“无隔离”的诚实发现）。
4. 许可证审计：232 个 Python 包、4 个前端 bundle 包、409 个 Rust crate 全部有结论；
   发现并记录 `lmnr-claude-code-proxy` 专有依赖风险。
5. 生成 `CHANGELOG.md`、`THIRD_PARTY_NOTICES`、`LICENSE_REVIEW.md`。
6. 37 项根目录临时文件完成分类：2 项保留、35 项归档（SHA-256 全部 MATCH）、0 删除。
7. 全量回归 **963 passed / 5 skipped / 4 deselected**；RC21 专项 30 passed；
   Durable/Recovery/Release 150 passed；RC12–RC20 195 passed。

## 3. 阻塞项（按优先级）

| # | 阻塞 | 影响 | 需要 |
|---|---|---|---|
| 1 | 项目 LICENSE 未确定 | 无法合法公开源码/分发 | 负责人书面决定 |
| 2 | `lmnr-claude-code-proxy`（Proprietary） | 打包 venv 分发侵权风险 | 排除该包或取得 Laminar 授权 |
| 3 | 真实付费模型未调用 | 模型能力与成本无法验收 | 一次有界调用授权 |
| 4 | NSIS 静默安装 exit 2 | 安装流程未端到端验证 | 普通交互桌面复验或 MSI |
| 5 | MSI 打包 WiX 下载失败 | 无 MSI 产物 | 可写缓存 + 网络 |
| 6 | Crossref SSL 不可达 | 真实文献核验不完整 | 网络恢复后复跑 |

## 4. 发布物料状态

| 物料 | 状态 |
|---|---|
| `README.md` | 存在（13,943 bytes），需按 v1.0.0 复核 |
| `CHANGELOG.md` | **本轮新增** |
| `THIRD_PARTY_NOTICES` | **本轮新增**（683 行，232 + 4 + 409 项） |
| `LICENSE` | **未创建**（BLOCKED，见 `LICENSE_REVIEW.md`） |
| `THIRD_PARTY_LICENSE_AUDIT.md` | **本轮新增** |
| 安装说明/部署说明 | 已有 `deploy/README.md`，需复核 |
| Release Notes | 未生成（待 GO 后） |

## 5. 下一步（需用户批准后才执行）

1. 确认项目许可证与版权主体 → 生成 `LICENSE`；
2. 决定 `lmnr-claude-code-proxy` 处置 → 更新打包脚本；
3. 授权一次有界模型调用 → 关闭门禁 8；
4. 在普通桌面会话复验 NSIS 安装 → 关闭门禁 13；
5. 网络恢复后复跑 Crossref → 升级门禁 9；
6. 上述完成后重新独立验收；只有全部强制门禁 PASS 才允许改判 GO；
7. GO 之后再由用户批准 `git add/commit/push`、PR 与 GitHub Release。

## 6. 声明

本任务未执行：Git 提交、推送、合并、PR、GitHub Release、生产部署、生产数据库迁移、
付费模型调用、系统级沙箱安装。所有结论均来自本轮真实命令输出与文件证据。
